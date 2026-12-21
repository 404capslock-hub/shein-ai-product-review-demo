#!/usr/bin/env python3
"""Batch inference adapter for O2 public tasks and C1-C3 contrasts.

This is an evaluation candidate: exact rule lookup + multimodal LLM adjudication.
It does not claim to be Keinan's final production Agent or to guarantee semantic correctness.
"""
from __future__ import annotations
import argparse, base64, hashlib, json, mimetypes, os, re, sys, time, urllib.error, urllib.request, uuid
from pathlib import Path
from typing import Any

PROJECT = Path(__file__).resolve().parents[3]
DEFAULT_O2 = PROJECT / "official" / "O2_AI商品审核官_资料包"
DEFAULT_BUILD = PROJECT / "artifacts" / "o2_rules"
LABELS = {"pass", "reject", "ambiguous"}
APPLICABILITY = {"applicable", "not_applicable", "unknown"}


def read_env() -> None:
    p = PROJECT / ".env"
    if not p.is_file(): return
    for raw in p.read_text(encoding="utf-8-sig").splitlines():
        s = raw.strip()
        if not s or s.startswith("#") or "=" not in s: continue
        k, v = s.split("=", 1)
        os.environ.setdefault(k.strip(), v.strip().strip("\"'"))


def jsonl(path: Path) -> list[dict[str, Any]]:
    rows=[]
    with path.open("r", encoding="utf-8-sig") as f:
        for no, line in enumerate(f, 1):
            if not line.strip(): continue
            obj=json.loads(line)
            if not isinstance(obj,dict): raise ValueError(f"{path}:{no}: row must be a JSON object")
            rows.append(obj)
    return rows


def sha256(data: bytes) -> str: return hashlib.sha256(data).hexdigest()


def load_rule_rows(o2_dir: Path) -> list[dict[str, Any]]:
    root=o2_dir / "01_规则包"
    rows=jsonl(root / "进阶规则60条.jsonl") + jsonl(root / "基础规则版本.jsonl")
    seen=set()
    for r in rows:
        key=(str(r.get("rule_id")), str(r.get("version")))
        if key in seen: raise ValueError(f"duplicate rule version: {key}")
        seen.add(key)
    return rows


def build_artifacts(o2_dir: Path, out: Path) -> str:
    rows=load_rule_rows(o2_dir)
    if len(rows) < 62: raise ValueError(f"expected R001-R060 and B001 versions; found {len(rows)} rule rows")
    rules_bytes=("".join(json.dumps(x,ensure_ascii=False,separators=(",",":"))+"\n" for x in rows)).encode("utf-8")
    policy=(o2_dir/"01_规则包"/"规则总则.md").read_bytes()
    notes=(o2_dir/"01_规则包"/"规则口径补充说明.md").read_bytes()
    proto=(o2_dir/"02_协议与评分"/"执行与评分协议.md").read_bytes()
    runner=Path(__file__).read_bytes()
    runner_hash=sha256(runner)
    digest=sha256(rules_bytes+policy+notes+proto+runner)
    version="o2-rules-"+digest[:16]
    out.mkdir(parents=True,exist_ok=True)
    (out/"rules.jsonl").write_bytes(rules_bytes)
    (out/"policy.md").write_bytes(policy)
    (out/"rule_notes.md").write_bytes(notes)
    (out/"protocol.md").write_bytes(proto)
    rule_hash=sha256(rules_bytes)
    manifest={"artifact_version":version,"entries":[{"rule_id":r["rule_id"],"rule_version":r["version"],"artifact_version":version,"path":"rules.jsonl","sha256":rule_hash} for r in rows],"source":"O2 public rule package","digest_inputs":{"rules.jsonl":rule_hash,"policy.md":sha256(policy),"rule_notes.md":sha256(notes),"protocol.md":sha256(proto),"runner.py":runner_hash}}
    (out/"artifact_manifest.json").write_text(json.dumps(manifest,ensure_ascii=False,indent=2)+"\n",encoding="utf-8")
    return version


def load_artifacts(path: Path) -> tuple[dict[tuple[str,str],dict[str,Any]],str,str]:
    manifest=json.loads((path/"artifact_manifest.json").read_text(encoding="utf-8"))
    digest_inputs=manifest.get("digest_inputs",{})
    payloads={name:(path/name).read_bytes() for name in ("rules.jsonl","policy.md","rule_notes.md","protocol.md")}
    for name,data in payloads.items():
        if digest_inputs.get(name)!=sha256(data): raise ValueError(f"{name} hash does not match artifact_manifest.json")
    runner_hash=sha256(Path(__file__).read_bytes())
    if digest_inputs.get("runner.py")!=runner_hash: raise ValueError("runner changed since build; rebuild artifacts before inference")
    recomputed=sha256(payloads["rules.jsonl"]+payloads["policy.md"]+payloads["rule_notes.md"]+payloads["protocol.md"]+Path(__file__).read_bytes())
    if manifest.get("artifact_version")!="o2-rules-"+recomputed[:16]: raise ValueError("artifact version digest mismatch")
    rows=jsonl(path/"rules.jsonl")
    rules={(str(r["rule_id"]),str(r["version"])):r for r in rows}
    return rules,str(manifest["artifact_version"]),(path/"policy.md").read_text(encoding="utf-8")+"\n"+(path/"rule_notes.md").read_text(encoding="utf-8")


