"""Compose preparation, worker identity, rejected trace recovery and early handoff."""

import hashlib
import json
import subprocess
import sys
import tempfile
import unittest
from datetime import UTC, datetime, timedelta
from pathlib import Path
from unittest.mock import patch

from scripts import prepare_run as prepare
from scripts import validate_worker_runtime as runtime
from scripts.provider_runtime import launch_binding_errors, read_runtime_events
from scripts.merge_techops_result import merge_result
from tests.parent_status_support import write_parent_status_session
from tests.worker_response_support import stage_worker_response


ROOT = Path(__file__).resolve().parents[1]
PARENT = "00000000-0000-0000-0000-000000000001"
CHILD = "00000000-0000-0000-0000-000000000002"
START = "2026-10-09T20:00:00Z"
DISPATCH = "2026-10-09T20:00:10Z"
HANDLE = "/root/evidence"


class V6Recovery(unittest.TestCase):
    def setUp(self):
        directory = tempfile.TemporaryDirectory()
        self.addCleanup(directory.cleanup)
        self.root = Path(directory.name)
        self.preparation_count = 0
        self.inputs = self.root / "inputs.json"
        self.inputs.write_text(json.dumps({"schema_version": 1, "status": "explicit",
            "precedence_rule": prepare.DEFAULT_PRECEDENCE_RULE,
            "inputs": [{"Input ID": "IN-001", "Input or artifact": "Current issue",
                        "Source or path": "Current request", "Authority": "User",
                        "Classification": "work item", "Expected use": "Investigate", "Status": "Registered"}]}))

    def prepare(self, continuation=False, archive=False):
        start = datetime.fromisoformat(START.replace("Z", "+00:00")) + timedelta(microseconds=self.preparation_count)
        self.preparation_count += 1
        provider_session = None
        if archive:
            artifact_root = self.root / ".thoughts" / "ISSUE-1" / "run"
            provider_session = write_parent_status_session(
                self.root / "parent-status.jsonl", artifact_root, fresh_start=True,
                timestamp=(datetime.fromisoformat(START.replace("Z", "+00:00")).replace(microsecond=0)
                           - timedelta(seconds=1)).isoformat(),
            )
        with patch.object(prepare, "datetime", wraps=datetime) as clock:
            clock.now.return_value = start
            return prepare.prepare_run(self.root, "ISSUE-1", "techops_issue_remediation", None, continuation,
                                       archive_stale_run=archive, input_manifest=self.inputs,
                                       provider_session=provider_session)

    def command(self, script, *arguments):
        return subprocess.run([sys.executable, str(ROOT / "scripts" / script), *map(str, arguments)],
                              capture_output=True, text=True)

    def test_fresh_archive_activation_merge_and_continuation_share_identity(self):
        prior = self.prepare()
        prior_id = json.loads(Path(prior["finalization_packet"]).read_text())["identity"]["Run ID"]
        run = self.prepare(archive=True)
        packet_path = Path(run["finalization_packet"])
        packet = json.loads(packet_path.read_text())
        self.assertNotEqual(packet["identity"]["Run ID"], prior_id)
        self.assertEqual(Path(run["archived_prior_run"]).parent, packet_path.parent.parent / "archive")
        bundle = run["activation_packet_bundle"]
        assignment = self.root / "assignment.json"
        assignment.write_text(json.dumps({"objective": "Read current issue", "input_paths": [str(self.inputs)]}))
        guarded = self.command("validate_worker_runtime.py", "--activation-packet-bundle", bundle["path"],
                               "--expected-agent", "current_state_investigator", "--expected-bundle-sha256",
                               bundle["sha256"], "--assignment", assignment)
        self.assertEqual(guarded.returncode, 0, guarded.stdout + guarded.stderr)
        envelope = json.loads(json.loads(guarded.stdout)["activation_message"].splitlines()[1])
        self.assertEqual(envelope["run_id"], packet["identity"]["Run ID"])
        self.assertEqual(envelope["finalization_packet"], str(packet_path))
        self.assertNotIn("/runs/", envelope["finalization_packet"])
        template = json.loads((ROOT / "templates/finalization_packet.json").read_text())
        result = {"run_id": envelope["run_id"], "worker_result": {
            **dict.fromkeys(template["worker_results"][0], "Current-run evidence"),
            "Worker": "issue-evidence", "Outcome": "complete"}, "evidence": [
                {**dict.fromkeys(template["evidence"][0], "Current issue"), "Evidence ID": "E-ISS-1"}],
            "integration_decision": {"decision": "not_required", "reason": "One component", "evidence_refs": "E-ISS-1"}}
        trace_path, _ = stage_worker_response(run, "current_state_investigator", result)
        merge_result(packet_path, "current_state_investigator", trace=trace_path)
        self.assertEqual(json.loads(packet_path.read_text())["worker_results"][0]["Worker"], "issue-evidence")
        continued = self.prepare(continuation=True)
        messages = json.loads(Path(continued["activation_packet_bundle"]["path"]).read_text())["packets"]
        self.assertTrue(all(row["run_id"] == envelope["run_id"] for row in messages.values()))
        for row in messages.values():
            self.assertIn("Apply Test Scope from the shared instructions", row["repository_instructions"])
            self.assertIn("unless the user specifically requested that full suite", row["developer_instructions"])

    def test_accepted_result_can_be_recovered_and_merged_after_quarantine(self):
        from scripts.accepted_result_recovery import quarantined_accepted_artifacts
        run = self.prepare()
        root = Path(run["artifact_root"])
        packet_path = Path(run["finalization_packet"])
        template = json.loads((ROOT / "templates/finalization_packet.json").read_text())
        result = {"run_id": run["run_id"], "worker_result": {
            **dict.fromkeys(template["worker_results"][0], "Current-run evidence"),
            "Worker": "issue-evidence", "Outcome": "complete"}, "evidence": [
                {**dict.fromkeys(template["evidence"][0], "Current issue"), "Evidence ID": "E-ISS-1"}],
            "integration_decision": {"decision": "not_required", "reason": "One component", "evidence_refs": "E-ISS-1"}}
        trace_path, _ = stage_worker_response(run, "current_state_investigator", result)
        merge_result(packet_path, "current_state_investigator", trace=trace_path)
        contract = json.loads((root / "role_bindings.json").read_text())["worker_contracts"]["current_state_investigator"]
        for field in ("output", "result"):
            path = Path(contract[field])
            path.rename(path.with_name(path.stem + ".rejected" + path.suffix))
        restored = quarantined_accepted_artifacts(root)
        for path, data in restored.items():
            path.write_bytes(data)
        merge_result(packet_path, "current_state_investigator", trace=trace_path)
        self.assertEqual(json.loads(packet_path.read_text())["worker_results"][0], result["worker_result"])

    def test_continuation_restores_verified_artifacts_and_preserves_failure(self):
        run = self.prepare()
        root = Path(run["artifact_root"])
        bindings_path = root / "role_bindings.json"
        bindings = json.loads(bindings_path.read_text())
        parent = {"provider_session": str(self.root / "parent.jsonl"), "parent_thread_id": PARENT,
                  "turn_id": "previous", "input_paths": []}
        bindings["parent_context"] = parent
        bindings_path.write_text(json.dumps(bindings))
        failure = b'{"status":"failed","errors":["worker_result_source_missing:issue-evidence"]}'
        closure = b'{"terminal_observations":[]}'
        (root / "finalization_failure.json").write_bytes(failure)
        (root / "runtime_closure.json").write_bytes(closure)
        expected = {root / "output.md": b"accepted output", root / "result.json": b"accepted result"}
        verified = {"artifacts": expected, "terminal_at": START,
                    "failure_bytes": failure, "closure_bytes": closure}
        with patch("scripts.accepted_result_recovery.terminal_handoff_recovery", return_value=verified), \
             patch("scripts.provider_runtime.parent_context_audit", return_value={**parent, "status": "passed", "errors": []}) as audit:
            continued = self.prepare(continuation=True)
        self.assertEqual(continued["run_id"], run["run_id"])
        self.assertEqual({path: path.read_bytes() for path in expected}, expected)
        self.assertEqual(Path(continued["recovered_failure"]).read_bytes(), failure)
        self.assertFalse((root / "finalization_failure.json").exists())
        self.assertFalse((root / "runtime_closure.json").exists())
        self.assertEqual(audit.call_args_list[1].kwargs["terminal_at"], START)
        self.assertNotIn("terminal_at", audit.call_args_list[0].kwargs)

    def test_fresh_archive_preserves_recorded_workers_without_importing_their_status(self):
        prior = self.prepare()
        root = Path(prior["artifact_root"])
        ledger = {"thread_mappings": {HANDLE: CHILD}, "events": [], "failed_dispatches": [],
                  "timing": {"open_worker_intervals": 1}}
        (root / "runtime_dispatches.json").write_text(json.dumps(ledger))
        before = {path.relative_to(root): path.read_bytes() for path in root.rglob("*") if path.is_file()}
        with self.assertRaisesRegex(ValueError, "run_already_active"):
            self.prepare(archive=True)
        self.assertEqual(before, {path.relative_to(root): path.read_bytes() for path in root.rglob("*") if path.is_file()})
        ledger["timing"]["open_worker_intervals"] = 0
        (root / "runtime_dispatches.json").write_text(json.dumps(ledger))
        archived = self.prepare(archive=True)
        stale = Path(archived["archived_prior_run"])
        self.assertEqual(json.loads((stale / "runtime_dispatches.json").read_text())["thread_mappings"], {HANDLE: CHILD})
        self.assertNotEqual(Path(archived["work_record"]).resolve(), (stale / "work_record.md").resolve())

    def test_terminal_work_record_cannot_hide_an_active_worker_during_archive(self):
        prior = self.prepare()
        root = Path(prior["artifact_root"])
        record = root / "work_record.md"
        record.write_text(record.read_text().replace(
            "| State | `intake` / `classified` / `in_progress` / `awaiting_input` / `blocked` / "
            "`ready_for_implementation` / `implementation` / `code_review` / `validation` / `handoff` / `completed` |",
            "| State | completed |",
        ))
        (root / "runtime_dispatches.json").write_text(json.dumps({
            "thread_mappings": {HANDLE: CHILD}, "events": [], "failed_dispatches": [],
            "timing": {"open_worker_intervals": 1},
        }))
        before = {path.relative_to(root): path.read_bytes() for path in root.rglob("*") if path.is_file()}
        with self.assertRaisesRegex(ValueError, "run_already_active"):
            self.prepare(archive=True)
        self.assertEqual(before, {path.relative_to(root): path.read_bytes() for path in root.rglob("*") if path.is_file()})
        self.assertFalse(any(path.name.startswith("stale-") for path in (root.parent / "archive").glob("*")))

        ledger = json.loads((root / "runtime_dispatches.json").read_text())
        ledger["timing"]["open_worker_intervals"] = 0
        (root / "runtime_dispatches.json").write_text(json.dumps(ledger))
        archived = self.prepare(archive=True)
        self.assertTrue(Path(archived["archived_prior_run"]).is_dir())

    def test_fresh_preparation_archives_orphaned_receipts_without_importing_them(self):
        root = self.root / ".thoughts" / "ISSUE-1"
        root.mkdir(parents=True)
        (root / "runtime_dispatches.json").write_text(json.dumps({"thread_mappings": {HANDLE: CHILD},
            "events": [], "failed_dispatches": []}))
        (root / "run_inputs.json").write_text(json.dumps({"schema_version": 1, "inputs": []}))
        before = {path.name: path.read_bytes() for path in root.iterdir()}
        run = self.prepare()
        archive = Path(run["archived_prior_run"])
        for name, content in before.items():
            self.assertEqual((archive / name).read_bytes(), content)
        self.assertNotEqual(json.loads((root / "run_inputs.json").read_text())["inputs"], [])

    def test_activation_rejects_missing_and_wrong_run_identity(self):
        run = self.prepare()
        path = Path(run["activation_packet_bundle"]["path"])
        original = json.loads(path.read_text())
        for identity in (None, "wrong-run"):
            bundle = json.loads(json.dumps(original))
            envelope = bundle["packets"]["current_state_investigator"]
            if identity is None:
                del envelope["run_id"]
                del envelope["finalization_packet"]
            else:
                envelope["run_id"] = identity
            path.write_text(json.dumps(bundle))
            errors = runtime.activation_packet_errors(path, "current_state_investigator",
                                                      hashlib.sha256(path.read_bytes()).hexdigest())
            self.assertTrue(any("worker_run_identity" in error for error in errors), errors)

    def rejected_trace(self, run):
        root = Path(run["finalization_packet"]).parent
        parent = self.root / "parent.jsonl"
        rows = [{"timestamp": START, "type": "session_meta", "payload": {"id": PARENT}},
                {"timestamp": DISPATCH, "type": "response_item", "payload": {"type": "function_call",
                 "namespace": "collaboration", "name": "spawn_agent", "call_id": "spawn",
                 "arguments": json.dumps({"task_name": "evidence", "fork_turns": "none",
                    "model": "gpt-6-luna", "reasoning_effort": "high"})}},
                {"timestamp": "2026-10-09T20:00:11Z", "type": "event_msg", "payload": {"item": {
                 "type": "SubAgentActivity", "kind": "started", "agent_path": HANDLE, "agent_thread_id": CHILD,
                 "model": "gpt-6-luna", "reasoning_effort": "high"}}},
                {"timestamp": "2026-10-09T20:00:12Z", "type": "response_item", "payload": {
                 "type": "function_call_output", "call_id": "spawn", "output": json.dumps({"task_name": HANDLE})}}]
        parent.write_text("".join(json.dumps(row) + "\n" for row in rows))
        child = self.root / "child.jsonl"
        rows = [{"timestamp": START, "type": "session_meta", "payload": {"id": CHILD}},
                {"timestamp": "2026-10-09T20:01:00Z", "type": "response_item", "payload": {
                 "type": "custom_tool_call", "input": "find .thoughts/ISSUE-1/runs -type f"}},
                {"timestamp": "2026-10-09T20:01:20Z", "type": "turn_context", "payload": {
                 "turn_id": "00000000-0000-0000-0000-000000000004", "model": "gpt-6-luna", "effort": "high"}},
                {"timestamp": "2026-10-09T20:01:30Z", "type": "response_item", "payload": {
                 "type": "message", "role": "assistant", "phase": "final_answer",
                 "content": [{"type": "output_text", "text": json.dumps({"output": "Rejected archived evidence",
                     "result": {"run_id": json.loads(Path(run["finalization_packet"]).read_text())[
                         "identity"]["Run ID"], "worker_result": {"Worker": "issue-evidence",
                         "Outcome": "complete"}, "evidence": []}})}]}}]
        child.write_text("".join(json.dumps(row) + "\n" for row in rows))
        observation = root / "observation.json"
        observation.write_text(json.dumps({"Provider handle": HANDLE, "Thread ID": CHILD,
            "Provider status": "completed", "Last dispatch at": DISPATCH, "Observed at": "2026-10-09T20:02:00Z",
            "Status source": "read_thread", "Latest turn started at": "2026-10-09T20:01:20Z",
            "Latest turn completed at": "2026-10-09T20:01:30Z",
            "Latest turn status": "completed", "Thread status": "idle",
            "Binding evidence": {"activation_packet_delivered": True}}))
        trace = root / "issue_evidence_trace.json"
        exported = self.command("worker_runtime_evidence.py", "--provider-session", parent,
            "--parent-thread-id", PARENT, "--started-at", START, "--ledger", root / "runtime_dispatches.json",
            "--worker-session", child, "--observation", observation, "--agent", "current_state_investigator",
            "--trace", trace)
        self.assertEqual(exported.returncode, 2, exported.stdout + exported.stderr)
        self.assertIn("forbidden_context_reference:archived_artifact", exported.stdout)
        violation = json.loads(exported.stdout)["context_violations"][0]
        self.assertEqual(violation["error"], "forbidden_context_reference:archived_artifact")
        self.assertEqual(violation["trace_path"], ["tool_trace", "0", "input"])
        self.assertIn(".thoughts/ISSUE-1/runs", violation["reference"])
        self.assertNotIn("command", violation)
        self.assertEqual(json.loads(trace.read_text())["audit"]["context_violations"][0], violation)
        ledger = json.loads((root / "runtime_dispatches.json").read_text())
        dispatch = next(row for row in ledger["events"] if row.get("Operation") == "spawn_agent")
        self.assertEqual(dispatch["Launch"], {"model": "gpt-6-luna", "reasoning_effort": "high", "fork_turns": "none"})
        self.assertEqual((dispatch["Observed model"], dispatch["Observed effort"]), ("gpt-6-luna", "high"))
        self.assertEqual(json.loads(trace.read_text())["activation_metadata"], {"model": "gpt-6-luna", "effort": "high"})
        return trace

    def test_provider_reported_activation_mismatch_is_rejected(self):
        run = self.prepare()
        parent = self.root / "parent_metadata_mismatch.jsonl"
        rows = [
            {"timestamp": START, "type": "session_meta", "payload": {"id": PARENT}},
            {"timestamp": DISPATCH, "type": "response_item", "payload": {"type": "function_call",
             "namespace": "collaboration", "name": "spawn_agent", "call_id": "spawn",
             "arguments": json.dumps({"task_name": "evidence", "fork_turns": "none",
                "model": "gpt-6-luna", "reasoning_effort": "high"})}},
            {"timestamp": "2026-10-09T20:00:11Z", "type": "event_msg", "payload": {"item": {
             "type": "SubAgentActivity", "kind": "started", "agent_path": HANDLE, "agent_thread_id": CHILD,
             "model": "gpt-6.1-sol", "reasoning_effort": "high"}}},
        ]
        parent.write_text("".join(json.dumps(row) + "\n" for row in rows))
        child = self.root / "child_metadata_mismatch.jsonl"
        child.write_text(json.dumps({"timestamp": START, "type": "session_meta", "payload": {"id": CHILD}}) + "\n")
        ledger = read_runtime_events(parent, PARENT, START)
        dispatch = next(row for row in ledger["events"] if row.get("Operation") == "spawn_agent")
        trace = {"spawn": {"provider_handle": HANDLE}, "launch": dispatch["Launch"],
                 "activation_metadata": {"model": dispatch["Observed model"], "effort": dispatch["Observed effort"]},
                 "runtime_configurations": [], "trace_retrieval": str(child), "thread_id": CHILD,
                 "status_observation": {"Observed at": "2026-10-09T20:02:00Z"}}
        errors = launch_binding_errors(trace, Path(run["artifact_root"]), "current_state_investigator", ledger)
        self.assertIn("worker_activation_model_mismatch:current_state_investigator", errors)

    def test_exported_trace_preserves_completed_result_hash(self):
        run = self.prepare()
        trace = json.loads(self.rejected_trace(run).read_text())
        receipt = trace["result_artifact"]
        staged = Path(receipt["path"])
        self.assertNotEqual(staged, Path(run["worker_contracts"]["current_state_investigator"]["result"]))
        self.assertEqual(receipt["sha256"], hashlib.sha256(staged.read_bytes()).hexdigest())

    def test_recovery_rejects_manually_added_launch_errors(self):
        run = self.prepare()
        trace = self.rejected_trace(run)
        value = json.loads(trace.read_text())
        value["launch_errors"].append("assignment_scope_violation: manually inserted")
        value["audit"]["errors"] = runtime.trace_errors(value, require_freshness=True)
        trace.write_text(json.dumps(value))
        result = self.command("validate_worker_runtime.py", "--transition", "replace",
            "--provider-status", "completed", "--rejected-trace", trace,
            "--provider-handle", HANDLE, "--last-dispatch-at", DISPATCH)
        self.assertEqual(result.returncode, 2, result.stdout + result.stderr)
        self.assertIn("rejected_result_launch_errors_mismatch", result.stdout)

    def test_exported_rejection_allows_only_matching_completed_task_replacement(self):
        run = self.prepare()
        trace = self.rejected_trace(run)
        rejected = json.loads(trace.read_text())
        self.assertEqual(rejected["audit"]["status"], "rejected")
        self.assertEqual(rejected["events"][0]["guard_result"], "blocked")
        self.assertEqual(rejected["audit"]["errors"], runtime.trace_errors(rejected, require_freshness=True))
        command = ["--transition", "replace", "--provider-status", "completed", "--rejected-trace", trace,
                   "--provider-handle", HANDLE, "--last-dispatch-at", DISPATCH]
        allowed = self.command("validate_worker_runtime.py", *command)
        self.assertEqual(allowed.returncode, 0, allowed.stdout + allowed.stderr)
        wrong_handle = command.copy()
        wrong_handle[wrong_handle.index("--provider-handle") + 1] = CHILD
        wrong_result = self.command("validate_worker_runtime.py", *wrong_handle)
        self.assertIn("rejected_result_dispatch_mismatch", wrong_result.stdout)
        self.assertNotIn("replace_requires_failed_or_stopped_status:completed", wrong_result.stdout)
        for field, wrong in ((3, "running"), (7, "/root/other"), (9, START)):
            bad = list(command)
            bad[field] = wrong
            blocked = self.command("validate_worker_runtime.py", *bad)
            self.assertEqual(blocked.returncode, 2, blocked.stdout + blocked.stderr)
        blocked = self.command("validate_worker_runtime.py", "--transition", "replace", "--provider-status", "completed")
        self.assertEqual(blocked.returncode, 2)
        rejected["run_id"] = "old-run"
        trace.write_text(json.dumps(rejected))
        self.assertEqual(self.command("validate_worker_runtime.py", *command).returncode, 2)
        rejected["run_id"] = json.loads(Path(run["finalization_packet"]).read_text())["identity"]["Run ID"]
        rejected["tool_trace"] = []
        rejected["audit"]["errors"] = []
        trace.write_text(json.dumps(rejected))
        self.assertEqual(self.command("validate_worker_runtime.py", *command).returncode, 2)
        rejected["audit"] = {"status": "passed", "errors": []}
        trace.write_text(json.dumps(rejected))
        self.assertEqual(self.command("validate_worker_runtime.py", *command).returncode, 2)

    def test_replacement_uses_recorded_worker_identity(self):
        run = self.prepare()
        trace = self.rejected_trace(run)
        command = ['--transition', 'replace', '--rejected-trace', trace]
        missing_status = self.command('validate_worker_runtime.py', *command)
        self.assertEqual(missing_status.returncode, 2, missing_status.stdout + missing_status.stderr)
        self.assertIn('terminal_provider_inventory_required', missing_status.stdout)
        ledger_path = Path(run['runtime_evidence']['ledger'])
        ledger = json.loads(ledger_path.read_text())
        parent = Path(ledger['provider_session'])
        inventory = [
            {'timestamp': '2026-10-09T20:02:00Z', 'type': 'response_item', 'payload': {
                'type': 'function_call', 'namespace': 'collaboration', 'name': 'list_agents',
                'call_id': 'inventory', 'arguments': '{}'}},
            {'timestamp': '2026-10-09T20:02:01Z', 'type': 'response_item', 'payload': {
                'type': 'function_call_output', 'call_id': 'inventory', 'output': json.dumps({
                    'agents': [{'agent_name': HANDLE, 'agent_status': {'completed': 'Done'}}]})}},
        ]
        parent_prefix = parent.read_text()
        with parent.open('a') as stream:
            stream.write(''.join(json.dumps(row) + '\n' for row in inventory))
        allowed = self.command('validate_worker_runtime.py', *command)
        self.assertEqual(allowed.returncode, 0, allowed.stdout + allowed.stderr)
        self.assertEqual(json.loads(allowed.stdout)['status'], 'allowed')
        original_parent = parent.read_text()
        inventory[-1]['payload']['output'] = json.dumps({'agents': [{
            'agent_name': HANDLE, 'agent_status': {'running': 'Active'}}]})
        parent.write_text(parent_prefix + ''.join(json.dumps(row) + '\n' for row in inventory))
        blocked = self.command('validate_worker_runtime.py', *command)
        self.assertEqual(blocked.returncode, 2, blocked.stdout + blocked.stderr)
        parent.write_text(original_parent)
        stale_inventory = original_parent.replace('2026-10-09T20:02:01Z', '2026-10-09T20:01:50Z')
        parent.write_text(stale_inventory)
        stale = self.command('validate_worker_runtime.py', *command)
        self.assertEqual(stale.returncode, 2, stale.stdout + stale.stderr)
        self.assertIn('rejected_result_status_stale', stale.stdout)
        parent.write_text(original_parent)
        bundle = run['activation_packet_bundle']
        assignment = self.root / 'automatic_retry.json'
        assignment.write_text(json.dumps({'objective': 'Correct the rejected result', 'input_paths': []}))
        dispatch = Path(run['artifact_root']) / 'automatic_retry.txt'
        activation = self.command('validate_worker_runtime.py', '--activation-packet-bundle', bundle['path'],
                                  '--expected-agent', 'current_state_investigator', '--expected-bundle-sha256',
                                  bundle['sha256'], '--assignment', assignment, '--dispatch-file', dispatch,
                                  '--rejected-trace', trace)
        self.assertEqual(activation.returncode, 0, activation.stdout + activation.stderr)
        self.assertTrue(dispatch.is_file())
        ledger['rejected_results']['current_state_investigator']['Provider handle'] = '/root/wrong'
        ledger_path.write_text(json.dumps(ledger))
        blocked = self.command('validate_worker_runtime.py', *command)
        self.assertEqual(blocked.returncode, 2, blocked.stdout + blocked.stderr)

    def test_prepared_worker_names_resolve_for_every_playbook(self):
        for index, playbook in enumerate(sorted(prepare.PLAYBOOKS)):
            with self.subTest(playbook=playbook):
                run = prepare.prepare_run(self.root, "CASE-" + str(index), playbook, None, False,
                    input_manifest=self.inputs,
                    primary_question="Which boundary owns this behavior?" if playbook == "technical_spike" else None,
                    started_at=datetime.now(UTC).isoformat() if playbook == "technical_spike" else None)
                for role in run["bindings"]:
                    self.assertEqual(runtime.worker_binding(run, role), role)
                for role, contract in run.get("worker_contracts", {}).items():
                    if not isinstance(contract, dict):
                        continue
                    worker = contract.get("worker") or contract.get("worker_id")
                    if worker:
                        bound = runtime.worker_binding(run, worker)
                        self.assertIn(bound, run["bindings"])
                        if role in run["bindings"]:
                            self.assertEqual(bound, role)

    def test_replacement_transition_resolves_logical_worker_roles(self):
        run = self.prepare()
        trace = self.rejected_trace(run)
        value = json.loads(trace.read_text())
        value["spawn"]["agent"] = "issue-evidence"
        value["spawn"].pop("binding_agent", None)
        value["audit"]["errors"] = runtime.trace_errors(value, require_freshness=True)
        trace.write_text(json.dumps(value))
        allowed = self.command("validate_worker_runtime.py", "--transition", "replace",
            "--provider-status", "completed", "--rejected-trace", trace,
            "--provider-handle", HANDLE, "--last-dispatch-at", DISPATCH)
        self.assertEqual(allowed.returncode, 0, allowed.stdout + allowed.stderr)

    def test_replacement_transition_does_not_authorize_an_ordinary_activation(self):
        run = self.prepare()
        trace = self.rejected_trace(run)
        bundle = run["activation_packet_bundle"]
        transition = self.command("validate_worker_runtime.py", "--transition", "replace",
            "--provider-status", "completed", "--rejected-trace", trace,
            "--provider-handle", HANDLE, "--last-dispatch-at", DISPATCH)
        self.assertEqual(transition.returncode, 0, transition.stdout + transition.stderr)
        self.assertIn("corrected activation", json.loads(transition.stdout)["next_action"])
        assignment = self.root / "retry.json"
        assignment.write_text(json.dumps({"objective": "Reverify rejected evidence"}))
        dispatch = Path(run["artifact_root"]) / "retry.txt"
        activation = ["--activation-packet-bundle", bundle["path"], "--expected-agent", "current_state_investigator",
            "--expected-bundle-sha256", bundle["sha256"], "--assignment", assignment, "--dispatch-file", dispatch]
        blocked = self.command("validate_worker_runtime.py", *activation)
        self.assertEqual(blocked.returncode, 2)
        self.assertFalse(dispatch.exists())
        guidance = json.loads(blocked.stdout)["recovery_required"]
        self.assertEqual(guidance["rejected_trace"], str(trace.resolve()))
        self.assertEqual(guidance["provider_handle"], HANDLE)
        self.assertEqual(guidance["required_options"], ["--rejected-trace"])
        corrected = self.command("validate_worker_runtime.py", *activation, "--rejected-trace", trace,
            "--provider-handle", HANDLE, "--last-dispatch-at", DISPATCH, "--provider-status", "completed")
        self.assertEqual(corrected.returncode, 0, corrected.stdout + corrected.stderr)
        self.assertTrue(dispatch.is_file())
        repeated = self.command("validate_worker_runtime.py", *activation, "--rejected-trace", trace,
            "--provider-handle", HANDLE, "--last-dispatch-at", DISPATCH, "--provider-status", "completed")
        self.assertEqual(repeated.returncode, 2)
        self.assertIn("activation_repair_limit_reached", repeated.stdout)

    def test_recovery_does_not_overwrite_a_different_rejected_output(self):
        run = self.prepare()
        rejected_path = self.rejected_trace(run)
        bundle = run["activation_packet_bundle"]
        packet = json.loads(Path(bundle["path"]).read_text())["packets"]["current_state_investigator"]
        output = Path(packet["worker_contract"]["output"])
        output.write_text("New rejected output")
        archived = output.with_name(output.stem + ".rejected" + output.suffix)
        archived.write_text("Earlier rejected output")
        digest = hashlib.sha256(output.read_bytes()).hexdigest()
        preserved = output.with_name(output.stem + ".rejected." + digest + output.suffix)
        preserved.write_text("Conflicting bytes")
        assignment = self.root / "correction.json"
        assignment.write_text(json.dumps({"objective": "Reverify current evidence"}))
        args = ("--activation-packet-bundle", bundle["path"],
            "--expected-agent", "current_state_investigator", "--expected-bundle-sha256", bundle["sha256"],
            "--assignment", assignment, "--dispatch-file", Path(run["artifact_root"]) / "correction.txt",
            "--rejected-trace", rejected_path, "--provider-handle", HANDLE, "--last-dispatch-at", DISPATCH,
            "--provider-status", "completed")
        guarded = self.command("validate_worker_runtime.py", *args)
        self.assertEqual(guarded.returncode, 2)
        self.assertIn("recovery_rejected_output_conflict", guarded.stdout)
        self.assertEqual(output.read_text(), "New rejected output")
        self.assertEqual(archived.read_text(), "Earlier rejected output")
        preserved.unlink()
        guarded = self.command("validate_worker_runtime.py", *args)
        self.assertEqual(guarded.returncode, 0, guarded.stdout + guarded.stderr)
        self.assertFalse(output.exists())
        self.assertEqual(preserved.read_text(), "New rejected output")
        self.assertEqual(archived.read_text(), "Earlier rejected output")

    def test_corrected_activation_preserves_previously_accepted_role_artifacts(self):
        run = self.prepare()
        rejected = self.rejected_trace(run)
        bundle = run["activation_packet_bundle"]
        contract = json.loads(Path(bundle["path"]).read_text())["packets"]["current_state_investigator"]["worker_contract"]
        packet_path = Path(run["finalization_packet"])
        current = json.loads(packet_path.read_text())
        current["worker_results"] = [{"Worker": contract.get("worker") or contract["worker_id"], "Outcome": "complete"}]
        packet_path.write_text(json.dumps(current))
        paths = [Path(contract[field]) for field in ("output", "result")]
        for path in paths:
            path.write_text("previously accepted")
        assignment = self.root / "correction.json"
        assignment.write_text(json.dumps({"objective": "Correct the rejected follow-up"}))
        result = self.command("validate_worker_runtime.py", "--activation-packet-bundle", bundle["path"],
            "--expected-agent", "current_state_investigator", "--expected-bundle-sha256", bundle["sha256"],
            "--assignment", assignment, "--dispatch-file", Path(run["artifact_root"]) / "correction.txt",
            "--rejected-trace", rejected, "--provider-handle", HANDLE, "--last-dispatch-at", DISPATCH,
            "--provider-status", "completed")
        self.assertEqual(result.returncode, 0, result.stdout + result.stderr)
        for path in paths:
            self.assertEqual(path.read_text(), "previously accepted")

    def test_fresh_replacement_preserves_rejected_activity_and_can_merge_current_result(self):
        run = self.prepare()
        rejected_path = self.rejected_trace(run)
        bundle = run["activation_packet_bundle"]
        assignment = self.root / "corrected_assignment.json"
        assignment.write_text(json.dumps({"objective": "Reverify the rejected evidence", "input_paths": []}))
        envelope = json.loads(Path(bundle["path"]).read_text())["packets"]["current_state_investigator"]
        outputs = [Path(envelope["worker_contract"][field]) for field in ("output", "result")]
        for output in outputs:
            output.write_text("Rejected analytical output")
        guarded = self.command("validate_worker_runtime.py", "--activation-packet-bundle", bundle["path"],
            "--expected-agent", "current_state_investigator", "--expected-bundle-sha256", bundle["sha256"],
            "--assignment", assignment, "--dispatch-file", Path(run["artifact_root"]) / "activation_corrected.txt",
            "--rejected-trace", rejected_path, "--provider-handle", HANDLE, "--last-dispatch-at", DISPATCH,
            "--provider-status", "completed")
        self.assertEqual(guarded.returncode, 0, guarded.stdout + guarded.stderr)
        for output in outputs:
            self.assertFalse(output.exists())
            self.assertEqual(output.with_name(output.stem + ".rejected" + output.suffix).read_text(),
                             "Rejected analytical output")
        rejected_bytes = rejected_path.read_bytes()
        parent = self.root / "parent.jsonl"
        dispatch = "2026-10-09T20:03:00Z"
        fresh_handle = "/root/evidence_retry"
        fresh_child = "00000000-0000-0000-0000-000000000003"
        with parent.open("a") as stream:
            stream.write(json.dumps({"timestamp": dispatch, "type": "response_item", "payload": {
                "type": "function_call", "namespace": "collaboration", "name": "spawn_agent",
                "arguments": json.dumps({"task_name": "evidence_retry", "message": json.loads(guarded.stdout)["activation_message"],
                    "fork_turns": "none", "model": envelope["model"], "reasoning_effort": envelope["effort"]})}}) + "\n")
            stream.write(json.dumps({"timestamp": dispatch, "type": "event_msg", "payload": {"item": {
                "type": "SubAgentActivity", "kind": "started", "agent_path": fresh_handle,
                "agent_thread_id": fresh_child}}}) + "\n")
        child = self.root / "fresh_child.jsonl"
        contract_path = Path(run["artifact_root"]) / "activation_corrected.txt"
        template = json.loads((ROOT / "templates/finalization_packet.json").read_text())
        result = {"run_id": envelope["run_id"], "worker_result": {
            **dict.fromkeys(template["worker_results"][0], "Reverified current-run evidence"),
            "Worker": "issue-evidence", "Outcome": "complete"}, "evidence": [
                {**dict.fromkeys(template["evidence"][0], "Current issue"), "Evidence ID": "E-ISS-1"}],
            "integration_decision": {"decision": "not_required", "reason": "One component", "evidence_refs": "E-ISS-1"}}
        child.write_text("\n".join(json.dumps(row) for row in [
            {"timestamp": dispatch, "type": "session_meta", "payload": {"id": fresh_child}},
            {"timestamp": "2026-10-09T20:03:30Z", "type": "response_item", "payload": {
                "type": "custom_tool_call", "call_id": "contract", "input":
                'await tools.exec_command(' + json.dumps({"cmd": "cat " + str(contract_path)}) + ')'}},
            {"timestamp": "2026-10-09T20:03:31Z", "type": "response_item", "payload": {
                "type": "custom_tool_call_output", "call_id": "contract", "output": contract_path.read_text()}},
            {"timestamp": "2026-10-09T20:03:32Z", "type": "turn_context", "payload": {
                "turn_id": "00000000-0000-0000-0000-000000000005", "model": envelope["model"], "effort": envelope["effort"]}},
            {"timestamp": "2026-10-09T20:03:33Z", "type": "response_item", "payload": {
                "type": "message", "role": "assistant", "phase": "final_answer",
                "content": [{"type": "output_text", "text": json.dumps({
                    "output": "Corrected current-run evidence", "result": result})}]}}
        ]) + "\n")
        root = rejected_path.parent
        observation_path = root / "observation.json"
        observation = json.loads(observation_path.read_text())
        observation.update({"Provider handle": fresh_handle, "Thread ID": fresh_child,
                            "Last dispatch at": dispatch, "Latest turn started at": "2026-10-09T20:03:32Z",
                            "Latest turn completed at": "2026-10-09T20:03:33Z",
                            "Observed at": "2026-10-09T20:04:00Z"})
        observation.pop("Binding evidence")
        observation_path.write_text(json.dumps(observation))
        collect = ("worker_runtime_evidence.py", "--provider-session", parent,
            "--parent-thread-id", PARENT, "--started-at", START, "--ledger", root / "runtime_dispatches.json",
            "--worker-session", child, "--observation", observation_path,
            "--agent", "current_state_investigator", "--trace", rejected_path)
        exported = self.command(*collect)
        self.assertEqual(exported.returncode, 0, exported.stdout + exported.stderr)
        corrected_path = Path(json.loads(exported.stdout)["trace"])
        self.assertEqual(corrected_path.parent, root)
        self.assertNotEqual(corrected_path, rejected_path)
        self.assertIn(corrected_path, root.glob("trace*.json"))
        corrected = json.loads(corrected_path.read_text())
        self.assertEqual(corrected["audit"]["status"], "passed")
        self.assertEqual(len(corrected["tool_trace"]), 2)
        self.assertEqual(runtime.trace_errors(corrected, require_freshness=True), [])
        self.assertEqual(rejected_path.read_bytes(), rejected_bytes)
        retry = self.command(*collect)
        self.assertEqual(retry.returncode, 0, retry.stdout + retry.stderr)
        self.assertEqual(json.loads(retry.stdout)["trace"], str(corrected_path))
        self.assertEqual(rejected_path.read_bytes(), rejected_bytes)
        bundle = json.loads(Path(run["activation_packet_bundle"]["path"]).read_text())
        envelope = bundle["packets"]["current_state_investigator"]
        packet_path = Path(run["finalization_packet"])
        packet = json.loads(packet_path.read_text())
        self.assertEqual(packet["runtime_audits"][0]["Trace path"], str(corrected_path))
        merge_result(Path(envelope["finalization_packet"]), "current_state_investigator")
        self.assertEqual(json.loads(Path(envelope["finalization_packet"]).read_text())[
            "worker_results"][0]["Outcome"], "complete")

    def test_binding_receipt_error_describes_expected_json_type(self):
        run = self.prepare()
        trace = self.rejected_trace(run)
        root = trace.parent
        observation_path = root / "observation.json"
        observation = json.loads(observation_path.read_text())
        observation["Binding evidence"] = "Envelope delivered"
        observation_path.write_text(json.dumps(observation))
        exported = self.command("worker_runtime_evidence.py", "--provider-session", self.root / "parent.jsonl",
            "--parent-thread-id", PARENT, "--started-at", START, "--ledger", root / "runtime_dispatches.json",
            "--worker-session", self.root / "child.jsonl", "--observation", observation_path,
            "--agent", "current_state_investigator", "--trace", trace)
        self.assertEqual(exported.returncode, 2)
        self.assertIn("expected JSON object, received str", exported.stdout)
        self.assertNotIn("Traceback", exported.stderr)

    def test_early_failure_keeps_rejected_artifacts_without_blank_claims_or_false_release(self):
        run = self.prepare()
        packet = Path(run["finalization_packet"])
        before = packet.read_bytes()
        trace = self.rejected_trace(run)
        contract = run["worker_contracts"]["current_state_investigator"]
        Path(contract["output"]).write_text("Rejected narrative; must not become a diagnosis")
        Path(contract["result"]).write_text('{"run_id":"not-provided"}')
        report = self.command("finalize_work_record.py", "--packet", packet,
                              "--workflow-failure", "forbidden_context_reference:archived_artifact")
        self.assertEqual(report.returncode, 2, report.stderr)
        for phrase in ("No accepted worker result", "Dispatched workers without an accepted result",
                       "Unaccepted worker artifact", "runtime closure unverified", str(trace), contract["output"],
                       contract["result"], "handoff_failure.md", "Recorded engineering state: unknown"):
            self.assertIn(phrase, report.stdout)
        for phrase in ("Recorded proposed action", "owner: ;", "state: .", "runtime not released",
                       "inspect the recorded fix design", "Rejected narrative", "Tip:"):
            self.assertNotIn(phrase, report.stdout)
        self.assertEqual(packet.read_bytes(), before)
        saved = (packet.parent / "handoff_failure.md").read_text()
        self.assertEqual(saved.strip(), report.stdout.strip())
        response = self.root / "proposed_response.md"
        response.write_text(saved)
        canonical = packet.parent / "handoff_failure.md"
        self.assertEqual(subprocess.run(["cmp", "-s", canonical, response]).returncode, 0)
        for altered in ("Tip: unrelated skill\n" + saved, saved + "Additional summary\n"):
            response.write_text(altered)
            self.assertNotEqual(subprocess.run(["cmp", "-s", canonical, response]).returncode, 0)


if __name__ == "__main__":
    unittest.main()
