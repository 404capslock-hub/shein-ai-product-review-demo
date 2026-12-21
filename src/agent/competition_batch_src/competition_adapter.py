"""Competiton input contract adapter; intentionally does not invent rule decisions."""
from __future__ import annotations
from typing import Any

REQUIRED_TASK_FIELDS = ("audit_unit_id", "rule_id", "rule_version", "materials")


def validate_audit_task(task: dict[str, Any]) -> list[str]:
    errors=[]
    for key in REQUIRED_TASK_FIELDS:
        if key not in task:
            errors.append(f"missing required field: {key}")
    if "materials" in task and not isinstance(task["materials"], list):
        errors.append("materials must be a list")
    for index, material in enumerate(task.get("materials", [])):
        if not isinstance(material, dict):
            errors.append(f"materials[{index}] must be an object")
            continue
        for key in ("material_id", "material_type", "page_index"):
            if key not in material:
                errors.append(f"materials[{index}] missing {key}")
    return errors


def select_rule_version(task: dict[str, Any], rule_specs: list[dict[str, Any]]) -> dict[str, Any] | None:
    """Select exact rule_id + version only; never silently fall back to latest."""
    wanted_id=str(task.get("rule_id", ""))
    wanted_version=str(task.get("rule_version", ""))
    return next((r for r in rule_specs if str(r.get("rule_id")) == wanted_id and str(r.get("version", r.get("rule_version", ""))) == wanted_version), None)


def build_execution_stub(task: dict[str, Any], rule_spec: dict[str, Any] | None) -> dict[str, Any]:
    errors=validate_audit_task(task)
    if errors:
        return {"execution_status":"error", "label":None, "error_code":"INVALID_TASK", "errors":errors}
    if rule_spec is None:
        return {"execution_status":"error", "label":None, "error_code":"RULE_VERSION_NOT_FOUND", "audit_unit_id":task["audit_unit_id"], "rule_id":task["rule_id"], "rule_version":task["rule_version"]}
    # Deliberately no fabricated label: rule predicate execution requires visual facts.
    return {"execution_status":"not_evaluated", "label":None, "audit_unit_id":task["audit_unit_id"], "rule_id":task["rule_id"], "rule_version":task["rule_version"], "materials":task["materials"], "reason":"Rule version resolved; predicate/fact evaluation is not implemented in this adapter."}
