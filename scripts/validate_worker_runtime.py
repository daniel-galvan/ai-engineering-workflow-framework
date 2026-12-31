#!/usr/bin/env python3
"""Validate worker binding delivery and unsafe runtime transitions."""

from __future__ import annotations

import argparse
import hashlib
import json
import re
import shlex
import subprocess
import sys
import tempfile
from datetime import UTC, datetime
from pathlib import Path

try:
    from artifact_layout import item_root
except ModuleNotFoundError:
    from scripts.artifact_layout import item_root


# Same-name aliases preserve compatibility exports and make that intent explicit to static analyzers.
try:
    from runtime_checks import (
        prepared_package_errors,
        worker_binding,
        trace_identity_errors as trace_identity_errors,
        activation_message,
        dispatch_message,
        dispatch_notice,
        delivery_start_errors,
        transition_error,
        rejected_result_errors,
        terminal_observation_errors as terminal_observation_errors,
        techops_check_errors as techops_check_errors,
        _trace_strings as _trace_strings,
        _listing_command as _listing_command,
        _listing_outputs as _listing_outputs,
        _verified_dispatch_content as _verified_dispatch_content,
        _authorized_read as _authorized_read,
        _literal_argument as _literal_argument,
        _tool_operations as _tool_operations,
        _python_read_targets as _python_read_targets,
        _read_targets as _read_targets,
        _dispatch_segment as _dispatch_segment,
        _read_output_prefixes as _read_output_prefixes,
        observed_dispatch_binding as observed_dispatch_binding,
        _instruction_contents as _instruction_contents,
        _ancestor_instruction_reads as _ancestor_instruction_reads,
        context_trace_errors as context_trace_errors,
        trace_errors,
    )
except ModuleNotFoundError:
    from scripts.runtime_checks import (
        prepared_package_errors,
        worker_binding,
        trace_identity_errors as trace_identity_errors,
        activation_message,
        dispatch_message,
        dispatch_notice,
        delivery_start_errors,
        transition_error,
        rejected_result_errors,
        terminal_observation_errors as terminal_observation_errors,
        techops_check_errors as techops_check_errors,
        _trace_strings as _trace_strings,
        _listing_command as _listing_command,
        _listing_outputs as _listing_outputs,
        _verified_dispatch_content as _verified_dispatch_content,
        _authorized_read as _authorized_read,
        _literal_argument as _literal_argument,
        _tool_operations as _tool_operations,
        _python_read_targets as _python_read_targets,
        _read_targets as _read_targets,
        _dispatch_segment as _dispatch_segment,
        _read_output_prefixes as _read_output_prefixes,
        observed_dispatch_binding as observed_dispatch_binding,
        _instruction_contents as _instruction_contents,
        _ancestor_instruction_reads as _ancestor_instruction_reads,
        context_trace_errors as context_trace_errors,
        trace_errors,
    )


try:
    from runtime_checks import (
        ACTIVE_STATUSES as ACTIVE_STATUSES,
        TERMINAL_STATUSES as TERMINAL_STATUSES,
        DESTRUCTIVE_TRANSITIONS as DESTRUCTIVE_TRANSITIONS,
        TRACE_METADATA_KEYS as TRACE_METADATA_KEYS,
        FORBIDDEN_CONTEXT_PATTERNS,
    )
except ModuleNotFoundError:
    from scripts.runtime_checks import (
        ACTIVE_STATUSES as ACTIVE_STATUSES,
        TERMINAL_STATUSES as TERMINAL_STATUSES,
        DESTRUCTIVE_TRANSITIONS as DESTRUCTIVE_TRANSITIONS,
        TRACE_METADATA_KEYS as TRACE_METADATA_KEYS,
        FORBIDDEN_CONTEXT_PATTERNS,
    )


try:
    from runtime_checks import TECHOPS_CHECKS as TECHOPS_CHECKS, THOUGHT_PATH as THOUGHT_PATH
except ModuleNotFoundError:
    from scripts.runtime_checks import TECHOPS_CHECKS as TECHOPS_CHECKS, THOUGHT_PATH as THOUGHT_PATH


ROOT = Path(__file__).resolve().parents[1]
V40_RUNTIME_FIXTURE = ROOT / "tests" / "fixtures" / "sentry_worker_runtime.json"
V41_CONTEXT_TRACE_FIXTURE = ROOT / "tests" / "fixtures" / "sentry_context_trace.json"
DELIVERY_WORKERS = {"implement": "implementer", "review": "reviewer", "validate": "tester", "handoff": "documenter"}


def _pending_rejections(root: Path) -> dict:
    ledger_path = root / "runtime_dispatches.json"
    if not ledger_path.exists():
        return {}
    ledger = json.loads(ledger_path.read_text())
    current = json.loads((root / "finalization_packet.json").read_text())["identity"]["Run ID"]
    pending = ledger.get("rejected_results", {})
    if not isinstance(pending, dict):
        raise ValueError("worker_rejection_receipt_invalid")
    for receipt in pending.values():
        path = Path(receipt["trace"])
        if (receipt["run_id"] != current or path.resolve().parent != root.resolve()
                or hashlib.sha256(path.read_bytes()).hexdigest() != receipt["sha256"]):
            raise ValueError("worker_rejection_receipt_invalid")
    return pending


