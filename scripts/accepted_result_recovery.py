"""Bounded re-attestation of an accepted TechOps planning result."""

import hashlib
import json
import re
import shlex
from pathlib import Path


ATTESTATION = ("Accepted-result refresh: The intervening messages requested status or closure only; "
               "they contained no substantive correction or new task. The accepted findings are unchanged.")
OBJECTIVE = ("Review all messages and follow-ups received after your previously accepted answer and before this assignment. "
             "If and only if they requested status or closure only and contained no substantive correction "
             "or new task, return the exact accepted result and exact accepted output from the assigned files, "
             "appending this sentence to the output after two newlines: " + ATTESTATION + " "
             "If you cannot verify that, return a blocked result instead. Do not investigate, edit, test or build.")
ROLES = {"current_state_investigator", "dependency_analyst", "repository_integrator", "solution_architect", "reviewer"}
CANDIDATE_SOURCE_GUARD_FAILURE = "delivery_activation_runtime_invalid:recovered_candidate_source_checkout_changed"
SPIKE_HANDOFF_DELIVERY_FAILURE = ("Documenter replacement runtime audit rejected: worker_dispatch_consumption_unverified, "
                                 "provider_binding_not_delivered, forbidden_context_reference:session_log; "
                                 "permitted repair exhausted.")


def digest(path: Path) -> str:
    return hashlib.sha256(path.read_bytes()).hexdigest()


def quarantined_accepted_artifacts(root: Path) -> dict[Path, bytes]:
    """Identify missing accepted files only from matching, audited worker evidence."""
    try:
        from runtime_checks import result_artifact_errors, trace_errors, trace_identity_errors
        from merge_techops_result import TABLES
    except ModuleNotFoundError:
        from scripts.runtime_checks import result_artifact_errors, trace_errors, trace_identity_errors
        from scripts.merge_techops_result import TABLES
    root = root.resolve()
    try:
        packet = json.loads((root / "finalization_packet.json").read_text())
        bindings = json.loads((root / "role_bindings.json").read_text())
        restored = {}
        for agent, contract in bindings.get("worker_contracts", {}).items():
            if not isinstance(contract, dict) or not contract.get("result_hash_required"):
                continue
            worker = contract.get("worker") or contract.get("worker_id")
            outcomes = {"complete", "blocked"} if bindings.get("lifecycle") == "remediation" else {"complete"}
            rows = [row for row in packet.get("worker_results", []) if row.get("Worker") == worker
                    and row.get("Outcome") in outcomes]
            target = Path(contract["result"])
            if not rows:
                continue
            if len(rows) != 1 or target.is_symlink() or target.resolve().parent != root:
                raise ValueError("accepted_artifact_evidence_unverified")
            matches = []
            for path in root.glob("*trace*.json"):
                if path.is_symlink():
                    continue
                trace = json.loads(path.read_text())
                if (trace.get("run_id") != packet["identity"]["Run ID"] or trace.get("worker") != agent
                        or trace.get("audit", {}).get("status") != "passed"):
                    continue
                artifact = trace.get("result_artifact", {})
                staged = Path(artifact.get("path", ""))
                if not staged.is_file() or digest(staged) != artifact.get("sha256"):
                    continue
                previous = json.loads(staged.read_text())
                if previous.get("worker_result") != rows[0]:
                    continue
                if any(any(next((current for current in packet.get(table, []) if current.get(key) == row.get(key)), None) != row
                           for row in previous.get(table, [])) for table, key in TABLES.items()):
                    continue
                handle, thread = trace.get("spawn", {}).get("provider_handle"), trace.get("thread_id")
                if (trace_errors(trace, require_freshness=True)
                        or trace_identity_errors(trace, root, agent, handle, thread)
                        or result_artifact_errors(trace, bindings, root, agent)):
                    continue
                pair = {}
                mismatched = False
                for field, stage_field, hash_field in (("result", "path", "sha256"),
                                                       ("output", "output_path", "output_sha256")):
                    destination, source = Path(contract[field]), Path(artifact[stage_field])
                    if destination.is_symlink() or destination.resolve().parent != root or digest(source) != artifact[hash_field]:
                        raise ValueError("accepted_artifact_evidence_unverified")
                    data = source.read_bytes()
                    copies = destination.parent.glob(destination.stem + ".rejected*" + destination.suffix)
                    quarantined = any(not copy.is_symlink() and copy.is_file() and copy.read_bytes() == data for copy in copies)
                    if destination.exists():
                        if destination.read_bytes() != data:
                            mismatched = True
                    elif not quarantined:
                        raise ValueError("accepted_artifact_evidence_unverified")
                    if quarantined:
                        pair[destination] = data
                if pair and mismatched:
                    raise ValueError("accepted_artifact_evidence_unverified")
                if pair:
                    matches.append(pair)
            if matches and any(match != matches[0] for match in matches):
                raise ValueError("accepted_artifact_evidence_unverified")
            if matches:
                restored.update(matches[0])
        if not restored:
            raise ValueError("accepted_artifact_recovery_not_needed")
        return restored
    except (OSError, KeyError, TypeError, AttributeError, json.JSONDecodeError) as error:
        raise ValueError("accepted_artifact_evidence_unverified") from error


