#!/usr/bin/env python3
"""Minimal image+text agent skeleton for the SHEIN AI challenge."""
from __future__ import annotations

import argparse
import base64
import json
import os
import sys
import time
import urllib.error
import urllib.request
from pathlib import Path
from typing import Any

MAX_INLINE_IMAGE_BYTES = 32 * 1024 * 1024
SUPPORTED_IMAGE_MIME_TYPES = {"image/jpeg", "image/png", "image/gif", "image/webp"}


def load_local_env() -> None:
    """Load simple KEY=VALUE entries from project .env without extra packages."""
    env_path = Path(__file__).resolve().parent.parent / ".env"
    if not env_path.is_file():
        return
    for raw_line in env_path.read_text(encoding="utf-8-sig").splitlines():
        line = raw_line.strip()
        if not line or line.startswith("#") or "=" not in line:
            continue
        key, value = line.split("=", 1)
        key, value = key.strip(), value.strip().strip("\"'")
        if key:
            os.environ.setdefault(key, value)


def load_input(path: Path) -> dict[str, Any]:
    with path.open("r", encoding="utf-8-sig") as stream:
        value = json.load(stream)
    if not isinstance(value, dict):
        raise ValueError("Input JSON must be an object.")
    for field in ("product_id", "title", "description"):
        if field not in value:
            raise ValueError(f"Missing required field: {field}")
    image_path = value.get("image_path")
    if image_path:
        image = Path(image_path)
        if not image.is_absolute():
            image = path.parent / image
        value["_resolved_image_path"] = str(image.resolve())
    return value


def _image_data_url(image_path: str) -> str:
    path = Path(image_path)
    size = path.stat().st_size
    if size > MAX_INLINE_IMAGE_BYTES:
        raise ValueError(f"Image is {size} bytes; inline DeepSeek images must not exceed 32 MiB.")
    with path.open("rb") as image_file:
        signature = image_file.read(16)
    if signature.startswith(b"\xff\xd8\xff"):
        mime_type = "image/jpeg"
    elif signature.startswith(b"\x89PNG\r\n\x1a\n"):
        mime_type = "image/png"
    elif signature.startswith((b"GIF87a", b"GIF89a")):
        mime_type = "image/gif"
    elif signature.startswith(b"RIFF") and signature[8:12] == b"WEBP":
        mime_type = "image/webp"
    else:
        mime_type = "application/octet-stream"
    if mime_type not in SUPPORTED_IMAGE_MIME_TYPES:
        raise ValueError(f"Unsupported image type for DeepSeek Vision: {mime_type}")
    encoded = base64.b64encode(path.read_bytes()).decode("ascii")
    return f"data:{mime_type};base64,{encoded}"


def _content_text(content: Any) -> str:
    if isinstance(content, str):
        return content
    if isinstance(content, list):
        parts = []
        for item in content:
            if isinstance(item, dict) and item.get("type") == "text":
                parts.append(str(item.get("text", "")))
        return "\n".join(parts).strip()
    return str(content)


def _parse_json_if_possible(value: str) -> Any:
    try:
        return json.loads(value)
    except json.JSONDecodeError:
        return value


class OpenAICompatibleClient:
    """Small stdlib client for providers exposing /chat/completions."""

    def __init__(self, base_url: str, api_key: str, timeout: int = 60):
        self.endpoint = base_url.rstrip("/") + "/chat/completions"
        self.api_key = api_key
        self.timeout = timeout

    def chat(self, model: str, messages: list[dict[str, Any]], api_key: str | None = None) -> str:
        key = api_key or self.api_key
        if not key:
            raise RuntimeError("API key is missing.")
        payload = json.dumps({"model": model, "messages": messages}, ensure_ascii=False).encode("utf-8")
        request = urllib.request.Request(
            self.endpoint,
            data=payload,
            headers={
                "Authorization": f"Bearer {key}",
                "Content-Type": "application/json",
            },
            method="POST",
        )
        try:
            with urllib.request.urlopen(request, timeout=self.timeout) as response:
                body = json.loads(response.read().decode("utf-8"))
        except urllib.error.HTTPError as exc:
            detail = exc.read().decode("utf-8", errors="replace")[:1200]
            raise RuntimeError(f"API HTTP {exc.code}: {detail}") from exc
        except urllib.error.URLError as exc:
            raise RuntimeError(f"API connection failed: {exc.reason}") from exc
        try:
            return _content_text(body["choices"][0]["message"]["content"])
        except (KeyError, IndexError, TypeError) as exc:
            raise RuntimeError("Unexpected API response: missing choices[0].message.content") from exc


