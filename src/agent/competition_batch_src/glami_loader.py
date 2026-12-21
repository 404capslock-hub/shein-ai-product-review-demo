"""GLAMI-1M test archive reader. Downloads only when explicitly requested."""
from __future__ import annotations
import argparse
import csv
import hashlib
import json
import os
import shutil
import sys
import urllib.error
import urllib.request
import zipfile
from pathlib import Path, PurePosixPath
from typing import Any, Iterator

# Hugging Face Hub file; the complete test-only archive is large (~1.39 GB).
DEFAULT_URL = "https://huggingface.co/datasets/glami/glami-1m/resolve/befda45d8d4e8b8082bb8a1912d1f9eb9483991c/GLAMI-1M-dataset--test-only.zip?download=true"
EXPECTED_SHA256 = ""  # Supply only after verifying checksum from the chosen mirror.


def download_archive(cache_dir: Path, url: str | None = None, max_bytes: int | None = None,
                     expected_sha256: str = EXPECTED_SHA256) -> Path:
    cache_dir.mkdir(parents=True, exist_ok=True)
    target = cache_dir / "glami-1m-test-only.zip"
    url = url or os.environ.get("GLAMI_DATASET_URL") or DEFAULT_URL
    expected_sha256 = os.environ.get("GLAMI_EXPECTED_SHA256", expected_sha256)
    mirrors = [x.strip() for x in os.environ.get("GLAMI_DATASET_MIRRORS", "").split(";") if x.strip()]
    urls = list(dict.fromkeys([url, *mirrors]))
    if target.is_file() and target.stat().st_size > 0:
        if expected_sha256 and _sha256(target) != expected_sha256:
            target.unlink()
        else:
            return target
    temp = target.with_suffix(".zip.part")
    errors=[]
    for candidate in urls:
        offset = temp.stat().st_size if temp.exists() else 0
        headers={"User-Agent": "shein-agent-demo/1.0"}
        if offset:
            headers["Range"] = f"bytes={offset}-"
        request = urllib.request.Request(candidate, headers=headers)
        try:
            with urllib.request.urlopen(request, timeout=90) as response:
                is_resume = offset > 0 and response.status == 206
                if offset and not is_resume:
                    offset = 0  # Server ignored Range; restart cleanly.
                length = response.headers.get("Content-Length")
                total = offset + int(length) if length and length.isdigit() else None
                if total is not None and max_bytes is not None and total > max_bytes:
                    raise ValueError(f"Remote archive is at least {total} bytes, above configured limit {max_bytes}.")
                with temp.open("ab" if is_resume else "wb") as out:
                    while True:
                        chunk=response.read(1024 * 1024)
                        if not chunk: break
                        out.write(chunk)
                        if max_bytes is not None and out.tell() + offset > max_bytes:
                            raise ValueError("Download exceeded configured maximum size.")
            digest = _sha256(temp)
            if expected_sha256 and digest.lower() != expected_sha256.lower():
                raise RuntimeError(f"SHA-256 mismatch: {digest}")
            temp.replace(target)
            return target
        except Exception as exc:
            errors.append(f"{candidate}: {type(exc).__name__}: {exc}")
            # Keep .part for a later resumable retry; move to the next mirror.
            continue
    raise RuntimeError("All GLAMI download sources failed: " + " | ".join(errors))


def _sha256(path: Path) -> str:
    digest = hashlib.sha256()
    with path.open("rb") as stream:
        for chunk in iter(lambda: stream.read(1024 * 1024), b""):
            digest.update(chunk)
    return digest.hexdigest()


def safe_extract_member(archive: zipfile.ZipFile, member: str, dest: Path) -> Path:
    name = PurePosixPath(member)
    if name.is_absolute() or ".." in name.parts:
        raise ValueError(f"Unsafe archive path: {member}")
    output = dest.joinpath(*name.parts)
    output.parent.mkdir(parents=True, exist_ok=True)
    with archive.open(member) as src, output.open("wb") as dst:
        shutil.copyfileobj(src, dst)
    return output


def find_csv_member(archive: zipfile.ZipFile) -> str:
    candidates = [n for n in archive.namelist() if n.lower().endswith(".csv") and "test" in n.lower()]
    if not candidates:
        candidates = [n for n in archive.namelist() if n.lower().endswith(".csv")]
    if not candidates:
        raise RuntimeError("No CSV file found in GLAMI archive.")
    return min(candidates, key=lambda x: (x.count("/"), len(x)))


def _field(row: dict[str, str], *names: str) -> str:
    by_lower = {k.lower().strip(): (v or "").strip() for k, v in row.items()}
    for name in names:
        if by_lower.get(name.lower()) is not None and by_lower.get(name.lower()) != "":
            return by_lower[name.lower()]
    return ""


def iter_csv_rows(csv_path: Path, limit: int | None = None) -> Iterator[dict[str, str]]:
    with csv_path.open("r", encoding="utf-8-sig", newline="") as stream:
        reader = csv.DictReader(stream)
        if not reader.fieldnames:
            raise RuntimeError("GLAMI CSV has no header row.")
        count = 0
        for row in reader:
            yield row
            count += 1
            if limit is not None and count >= limit:
                break