def _submission_role(reason: str) -> str:
    role, separator, failed_role = reason.partition(" result rejected: worker_final_response_submission_invalid:")
    return role if separator and role.isidentifier() and role == failed_role else ""


def _registered_binding_role(reason: str) -> str:
    role, separator, error = reason.partition("_recollection_merge_blocked:")
    return role if separator and role.isidentifier() and error == "provider_binding_not_delivered" else ""


PLANNED_OUTCOME_STAGING_PREFIX = "delivery staging failed: "


def _planned_outcome_staging_errors(reason: str) -> list[str]:
    if not reason.startswith(PLANNED_OUTCOME_STAGING_PREFIX):
        return []
    errors = reason.removeprefix(PLANNED_OUTCOME_STAGING_PREFIX).split(";")
    return errors if all(re.fullmatch(r"complete solution required outcome remains planned in row [1-9]\d*", error)
                         for error in errors) else []


def terminal_handoff_recovery_reason(errors: list) -> str:
    if not isinstance(errors, list) or len(errors) != 1 or not isinstance(errors[0], str):
        return ""
    if errors[0].startswith("finalization_contract_failure:"):
        return "finalization_contract_failure"
    if errors[0] == SPIKE_HANDOFF_DELIVERY_FAILURE:
        return errors[0]
    if _planned_outcome_staging_errors(errors[0]):
        return errors[0]
    reason = errors[0].split(";", 1)[0]
    if (_submission_role(reason) or _registered_binding_role(reason)
            or reason.startswith("worker_result_source_missing:") or reason in {
            "feature_delivery_worker_not_complete:validate", CANDIDATE_SOURCE_GUARD_FAILURE}):
        return reason
    return ""


def _candidate_guard_finalizer(packet_path: Path, packet: dict, bindings: dict, ledger: dict, observed_at: str) -> Path:
    """Prove this terminal failure was a lost first-edit receipt after a refresh."""
    try:
        from merge_techops_result import merged_result_errors
        from runtime_checks import _candidate_source_guard_already_allowed, _verified_dispatch_content, trace_identity_errors
    except ModuleNotFoundError:
        from scripts.merge_techops_result import merged_result_errors
        from scripts.runtime_checks import _candidate_source_guard_already_allowed, _verified_dispatch_content, trace_identity_errors

    root = packet_path.parent
    error = "terminal_candidate_source_guard_unverified"
    audits = [row for row in packet["runtime_audits"] if row.get("Worker") == "implement"]
    results = [row for row in packet["worker_results"] if row.get("Worker") == "implement"]
    if (bindings.get("lifecycle") != "remediation" or len(audits) != 1 or len(results) != 1
            or results[0].get("Outcome") != "blocked" or merged_result_errors(packet, bindings, root)):
        raise ValueError(error)
    audit = audits[0]
    trace_path = Path(audit["Trace path"])
    if trace_path.is_symlink() or trace_path.resolve().parent != root:
        raise ValueError(error)
    trace = json.loads(trace_path.read_text())
    handle = audit["Provider handle"]
    if (trace.get("audit", {}).get("status") != "passed" or ledger["thread_mappings"].get(handle) != audit["Thread ID"]
            or trace_identity_errors(trace, root, "implementer", handle, audit["Thread ID"], validation_packet=packet)):
        raise ValueError(error)
    content = _verified_dispatch_content(trace)
    if not content:
        raise ValueError(error)
    activation = json.loads(content.split("\n", 2)[1])
    if not _candidate_source_guard_already_allowed(packet_path, ledger, handle, activation, observed_at):
        raise ValueError(error)
    return Path(activation["worker_contract"]["before_source_change_guard"]).with_name("finalize_work_record.py")


