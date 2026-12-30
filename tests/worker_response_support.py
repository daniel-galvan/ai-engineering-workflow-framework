import hashlib
import json
import re
from datetime import datetime, timedelta
from pathlib import Path

from scripts import provider_runtime, validate_worker_runtime
from scripts.work_record_format import expand_work_record_with_snapshot, published_plan_path
from scripts.worker_runtime_evidence import export_worker_trace


PARENT = "00000000-0000-0000-0000-000000000101"
CHILD = "00000000-0000-0000-0000-000000000102"
_DISPATCH_COUNTS = {}


def published_handoff(root, record):
    """Only run-local link targets may differ from the verified response."""
    def retained(match):
        source = Path(match[1])
        if source == root / "work_record.md":
            return f"]({record})"
        if source.name == "implementation_plan.md":
            _, terminal = expand_work_record_with_snapshot((root / "work_record.md").read_text(), root)
            target = published_plan_path(terminal)
        else:
            digest = hashlib.sha256(source.read_bytes()).hexdigest()
            target = root.parent / "archive" / "_published_files" / digest / source.name
        assert target.read_bytes() == source.read_bytes()
        return f"]({target})"

    return re.sub(r"\]\((" + re.escape(str(root)) + r"/[^)]+)\)", retained, (root / "handoff_response.md").read_text())


def shared_test_scope():
    contract = Path(__file__).resolve().parents[1] / "contracts" / "workflow_execution.md"
    heading = "\n## Test Scope\n\n"
    section = contract.read_text().split(heading, 1)[1].split("\n## ", 1)[0]
    return heading.strip() + "\n\n" + section.strip()


def stage_worker_response(run, role, result, output="Synthetic worker response.", *,
                          provider_handle="/root/worker", child_thread_id=CHILD, include_runtime_configuration=True):
    """Build a fresh provider trace around one final response for merger tests."""
    root = Path(run["artifact_root"])
    key = (run["run_id"], role)
    count = _DISPATCH_COUNTS.get(key, 0)
    dispatch_seconds = 1 + count * 20
    bundle = json.loads(Path(run["activation_packet_bundle"]["path"]).read_text())
    packet = bundle["packets"][role]
    activation = root / f"{role}_activation.txt"
    message = validate_worker_runtime.dispatch_message(
        packet, validate_worker_runtime.activation_message(packet, {"objective": "Return the current result"}), activation)
    base = datetime.fromisoformat(run["prepared_at"].replace("Z", "+00:00"))

    def event(seconds, kind, **payload):
        return {"timestamp": (base + timedelta(seconds=seconds)).isoformat(), "type": kind, "payload": payload}

    bindings = json.loads((root / "role_bindings.json").read_text())
    parent_context = bindings.get("parent_context")
    parent_thread_id = parent_context["parent_thread_id"] if parent_context else PARENT
    parent = (Path(parent_context["provider_session"]) if parent_context
              else root / "worker_response_parent.jsonl")
    if parent.exists():
        parent_rows = [json.loads(line) for line in parent.read_text().splitlines()]
        if (not parent_rows or parent_rows[0].get("type") != "session_meta"
                or parent_rows[0].get("payload", {}).get("id") != parent_thread_id):
            raise ValueError("fixture_parent_session_mismatch")
    else:
        parent_rows = [event(0, "session_meta", id=parent_thread_id)]
    parent_rows.extend([
        event(1, "response_item", type="function_call", namespace="collaboration", name="spawn_agent",
              call_id="spawn", arguments=json.dumps({"task_name": provider_handle.rsplit("/", 1)[-1], "message": message,
                  "fork_turns": "none", "model": packet["model"], "reasoning_effort": packet["effort"]})),
        event(1, "event_msg", item={"type": "SubAgentActivity", "kind": "started",
              "agent_path": provider_handle, "agent_thread_id": child_thread_id,
              "model": packet["model"], "reasoning_effort": packet["effort"]}),
        event(2, "response_item", type="function_call_output", call_id="spawn",
              output=json.dumps({"task_name": provider_handle})),
        event(4, "event_msg", item={"type": "SubAgentActivity", "kind": "completed", "agent_path": provider_handle}),
    ])
    if count:
        parent_rows.extend([
            event(dispatch_seconds, "response_item", type="function_call", namespace="collaboration",
                  name="followup_task", call_id="followup", arguments=json.dumps({
                      "target": provider_handle, "message": "Return the current corrected result"})),
            event(dispatch_seconds + 1, "response_item", type="function_call_output", call_id="followup", output=""),
            event(dispatch_seconds + 4, "event_msg", item={"type": "SubAgentActivity", "kind": "completed",
                  "agent_path": provider_handle}),
        ])
    parent.write_text("\n".join(json.dumps(row) for row in parent_rows) + "\n")

    child = root / f"worker_response_child_{role}.jsonl"
    child_rows = [
        event(0, "session_meta", id=child_thread_id),
        event(dispatch_seconds + 1, "response_item", type="custom_tool_call", call_id="binding", name="exec",
              input='await tools.exec_command(' + json.dumps({"cmd": "cat " + str(activation)}) + ')'),
        event(dispatch_seconds + 2, "response_item", type="custom_tool_call_output", call_id="binding", output=activation.read_text()),
        event(dispatch_seconds + 3, "response_item", type="message", role="assistant", phase="final_answer",
                  content=[{"type": "output_text", "text": json.dumps({"output": output, "result": result,
                  **({"asset_manifest": {}} if (packet.get("worker_contract") or {}).get("asset_inventory") else {})})}]),
    ]
    runtime_context = {"turn_id": "00000000-0000-0000-0000-000000000103"}
    if include_runtime_configuration:
        runtime_context.update(model=packet["model"], effort=packet["effort"])
    child_rows.insert(3, event(dispatch_seconds + 2, "turn_context", **runtime_context))
    child.write_text("\n".join(json.dumps(row) for row in child_rows) + "\n")

    stamp = lambda seconds: (base + timedelta(seconds=seconds)).isoformat()
    observation = {"Provider handle": provider_handle, "Thread ID": child_thread_id, "Provider status": "idle",
        "Observed at": stamp(dispatch_seconds + 5), "Status source": "read_thread", "Last dispatch at": stamp(dispatch_seconds),
        "Latest turn started at": stamp(dispatch_seconds + 2), "Latest turn completed at": stamp(dispatch_seconds + 3),
        "Latest turn status": "completed", "Thread status": "idle"}
    ledger = provider_runtime.read_runtime_events(parent, parent_thread_id, run["runtime_evidence"]["run_started_at"])
    trace = export_worker_trace(ledger, child, role, observation, run_id=run["run_id"], artifact_root=root)
    Path(run["runtime_evidence"]["ledger"]).write_text(json.dumps(ledger))
    trace_path = root / f"worker_response_trace_{role}.json"
    trace_path.write_text(json.dumps(trace))
    _DISPATCH_COUNTS[key] = count + 1
    return trace_path, trace