def normalize_row(row: dict[str, str], image_root: Path | None = None) -> dict[str, Any]:
    image_id = _field(row, "image_id", "image", "id")
    image_path = None
    if image_root and image_id:
        candidates = [image_root / image_id, image_root / f"{image_id}.jpg", image_root / f"{image_id}.jpeg", image_root / f"{image_id}.png"]
        image_path = next((str(p.resolve()) for p in candidates if p.is_file()), None)
    return {
        "product_id": image_id or _field(row, "product_id", "item_id") or "unknown",
        "market": _field(row, "geo", "market", "country"),
        "language": _field(row, "language", "lang"),
        "category": _field(row, "category_name", "category", "label"),
        "title": _field(row, "name", "title", "product_name"),
        "description": _field(row, "description", "product_description"),
        "image_id": image_id,
        "image_path": image_path,
        "source": "GLAMI-1M",
        "compliance_label": None,
        "warning": "商品类别标签不是合规审核标签；此样本仅用于图文理解烟测。",
    }


def load_local(csv_path: Path, image_root: Path | None, limit: int) -> list[dict[str, Any]]:
    return [normalize_row(row, image_root) for row in iter_csv_rows(csv_path, limit)]


def extract_sample(archive_path: Path, output_dir: Path, limit: int = 20) -> list[dict[str, Any]]:
    output_dir.mkdir(parents=True, exist_ok=True)
    with zipfile.ZipFile(archive_path) as archive:
        csv_member = find_csv_member(archive)
        csv_path = safe_extract_member(archive, csv_member, output_dir / "metadata")
        rows = list(iter_csv_rows(csv_path, limit))
        # Try common folder conventions; do not unpack the whole image archive.
        # Index candidate image members once; avoid rescanning the full ZIP for
        # every sampled row (the archive contains many image entries).
        wanted_ids = {_field(row, "image_id", "image", "id") for row in rows}
        wanted_names = {f"{image_id}{ext}" for image_id in wanted_ids for ext in (".jpg", ".jpeg", ".png", ".webp") if image_id}
        image_members = {}
        for member in archive.namelist():
            basename = PurePosixPath(member).name
            if basename in wanted_names and not member.endswith("/"):
                image_id = basename.rsplit(".", 1)[0]
                image_members.setdefault(image_id, member)
        image_root = output_dir / "images"
        for image_id, member in image_members.items():
            safe_extract_member(archive, member, image_root)
        normalized = []
        for row in rows:
            record = normalize_row(row)
            member = image_members.get(record["image_id"])
            if member:
                record["image_path"] = str((image_root / Path(*PurePosixPath(member).parts)).resolve())
            normalized.append(record)
    (output_dir / "sample.jsonl").write_text("".join(json.dumps(r, ensure_ascii=False) + "\n" for r in normalized), encoding="utf-8")
    return normalized


def main() -> int:
    parser = argparse.ArgumentParser(description="Read a small GLAMI-1M sample; no download by default.")
    parser.add_argument("--cache-dir", type=Path, default=Path("data/cache/glami"))
    parser.add_argument("--archive", type=Path, help="Use an already downloaded test-only ZIP")
    parser.add_argument("--download", action="store_true", help="Explicitly download the large test-only ZIP")
    parser.add_argument("--url", help="Primary source URL; may also set GLAMI_DATASET_URL")
    parser.add_argument("--csv", type=Path, help="Read an extracted CSV instead of a ZIP")
    parser.add_argument("--images", type=Path)
    parser.add_argument("--output-dir", type=Path, default=Path("data/glami_sample"))
    parser.add_argument("--output-jsonl", type=Path, help="Write normalized product records to JSONL")
    parser.add_argument("--limit", type=int, default=10)
    parser.add_argument("--max-download-gb", type=float, default=2.0)
    args = parser.parse_args()
    if args.limit < 1:
        parser.error("--limit must be at least 1")
    try:
        if args.csv:
            records = load_local(args.csv, args.images, args.limit)
        else:
            archive = args.archive
            if args.download:
                archive = download_archive(args.cache_dir, args.url, int(args.max_download_gb * 1024**3))
            if not archive:
                parser.error("Provide --csv, --archive, or explicitly pass --download.")
            records = extract_sample(archive, args.output_dir, args.limit)
        if args.output_jsonl:
            args.output_jsonl.parent.mkdir(parents=True, exist_ok=True)
            args.output_jsonl.write_text("".join(json.dumps(r, ensure_ascii=False) + "\n" for r in records), encoding="utf-8")
            print(json.dumps({"status": "ok", "count": len(records), "output_jsonl": str(args.output_jsonl)}, ensure_ascii=False))
        else:
            print(json.dumps({"status": "ok", "count": len(records), "records": records}, ensure_ascii=False, indent=2))
        return 0
    except Exception as exc:
        print(json.dumps({"status": "error", "error_type": type(exc).__name__, "error": str(exc)}, ensure_ascii=False), file=sys.stderr)
        return 2

if __name__ == "__main__":
    raise SystemExit(main())