def _rejected_submission_finalizer(packet_path: Path, role: str, ledger: dict) -> Path:
    """Allow collection again only when the unchanged response validates under its own assignment."""
    try:
        from runtime_checks import observed_dispatch_binding, worker_response_builder
        from worker_runtime_evidence import worker_final_response
    except ModuleNotFoundError:
        from scripts.runtime_checks import observed_dispatch_binding, worker_response_builder
        from scripts.worker_runtime_evidence import worker_final_response

    root = packet_path.parent
    error = "terminal_worker_submission_unverified"
    pending = ledger["rejected_results"][role]
    path = Path(pending["trace"])
    if path.is_symlink() or path.resolve().parent != root or digest(path) != pending["sha256"]:
        raise ValueError(error)
    trace = json.loads(path.read_text())
    handle = pending["Provider handle"]
    invalid = "worker_final_response_submission_invalid:" + role
    if (trace.get("run_id") != pending["run_id"] or trace.get("last_dispatch_at") != pending["Last dispatch at"]
            or trace.get("thread_id") != ledger["thread_mappings"].get(handle) or trace["spawn"].get("provider_handle") != handle
            or trace["audit"].get("status") != "rejected" or set(trace["audit"].get("errors", [])) != {invalid, "worker_fan_in_rejected"}):
        raise ValueError(error)
    original_dispatch = trace["spawn"].pop("dispatch_file", None)
    proof = observed_dispatch_binding(trace, root)
    if not original_dispatch or proof.get("binding_agent") != role or proof.get("dispatch_file") == original_dispatch:
        raise ValueError(error)
    trace["spawn"].update(proof)
    builder = worker_response_builder(trace, {})
    if not builder:
        raise ValueError(error)
    status = trace["status_observation"]
    worker_final_response(Path(trace["trace_retrieval"]), trace["last_dispatch_at"], status["Observed at"],
                          status.get("Latest turn started at"), turn_id=status.get("Latest turn ID"),
                          packet_path=packet_path, agent=role, builder=builder)
    return builder.with_name("finalize_work_record.py")


def _verify_registered_binding(root: Path, packet: dict, bindings: dict, ledger: dict, role: str) -> None:
    try:
        from runtime_checks import _followup_after_completed_repair, latest_worker_dispatch, trace_errors, trace_identity_errors
    except ModuleNotFoundError:
        from scripts.runtime_checks import _followup_after_completed_repair, latest_worker_dispatch, trace_errors, trace_identity_errors

    contract = bindings["worker_contracts"][role]
    worker = contract.get("worker") or contract.get("worker_id")
    audit, = [row for row in packet["runtime_audits"] if row.get("Worker") == worker]
    path = Path(audit["Trace path"])
    if path.is_symlink() or path.resolve().parent != root:
        raise ValueError("terminal_registered_binding_unverified")
    trace = json.loads(path.read_text())
    handle, thread, dispatch = audit["Provider handle"], audit["Thread ID"], audit["Last dispatch at"]
    if (trace.get("audit") != {"status": "passed", "errors": []} or dispatch != trace.get("last_dispatch_at")
            or ledger["thread_mappings"].get(handle) != thread
            or latest_worker_dispatch(ledger, handle)["Last dispatch at"] != dispatch
            or not _followup_after_completed_repair(trace, root, role, bindings, packet["activation_repairs"][role], ledger)
            or trace_errors(trace, require_freshness=True, validation_packet=packet)
            or trace_identity_errors(trace, root, worker, handle, thread, validation_packet=packet)):
        raise ValueError("terminal_registered_binding_unverified")


