"""Deterministic B001 evaluator over VLM/LLM-extracted structured facts.
Facts are observations, not raw-image verification; evidence must be reviewed upstream.
"""
from __future__ import annotations
from datetime import date
import re, unicodedata
from typing import Any


def _norm_model(value: Any) -> str:
    if not isinstance(value,str): return ""
    # B001 supplied rule says ignore ASCII spaces/hyphens and Latin case only.
    return value.replace(" ","").replace("-","").upper()


def _date(value: Any) -> date | None:
    if not isinstance(value,str): return None
    try:
        parsed=date.fromisoformat(value)
        if parsed.isoformat()!=value: return None
        return parsed
    except ValueError:
        return None


def _fact_status(facts: dict[str,Any]) -> str:
    return str(facts.get("readability","readable"))


def infer_b001(task: dict[str,Any], facts: dict[str,Any], spec: dict[str,Any]) -> dict[str,Any]:
    if task.get("rule_id")!="B001" or str(task.get("rule_version"))!=str(spec.get("rule_version")):
        return {"execution_status":"error","label":None,"error_code":"RULE_VERSION_MISMATCH"}
    meta=task.get("metadata") or {}
    unknown=[k for k in ("market","category","power_mode") if meta.get(k) is None]
    if unknown:
        return {"execution_status":"completed","label":"ambiguous","applicability":"unknown","reason_code":"applicability_unknown","missing_conditions":unknown,"checks":[]}
    if meta.get("market")!="Q" or meta.get("category")!="桌面灯" or meta.get("power_mode")!="可充电" or meta.get("is_multi_pack") is True:
        return {"execution_status":"completed","label":"pass","applicability":"not_applicable","reason_code":"rule_not_applicable","checks":[]}
    if _fact_status(facts)!="readable":
        return {"execution_status":"completed","label":"ambiguous","applicability":"applicable","reason_code":"blocking_unknown","checks":[{"check_id":"FACT_READABILITY","status":"ambiguous"}]}

    labels=[x for x in facts.get("package_labels",[]) if not x.get("void_mark",False)]
    certificates=[x for x in facts.get("certificates",[]) if not x.get("void_mark",False)]
    checks=[]
    # B001 explicit conflict scan has precedence over ordinary failures.
    numbers={str(x.get("material_number")) for x in labels if x.get("material_number") is not None}
    conflict=None
    if len(numbers)>1:
        conflict="active_package_labels_disagree"
    by_number={}
    for c in certificates:
        n=c.get("material_number")
        if n is not None:
            interval=(c.get("effective_start"),c.get("effective_end"))
            by_number.setdefault(str(n),set()).add(interval)
    if any(len(v)>1 for v in by_number.values()):
        conflict="same_number_certificates_have_different_validity"
    if facts.get("explicit_conflict"):
        conflict=str(facts["explicit_conflict"])
    if conflict:
        return {"execution_status":"completed","label":"ambiguous","applicability":"applicable","reason_code":"material_conflict","conflict":conflict,"checks":[{"check_id":"B001-C10","status":"ambiguous","fact":conflict}]}

    failed=[]; unknowns=[]
    def check(cid: str, state: str, detail: str):
        checks.append({"check_id":cid,"status":state,"detail":detail})
        if state=="reject": failed.append(cid)
        elif state=="ambiguous": unknowns.append(cid)

    if not labels:
        if facts.get("package_material_complete",True): check("B001-C1","reject","在完整清晰的包装检查范围内未发现有效标签")
        else: check("B001-C1","ambiguous","包装材料/范围不完整")
    else:
        label=labels[0]
        model=label.get("model"); material=str(label.get("material_number") or "")
        check("B001-C1", "pass" if model else "reject", "型号字段存在" if model else "型号字段缺失")
        declared=meta.get("declared_model")
        if model is None or declared is None:
            check("B001-C2","ambiguous","型号或申报型号不可确认")
        else:
            check("B001-C2","pass" if _norm_model(model)==_norm_model(declared) else "reject",f"包装型号={model}; 申报型号={declared}")
        if not material:
            check("B001-C3","reject","材料编号字段缺失")
        else:
            ok=bool(re.fullmatch(r"QLAB-[0-9]{6}",unicodedata.normalize("NFKC",material).strip()))
            check("B001-C3","pass" if ok else "reject",f"材料编号={material}")
        same_label=bool(model and material and label.get("label_box_id") is not None)
        check("B001-C4","pass" if same_label else "reject","型号和材料编号在同一标签记录中" if same_label else "型号与材料编号未能确认来自同一标签")
        size=meta.get("package_longest_edge_mm")
        threshold=spec.get("parameters",{}).get("small_package_threshold_mm")
        if not isinstance(size,(int,float)) or not isinstance(threshold,(int,float)):
            check("B001-C5","ambiguous","包装申报尺寸或版本阈值缺失/非法")
        elif size>=threshold:
            ok=label.get("carrier")=="outer_package"
            check("B001-C5","pass" if ok else "reject",f"{size}mm >= {threshold}mm，要求外包装标签")
        else:
            ok=label.get("carrier")=="outer_package" or (label.get("carrier")=="attached_tag" and label.get("connection_visible") is True)
            check("B001-C5","pass" if ok else "reject",f"{size}mm < {threshold}mm，小包装允许外包装或连接可见的固定附签")

    if not certificates:
        if facts.get("certificate_material_complete",True): check("B001-C6","reject","完整提交材料中未发现有效证明文件")
        else: check("B001-C6","ambiguous","证明文件材料未完整确认")
    else:
        cert=certificates[0]
        required=("material_number","covered_models","effective_start","effective_end")
        missing=[k for k in required if cert.get(k) in (None,"")]
        check("B001-C6","reject" if missing else "pass",f"证明字段缺失: {missing}" if missing else "证明文件四字段齐全")
        package_number=(labels[0].get("material_number") if labels else None)
        cert_number=cert.get("material_number")
        if package_number is None or cert_number is None:
            check("B001-C7","ambiguous","包装/证明编号不可确认")
        else:
            a=unicodedata.normalize("NFKC",str(package_number)).strip(); b=unicodedata.normalize("NFKC",str(cert_number)).strip()
            check("B001-C7","pass" if a==b else "reject",f"包装编号={a}; 证明编号={b}")
        covered=cert.get("covered_models")
        if not isinstance(covered,list) or meta.get("declared_model") is None:
            check("B001-C8","ambiguous","覆盖型号列表或申报型号不可确认")
        else:
            ok=any(_norm_model(x)==_norm_model(meta["declared_model"]) for x in covered)
            check("B001-C8","pass" if ok else "reject","申报型号在证明覆盖型号列表中" if ok else "证明覆盖型号不含申报型号")
        start=_date(cert.get("effective_start")); end=_date(cert.get("effective_end")); review=_date(meta.get("review_date"))
        if not start or not end or not review:
            check("B001-C9","reject","日期非法或缺失")
        elif start>end or not (start<=review<=end):
            check("B001-C9","reject",f"有效期 {start} 至 {end} 未覆盖审核日 {review}")
        else: check("B001-C9","pass",f"审核日 {review} 在闭区间 {start} 至 {end} 内")

    # Conflict was already checked first; any proven failure outranks unrelated unknowns.
    if failed: label="reject"; reason="proven_requirement_failure"
    elif unknowns: label="ambiguous"; reason="blocking_unknown"
    else: label="pass"; reason="all_checks_satisfied"
    return {"execution_status":"completed","label":label,"applicability":"applicable","reason_code":reason,"failed_checks":failed,"unknown_checks":unknowns,"checks":checks,"rule_version":spec["rule_version"]}
