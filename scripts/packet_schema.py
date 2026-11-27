"""Shared packet field validation for merging and finalization."""

import hashlib
import json
import re
from pathlib import Path

ROOT = Path(__file__).resolve().parents[1]
PACKET_TEMPLATE = ROOT / "templates" / "finalization_packet.json"
CLOSURE_TEMPLATE = ROOT / "templates" / "runtime_closure.json"
UUID_PATTERN = re.compile(r"[0-9a-fA-F]{8}-[0-9a-fA-F]{4}-[0-9a-fA-F]{4}-[0-9a-fA-F]{4}-[0-9a-fA-F]{12}")
USER_DECISION_FIELDS = {"evidence": ("Evidence ID", "E"), "claims": ("Claim ID", "CL"),
                        "decisions": ("Decision ID", "DE"), "actions": ("Action ID", "A")}


def user_decision_rows(packet: dict) -> dict:
    """Select Coordinator-recorded user decisions and their reasoning links."""
    return {table: [row for row in packet.get(table, [])
                    if re.fullmatch(rf"{prefix}-USER-[0-9a-f]{{16}}", str(row.get(field, "")))]
            for table, (field, prefix) in USER_DECISION_FIELDS.items()}


def record_user_decision(packet: dict, question: str, answer: str) -> str:
    question, answer = " ".join(question.split()), " ".join(answer.split())
    if not question or not answer:
        raise ValueError("user_decision_question_and_answer_required")
    suffix = "USER-" + hashlib.sha256(question.encode()).hexdigest()[:16]
    evidence, claim, decision, action = (f"{prefix}-{suffix}" for _, prefix in USER_DECISION_FIELDS.values())
    statement = f"{question} User answer: {answer}"
    confidence = {"Confidence": "High", "Uncertainty": "None"}
    rows = {
        "evidence": {"Evidence ID": evidence, "Source": "Current user reply", "Summary": statement,
                     "Status": "Verified", **confidence},
        "claims": {"Claim ID": claim, "Claim": statement, "Evidence refs": evidence, "Status": "Supported", **confidence},
        "decisions": {"Decision ID": decision, "Decision": statement, "Claim refs": claim,
                      "Owner": "User", "Status": "Confirmed"},
        "actions": {"Action ID": action, "Action": "Apply the answer to the affected work and reconcile dependent results.",
                    "Decision ref": decision, "Owner": "Coordinator", "Status": "Open"},
    }
    for table, (field, _) in USER_DECISION_FIELDS.items():
        updated = rows[table]
        existing = packet[table]
        for index, row in enumerate(existing):
            if row.get(field) == updated[field]:
                existing[index] = updated
                break
        else:
            existing.append(updated)
    return decision


def shape_errors(value: object, template: object, path: str) -> list[str]:
    if isinstance(template, dict):
        if not isinstance(value, dict):
            return [f"{path} must be an object"]
        errors = [f"{path}.{key} is missing" for key in template if key not in value]
        for key in template.keys() & value.keys():
            errors.extend(shape_errors(value[key], template[key], f"{path}.{key}"))
        return errors
    if isinstance(template, list):
        if not isinstance(value, list):
            return [f"{path} must be a list"]
        if template:
            return [
                error
                for index, item in enumerate(value)
                for error in shape_errors(item, template[0], f"{path}[{index}]")
            ]
        return []
    if not isinstance(value, type(template)):
        return [f"{path} must be {type(template).__name__}"]
    return []


def _validate_shapes(packet: object, closure: object) -> None:
    errors = shape_errors(packet, json.loads(PACKET_TEMPLATE.read_text()), "packet")
    errors.extend(shape_errors(closure, json.loads(CLOSURE_TEMPLATE.read_text()), "closure"))
    if errors:
        raise ValueError("packet_schema_invalid: " + "; ".join(errors))


def normalize_runtime_closure(closure: dict[str, object]) -> None:
    for row in closure.get("runtime_closure", []):
        if not isinstance(row, dict):
            continue
        handles = UUID_PATTERN.findall(str(row.get("Completed worker handles", "")))
        if handles and str(row.get("Runtime status", "")).strip().lower() == "released":
            row["Completed worker handles"] = ", ".join(dict.fromkeys(handles))
            evidence = str(row.get("Closure evidence or blocker", ""))
            if str(row.get("Runtime status", "")).strip().lower() == "released" and any(
                handle.lower() not in evidence.lower() for handle in handles
            ):
                row["Closure evidence or blocker"] = f"{evidence.rstrip('.')} Completed handles: {', '.join(handles)}."