def _verify_planned_outcome_staging(root: Path, packet: dict, bindings: dict, staging_errors: list[str]) -> None:
    try:
        from merge_techops_result import FEATURE_REMEDIATION_WORKERS, merged_result_errors
        from review_evidence import plan_design_errors, validation_report_errors
    except ModuleNotFoundError:
        from scripts.merge_techops_result import FEATURE_REMEDIATION_WORKERS, merged_result_errors
        from scripts.review_evidence import plan_design_errors, validation_report_errors

    error = "terminal_planned_outcome_staging_unverified"
    plan = root / "implementation_plan.md"
    reentry = packet["reentry"]
    expected = {worker: "complete" for worker, _ in FEATURE_REMEDIATION_WORKERS.values()}
    observed = packet["worker_results"]
    if (bindings.get("playbook") not in {"feature_delivery", "techops_issue_remediation"}
            or bindings.get("lifecycle") != "remediation" or not reentry.get("Approval reference")
            or plan.is_symlink() or reentry.get("Approved plan") != str(plan)
            or digest(plan) != reentry.get("Approved plan SHA256")
            or plan_design_errors(plan.read_text(), require_complete=True) != staging_errors
            or len(observed) != len(expected) or {row["Worker"]: row["Outcome"] for row in observed} != expected
            or merged_result_errors(packet, bindings, root)):
        raise ValueError(error)
    for role in ("reviewer", "tester"):
        worker, _ = FEATURE_REMEDIATION_WORKERS[role]
        audit, = [row for row in packet["runtime_audits"] if row.get("Worker") == worker]
        trace_path = Path(audit["Trace path"])
        expected_output = Path(bindings["worker_contracts"][role]["output"])
        if (trace_path.is_symlink() or trace_path.resolve().parent != root
                or expected_output.is_symlink() or expected_output.resolve().parent != root):
            raise ValueError(error)
        trace = json.loads(trace_path.read_text())
        if (trace.get("run_id") != bindings["run_id"] or trace.get("audit", {}).get("status") != "passed"
                or trace.get("last_dispatch_at") != audit["Last dispatch at"]
                or digest(expected_output) != trace["result_artifact"]["output_sha256"]):
            raise ValueError(error)
    if validation_report_errors((root / "validation_report.md").read_text(), (root / "code_review.md").read_text(),
                                require_solved=True, expected_repository=Path(bindings["source_checkout"])):
        raise ValueError(error)