def _documenter_recovery_snapshot(root: Path, trace_path: Path) -> Path | None:
    """Find the packet bound to the rejected Documenter's guarded dispatch."""
    trace = json.loads(trace_path.read_text())
    spawn = trace["spawn"]
    receipts = json.loads((root / "activation_receipts.json").read_text())
    if not spawn.get("dispatch_file"):
        # A rejected worker may have attempted a guarded read without proving complete delivery.
        bindings = json.loads((root / "role_bindings.json").read_text())
        candidates = set()
        for row in trace.get("tool_trace", []):
            for name, arguments in _tool_operations(row):
                if name != "exec_command":
                    continue
                command = arguments.get("cmd")
                if not isinstance(command, str):
                    continue
                segment = _dispatch_segment(command)
                head, separator, tail = (command.partition(" && ") if re.match(r"\s*(?:sha256sum|shasum)\s", command)
                                         else (command, "", ""))
                try:
                    tokens = shlex.split(head)
                except (TypeError, ValueError):
                    continue
                hashed = tokens[:-1] in (["sha256sum"], ["shasum", "-a", "256"])
                if hashed:
                    # A paired checksum can identify the staged packet for repair, even when the read was clipped.
                    target = tokens[-1]
                    if (not separator or target.startswith("-") or any(char in head for char in "$`<>|;&\n")
                            or _read_targets(tail)[:1] != [target]):
                        continue
                    targets = [target]
                elif segment or not separator and len(tokens) == 2 and tokens[0] == "cat":
                    targets = _read_targets(command)
                else:
                    continue
                call_id = row.get("call_id")
                paired = [item for item in trace.get("tool_trace", []) if isinstance(item, dict)
                          and item.get("type") in {"function_call_output", "custom_tool_call_output"}
                          and call_id and item.get("call_id") == call_id]
                if len(paired) != 1:
                    continue
                cwd = Path(arguments.get("workdir") or bindings["execution_repository"])
                for target in targets:
                    path = Path(target) if Path(target).is_absolute() else cwd / target
                    receipt = receipts.get(path.name, {})
                    candidate = {**trace, "spawn": {**spawn, "dispatch_file": str(path),
                        "dispatch_file_sha256": receipt.get("sha256"), "binding_agent": "documenter"}}
                    content = _verified_dispatch_content(candidate)
                    if (path.is_symlink() or path.resolve().parent != root.resolve()
                            or receipt.get("agent") != "documenter" or receipt.get("run_id") != trace.get("run_id")
                            or not content):
                        continue
                    output = [value for _, value in _trace_strings({"tool_trace": paired})]
                    if hashed:
                        checksum = re.escape(f"{receipt['sha256']}  {target}")
                        matched = any(re.search(r"(?:^|\n|\\n)" + checksum + r"(?=$|\n|\\n)", value)
                                      for value in output)
                    else:
                        start = segment[1] if segment else 0
                        end = min(segment[2] if segment and segment[2] is not None else len(content), start + 256)
                        matched = start < end and any(content[start:end] in value for value in output)
                    if matched:
                        candidates.add(path.resolve())
        snapshots = {receipt.get("packet_snapshot_sha256") for receipt in receipts.values()
                     if isinstance(receipt, dict) and receipt.get("agent") == "documenter"
                     and receipt.get("run_id") == trace.get("run_id")}
        if len(candidates) != 1 or len(snapshots) != 1 or not all(
                isinstance(value, str) and re.fullmatch(r"[0-9a-f]{64}", value) for value in snapshots):
            raise ValueError("documenter_packet_snapshot_dispatch_unresolved")
        dispatch = candidates.pop()
        receipt = receipts[dispatch.name]
        spawn = {**spawn, "dispatch_file_sha256": receipt["sha256"]}
    else:
        dispatch = Path(spawn["dispatch_file"])
        receipt = receipts[dispatch.name]
    if (dispatch.resolve().parent != root.resolve() or dispatch.is_symlink()
            or receipt.get("agent") != "documenter" or receipt.get("run_id") != trace.get("run_id")
            or receipt.get("sha256") != spawn.get("dispatch_file_sha256")
            or hashlib.sha256(dispatch.read_bytes()).hexdigest() != receipt["sha256"]):
        raise ValueError("documenter_packet_snapshot_dispatch_mismatch")
    digest = receipt.get("packet_snapshot_sha256")
    header = re.search(r"\nCoordinator handoff packet SHA256: ([0-9a-f]{64})\nTyped assignment:\n",
                       dispatch.read_text())
    if digest is None:
        if header:
            raise ValueError("documenter_packet_snapshot_receipt_missing")
        return None  # Older runs did not capture a packet at activation.
    if (not isinstance(digest, str) or not re.fullmatch(r"[0-9a-f]{64}", digest)
            or not header or header.group(1) != digest):
        raise ValueError("documenter_packet_snapshot_invalid")
    snapshot = root / ("documenter_packet." + digest + ".json")
    if snapshot.is_symlink() or hashlib.sha256(snapshot.read_bytes()).hexdigest() != digest:
        raise ValueError("documenter_packet_snapshot_invalid")
    if json.loads(snapshot.read_text()).get("identity", {}).get("Run ID") != trace.get("run_id"):
        raise ValueError("documenter_packet_snapshot_run_mismatch")
    return snapshot


def documenter_correction_snapshot(root: Path, packet: dict, *, historical: bool = False) -> Path | None:
    """Check upstream dependencies against the input to a completed but invalid handoff."""
    try:
        from planning_contracts import _worker_runtime_audit_errors, reasoning_graph_errors
    except ModuleNotFoundError:
        from scripts.planning_contracts import _worker_runtime_audit_errors, reasoning_graph_errors
    audits = [row for row in packet.get("runtime_audits", []) if row.get("Worker") == "handoff"]
    if not audits or not reasoning_graph_errors(packet):
        return None
    path = root / "finalization_packet.json"
    errors = _worker_runtime_audit_errors({"runtime_audits": audits}, path, {"handoff"},
                                          historical_recovery=historical)
    if errors:
        raise ValueError(";".join(errors))
    snapshot = _documenter_recovery_snapshot(root, root / audits[0]["Trace path"])
    if not snapshot:
        raise ValueError("documenter_packet_snapshot_required")
    staged = json.loads(snapshot.read_text())
    if (staged["identity"]["Run ID"] != packet["identity"]["Run ID"] or reasoning_graph_errors(staged)
            or staged.get("activation_repairs") != packet.get("activation_repairs")
            or staged.get("runtime_audits") != [row for row in packet["runtime_audits"] if row["Worker"] != "handoff"]):
        raise ValueError("documenter_packet_snapshot_mismatch")
    return snapshot


def _defer_downstream_rejection(root: Path, agent: str, role: str, receipt: dict) -> bool:
    """Keep an inactive downstream rejection pending while an upstream role repairs the candidate."""
    order = {"implementer": 0, "reviewer": 1, "tester": 2}
    if agent not in order or role not in order or order[agent] >= order[role]:
        return False
    try:
        from worker_runtime_evidence import _native_terminal_observations, dispatch_audit_errors
        from provider_runtime import read_runtime_events
    except ModuleNotFoundError:
        from scripts.worker_runtime_evidence import _native_terminal_observations, dispatch_audit_errors
        from scripts.provider_runtime import read_runtime_events
    try:
        bindings = json.loads((root / "role_bindings.json").read_text())
        if (bindings.get("lifecycle") != "remediation" or bindings.get("playbook") not in {
                "feature_delivery", "techops_issue_remediation", "sentry_issue_remediation"}):
            return False
        ledger = json.loads((root / "runtime_dispatches.json").read_text())
        if dispatch_audit_errors({"runtime_audits": []}, root / "finalization_packet.json", closure_only=True):
            return False
        native = read_runtime_events(Path(ledger["provider_session"]), ledger["parent_thread_id"],
                                     ledger["run_started_at"], tuple(Path(p) for p in ledger.get("identity_sessions", [])))
        trace_path = Path(receipt["trace"]).resolve()
        if (trace_path.parent != root.resolve()
                or hashlib.sha256(trace_path.read_bytes()).hexdigest() != receipt["sha256"]):
            return False
        trace = json.loads(trace_path.read_text())
        handle, dispatch = receipt["Provider handle"], receipt["Last dispatch at"]
        if (trace.get("run_id") != receipt["run_id"]
                or worker_binding(bindings, trace["spawn"].get("agent")) != role
                or rejected_result_errors(trace, handle, dispatch)):
            return False
        observed = _native_terminal_observations(native, [handle])
        return (len(observed) == 1 and observed[0]["Last dispatch at"] == dispatch
                and observed[0]["Thread ID"] == trace.get("thread_id"))
    except (OSError, ValueError, KeyError, TypeError, AttributeError):
        return False


def _recovery_errors(path: Path, role: str, handle: str, dispatch: str, provider_status: str) -> list[str]:
    try:
        trace = json.loads(path.read_text())
        current = json.loads((path.parent / "finalization_packet.json").read_text())
        bindings = json.loads((path.parent / "role_bindings.json").read_text())
        role = worker_binding(bindings, role)
        if (trace.get("run_id") != current["identity"]["Run ID"]
                or worker_binding(bindings, trace["spawn"].get("agent") or trace["spawn"].get("expected_agent")) != role):
            return ["rejected_result_current_binding_required"]
        errors = rejected_result_errors(trace, handle, dispatch)
        try:
            from provider_runtime import launch_binding_errors
        except ModuleNotFoundError:
            from scripts.provider_runtime import launch_binding_errors
        if "launch_errors" in trace and trace["launch_errors"] != launch_binding_errors(trace, path.parent, role):
            errors.append("rejected_result_launch_errors_mismatch")
        if not errors or provider_status.strip().lower() != "completed":
            error = transition_error("replace", provider_status, rejected_result=not errors)
            if error:
                errors.append(error)
        if role in current.get("activation_repairs", {}):
            errors.append("activation_repair_limit_reached")
        return errors
    except (OSError, ValueError, TypeError, KeyError, AttributeError) as error:
        return ["rejected_result_trace_invalid:" + str(error)]