def analyze_image(product: dict[str, Any], provider: str, client: OpenAICompatibleClient | None) -> str:
    image_path = product.get("_resolved_image_path")
    if not image_path:
        return "未提供商品图片，视觉分析已跳过。"
    if not Path(image_path).is_file():
        raise FileNotFoundError(f"Image file not found: {image_path}")
    if provider == "mock":
        return "[mock] 已接收图片；此处应由 VLM 描述可见文字、标识、图案和不确定区域。"
    assert client is not None
    image_url = _image_data_url(image_path)
    prompt = (
        "你是商品审核流程中的视觉观察模块。只描述图片中直接可见的内容：商品类型、可读文字/标识、"
        "宣传语、可能需要核实的视觉线索及无法辨认之处。区分观察与推测，不引用未提供的法规，"
        "不要输出最终合规结论。用简洁中文作答。"
    )
    return client.chat(
        os.environ.get("SHEIN_VLM_MODEL", "deepseek-flash"),
        [{"role": "user", "content": [
            {"type": "text", "text": prompt},
            {"type": "image_url", "image_url": {"url": image_url}},
        ]}],
        api_key=os.environ.get("SHEIN_VLM_API_KEY"),
    )


def analyze_text(product: dict[str, Any], image_observation: str, provider: str,
                 client: OpenAICompatibleClient | None) -> str:
    if provider == "mock":
        return json.dumps({
            "claims": ["Clinically proven", "eliminate fatigue instantly"],
            "absolute_or_efficacy_language": ["instantly", "eliminate fatigue"],
            "needs_verification": ["临床证明依据", "功效宣称适用的市场法规与证据"],
            "note": "Mock 示例，不是合规判定。",
        }, ensure_ascii=False)
    assert client is not None
    prompt = """你是商品审核流程中的文本预分析模块。只提取待核实的宣称与风险线索，不做通过/驳回结论，不自行编造法规要求。将图片观察当作模型线索而非已核实事实。请只返回合法 JSON 对象，字段为 claims（字符串数组）、absolute_or_efficacy_language（字符串数组）、needs_verification（字符串数组）、notes（字符串数组）。信息不足时写入 notes。"""
    content = {
        "market": product.get("market", "unspecified"),
        "title": product["title"],
        "description": product["description"],
        "image_observation": image_observation,
    }
    return client.chat(
        os.environ.get("SHEIN_LLM_MODEL", "deepseek-flash"),
        [
            {"role": "system", "content": prompt},
            {"role": "user", "content": json.dumps(content, ensure_ascii=False)},
        ],
        api_key=os.environ.get("SHEIN_LLM_API_KEY"),
    )


def run_audit(product: dict[str, Any], provider: str) -> dict[str, Any]:
    started = time.time()
    client = None
    if provider == "api":
        base_url = os.environ.get("SHEIN_API_BASE_URL", "https://api.deepseek.com")
        timeout = int(os.environ.get("SHEIN_API_TIMEOUT", "60"))
        client = OpenAICompatibleClient(base_url, os.environ.get("SHEIN_API_KEY", ""), timeout)
    image_observation = analyze_image(product, provider, client)
    text_observation = analyze_text(product, image_observation, provider, client)
    return {
        "product_id": product["product_id"],
        "market": product.get("market", "unspecified"),
        "status": "observations_only",
        "image_observation": image_observation,
        "text_observation": _parse_json_if_possible(text_observation),
        "elapsed_seconds": round(time.time() - started, 3),
        "disclaimer": "模型观察草稿；未连接规则库，不能视为合规审核结论。",
    }


def main() -> int:
    load_local_env()
    parser = argparse.ArgumentParser(description="Minimal SHEIN image+text agent skeleton")
    default_input = Path(__file__).resolve().parent.parent / "sample_input.json"
    parser.add_argument(
        "--input", type=Path, default=default_input,
        help=f"Path to input JSON (default: {default_input})",
    )
    parser.add_argument("--provider", choices=("mock", "api"), default="mock")
    parser.add_argument("--output", type=Path, help="Optional output JSON path; defaults to stdout")
    args = parser.parse_args()
    try:
        product = load_input(args.input)
        report = run_audit(product, args.provider)
        rendered = json.dumps(report, ensure_ascii=False, indent=2) + "\n"
        if args.output:
            args.output.write_text(rendered, encoding="utf-8")
        else:
            sys.stdout.write(rendered)
        return 0
    except Exception as exc:  # Keep execution failures distinct from audit labels.
        error = {"status": "error", "error_type": type(exc).__name__, "error": str(exc)}
        sys.stderr.write(json.dumps(error, ensure_ascii=False) + "\n")
        return 2


if __name__ == "__main__":
    raise SystemExit(main())