def terminal_handoff_recovery(root: Path) -> dict:
    """Verify a terminal handoff failure before resuming with accepted worker results."""
    try:
        from planning_contracts import technical_spike_dependency_errors, terminal_closure_dispatch_errors
        from provider_runtime import timestamp
        from worker_runtime_evidence import dispatch_audit_errors, _native_terminal_observations
    except ModuleNotFoundError:
        from scripts.planning_contracts import technical_spike_dependency_errors, terminal_closure_dispatch_errors
        from scripts.provider_runtime import timestamp
        from scripts.worker_runtime_evidence import dispatch_audit_errors, _native_terminal_observations
    root = root.resolve()
    try:
        failure_path, closure_path = root / "finalization_failure.json", root / "runtime_closure.json"
        failure_bytes, closure_bytes = failure_path.read_bytes(), closure_path.read_bytes()
        failure, closure = json.loads(failure_bytes), json.loads(closure_bytes)
        packet_path = root / "finalization_packet.json"
        packet_bytes = packet_path.read_bytes()
        packet = json.loads(packet_bytes)
        bindings = json.loads((root / "role_bindings.json").read_text())
        ledger = json.loads((root / "runtime_dispatches.json").read_text())
        snapshot = Path(failure["packet_snapshot"])
        handles = sorted(ledger["thread_mappings"])
        observations = closure["terminal_observations"]
        errors = failure.get("errors", [])
        reason = terminal_handoff_recovery_reason(errors)
        submission_role = _submission_role(reason)
        registered_role = _registered_binding_role(reason)
        staging_errors = _planned_outcome_staging_errors(reason)
        if snapshot.is_symlink() or snapshot.resolve().parent != root or not snapshot.is_file():
            raise ValueError("accepted_artifact_failure_unverified")
        snapshot_bytes = snapshot.read_bytes()
        source_guard_recovery = reason == CANDIDATE_SOURCE_GUARD_FAILURE
        spike_recovery = reason == SPIKE_HANDOFF_DELIVERY_FAILURE
        refreshed_recovery = bool(source_guard_recovery or submission_role or registered_role or staging_errors)
        if refreshed_recovery:
            recorded = json.loads(snapshot_bytes)
            for key in ("Framework commit / status", "Plugin package / version"):
                recorded["identity"][key] = packet["identity"][key]
            packet_matches = recorded == packet
        else:
            packet_matches = snapshot_bytes == packet_bytes
        snapshot_hash = hashlib.sha256(snapshot_bytes).hexdigest()
        packet_hash = hashlib.sha256(packet_bytes).hexdigest() if staging_errors else snapshot_hash
        if not (failure.get("status") == "failed" and failure.get("stage") == "workflow"
                and failure.get("reported_by") == "Coordinator" and failure.get("runtime_closure") == "terminal"
                and failure.get("run_id") == bindings.get("run_id") == packet["identity"]["Run ID"]
                and reason and packet_matches
                and snapshot_hash == failure.get("snapshot_sha256") and packet_hash == failure.get("packet_sha256")
                and handles and set(ledger.get("rejected_results", {})) == (
                    {"documenter"} if spike_recovery else {submission_role} if submission_role else set())
                and ledger.get("timing", {}).get("open_worker_intervals") == 0
                and len(observations) == len(handles)
                and not terminal_closure_dispatch_errors(packet_path, observations, historical_recovery=True)
                and not dispatch_audit_errors({"runtime_audits": []}, packet_path, closure_only=True, historical_recovery=True)
                and _native_terminal_observations(ledger, handles, require_terminal=False) == observations):
            raise ValueError("accepted_artifact_failure_unverified")
        parent = bindings["parent_context"]
        session = Path(parent["provider_session"])
        expected_script = Path(bindings["framework_package"]["root"]) / "scripts/finalize_work_record.py"
        correction = None
        if reason == "finalization_contract_failure":
            try:
                from validate_worker_runtime import documenter_correction_snapshot
            except ModuleNotFoundError:
                from scripts.validate_worker_runtime import documenter_correction_snapshot
            if (bindings.get("lifecycle") != "planning" or not bindings.get("documenter_packet_stager")
                    or bindings.get("handoff_correction_resumed") or "documenter" in packet.get("activation_repairs", {})):
                raise ValueError("terminal_handoff_correction_unverified")
            correction = documenter_correction_snapshot(root, packet, historical=True)
            if not correction:
                raise ValueError("terminal_handoff_correction_unverified")
        elif source_guard_recovery:
            expected_script = _candidate_guard_finalizer(packet_path, packet, bindings, ledger, failure["observed_at"])
        elif submission_role:
            expected_script = _rejected_submission_finalizer(packet_path, submission_role, ledger)
        elif registered_role:
            _verify_registered_binding(root, packet, bindings, ledger, registered_role)
        elif staging_errors:
            _verify_planned_outcome_staging(root, packet, bindings, staging_errors)
        elif spike_recovery:
            pending = ledger["rejected_results"]["documenter"]
            trace = Path(pending["trace"])
            repair = packet.get("activation_repairs", {}).get("documenter", {})
            if (bindings.get("playbook") != "technical_spike" or not bindings.get("worker_result_merger")
                    or any(row["Worker"] == "handoff" for row in packet["runtime_audits"])
                    or pending["run_id"] != bindings["run_id"] or trace.is_symlink() or trace.resolve().parent != root
                    or digest(trace) != pending["sha256"] or repair.get("Rejected trace SHA256") != pending["sha256"]
                    or technical_spike_dependency_errors(packet_path, bindings, "documenter", historical_recovery=True)):
                raise ValueError("terminal_spike_handoff_evidence_unverified")
        events, failed_staging_turns, turn = [], set(), None
        with session.open() as source:
            header = json.loads(next(source))
            if header.get("type") != "session_meta" or header.get("payload", {}).get("id") != parent["parent_thread_id"]:
                raise ValueError("accepted_artifact_failure_unverified")
            for line in source:
                row = json.loads(line)
                payload = row.get("payload", {})
                if row.get("type") == "turn_context":
                    turn = payload.get("turn_id")
                item = payload.get("item", {})
                command = item.get("command", [])
                if ((not refreshed_recovery and turn != parent["turn_id"]) or row.get("type") != "event_msg"
                        or payload.get("type") != "item_completed" or item.get("type") != "CommandExecution"
                        or item.get("status") != "failed" or item.get("exit_code") != 2
                        or not isinstance(command, list) or len(command) != 3 or command[1] not in {"-c", "-lc"}):
                    continue
                try:
                    args = shlex.split(command[2])
                    observed, finished = timestamp(failure["observed_at"]), timestamp(row["timestamp"])
                    if (staging_errors and len(args) == 10 and Path(args[0]).name in {"python", "python3"}
                            and Path(args[1]) == expected_script.with_name("stage_documenter_packet.py")
                            and args[2:5] == ["--packet", str(packet_path), "--coordinator-model-effort"]
                            and args[6:] == ["--prompt-conformance", "pass", "--engineering-outcome", "solved"]
                            and finished < observed and json.loads(item["aggregated_output"]) == {
                                "status": "blocked", "reason": ";".join(staging_errors)}):
                        failed_staging_turns.add(turn)
                    if (len(args) == 6 and (not staging_errors or turn in failed_staging_turns)
                            and Path(args[0]).name in {"python", "python3"}
                            and Path(args[1]) == expected_script and args[2:4] == ["--packet", str(packet_path)]
                            and args[4:] == ["--workflow-failure", errors[0]]
                            and 0 <= (finished - observed).total_seconds() <= 60):
                        events.append(row["timestamp"])
                except (ValueError, KeyError, TypeError):
                    continue
        if len(events) != 1:
            raise ValueError("accepted_artifact_failure_unverified")
        if refreshed_recovery or spike_recovery or correction:
            artifacts = {}
        elif reason == "feature_delivery_worker_not_complete:validate":
            try:
                from merge_techops_result import merged_result_errors
                from review_evidence import validation_report_errors
            except ModuleNotFoundError:
                from scripts.merge_techops_result import merged_result_errors
                from scripts.review_evidence import validation_report_errors
            expected = {"implement": "complete", "review": "complete", "validate": "blocked"}
            observed = packet.get("worker_results", [])
            if (bindings.get("playbook") != "feature_delivery" or bindings.get("lifecycle") != "remediation"
                    or len(observed) != len(expected) or {row["Worker"]: row["Outcome"] for row in observed} != expected
                    or merged_result_errors(packet, bindings, root)
                    or validation_report_errors((root / "validation_report.md").read_text(),
                                                (root / "code_review.md").read_text(),
                                                expected_repository=Path(bindings["source_checkout"]))):
                raise ValueError("terminal_handoff_delivery_evidence_unverified")
            artifacts = {}
        else:
            artifacts = quarantined_accepted_artifacts(root)
            failed_worker = reason.split(":", 1)[1].strip()
            if not any((contract.get("worker") or contract.get("worker_id")) == failed_worker
                       and Path(contract.get("result", "")) in artifacts
                       for contract in bindings.get("worker_contracts", {}).values()):
                raise ValueError("accepted_artifact_failure_unverified")
        return {"artifacts": artifacts, "terminal_at": events[0],
                "failure_bytes": failure_bytes, "closure_bytes": closure_bytes,
                **({"retry_handoff": True} if spike_recovery else {}),
                **({"handoff_input": json.loads(correction.read_text())} if correction else {})}
    except (OSError, KeyError, TypeError, AttributeError, StopIteration, json.JSONDecodeError) as error:
        raise ValueError("accepted_artifact_failure_unverified") from error