def _recorded_recovery_identity(path: Path, expected_agent: str | None) -> tuple[str, str, str]:
    """Resolve only the pending rejection whose latest native dispatch matches its terminal trace."""
    try:
        from provider_runtime import latest_worker_dispatch, read_runtime_events, timestamp, validate_prepared_provider_source
        from worker_runtime_evidence import _native_terminal_observations
    except ModuleNotFoundError:
        from scripts.provider_runtime import latest_worker_dispatch, read_runtime_events, timestamp, validate_prepared_provider_source
        from scripts.worker_runtime_evidence import _native_terminal_observations
    root = path.resolve().parent
    bindings = json.loads((root / "role_bindings.json").read_text())
    trace = json.loads(path.read_text())
    role = worker_binding(bindings, trace["spawn"].get("agent") or trace["spawn"].get("expected_agent"))
    if expected_agent and worker_binding(bindings, expected_agent) != role:
        raise ValueError("rejected_result_current_binding_required")
    receipt = _pending_rejections(root).get(role)
    if not receipt or Path(receipt["trace"]).resolve() != path.resolve():
        raise ValueError("worker_rejection_receipt_invalid")
    handle, dispatch = receipt["Provider handle"], receipt["Last dispatch at"]
    ledger = json.loads((root / "runtime_dispatches.json").read_text())
    contract = bindings["runtime_evidence"]
    if (Path(contract["ledger"]).resolve() != root / "runtime_dispatches.json"
            or ledger.get("identity_sessions", []) != contract.get("identity_sessions", [])):
        raise ValueError("runtime_dispatch_ledger_mismatch")
    source = Path(ledger["provider_session"])
    validate_prepared_provider_source(bindings, source, ledger["parent_thread_id"], ledger["run_started_at"])
    native = read_runtime_events(source, ledger["parent_thread_id"], ledger["run_started_at"],
                                 tuple(Path(item) for item in ledger.get("identity_sessions", [])))
    latest = latest_worker_dispatch(native, handle, include_failed=True)
    if (latest["Last dispatch at"] != dispatch or native["thread_mappings"].get(handle) != trace["thread_id"]):
        raise ValueError("rejected_result_dispatch_mismatch")
    observed = _native_terminal_observations(native, [handle])[0]
    if (observed["Thread ID"] != trace["thread_id"]
            or timestamp(observed["Observed at"]) < timestamp(trace["status_observation"]["Observed at"])):
        raise ValueError("rejected_result_status_stale")
    status = str(observed["Provider status"]).lower()
    if status == "idle" and observed.get("Latest turn status") == "completed":
        status = "completed"
    return handle, dispatch, status


def _candidate_worker_started(root: Path, packet: dict) -> bool:
    """Require a native spawn bound to the current candidate before allowing edited source."""
    if not (root / "activation_receipts.json").is_file():
        return False
    try:
        from provider_runtime import read_runtime_events, validate_prepared_provider_source
        from runtime_checks import live_dispatch_binding
    except ModuleNotFoundError:
        from scripts.provider_runtime import read_runtime_events, validate_prepared_provider_source
        from scripts.runtime_checks import live_dispatch_binding
    bindings = json.loads((root / "role_bindings.json").read_text())
    if not (parent := bindings.get("parent_context")):
        return False
    contract = bindings["runtime_evidence"]
    source, thread, started = Path(parent["provider_session"]), parent["parent_thread_id"], contract["run_started_at"]
    validate_prepared_provider_source(bindings, source, thread, started)
    native = read_runtime_events(source, thread, started, tuple(Path(path) for path in contract.get("identity_sessions", [])))
    for event in native["events"]:
        if event.get("Operation") != "spawn_agent":
            continue
        proof = live_dispatch_binding(event, packet["agent"], root, packet["run_id"], native["timing"]["observed_until"])
        if not proof.get("dispatch_file"):
            continue
        content = _verified_dispatch_content({"run_id": packet["run_id"], "spawn": {**proof, "agent": packet["agent"]}})
        if content:
            dispatched = json.loads(content.split("\n", 2)[1])
            if (dispatched.get("worker_contract") or {}).get("recovered_candidate") == packet["worker_contract"]["recovered_candidate"]:
                return True
    return False


def design_dependency_errors(root: Path, bindings: dict) -> list[str]:
    """Check the same accepted inputs on initial design, revision and planning recovery."""
    playbook = bindings.get("playbook")
    if bindings.get("lifecycle") != "planning" or playbook not in {"feature_delivery", "techops_issue_remediation"}:
        return []
    try:
        from planning_contracts import _worker_runtime_audit_errors, techops_design_gate_errors
        from merge_techops_result import merged_result_errors
    except ModuleNotFoundError:
        from scripts.planning_contracts import _worker_runtime_audit_errors, techops_design_gate_errors
        from scripts.merge_techops_result import merged_result_errors

    path = root / "finalization_packet.json"
    packet = json.loads(path.read_text())
    deep = packet["identity"].get("Requested profile") == "deep"
    if playbook == "feature_delivery":
        required = {"feature-context", "impact-analysis"}
        receipts = root / "activation_receipts.json"
        selected = json.loads(receipts.read_text()).values() if receipts.is_file() else ()
        if (deep or any(row.get("agent") == "repository_integrator" and row.get("run_id") == bindings["run_id"]
                        for row in selected)
                or any(row.get("Worker") == "repository-integration"
                       for key in ("workers", "worker_results", "runtime_audits") for row in packet.get(key, []))):
            required.add("repository-integration")
        for key in ("workers", "worker_results"):
            incomplete = [worker for worker in sorted(required)
                          if [row.get("Outcome") for row in packet.get(key, []) if row.get("Worker") == worker]
                          != ["complete"]]
            if incomplete:
                return ["feature_design_prerequisites_incomplete:" + ",".join(incomplete)]
    else:
        errors = techops_design_gate_errors(packet)
        if errors:
            return errors
        required = {"issue-evidence", "failure-path"}
        if deep or packet["integration_decision"]["decision"] == "required":
            required.add("repository-integration")

    dependencies = {**packet, "terminal_observations": []}
    for key in ("worker_results", "runtime_audits"):
        dependencies[key] = [row for row in packet.get(key, []) if row.get("Worker") in required]
    return (merged_result_errors(dependencies, bindings, root)
            + _worker_runtime_audit_errors(dependencies, path, required))