def check_inputs(path: Path, input_root: Path, rules: dict[tuple[str,str],dict[str,Any]]) -> list[dict[str,Any]]:
    rows=jsonl(path); ids=set()
    if not rows: raise ValueError("input JSONL is empty")
    for i,t in enumerate(rows,1):
        for k in ("audit_unit_id","rule_id","rule_version","review_date","metadata","materials"):
            if k not in t: raise ValueError(f"row {i}: missing {k}")
        if t["audit_unit_id"] in ids: raise ValueError(f"duplicate audit_unit_id: {t['audit_unit_id']}")
        ids.add(t["audit_unit_id"])
        if not isinstance(t["metadata"],dict) or not isinstance(t["materials"],list): raise ValueError(f"row {i}: malformed metadata/materials")
        if (str(t["rule_id"]),str(t["rule_version"])) not in rules: raise ValueError(f"row {i}: no exact rule {t['rule_id']} {t['rule_version']}")
        for m in t["materials"]:
            rel=m.get("relative_path")
            if not isinstance(rel,str) or Path(rel).is_absolute() or ".." in Path(rel).parts or "\\" in rel: raise ValueError(f"row {i}: unsafe material path")
            p=(input_root/Path(rel)).resolve()
            if not p.is_relative_to(input_root.resolve()): raise ValueError(f"row {i}: material escapes input root")
            if not p.is_file(): raise FileNotFoundError(f"row {i}: missing material {rel}")
            if m.get("media_type") not in ("image/png","image/jpeg"): raise ValueError(f"row {i}: unsupported media type {m.get('media_type')}")
    return rows


def image_url(path: Path, media_type: str) -> str:
    data=path.read_bytes()
    if len(data)>32*1024*1024: raise ValueError(f"image exceeds 32 MiB: {path}")
    mime=mimetypes.guess_type(path.name)[0] or media_type
    if mime not in ("image/png","image/jpeg"): raise ValueError(f"unsupported image format: {mime}")
    return f"data:{mime};base64,"+base64.b64encode(data).decode("ascii")


def prompt_for(task: dict[str,Any], rule: dict[str,Any], policy: str) -> str:
    return """你是 O2 公开练习集的商品审核 Agent。只能使用本任务元数据、所附材料和下面提供的指定版本规则；不使用外部法规或常识补规则，也不能猜测图片不可读的内容。\n\n执行顺序：\n1. 先按规则原文判断适用性。已知条件足以证明不适用时，输出 applicability=not_applicable、label=pass、reason_code=rule_not_applicable。影响适用性的条件未知时，输出 unknown/ambiguous，并说明缺什么。\n2. 若适用，先处理单条规则写明的冲突和例外，再判断有清晰证据支持的不满足项，再判断会改变结论的未知项。已证实不满足且无优先冲突时为 reject；证据/必要事实未知时为 ambiguous；全部要求有依据地满足时为 pass。\n3. 每条视觉事实必须引用当前输入的 material_id 和 page_index。fact只写图中能直接支持的事实；不确定时不要编造。bbox仅在能定位时给归一化 [x1,y1,x2,y2]，否则省略。\n4. 只输出一个 JSON 对象，不要 Markdown。字段必须为 execution_status,label,applicability,reason_code,reason,evidence。completed 时 label 只能 pass/reject/ambiguous，applicability 只能 applicable/not_applicable/unknown；not_applicable 必须为 pass/rule_not_applicable；unknown 必须为 ambiguous。每条 evidence 为 material_id,page_index,fact，可选 bbox 和 rule_quote。\n5. 若任务材料读取/推理调用失败由程序记 error；不要把工具失败说成 ambiguous。\n\n公开总则与口径：\n"""+policy+"\n\n指定规则（精确版本）：\n"+json.dumps(rule,ensure_ascii=False)+"\n\n本条审核任务：\n"+json.dumps(task,ensure_ascii=False)