def authorize(root: Path, role: str, handle: str, status: str) -> dict:
    """Verify the failed run, original accepted evidence, and terminal latest worker dispatch."""
    try:
        from runtime_checks import trace_errors, trace_identity_errors, terminal_observation_errors
        from provider_runtime import latest_worker_dispatch, timestamp
        from planning_contracts import terminal_closure_dispatch_errors
        from worker_runtime_evidence import dispatch_audit_errors
        from validate_worker_runtime import _pending_rejections
    except ModuleNotFoundError:
        from scripts.runtime_checks import trace_errors, trace_identity_errors, terminal_observation_errors
        from scripts.provider_runtime import latest_worker_dispatch, timestamp
        from scripts.planning_contracts import terminal_closure_dispatch_errors
        from scripts.worker_runtime_evidence import dispatch_audit_errors
        from scripts.validate_worker_runtime import _pending_rejections
    root = root.resolve()
    try:
        bindings = json.loads((root / "role_bindings.json").read_text())
        current = json.loads((root / "finalization_packet.json").read_text())
        failure_path = root / "finalization_failure.json"
        failure = json.loads(failure_path.read_text())
        recovery = bindings["handoff_recovery"]
        snapshot = Path(failure["packet_snapshot"])
        if (role not in ROLES or bindings.get("playbook") != "techops_issue_remediation"
                or bindings.get("lifecycle") != "planning" or current["identity"].get("Lifecycle") != "planning"
                or failure.get("status") != "failed" or failure.get("stage") != "workflow"
                or failure.get("runtime_closure") != "terminal" or failure.get("reported_by") != "Coordinator"
                or failure.get("run_id") != current["identity"]["Run ID"]
                or recovery.get("run_id") != failure.get("run_id")
                or recovery.get("failure_sha256") != digest(failure_path)
                or snapshot.resolve().parent != root or snapshot.is_symlink()
                or digest(snapshot) != failure.get("snapshot_sha256")
                or failure.get("packet_sha256") != failure.get("snapshot_sha256")):
            raise ValueError("accepted_refresh_failure_binding_invalid")
        old = json.loads(snapshot.read_text())
        contract = bindings["worker_contracts"][role]
        worker = contract.get("worker_id") or contract.get("worker")
        audits = [row for row in old["runtime_audits"] if row.get("Worker") == worker]
        rows = [row for row in old["worker_results"] if row.get("Worker") == worker and row.get("Outcome") == "complete"]
        if len(audits) != 1 or len(rows) != 1 or audits[0].get("Provider handle") != handle:
            raise ValueError("accepted_refresh_prior_result_required")
        if [row for row in current.get("worker_results", []) if row.get("Worker") == worker] != rows:
            raise ValueError("accepted_refresh_prior_result_changed")
        if role in current.get("accepted_result_refreshes", {}) or role in current.get("activation_repairs", {}):
            raise ValueError("accepted_refresh_limit_reached")
        if _pending_rejections(root):
            raise ValueError("accepted_refresh_rejection_pending")
        prior = audits[0]
        trace_path = Path(prior["Trace path"])
        if trace_path.resolve().parent != root or trace_path.is_symlink():
            raise ValueError("accepted_refresh_trace_invalid")
        trace = json.loads(trace_path.read_text())
        errors = trace_errors(trace, require_freshness=True)
        errors += trace_identity_errors(trace, root, worker, handle, prior["Thread ID"])
        if errors or trace.get("last_dispatch_at") != prior.get("Last dispatch at"):
            raise ValueError("accepted_refresh_prior_trace_invalid:" + ";".join(errors))
        output, result = Path(contract["output"]), Path(contract["result"])
        if any(p.resolve().parent != root or p.is_symlink() for p in (output, result)):
            raise ValueError("accepted_refresh_artifact_invalid")
        staged = trace["result_artifact"]
        if (output.read_bytes() != Path(staged["output_path"]).read_bytes()
                or json.loads(result.read_text()) != json.loads(Path(staged["path"]).read_text())):
            raise ValueError("accepted_refresh_artifact_changed")
        ledger = json.loads((root / "runtime_dispatches.json").read_text())
        latest = latest_worker_dispatch(ledger, handle, include_failed=True)
        if (latest != latest_worker_dispatch(ledger, handle)
                or latest.get("Operation") not in {"send_message", "followup_task"}
                or timestamp(latest["Last dispatch at"]) <= timestamp(prior["Last dispatch at"])
                or ledger.get("thread_mappings", {}).get(handle) != prior["Thread ID"]):
            raise ValueError("accepted_refresh_later_dispatch_required")
        closure = json.loads((root / "runtime_closure.json").read_text())
        observations = closure["terminal_observations"]
        terminal = [row for row in observations if row.get("Provider handle") == handle]
        if (status not in {"completed", "idle"} or len(terminal) != 1
                or terminal[0].get("Provider status") != status
                or terminal[0].get("Last dispatch at") != latest["Last dispatch at"]
                or terminal_observation_errors(terminal, [handle])
                or terminal_closure_dispatch_errors(root / "finalization_packet.json", observations)
                or dispatch_audit_errors({"runtime_audits": []}, root / "finalization_packet.json", closure_only=True)):
            raise ValueError("accepted_refresh_terminal_evidence_invalid")
        return {"run_id": failure["run_id"], "worker": worker, "handle": handle,
                "thread_id": prior["Thread ID"], "prior_trace": str(trace_path), "prior_trace_sha256": digest(trace_path),
                "failure_sha256": digest(failure_path), "result": str(result), "result_sha256": digest(result),
                "output": str(output), "output_sha256": digest(output), "last_dispatch_at": latest["Last dispatch at"]}
    except (OSError, KeyError, TypeError, AttributeError, json.JSONDecodeError) as error:
        raise ValueError("accepted_refresh_evidence_invalid:" + str(error)) from error