def delivery_dependency_errors(root: Path, agent: str, bindings: dict) -> list[str]:
    """Require coordinator-accepted upstream results before starting a delivery worker."""
    if bindings.get("lifecycle") != "remediation" or agent not in {"reviewer", "tester"}:
        return []
    if bindings.get("playbook") not in {"feature_delivery", "techops_issue_remediation", "sentry_issue_remediation"}:
        return []
    try:
        from planning_contracts import _worker_runtime_audit_errors
        from merge_techops_result import merged_result_errors
        from review_evidence import _candidate_fields, candidate_fingerprint, plan_review_coverage_errors, review_report_errors, review_candidate_metadata_errors
    except ModuleNotFoundError:
        from scripts.planning_contracts import _worker_runtime_audit_errors
        from scripts.merge_techops_result import merged_result_errors
        from scripts.review_evidence import _candidate_fields, candidate_fingerprint, plan_review_coverage_errors, review_report_errors, review_candidate_metadata_errors
    try:
        packet_path = root / "finalization_packet.json"
        packet = json.loads(packet_path.read_text())
        required = {"implement"} if agent == "reviewer" else {"implement", "review"}
        results = packet.get("worker_results", [])
        if any(sum(row.get("Worker") == worker and row.get("Outcome") == "complete" for row in results) != 1
               for worker in required):
            return ["delivery_dependency_not_accepted:" + agent]
        audits = packet.get("runtime_audits", [])
        completed = {row.get("Worker") for row in audits}
        if not required <= completed:
            return ["delivery_dependency_audit_missing:" + agent]
        dependencies = {**packet,
                        "worker_results": [row for row in results if row.get("Worker") in required],
                        "runtime_audits": [row for row in audits if row.get("Worker") in required],
                        "terminal_observations": []}
        errors = _worker_runtime_audit_errors(dependencies, packet_path, required)
        errors.extend(merged_result_errors(dependencies, bindings, root))
        if errors:
            return ["delivery_dependency_unverified:" + agent, *errors]
        if agent == "tester":
            review = (root / "code_review.md").read_text()
            audit = next(row for row in audits if row.get("Worker") == "review")
            trace_path = Path(audit["Trace path"])
            trace = json.loads((trace_path if trace_path.is_absolute() else root / trace_path).read_text())
            if hashlib.sha256(review.encode()).hexdigest() != trace["result_artifact"]["output_sha256"]:
                return ["delivery_review_output_changed"]
            fields, field_errors = _candidate_fields(review)
            errors = review_report_errors(review, require_accepted=True) + field_errors + review_candidate_metadata_errors(review)
            if bindings["playbook"] in {"feature_delivery", "techops_issue_remediation"}:
                errors.extend(plan_review_coverage_errors((root / "implementation_plan.md").read_text(), review))
            if errors:
                return ["delivery_review_not_accepted", *errors]
            repository = Path(fields["Repository"])
            untracked = json.loads(fields["Untracked candidate files"])
            if (not repository.is_absolute() or repository.resolve() != Path(bindings["source_checkout"]).resolve()
                    or not isinstance(untracked, list) or any(not isinstance(name, str) for name in untracked)
                    or candidate_fingerprint(repository, fields["Base revision"], untracked) != fields["Candidate SHA256"]):
                return ["delivery_review_candidate_changed"]
        return []
    except (OSError, ValueError, KeyError, TypeError, AttributeError, StopIteration, subprocess.CalledProcessError) as error:
        return ["delivery_dependency_invalid:" + str(error)]