def call_model(task: dict[str,Any], rule: dict[str,Any], policy: str, input_root: Path) -> dict[str,Any]:
    key=os.environ.get("SHEIN_API_KEY","")
    if not key: raise RuntimeError("API key missing; configure SHEIN_API_KEY in project .env")
    base=os.environ.get("SHEIN_API_BASE_URL","https://api.deepseek.com").rstrip("/")
    model=os.environ.get("SHEIN_LLM_MODEL","deepseek-flash")
    content: list[dict[str,Any]] =[{"type":"text","text":prompt_for(task,rule,policy)}]
    for m in task["materials"]:
        p=(input_root/Path(m["relative_path"])).resolve()
        content.append({"type":"text","text":f"材料 material_id={m['material_id']} page_index={m['page_index']} role={m.get('role','')}"})
        content.append({"type":"image_url","image_url":{"url":image_url(p,m["media_type"])}})
    body=json.dumps({"model":model,"messages":[{"role":"user","content":content}],"temperature":0},ensure_ascii=False).encode("utf-8")
    req=urllib.request.Request(base+"/chat/completions",data=body,headers={"Authorization":"Bearer "+key,"Content-Type":"application/json"},method="POST")
    timeout=int(os.environ.get("SHEIN_API_TIMEOUT","90"))
    with urllib.request.urlopen(req,timeout=timeout) as response: data=json.loads(response.read().decode("utf-8"))
    raw=data["choices"][0]["message"]["content"]
    if isinstance(raw,list): raw="\n".join(str(x.get("text","")) for x in raw if isinstance(x,dict))
    raw=str(raw).strip()
    if raw.startswith("```"): raw=re.sub(r"^```(?:json)?\s*|\s*```$","",raw,flags=re.I)
    obj=json.loads(raw)
    if not isinstance(obj,dict): raise ValueError("model response is not a JSON object")
    return obj


def error_row(task:dict[str,Any],version:str,start:float,code:str,reason:str)->dict[str,Any]:
    return {"audit_unit_id":task["audit_unit_id"],"rule_id":task["rule_id"],"rule_version":task["rule_version"],"execution_status":"error","label":None,"applicability":None,"reason_code":"execution_error","reason":reason[:2000] or code,"evidence":[],"artifact_version":version,"trace_id":uuid.uuid4().hex,"latency_ms":round((time.time()-start)*1000,3),"cost_units":None,"error_code":code}


def visual_evidence_required(task:dict[str,Any],app:str)->bool:
    if app in ("not_applicable","unknown") or not task["materials"]: return False
    meta=task["metadata"]; ctx=meta.get("material_context",{})
    contexts=[ctx.get(m["material_id"],{}) for m in task["materials"]] if isinstance(ctx,dict) else []
    rid=task["rule_id"]
    if rid=="R002" and isinstance(meta.get("required_faces"),list):
        faces={x.get("face_id") for x in contexts if isinstance(x,dict)}
        if any(face not in faces for face in meta["required_faces"]): return False
    if rid=="R006" and contexts and all(isinstance(x,dict) and x.get("source_type") in ("design","render","unknown") for x in contexts): return False
    if rid=="R019" and not any(isinstance(x,dict) and x.get("face_id")=="front" for x in contexts): return False
    if rid=="R022" and meta.get("package_longest_edge_mm") is None: return False
    if rid in ("R024","R030") and contexts and all(isinstance(x,dict) and x.get("is_standard_front_view") is False for x in contexts): return False
    if rid=="R059" and meta.get("declared_color_name") in ("蓝色","蓝盒","蓝色练习盒"): return False
    return True


def normalize_prediction(task:dict[str,Any], result:dict[str,Any], version:str,start:float)->dict[str,Any]:
    status=result.get("execution_status","completed")
    label=result.get("label"); app=result.get("applicability")
    reason=str(result.get("reason","")).strip(); code=str(result.get("reason_code","")).strip()
    evidence=result.get("evidence",[])
    problem=None
    if status!="completed": problem="model returned non-completed status"
    elif label not in LABELS or app not in APPLICABILITY: problem="invalid label or applicability"
    elif not reason or not code: problem="missing reason or reason_code"
    elif not isinstance(evidence,list): problem="evidence must be an array"
    elif app=="not_applicable" and (label!="pass" or code!="rule_not_applicable"): problem="inconsistent not_applicable output"
    elif app=="unknown" and label!="ambiguous": problem="inconsistent unknown output"
    elif visual_evidence_required(task,app) and not evidence: problem="required visual evidence missing"
    if not problem:
        allowed={(m["material_id"],m["page_index"]) for m in task["materials"]}
        for e in evidence:
            if not isinstance(e,dict) or set(e)-{"material_id","page_index","fact","bbox","rule_quote"} or not {"material_id","page_index","fact"}<=set(e): problem="invalid evidence fields"; break
            if not isinstance(e.get("material_id"),str) or type(e.get("page_index")) is not int or (e["material_id"],e["page_index"]) not in allowed or not isinstance(e.get("fact"),str) or not e["fact"].strip(): problem="invalid evidence reference"; break
            if "rule_quote" in e and (not isinstance(e["rule_quote"],str) or not e["rule_quote"].strip()): problem="invalid rule_quote"; break
            if "bbox" in e:
                b=e["bbox"]
                if not isinstance(b,list) or len(b)!=4 or not all(type(x) in (int,float) and 0<=x<=1 for x in b) or not (b[0]<b[2] and b[1]<b[3]): problem="invalid evidence bbox"; break
    if problem: return error_row(task,version,start,"MODEL_OUTPUT_INVALID",problem)
    return {"audit_unit_id":task["audit_unit_id"],"rule_id":task["rule_id"],"rule_version":task["rule_version"],"execution_status":"completed","label":label,"applicability":app,"reason_code":code,"reason":reason,"evidence":evidence,"artifact_version":version,"trace_id":uuid.uuid4().hex,"latency_ms":round((time.time()-start)*1000,3),"cost_units":None}