def verify_response(root: Path, role: str, trace: dict) -> None:
    """Recheck a guarded refresh before either audit registration or result merging."""
    root = root.resolve()
    try:
        packet = json.loads((root / "finalization_packet.json").read_text())
        grant = packet.get("accepted_result_refreshes", {}).get(role)
        if not grant:
            return
        for field in ("prior_trace", "result", "output"):
            path = Path(grant[field])
            if path.resolve().parent != root or path.is_symlink():
                raise ValueError("accepted_refresh_saved_evidence_changed")
        if digest(Path(grant["prior_trace"])) != grant["prior_trace_sha256"]:
            raise ValueError("accepted_refresh_saved_evidence_changed")
        prior = json.loads(Path(grant["prior_trace"]).read_text())["result_artifact"]
        prior_result, prior_output = Path(prior["path"]), Path(prior["output_path"])
        if (digest(prior_result) != prior["sha256"] or digest(prior_output) != prior["output_sha256"]
                or digest(prior_output) != grant["output_sha256"]
                or json.loads(prior_result.read_text()) != json.loads(Path(grant["result"]).read_text())
                or Path(grant["output"]).read_text() not in {
                    prior_output.read_text(), prior_output.read_text() + "\n\n" + ATTESTATION}):
            raise ValueError("accepted_refresh_saved_evidence_changed")
        if (digest(root / "finalization_failure.json") != grant["failure_sha256"]
                or trace["run_id"] != grant["run_id"] or trace["thread_id"] != grant["thread_id"]
                or trace["spawn"]["provider_handle"] != grant["handle"]):
            raise ValueError("accepted_refresh_binding_changed")
        try:
            from provider_runtime import timestamp
        except ModuleNotFoundError:
            from scripts.provider_runtime import timestamp
        if timestamp(trace["last_dispatch_at"]) <= timestamp(grant["last_dispatch_at"]):
            raise ValueError("accepted_refresh_dispatch_not_new")
        # The trace's delivery proof must identify the exact guarded assignment.
        try:
            from runtime_checks import _verified_dispatch_content
        except ModuleNotFoundError:
            from scripts.runtime_checks import _verified_dispatch_content
        content = _verified_dispatch_content(trace)
        if content is None or hashlib.sha256(content.encode()).hexdigest() != grant["dispatch_sha256"]:
            raise ValueError("accepted_refresh_dispatch_mismatch")
        artifact = trace["result_artifact"]
        if (json.loads(Path(artifact["path"]).read_text()) != json.loads(prior_result.read_text())
                or Path(artifact["output_path"]).read_text() != prior_output.read_text() + "\n\n" + ATTESTATION):
            raise ValueError("accepted_refresh_response_changed_or_unattested")
    except (OSError, KeyError, TypeError, AttributeError, json.JSONDecodeError) as error:
        raise ValueError("accepted_refresh_response_invalid:" + str(error)) from error