def activation_packet_errors(path: Path, expected_agent: str, expected_sha256: str,
                             *, rejected_trace_sha256: str | None = None,
                             recovery_packet_path: Path | None = None,
                             recovery_required: dict | None = None,
                             accepted_refresh_handle: str | None = None,
                             accepted_refresh_status: str | None = None) -> list[str]:
    if not path.is_file():
        return ["activation_packet_unavailable"]
    if hashlib.sha256(path.read_bytes()).hexdigest() != expected_sha256:
        return ["activation_packet_hash_mismatch"]
    try:
        bundle = json.loads(path.read_text())
    except (json.JSONDecodeError, OSError):
        return ["activation_packet_invalid"]
    packets = bundle.get("packets")
    if not isinstance(packets, dict) or not isinstance(packets.get(expected_agent), dict):
        return ["activation_packet_agent_unavailable"]
    packet = packets[expected_agent]
    errors: list[str] = prepared_package_errors(path.parent) if (path.parent / "role_bindings.json").is_file() else []
    failure_path = path.parent / "finalization_failure.json"
    if failure_path.is_file():
        try:
            failure = json.loads(failure_path.read_text())
            recovery = False
            bindings_path = path.parent / "role_bindings.json"
            if expected_agent == "documenter" and rejected_trace_sha256 and bindings_path.is_file():
                bindings = json.loads(bindings_path.read_text())
                receipt = bindings.get("handoff_recovery", {})
                current_identity = json.loads((path.parent / "finalization_packet.json").read_text())["identity"]
                recovery = (bindings.get("playbook") == "techops_issue_remediation"
                            and current_identity.get("Lifecycle") == "planning"
                            and receipt.get("run_id") == failure.get("run_id") == packet.get("run_id")
                            and receipt.get("failure_sha256") == hashlib.sha256(failure_path.read_bytes()).hexdigest())
            if accepted_refresh_handle:
                try:
                    from accepted_result_recovery import authorize
                except ModuleNotFoundError:
                    from scripts.accepted_result_recovery import authorize
                try:
                    authorize(path.parent, expected_agent, accepted_refresh_handle, accepted_refresh_status)
                    recovery = True
                except ValueError as error:
                    errors.append(str(error))
            if failure.get("status") == "failed" and (
                    (failure.get("stage") == "workflow" and not recovery)
                    or int(failure.get("attempt_count", 0)) >= 2):
                errors.append("worker_activation_requires_planning_recovery")
        except (OSError, ValueError, TypeError, KeyError, AttributeError):
            errors.append("worker_activation_failure_receipt_invalid")
    try:
        pending = _pending_rejections(path.parent)
        correcting = (expected_agent in pending
                      and pending[expected_agent]["sha256"] == rejected_trace_sha256)
        for role, receipt in pending.items():
            # A local correction does not accept results or clear another role's rejection.
            if correcting and role != expected_agent:
                continue
            if role != expected_agent and _defer_downstream_rejection(path.parent, expected_agent, role, receipt):
                continue
            if role != expected_agent or receipt["sha256"] != rejected_trace_sha256:
                errors.append("worker_activation_rejected_result_pending:" + role)
                if recovery_required is not None and not recovery_required:
                    recovery_required.update({
                        "agent": role, "rejected_trace": receipt["trace"],
                        "provider_handle": receipt["Provider handle"], "last_dispatch_at": receipt["Last dispatch at"],
                        "required_options": ["--rejected-trace"],
                        "next_action": "Refresh terminal provider status, then use the rejected trace for corrected activation.",
                    })
    except (OSError, ValueError, TypeError, KeyError) as error:
        errors.append("worker_rejection_receipt_invalid:" + str(error))
    if packet.get("required_prefix") != "Coordinator initialization: complete":
        errors.append("activation_packet_prefix_invalid")
    if packet.get("agent") != expected_agent:
        errors.append("activation_packet_agent_mismatch")
    definition = Path(str(packet.get("definition", "")))
    if not definition.is_file():
        errors.append("provider_definition_unavailable")
    elif hashlib.sha256(definition.read_bytes()).hexdigest() != packet.get("definition_sha256"):
        errors.append("provider_definition_hash_mismatch")
    if not str(packet.get("developer_instructions", "")).strip():
        errors.append("provider_instructions_unavailable")
    if not packet.get("model") or not packet.get("effort"):
        errors.append("provider_binding_incomplete")
    model_mode = packet.get("worker_model_mode", "configured")
    if model_mode == "inherited":
        errors.append("worker_model_policy_requires_configured:" + expected_agent)
    elif model_mode != "configured":
        errors.append("worker_model_mode_invalid")
    bindings_path = path.parent / "role_bindings.json"
    if bindings_path.is_file():
        try:
            bindings = json.loads(bindings_path.read_text())
            if model_mode != bindings.get("worker_model_mode", "configured"):
                errors.append("worker_model_mode_mismatch")
            if "bindings" in bindings:
                expected = bindings["bindings"].get(expected_agent, {})
                if any(packet.get(key) != expected.get(key) for key in ("model", "effort", "agent_type")):
                    errors.append("provider_binding_mismatch:" + expected_agent)
        except (OSError, ValueError, TypeError, AttributeError):
            errors.append("role_bindings_invalid")
    contract = packet.get("worker_contract")
    if "run_id" in packet or "finalization_packet" in packet:
        current_path = path.parent / "finalization_packet.json"
        try:
            current = json.loads(current_path.read_text())
            if (not packet.get("run_id") or packet["run_id"] != current["identity"]["Run ID"]
                    or packet.get("finalization_packet") != str(current_path.resolve())):
                errors.append("worker_run_identity_mismatch")
            if packet.get("lifecycle") and packet["lifecycle"] != current["identity"].get("Lifecycle"):
                errors.append("worker_lifecycle_mismatch:expected=" + packet["lifecycle"]
                              + ";received=" + str(current["identity"].get("Lifecycle")))
            if packet.get("execution_profile") and packet["execution_profile"] != current["identity"].get("Requested profile"):
                errors.append("worker_execution_profile_mismatch:expected=" + packet["execution_profile"]
                              + ";received=" + str(current["identity"].get("Requested profile")))
        except (OSError, ValueError, KeyError, TypeError):
            errors.append("worker_run_identity_unavailable")
    elif isinstance(contract, dict) and "run_id" in str(contract.get("result_instructions", "")):
        errors.append("worker_run_identity_not_delivered")
    if isinstance(contract, dict) and "output" in contract:
        for field in ("output", "result", "implementation_plan"):
            if field in contract:
                output = Path(str(contract[field]))
                if not output.is_absolute() or output.resolve().parent != path.parent.resolve():
                    errors.append(f"worker_{field}_outside_current_run")
    if bindings_path.is_file():
        try:
            from planning_contracts import technical_spike_dependency_errors
        except ModuleNotFoundError:
            from scripts.planning_contracts import technical_spike_dependency_errors
        try:
            errors.extend(technical_spike_dependency_errors(
                path.parent / "finalization_packet.json", json.loads(bindings_path.read_text()), expected_agent,
                require_staged=True))
        except (OSError, ValueError, KeyError, TypeError, AttributeError):
            errors.append("technical_spike_dependency_bindings_invalid")
    budget_path = path.parent / "run_budget.json"
    if budget_path.is_file():
        try:
            budget = json.loads(budget_path.read_text())
            activation_deadline = datetime.fromisoformat(
                str(budget["activation_deadline_at"]).replace("Z", "+00:00")
            )
            if activation_deadline.tzinfo is None:
                raise ValueError
            if datetime.now(UTC) >= activation_deadline.astimezone(UTC):
                errors.append("run_budget_finalization_reserve")
        except (KeyError, ValueError, json.JSONDecodeError, OSError):
            errors.append("run_budget_invalid")
    input_manifest = packet.get("run_input_manifest")
    if not isinstance(input_manifest, dict):
        errors.append("run_input_manifest_not_delivered")
    else:
        if input_manifest.get("status") != "explicit":
            errors.append("run_input_manifest_required")
        if not input_manifest.get("path") or not input_manifest.get("sha256"):
            errors.append("run_input_manifest_metadata_incomplete")
        if not isinstance(input_manifest.get("inputs"), list) or not input_manifest["inputs"]:
            errors.append("run_input_manifest_inputs_missing")
        manifest_path = Path(str(input_manifest.get("path", ""))).expanduser()
        if manifest_path.is_file():
            if hashlib.sha256(manifest_path.read_bytes()).hexdigest() != str(input_manifest.get("sha256")):
                errors.append("run_input_manifest_hash_mismatch")
        elif manifest_path:
            errors.append("run_input_manifest_unavailable")
    bindings_path = path.parent / "role_bindings.json"
    if expected_agent in {"dependency_analyst", "repository_integrator", "solution_architect"} and bindings_path.is_file():
        try:
            bindings = json.loads(bindings_path.read_text())
            if bindings.get("playbook") == "feature_delivery" and bindings.get("lifecycle") == "planning":
                current = json.loads((path.parent / "finalization_packet.json").read_text())
                for table in ("workers", "worker_results"):
                    rows = [row for row in current.get(table, []) if row.get("Worker") == "feature-context"]
                    if len(rows) != 1 or rows[0].get("Outcome") != "complete":
                        errors.append("feature_context_not_complete")
                        break
                else:
                    try:
                        from asset_manifest import asset_gate_errors
                    except ModuleNotFoundError:
                        from scripts.asset_manifest import asset_gate_errors
                    errors.extend("feature_asset_gate_invalid:" + error for error in asset_gate_errors(
                        path.parent / "asset_manifest.json", path.parent / "run_inputs.json", current["work_item"]["ID"]))
        except (OSError, ValueError, TypeError, KeyError, AttributeError):
            errors.append("feature_context_gate_invalid")
    if expected_agent in {"reviewer", "tester"} and bindings_path.is_file():
        try:
            errors.extend(delivery_dependency_errors(path.parent, expected_agent, json.loads(bindings_path.read_text())))
        except (OSError, ValueError, TypeError, AttributeError):
            errors.append("delivery_dependency_bindings_invalid")
    if expected_agent == "solution_architect" and bindings_path.is_file():
        try:
            errors.extend(design_dependency_errors(path.parent, json.loads(bindings_path.read_text())))
        except (OSError, ValueError, TypeError, KeyError, AttributeError):
            errors.append("planning_design_gate_invalid")
    if expected_agent == "documenter" and bindings_path.is_file():
        handoff_packet_path = recovery_packet_path or path.parent / "finalization_packet.json"
        try:
            bindings = json.loads(bindings_path.read_text())
        except (OSError, json.JSONDecodeError):
            errors.append("role_bindings_invalid")
        else:
            if (not recovery_packet_path and isinstance(bindings, dict) and bindings.get("lifecycle") == "planning"
                    and bindings.get("playbook") in {"feature_delivery", "techops_issue_remediation"}
                    and handoff_packet_path.is_file()):
                try:
                    snapshot = documenter_correction_snapshot(path.parent, json.loads(handoff_packet_path.read_text()))
                    if snapshot:
                        handoff_packet_path = snapshot
                except (OSError, ValueError, KeyError, TypeError, AttributeError) as error:
                    return errors + ["documenter_packet_snapshot_unverified:" + str(error)]
            if isinstance(bindings, dict) and bindings.get("playbook") == "feature_delivery":
                try:
                    current = json.loads(handoff_packet_path.read_text())
                    if bindings.get("lifecycle") and current.get("identity", {}).get("Lifecycle") != bindings["lifecycle"]:
                        errors.append("feature_delivery_packet_lifecycle_mismatch")
                except (OSError, ValueError, TypeError, AttributeError):
                    errors.append("feature_delivery_packet_invalid")
                try:
                    from planning_contracts import feature_delivery_pre_handoff_errors
                except ModuleNotFoundError:  # Imported as scripts.validate_worker_runtime from the repository root.
                    from scripts.planning_contracts import feature_delivery_pre_handoff_errors
                errors.extend(feature_delivery_pre_handoff_errors(handoff_packet_path))
            elif isinstance(bindings, dict) and bindings.get("playbook") == "techops_issue_remediation":
                packet_path = handoff_packet_path
                try:
                    planning = json.loads(packet_path.read_text())
                    if planning.get("identity", {}).get("Lifecycle") == "planning":
                        completed = {row.get("Worker") for row in planning.get("worker_results", [])
                                     if row.get("Outcome") == "complete"}
                        required = {"issue-evidence", "failure-path", "fix-design"}
                        if planning.get("identity", {}).get("Requested profile") == "deep":
                            required.update({"repository-integration", "planning-review"})
                        if not required <= completed:
                            errors.append("techops_pre_handoff_workers_incomplete")
                        try:
                            from planning_contracts import _techops_planning_contract_errors
                        except ModuleNotFoundError:
                            from scripts.planning_contracts import _techops_planning_contract_errors
                        errors.extend(_techops_planning_contract_errors(planning, packet_path, pre_handoff=True))
                except (OSError, ValueError, TypeError, AttributeError):
                    errors.append("techops_pre_handoff_packet_invalid")
    return errors