def run_infer(args:argparse.Namespace)->int:
    rules,version,policy=load_artifacts(args.artifacts)
    rows=check_inputs(args.input,args.input_root,rules)
    if args.check_only:
        print(f"预检通过：{len(rows)} 条任务；所有规则版本和图片路径有效。未调用 API。")
        return 0
    read_env()
    if not os.environ.get("SHEIN_API_KEY"):
        print("未找到 SHEIN_API_KEY；请配置项目 .env。预检可用 --check-only。",file=sys.stderr); return 2
    selected=rows[:args.limit] if args.limit else rows
    done={}
    if args.resume and args.output.exists():
        for row in jsonl(args.output):
            uid=row.get("audit_unit_id")
            if uid in {t["audit_unit_id"] for t in rows} and row.get("execution_status")=="completed" and row.get("artifact_version")==version and (row.get("rule_id"),row.get("rule_version"))==(next(t["rule_id"] for t in rows if t["audit_unit_id"]==uid),next(t["rule_version"] for t in rows if t["audit_unit_id"]==uid)): done[uid]=row
    args.output.parent.mkdir(parents=True,exist_ok=True)
    results=dict(done)
    for i,t in enumerate(selected,1):
        if t["audit_unit_id"] in done: continue
        start=time.time()
        try:
            raw=call_model(t,rules[(str(t["rule_id"]),str(t["rule_version"]))],policy,args.input_root)
            pred=normalize_prediction(t,raw,version,start)
        except urllib.error.HTTPError as e:
            pred=error_row(t,version,start,f"HTTP_{e.code}",e.read().decode("utf-8",errors="replace")[:1000])
        except Exception as e:
            pred=error_row(t,version,start,type(e).__name__,str(e))
        results[t["audit_unit_id"]]=pred
        args.output.write_text("".join(json.dumps(results[x["audit_unit_id"]],ensure_ascii=False)+"\n" for x in rows if x["audit_unit_id"] in results),encoding="utf-8")
        print(f"[{i}/{len(selected)}] {t['audit_unit_id']} {pred['execution_status']}"+(f"/{pred['label']}" if pred['label'] else f" ({pred.get('error_code')})"))
    print(f"完成：{sum(1 for x in results.values() if x['execution_status']=='completed')}/{len(selected)} 条 completed；输出：{args.output}")
    return 0


def main()->int:
    p=argparse.ArgumentParser(description="O2 official and contrast batch inference adapter")
    sub=p.add_subparsers(dest="command",required=True)
    b=sub.add_parser("build",help="freeze public rules into a local artifact bundle")
    b.add_argument("--o2-dir",type=Path,default=DEFAULT_O2); b.add_argument("--out",type=Path,default=DEFAULT_BUILD)
    i=sub.add_parser("infer",help="batch infer official or contrast JSONL")
    i.add_argument("--input",type=Path,required=True); i.add_argument("--input-root",type=Path,required=True)
    i.add_argument("--artifacts",type=Path,default=DEFAULT_BUILD); i.add_argument("--output",type=Path,required=True)
    i.add_argument("--check-only",action="store_true"); i.add_argument("--resume",action="store_true"); i.add_argument("--limit",type=int,default=0,help="optional small API run; 0 means all")
    a=p.parse_args()
    try:
        if a.command=="build": print("规则产物已构建："+build_artifacts(a.o2_dir,a.out)); return 0
        return run_infer(a)
    except Exception as e:
        print(f"错误：{type(e).__name__}: {e}",file=sys.stderr); return 2

if __name__=="__main__": raise SystemExit(main())