def self_test() -> None:
    with tempfile.TemporaryDirectory(prefix="workflow-worker-runtime-") as directory:
        root = Path(directory)
        definition = root / "worker.toml"
        definition.write_text('developer_instructions = "Do bounded work."\nmodel = "gpt-test"\n')
        packet = root / "worker.json"
        manifest_path = root / "run_inputs.json"
        manifest_path.write_text("{\"schema_version\": 1}\n")
        manifest_sha256 = hashlib.sha256(manifest_path.read_bytes()).hexdigest()
        packet.write_text(json.dumps({"packets": {"test_worker": {
            "required_prefix": "Coordinator initialization: complete",
            "agent": "test_worker",
            "definition": str(definition),
            "definition_sha256": hashlib.sha256(definition.read_bytes()).hexdigest(),
            "developer_instructions": "Do bounded work.",
            "model": "gpt-test",
            "effort": "low",
            "run_input_manifest": {
                "path": str(manifest_path),
                "sha256": manifest_sha256,
                "status": "explicit",
                "inputs": [{"Input ID": "USER-001", "Input or artifact": "Current context"}],
            },
        }}}) + "\n")
        packet_sha256 = hashlib.sha256(packet.read_bytes()).hexdigest()
        assert activation_packet_errors(packet, "test_worker", packet_sha256) == []
        documenter_bundle = json.loads(packet.read_text())
        documenter_bundle["packets"]["documenter"] = {
            **documenter_bundle["packets"]["test_worker"], "agent": "documenter",
        }
        packet.write_text(json.dumps(documenter_bundle))
        doc_sha256 = hashlib.sha256(packet.read_bytes()).hexdigest()
        assert activation_packet_errors(packet, "documenter", doc_sha256) == []
        (root / "role_bindings.json").write_text(json.dumps({"playbook": "feature_delivery"}))
        assert "pre-handoff packet unavailable" in " ".join(
            activation_packet_errors(packet, "documenter", doc_sha256)
        )
        (root / "role_bindings.json").write_text("{")
        assert "role_bindings_invalid" in activation_packet_errors(packet, "documenter", doc_sha256)
        (root / "role_bindings.json").write_text(json.dumps({"playbook": "techops_issue_remediation"}))
        assert "techops_pre_handoff_packet_invalid" in activation_packet_errors(packet, "documenter", doc_sha256)
        (root / "finalization_packet.json").write_text(json.dumps({
            "identity": {"Lifecycle": "planning"}, "worker_results": [],
        }))
        assert "techops_pre_handoff_workers_incomplete" in activation_packet_errors(packet, "documenter", doc_sha256)
        (root / "role_bindings.json").unlink()
        packet.write_text(json.dumps({"packets": {"test_worker": documenter_bundle["packets"]["test_worker"]}}))
        packet_sha256 = hashlib.sha256(packet.read_bytes()).hexdigest()
        (root / "run_budget.json").write_text(json.dumps({
            "activation_deadline_at": "2000-01-01T00:00:00Z",
        }))
        assert activation_packet_errors(packet, "test_worker", packet_sha256) == [
            "run_budget_finalization_reserve"
        ]
        (root / "run_budget.json").unlink()
        generated_packet = json.loads(packet.read_text())
        generated_packet["packets"]["test_worker"]["run_input_manifest"]["status"] = "generated_minimum"
        packet.write_text(json.dumps(generated_packet) + "\n")
        generated_sha256 = hashlib.sha256(packet.read_bytes()).hexdigest()
        assert activation_packet_errors(packet, "test_worker", generated_sha256) == [
            "run_input_manifest_required"
        ]
        assert activation_packet_errors(packet, "test_worker", "0" * 64) == [
            "activation_packet_hash_mismatch"
        ]
    trace = json.loads(V40_RUNTIME_FIXTURE.read_text())
    assert trace_errors(trace) == trace["expected_errors"]
    corrected = json.loads(json.dumps(trace))
    corrected["spawn"]["activation_packet_delivered"] = True
    corrected["events"] = [
        {"action": "wait", "provider_status": "running"},
        {"action": "fan_in", "provider_status": "completed"},
        {"action": "close", "provider_status": "completed"},
    ]
    corrected["analytical_failure"]["evidence_artifact_required"] = False
    assert trace_errors(corrected) == []
    context_trace = json.loads(V41_CONTEXT_TRACE_FIXTURE.read_text())
    assert trace_errors(context_trace) == context_trace["expected_errors"]
    clean_trace = json.loads(json.dumps(context_trace))
    clean_trace["tool_trace"] = [{"tool": "exec_command", "arguments": {"cmd": "rg -n 'J3V' current-run.md"}}]
    assert trace_errors(clean_trace) == []
    print("validate_worker_runtime self-test: passed")


def main() -> int:
    parser = argparse.ArgumentParser(description=__doc__)
    parser.add_argument("--activation-packet-bundle", type=Path)
    parser.add_argument("--expected-agent")
    parser.add_argument("--expected-bundle-sha256")
    parser.add_argument("--transition", choices=("wait", "interrupt", "close", "replace", "fan_in"))
    parser.add_argument("--provider-status")
    parser.add_argument("--before-source-change", type=Path)
    parser.add_argument("--implementer-handle")
    parser.add_argument("--rejected-trace", type=Path)
    parser.add_argument("--provider-handle")
    parser.add_argument("--last-dispatch-at")
    parser.add_argument("--accepted-refresh-handle", help="Bounded re-attestation of a previously accepted planning result")
    parser.add_argument("--trace", type=Path)
    parser.add_argument("--require-freshness", action="store_true")
    parser.add_argument("--assignment", type=Path)
    parser.add_argument("--activation-message", type=Path)
    parser.add_argument("--dispatch-file", type=Path,
                        help="Save complete guarded instructions and return a compact canonical launch message")
    parser.add_argument("--self-test", action="store_true")
    args = parser.parse_args()
    result: dict[str, object] = {"status": "allowed"}
    if args.self_test:
        self_test()
        return 0
    if args.rejected_trace and not any((args.provider_handle, args.last_dispatch_at, args.provider_status)):
        try:
            args.provider_handle, args.last_dispatch_at, args.provider_status = _recorded_recovery_identity(
                args.rejected_trace, args.expected_agent)
        except (OSError, ValueError, KeyError, TypeError, AttributeError) as error:
            print(json.dumps({"status": "blocked", "errors": [str(error)],
                              "next_action": "Refresh native terminal worker status and verify the pending rejection."}))
            return 2
    selected_modes = sum(
        bool(value) for value in (
            args.trace,
            args.activation_packet_bundle or args.expected_agent or args.expected_bundle_sha256,
            args.transition or (args.provider_status and not (args.before_source_change or args.activation_packet_bundle)),
            args.before_source_change,
        )
    )
    if selected_modes > 1:
        parser.error("activation, transition, trace and before-source-change modes are mutually exclusive")
    if args.implementer_handle and not args.before_source_change:
        parser.error("--implementer-handle requires --before-source-change")
    if args.require_freshness and not args.trace:
        parser.error("--require-freshness requires --trace")
    if args.accepted_refresh_handle and (not args.activation_packet_bundle or not args.assignment
            or not args.dispatch_file or not args.provider_status or args.rejected_trace
            or args.provider_handle or args.last_dispatch_at):
        parser.error("accepted refresh requires activation, assignment, dispatch file and terminal provider status")
    if any((args.rejected_trace, args.provider_handle, args.last_dispatch_at)) and (
            not (args.transition == "replace" or args.activation_packet_bundle)
            or not all((args.rejected_trace, args.provider_handle, args.last_dispatch_at, args.provider_status))):
        parser.error("recovery requires activation or replace, rejected trace, provider handle, dispatch and status")
    if args.rejected_trace and args.activation_packet_bundle and not (args.assignment and args.dispatch_file):
        parser.error("corrected activation requires --assignment and --dispatch-file")
    if args.dispatch_file and not args.assignment:
        parser.error("--dispatch-file requires --assignment in activation mode")
    if (args.assignment or args.activation_message or args.dispatch_file) and not args.activation_packet_bundle:
        parser.error("--assignment, --activation-message and --dispatch-file require activation mode")
    if args.before_source_change:
        if not args.implementer_handle or not args.provider_status:
            parser.error("--before-source-change requires --implementer-handle and --provider-status")
        errors = delivery_start_errors(args.before_source_change.resolve(), args.implementer_handle, args.provider_status)
    elif args.trace:
        try:
            context_details = []
            errors = trace_errors(json.loads(args.trace.read_text()), require_freshness=args.require_freshness,
                                  context_details=context_details)
            if context_details:
                result["context_violations"] = context_details
        except (OSError, ValueError, TypeError) as error:
            errors = [f"tool_trace_invalid:{error}"]
    elif args.activation_packet_bundle or args.expected_agent or args.expected_bundle_sha256:
        if not args.activation_packet_bundle or not args.expected_agent or not args.expected_bundle_sha256:
            parser.error(
                "--activation-packet-bundle, --expected-agent, and --expected-bundle-sha256 are required together"
            )
        errors = []
        rejection_hash = None
        recovery_packet_path = None
        if args.rejected_trace:
            if args.rejected_trace.resolve().parent != args.activation_packet_bundle.resolve().parent:
                errors.append("rejected_result_current_run_required")
            else:
                errors.extend(_recovery_errors(args.rejected_trace, args.expected_agent, args.provider_handle,
                                               args.last_dispatch_at, args.provider_status))
                if not errors:
                    rejection_hash = hashlib.sha256(args.rejected_trace.read_bytes()).hexdigest()
                    if args.expected_agent == "documenter":
                        try:
                            recovery_packet_path = _documenter_recovery_snapshot(
                                args.activation_packet_bundle.resolve().parent, args.rejected_trace)
                        except (OSError, ValueError, KeyError, TypeError, AttributeError) as error:
                            errors.append("documenter_packet_snapshot_unverified:" + str(error))
        if not errors:
            recovery_required = {}
            errors = activation_packet_errors(args.activation_packet_bundle.resolve(), args.expected_agent,
                args.expected_bundle_sha256, rejected_trace_sha256=rejection_hash, recovery_required=recovery_required,
                recovery_packet_path=recovery_packet_path,
                accepted_refresh_handle=args.accepted_refresh_handle, accepted_refresh_status=args.provider_status)
            if recovery_required:
                result["recovery_required"] = recovery_required
        if not errors:
            bundle = json.loads(args.activation_packet_bundle.read_text())
            packet = bundle["packets"][args.expected_agent]
            if packet.get("agent_type"):
                result["launch_arguments"] = {"fork_turns": "none", "agent_type": args.expected_agent}
            else:
                result["launch_arguments"] = {"fork_turns": "none", "model": packet["model"],
                                              "reasoning_effort": packet["effort"]}
            if args.assignment:
                try:
                    assignment = json.loads(args.assignment.read_text())
                    refresh = None
                    if args.accepted_refresh_handle:
                        try:
                            from accepted_result_recovery import authorize, OBJECTIVE
                        except ModuleNotFoundError:
                            from scripts.accepted_result_recovery import authorize, OBJECTIVE
                        refresh = authorize(args.activation_packet_bundle.resolve().parent, args.expected_agent,
                                            args.accepted_refresh_handle, args.provider_status)
                        if assignment != {"objective": OBJECTIVE, "input_paths": [refresh["output"], refresh["result"]]}:
                            raise ValueError("accepted_refresh_assignment_mismatch")
                    packet_snapshot_hash = None
                    if args.dispatch_file and args.expected_agent == "documenter" and not rejection_hash and not refresh:
                        packet_snapshot_hash = hashlib.sha256(Path(packet["finalization_packet"]).read_bytes()).hexdigest()
                    candidate_started = False
                    if (packet.get("worker_contract") or {}).get("recovered_candidate"):
                        if rejection_hash:
                            _recorded_recovery_identity(args.rejected_trace, args.expected_agent)
                            candidate_started = True
                        else:
                            candidate_started = _candidate_worker_started(args.activation_packet_bundle.resolve().parent, packet)
                    message = activation_message(packet, assignment, packet_snapshot_hash=packet_snapshot_hash,
                                                 verify_candidate_checkout=not candidate_started)
                    root = args.activation_packet_bundle.resolve().parent
                    repository = item_root(root).parent.parent
                    assigned = {(repository / path).resolve() for path in assignment.get("input_paths", [])}
                    control_paths = {(root / name).resolve() for name in ("role_bindings.json", "runtime_dispatches.json")}
                    if assigned & control_paths:
                        raise ValueError("coordinator_runtime_metadata_is_not_worker_input: use the typed activation and packet")
                    if args.expected_agent == "documenter":
                        current_path = Path(packet["finalization_packet"])
                        current = json.loads((recovery_packet_path or current_path).read_text())
                        audit_paths = {(current_path.parent / row["Trace path"]).resolve()
                                       for row in current.get("runtime_audits", []) if row.get("Trace path")}
                        if assigned & audit_paths:
                            raise ValueError("documenter_audit_trace_is_coordinator_input_only: use packet audit rows")
                    if args.rejected_trace:
                        if args.rejected_trace.resolve() in assigned:
                            raise ValueError("rejected_trace_is_guard_input_only")
                    expected = dispatch_notice(packet, message, args.dispatch_file) if args.dispatch_file else message
                    if args.activation_message and args.activation_message.read_text() != expected:
                        raise ValueError("activation_message_mismatch")
                    if args.dispatch_file:
                        message = dispatch_message(packet, message, args.dispatch_file,
                                                   packet_snapshot_hash=packet_snapshot_hash)
                        if refresh:
                            current_path = args.activation_packet_bundle.parent / "finalization_packet.json"
                            current = json.loads(current_path.read_text())
                            refresh["dispatch_sha256"] = hashlib.sha256(args.dispatch_file.read_bytes()).hexdigest()
                            current.setdefault("accepted_result_refreshes", {})[args.expected_agent] = refresh
                            with tempfile.NamedTemporaryFile("w", dir=current_path.parent, delete=False) as stream:
                                temporary = Path(stream.name)
                                json.dump(current, stream, indent=2)
                                stream.write("\n")
                            try:
                                temporary.replace(current_path)
                            finally:
                                temporary.unlink(missing_ok=True)
                            result["accepted_refresh_authorization"] = refresh
                        if rejection_hash:
                            quarantine = []
                            contract = packet.get("worker_contract") or {}
                            current_path = args.activation_packet_bundle.parent / "finalization_packet.json"
                            current = json.loads((recovery_packet_path or current_path).read_text())
                            worker = contract.get("worker") or contract.get("worker_id")
                            accepted = bool(contract.get("result_hash_required") and worker and any(
                                row.get("Worker") == worker and row.get("Outcome") in (
                                    {"complete", "blocked"} if current.get("identity", {}).get("Lifecycle") == "remediation"
                                    else {"complete"}) for row in current.get("worker_results", []) if isinstance(row, dict)))
                            outputs = [contract.get(field) for field in ("output", "result")]
                            if packet.get("agent") == "documenter":
                                outputs.append(packet["finalization_packet"])
                            for output in dict.fromkeys(output for output in outputs if output):
                                target = Path(output)
                                root = args.activation_packet_bundle.resolve().parent
                                if target.resolve().parent != root or target.is_symlink():
                                    raise ValueError("recovery_output_outside_current_run")
                                if accepted and target.resolve() != current_path.resolve():
                                    continue
                                if target.exists():
                                    rejected = target.with_name(target.stem + ".rejected" + target.suffix)
                                    if rejected.is_symlink():
                                        raise ValueError("recovery_rejected_output_conflict")
                                    if rejected.exists() and rejected.read_bytes() != target.read_bytes():
                                        digest = hashlib.sha256(target.read_bytes()).hexdigest()
                                        rejected = target.with_name(target.stem + ".rejected." + digest + target.suffix)
                                    if rejected.is_symlink() or rejected.exists() and rejected.read_bytes() != target.read_bytes():
                                        raise ValueError("recovery_rejected_output_conflict")
                                    quarantine.append((target, rejected))
                            for target, rejected in quarantine:
                                if target.resolve() == current_path.resolve():
                                    rejected.write_bytes(target.read_bytes())
                                else:
                                    target.replace(rejected)
                            current.setdefault("activation_repairs", {})[args.expected_agent] = {
                                "Attempt": 1, "Provider handle": args.provider_handle,
                                "Last dispatch at": args.last_dispatch_at, "Rejected trace SHA256": rejection_hash,
                                "Corrected dispatch SHA256": hashlib.sha256(args.dispatch_file.read_bytes()).hexdigest()}
                            with tempfile.NamedTemporaryFile("w", dir=current_path.parent, delete=False) as stream:
                                temporary = Path(stream.name)
                                json.dump(current, stream, indent=2)
                                stream.write("\n")
                            try:
                                temporary.replace(current_path)
                            finally:
                                temporary.unlink(missing_ok=True)
                            result["recovery_authorization"] = current["activation_repairs"][args.expected_agent]
                        result["dispatch_file"] = str(args.dispatch_file.resolve())
                        result["dispatch_file_sha256"] = hashlib.sha256(args.dispatch_file.read_bytes()).hexdigest()
                    result["activation_message"] = message
                    result["activation_message_sha256"] = hashlib.sha256(message.encode()).hexdigest()
                except (OSError, ValueError, TypeError) as error:
                    errors.append(f"activation_assignment_invalid:{error}")
            elif args.activation_message:
                errors.append("activation_message_requires_assignment")
            else:
                result["activation_packet"] = packet
    elif args.transition or args.provider_status:
        if not args.transition or not args.provider_status:
            parser.error("--transition and --provider-status are required together")
        errors = []
        if args.rejected_trace:
            try:
                trace = json.loads(args.rejected_trace.read_text())
                errors = rejected_result_errors(trace,
                                                args.provider_handle, args.last_dispatch_at)
                current = json.loads((args.rejected_trace.parent / "finalization_packet.json").read_text())
                if (not trace.get("run_id") or trace["run_id"] != current["identity"]["Run ID"]
                        or any(pattern.search(str(args.rejected_trace.resolve()))
                               for label, pattern in FORBIDDEN_CONTEXT_PATTERNS if label == "archived_artifact")):
                    errors.append("rejected_result_current_run_required")
            except (OSError, ValueError, KeyError, TypeError, AttributeError) as error:
                errors = [f"rejected_result_trace_invalid:{error}"]
        if not errors or args.provider_status.strip().lower() != "completed":
            error = transition_error(args.transition, args.provider_status,
                                     rejected_result=bool(args.rejected_trace) and not errors)
            if error:
                errors.append(error)
        if not errors and args.rejected_trace:
            role = (trace["spawn"].get("binding_agent") or trace["spawn"].get("agent")
                    or trace["spawn"].get("expected_agent"))
            errors.extend(_recovery_errors(args.rejected_trace, role, args.provider_handle,
                                           args.last_dispatch_at, args.provider_status))
            if not errors:
                result["next_action"] = (
                    "Run corrected activation with --activation-packet-bundle, --expected-agent, "
                    "--expected-bundle-sha256, --assignment, --dispatch-file and the same --rejected-trace. "
                    "Refresh the native terminal status before activation. "
                    "This transition check does not consume the recovery attempt or authorize an ordinary activation."
                )
    else:
        parser.error("choose --activation-packet-bundle, --transition, --trace, or --self-test")
    if errors:
        result.update(status="blocked", errors=errors)
        context_errors = [error for error in errors if error.startswith("parent_context_nonconformant:")]
        packet = args.before_source_change
        if args.activation_packet_bundle:
            packet = args.activation_packet_bundle.resolve().parent / "finalization_packet.json"
        if context_errors and packet:
            result["workflow_failure_command"] = shlex.join([
                sys.executable, str(ROOT / "scripts" / "finalize_work_record.py"),
                "--packet", str(packet.resolve()), "--workflow-failure", "; ".join(context_errors),
            ])
            result["next_action"] = (
                "Stop activation and run workflow_failure_command in the bound chat as a standalone literal tool call. "
                "The failure reporter collects closure from recorded provider evidence. Do not open session logs. "
                "Then follow the emitted publication command before attempting recovery."
            )
        print(json.dumps(result, sort_keys=True))
        return 2
    print(json.dumps(result, sort_keys=True))
    return 0


if __name__ == "__main__":
    raise SystemExit(main())
