"""Shared receipt acceptance across prepared playbook roles; no live workers."""

import hashlib
import json
import io
import subprocess
import sys
import tempfile
import unittest
from contextlib import redirect_stdout
from datetime import datetime, timedelta
from pathlib import Path
from unittest.mock import patch

from scripts import prepare_run as preparation
from scripts import validate_worker_runtime as runtime
from scripts import finalize_work_record as finalizer
from scripts.worker_runtime_evidence import read_runtime_events, export_worker_trace

PARENT = "00000000-0000-0000-0000-000000000001"
CHILD = "00000000-0000-0000-0000-000000000002"
CASES = {
    "sentry_issue_remediation": ("sentry_current_state_investigator", "sentry_dependency_analyst",
                                 "sentry_repository_integrator", "sentry_solution_architect", "documenter"),
    "feature_delivery": ("current_state_investigator", "dependency_analyst", "repository_integrator",
                         "solution_architect", "implementer", "reviewer", "tester", "documenter"),
    "techops_issue_remediation": ("current_state_investigator", "dependency_analyst", "repository_integrator",
                                  "solution_architect", "documenter"),
}


class SharedRuntimeAcceptance(unittest.TestCase):
    def test_missing_worker_status_gives_safe_collection_guidance(self):
        from scripts.worker_runtime_evidence import blocked_collector_result
        from scripts.provider_runtime import targeted_wait_projection_source
        reason = "terminal_inventory_unverified:terminal_observation_not_terminal:/root/worker"
        result = blocked_collector_result(ValueError(reason))
        self.assertEqual(result["reason"], reason)
        self.assertIn("status-only", result["next_action"])
        self.assertIn("Do not send workers status pings", result["next_action"])
        missing = blocked_collector_result(ValueError("terminal_provider_inventory_required"), {"/root/worker": CHILD})
        self.assertEqual(missing["status_projections"], [targeted_wait_projection_source(CHILD)])
        self.assertIn("Do not send workers status pings", missing["next_action"])
        self.assertNotIn("next_action", blocked_collector_result(ValueError("worker_trace_session_mismatch")))

    def test_export_status_failure_returns_the_exact_supported_projection(self):
        from scripts import worker_runtime_evidence as collector
        from scripts.provider_runtime import targeted_wait_projection_source
        with tempfile.TemporaryDirectory() as directory:
            fixture = self.fixture(directory)
            run, root, role, *_ = fixture
            _, ledger = self.export(fixture)
            arguments = [str(preparation.ROOT / "scripts/worker_runtime_evidence.py"),
                "--provider-session", str(root / "parent.jsonl"), "--parent-thread-id", PARENT,
                "--started-at", run["runtime_evidence"]["run_started_at"], "--ledger", run["runtime_evidence"]["ledger"],
                "--worker-session", str(root / "child.jsonl"), "--agent", role, "--trace", str(root / "pending.trace.json")]
            for prefix in ("terminal_observation_not_terminal", "terminal_observation_timestamp_invalid"):
                reason = prefix + ":/root/worker"
                output = io.StringIO()
                with self.subTest(prefix=prefix), patch.object(sys, "argv", arguments), \
                     patch.object(collector, "read_runtime_events", return_value=ledger), \
                     patch.object(collector, "export_worker_trace", side_effect=ValueError(reason)), redirect_stdout(output):
                    self.assertEqual(collector.main(), 2)
                receipt = json.loads(output.getvalue())
                self.assertEqual(receipt["reason"], reason)
                self.assertEqual(receipt["status_projections"], [targeted_wait_projection_source(CHILD)])
                self.assertIn("without modification", receipt["next_action"])
                self.assertFalse((root / "pending.trace.json").exists())

    def test_terminal_collection_requires_observations_after_pre_release(self):
        from scripts import worker_runtime_evidence as collector
        from scripts.provider_runtime import targeted_wait_projection_source
        with tempfile.TemporaryDirectory() as directory:
            fixture = self.fixture(directory)
            run, root, _, time, *_ = fixture
            _, ledger = self.export(fixture)
            closure = root / "runtime_closure.json"
            ledger["inventories"] = [{"Observed at": time(20), "raw_response": {"agents": [
                {"agent_name": "/root/worker", "agent_status": "completed"}]}}]
            closure.write_text('{"preserved": true}')
            packet = root / "finalization_packet.json"
            (root / "pre_release_check.json").write_text(json.dumps({"status": "passed",
                "packet_sha256": hashlib.sha256(packet.read_bytes()).hexdigest(), "validated_at": time(30)}))
            arguments = ["collector", "--provider-session", str(root / "parent.jsonl"),
                "--parent-thread-id", PARENT, "--started-at", run["runtime_evidence"]["run_started_at"],
                "--ledger", run["runtime_evidence"]["ledger"], "--closure", str(closure)]
            output = io.StringIO()
            with patch.object(sys, "argv", arguments), \
                 patch.object(collector, "read_runtime_events", return_value=ledger), redirect_stdout(output):
                self.assertEqual(collector.main(), 2)
            receipt = json.loads(output.getvalue())
            self.assertEqual(receipt["reason"], "terminal_observation_predates_pre_release:/root/worker")
            self.assertEqual(receipt["status_projections"], [targeted_wait_projection_source(CHILD)])
            self.assertEqual(closure.read_text(), '{"preserved": true}')
            for inventory in ledger["inventories"]:
                inventory["Observed at"] = time(31)
            collector.terminal_closure(ledger, observed_after=time(30))

    def test_idle_wait_snapshot_does_not_require_an_event_wake(self):
        from scripts.provider_runtime import targeted_thread_observation
        raw = {"wake": None, "polls": [{"thread": {"id": CHILD, "status": {"type": "idle", "activeFlags": []}},
            "latestTurn": {"id": "turn", "status": "completed", "startedAt": "2026-10-01T00:00:01Z",
                           "completedAt": "2026-10-01T00:00:02Z"}}]}
        def observe(value):
            return targeted_thread_observation(value, "worker", CHILD, "2026-10-01T00:00:00Z",
                                               "2026-10-01T00:00:03Z", "wait_threads")
        self.assertEqual(observe(raw)["Provider status"], "idle")
        for change in ("not_loaded", "pending", "wrong_thread", "future_completion", "wrong_wake", "provider_error"):
            value = json.loads(json.dumps(raw))
            if change == "not_loaded": value["polls"][0]["thread"]["status"]["type"] = "notLoaded"
            elif change == "pending": value["polls"][0]["thread"]["status"]["activeFlags"] = ["waiting"]
            elif change == "wrong_thread": value["polls"][0]["thread"]["id"] = PARENT
            elif change == "future_completion": value["polls"][0]["latestTurn"]["completedAt"] = "2026-10-01T00:00:04Z"
            elif change == "wrong_wake": value["wake"] = {"reason": "turnCompleted", "threadId": PARENT}
            else: value["errors"] = [{"threadId": CHILD}]
            with self.subTest(change=change): self.assertIsNone(observe(value))

    def test_wrapped_targeted_status_closes_workers_omitted_from_inventory(self):
        from scripts.worker_runtime_evidence import terminal_closure
        for wrapped in (False, True):
            for state in ("completed", "running", "provider_error", "transport_error", "wrong_thread",
                          "ambiguous_output", "newer_active_inventory"):
                with self.subTest(wrapped=wrapped, state=state), tempfile.TemporaryDirectory() as directory:
                    run, root, _, time, event, parent, *_ = self.fixture(directory)
                    response = {"thread": {"id": CHILD, "status": {"type": "notLoaded"}},
                        "turns": [{"id": "00000000-0000-0000-0000-000000000003",
                                   "status": "running" if state == "running" else "completed",
                                   "startedAt": time(5), "completedAt": time(10),
                                   "items": [{"text": "Private analytical result must not enter the status ledger"}]}]}
                    envelope = {"content": [{"type": "text", "text": json.dumps(response)}],
                                "isError": state == "provider_error"}
                    if state == "wrong_thread":
                        response["thread"]["id"] = "00000000-0000-0000-0000-000000000099"
                        envelope["content"][0]["text"] = json.dumps(response)
                    if state == "ambiguous_output":
                        envelope["content"].append(dict(envelope["content"][0]))
                    parent.extend([
                        event(19, "response_item", type="function_call", namespace="collaboration",
                              name="list_agents", call_id="inventory", arguments="{}"),
                        event(20, "response_item", type="function_call_output", call_id="inventory",
                              output=json.dumps({"agents": []}))])
                    arguments = {"threadId": CHILD, "turnLimit": 1, "includeOutputs": False}
                    if wrapped:
                        parent.append(event(21, "response_item", type="custom_tool_call", name="exec", call_id="status",
                            input="const r = await tools.mcp__codex_app__read_thread(" + json.dumps(arguments) + "); text(r);"))
                        output = [{"type": "input_text", "text": "Script completed\nWall time 0.1 seconds\nOutput:\n"},
                                  {"type": "input_text", "text": json.dumps(envelope)}]
                    else:
                        parent.append(event(21, "response_item", type="function_call",
                            name="mcp__codex_app__read_thread", call_id="status", arguments=json.dumps(arguments)))
                        output = json.dumps(envelope)
                    parent.append(event(22, "response_item", type="custom_tool_call_output" if wrapped else "function_call_output",
                                        call_id="status", output=output))
                    if state == "transport_error":
                        parent[-1]["payload"]["isError"] = True
                    agents = ([{"agent_name": "/root/worker", "agent_status": "running"}]
                              if state == "newer_active_inventory" else [])
                    parent.extend([
                        event(23, "response_item", type="function_call", namespace="collaboration",
                              name="list_agents", call_id="latest-inventory", arguments="{}"),
                        event(24, "response_item", type="function_call_output", call_id="latest-inventory",
                              output=json.dumps({"agents": agents}))])
                    source = root / "parent.jsonl"
                    source.write_text("\n".join(json.dumps(row) for row in parent) + "\n")
                    ledger = read_runtime_events(source, PARENT, run["runtime_evidence"]["run_started_at"])
                    self.assertEqual(len(ledger["status_probes"]), 1)
                    self.assertNotIn("Private analytical result", json.dumps(ledger["status_probes"]))
                    if state == "completed":
                        receipt = terminal_closure(ledger)
                        self.assertEqual(receipt["runtime_closure"][0]["Runtime status"], "Terminal")
                        self.assertEqual(
                            ledger["status_probes"][0]["terminal_observation"]["Latest turn ID"],
                            "00000000-0000-0000-0000-000000000003")
                    else:
                        with self.assertRaises(ValueError):
                            terminal_closure(ledger)

    def test_targeted_wait_certifies_only_matching_inactive_terminal_turn(self):
        from scripts.worker_runtime_evidence import terminal_closure
        for state in ("completed", "turn_completed", "idle_snapshot", "idle_pending", "unloaded_snapshot",
                      "wrong_wake", "wrong_thread", "wrong_turn", "running",
                      "active_thread", "missing_completion", "future_completion", "extra_poll"):
            with self.subTest(state=state), tempfile.TemporaryDirectory() as directory:
                run, root, _, time, event, parent, *_ = self.fixture(directory)
                turn = {"id": CHILD, "status": "completed", "startedAt": time(5), "completedAt": time(10)}
                response = {"wake": {"reason": "inactiveStatus", "threadId": CHILD}, "polls": [{
                    "thread": {"id": CHILD, "status": {"type": "notLoaded"}}, "latestTurn": turn}]}
                if state in {"idle_snapshot", "idle_pending", "unloaded_snapshot"}:
                    response["wake"] = None
                    if state != "unloaded_snapshot":
                        response["polls"][0]["thread"]["status"] = {"type": "idle", "activeFlags": []}
                    if state == "idle_pending":
                        response["polls"][0]["thread"]["status"]["activeFlags"] = ["pending"]
                if state in {"turn_completed", "wrong_turn"}:
                    response["wake"] = {"reason": "turnCompleted", "threadId": CHILD,
                                        "turnId": CHILD if state == "turn_completed" else PARENT}
                if state == "wrong_wake": response["wake"]["threadId"] = PARENT
                if state == "wrong_thread": response["polls"][0]["thread"]["id"] = PARENT
                if state == "running": turn["status"] = "running"
                if state == "active_thread": response["polls"][0]["thread"]["status"]["type"] = "active"
                if state == "missing_completion": turn.pop("completedAt")
                if state == "future_completion": turn["completedAt"] = time(30)
                if state == "extra_poll": response["polls"].append(response["polls"][0])
                arguments = {"targets": [{"threadId": CHILD}], "timeoutMs": 0}
                parent.extend([
                    event(19, "response_item", type="function_call", namespace="collaboration",
                          name="list_agents", call_id="inventory", arguments="{}"),
                    event(20, "response_item", type="function_call_output", call_id="inventory",
                          output=json.dumps({"agents": []})),
                    event(21, "response_item", type="function_call", name="mcp__codex_app__wait_threads",
                          call_id="status", arguments=json.dumps(arguments)),
                    event(22, "response_item", type="function_call_output", call_id="status",
                          output=json.dumps({"content": [{"type": "text", "text": json.dumps(response)}]}))])
                source = root / "parent.jsonl"
                source.write_text("\n".join(json.dumps(row) for row in parent) + "\n")
                ledger = read_runtime_events(source, PARENT, run["runtime_evidence"]["run_started_at"])
                if state in {"completed", "turn_completed", "idle_snapshot"}:
                    self.assertEqual(terminal_closure(ledger)["runtime_closure"][0]["Runtime status"], "Terminal")
                else:
                    with self.assertRaises(ValueError):
                        terminal_closure(ledger)

    def test_reconciled_closure_preserves_original_blocked_receipt(self):
        from scripts.worker_runtime_evidence import _preserve_closure
        with tempfile.TemporaryDirectory() as directory:
            path = Path(directory) / "runtime_closure.json"
            data = json.dumps({"runtime_closure": [{"Runtime status": "Blocked"}]}).encode()
            path.write_bytes(data)
            _preserve_closure(path)
            snapshot = path.with_name("runtime_closure.blocked." + hashlib.sha256(data).hexdigest() + ".json")
            self.assertEqual(snapshot.read_bytes(), data)
            _preserve_closure(path)
            snapshot.write_text("tampered")
            with self.assertRaisesRegex(ValueError, "runtime_closure_snapshot_invalid"):
                _preserve_closure(path)
            self.assertEqual(path.read_bytes(), data)
            path.unlink()
            path.symlink_to(Path(directory) / "missing.json")
            with self.assertRaisesRegex(ValueError, "runtime_closure_symlink_invalid"):
                _preserve_closure(path)

    def test_reconciled_closure_preserves_terminal_receipt(self):
        from scripts.worker_runtime_evidence import _preserve_closure
        with tempfile.TemporaryDirectory() as directory:
            path = Path(directory) / "runtime_closure.json"
            data = json.dumps({"runtime_closure": [{"Runtime status": "Terminal"}]}).encode()
            path.write_bytes(data)
            _preserve_closure(path)
            snapshot = path.with_name("runtime_closure.terminal." + hashlib.sha256(data).hexdigest() + ".json")
            self.assertEqual(snapshot.read_bytes(), data)
            _preserve_closure(path)
            snapshot.write_text("tampered")
            with self.assertRaisesRegex(ValueError, "runtime_closure_snapshot_invalid"):
                _preserve_closure(path)
            self.assertEqual(path.read_bytes(), data)

    def test_compact_wait_closure_rejects_modified_projection(self):
        from scripts.provider_runtime import targeted_wait_projection_source
        from scripts.worker_runtime_evidence import terminal_closure
        skill = (Path(__file__).resolve().parents[1] / "skills/run/SKILL.md").read_text()
        self.assertIn(targeted_wait_projection_source(CHILD), "\n".join(line.strip() for line in skill.splitlines()))
        for altered in (False, True, "wrapped"):
            with self.subTest(altered=altered), tempfile.TemporaryDirectory() as directory:
                run, root, _, time, event, parent, *_ = self.fixture(directory)
                status = {"wake": {"reason": "inactiveStatus", "threadId": CHILD}, "polls": [{
                    "thread": {"id": CHILD, "status": {"type": "notLoaded"}},
                    "latestTurn": {"id": CHILD, "status": "completed", "startedAt": time(5), "completedAt": time(10)}}]}
                source = targeted_wait_projection_source(CHILD) + ('\ntext("extra");' if altered else '')
                if altered == "wrapped":
                    status = {"content": [{"type": "text", "text": json.dumps(status)}]}
                parent.extend([
                    event(19, "response_item", type="function_call", namespace="collaboration",
                          name="list_agents", call_id="inventory", arguments="{}"),
                    event(20, "response_item", type="function_call_output", call_id="inventory",
                          output=json.dumps({"agents": []})),
                    event(21, "response_item", type="custom_tool_call", name="exec", call_id="status", input=source),
                    event(22, "response_item", type="custom_tool_call_output", call_id="status", output=[
                        {"type": "input_text", "text": "Script completed\nWall time 0.1 seconds\nOutput:\n"},
                        {"type": "input_text", "text": json.dumps(status)}])])
                path = root / "parent.jsonl"
                path.write_text("\n".join(json.dumps(row) for row in parent) + "\n")
                ledger = read_runtime_events(path, PARENT, run["runtime_evidence"]["run_started_at"])
                if altered:
                    with self.assertRaises(ValueError): terminal_closure(ledger)
                else:
                    self.assertEqual(terminal_closure(ledger)["runtime_closure"][0]["Runtime status"], "Terminal")

    def test_compact_worker_status_is_correlated_and_fails_closed(self):
        from scripts.provider_runtime import targeted_status_projection_source
        from scripts.worker_runtime_evidence import terminal_closure
        for state in ("completed", "running", "wrong_thread", "missing_turn", "stale", "truncated", "modified_source", "modified_envelope"):
            with self.subTest(state=state), tempfile.TemporaryDirectory() as directory:
                run, root, _, time, event, parent, *_ = self.fixture(directory)
                status = {"thread": {"id": CHILD, "status": {"type": "notLoaded"}},
                          "turns": [{"id": CHILD, "status": "completed", "startedAt": time(5),
                                     "completedAt": time(10)}]}
                if state == "running": status["thread"]["status"]["type"] = "active"
                if state == "wrong_thread": status["thread"]["id"] = PARENT
                if state == "missing_turn": status["turns"] = []
                if state == "stale": status["turns"][0]["startedAt"] = time(1)
                code = targeted_status_projection_source(CHILD)
                if state in {"modified_source", "modified_envelope"}: code += '\ntext("untrusted");'
                if state == "modified_envelope":
                    status = {"content": [{"type": "text", "text": json.dumps(status)}]}
                parent += [event(19, "response_item", type="function_call", namespace="collaboration",
                                 name="list_agents", call_id="inventory", arguments="{}"),
                           event(20, "response_item", type="function_call_output", call_id="inventory",
                                 output=json.dumps({"agents": []})),
                           event(21, "response_item", type="custom_tool_call", name="exec", call_id="status",
                                 input=code),
                           event(22, "response_item", type="custom_tool_call_output", call_id="status",
                                 output=[{"type": "input_text", "text": "Script completed\nWall time 0.1 seconds\nOutput:\n"},
                                         {"type": "input_text", "text": json.dumps(status)[:-5] if state == "truncated" else json.dumps(status)}])]
                source = root / "parent.jsonl"
                source.write_text("\n".join(json.dumps(row) for row in parent) + "\n")
                ledger = read_runtime_events(source, PARENT, run["runtime_evidence"]["run_started_at"])
                if state == "completed":
                    self.assertEqual(terminal_closure(ledger)["runtime_closure"][0]["Runtime status"], "Terminal")
                else:
                    with self.assertRaises(ValueError): terminal_closure(ledger)

    def test_failure_before_worker_dispatch_has_verified_zero_handle_closure(self):
        with tempfile.TemporaryDirectory() as directory:
            fixture = self.fixture(directory, "techops_issue_remediation", "current_state_investigator")
            run, root, _, _, _, parent, *_ = fixture
            parent[:] = parent[:1]
            parent_path = root / "parent.jsonl"
            parent_path.write_text("\n".join(json.dumps(row) for row in parent) + "\n")

            result = subprocess.run([sys.executable, str(preparation.ROOT / "scripts/finalize_work_record.py"),
                "--packet", str(root / "finalization_packet.json"), "--workflow-failure", "run_input_manifest_required",
                "--provider-session", str(parent_path), "--parent-thread-id", PARENT],
                capture_output=True, text=True, timeout=30)
            self.assertEqual(result.returncode, 2, result.stdout + result.stderr)
            closure = json.loads((root / "runtime_closure.json").read_text())
            receipt = json.loads((root / "finalization_failure.json").read_text())
            self.assertEqual(receipt["runtime_closure"], "terminal")
            self.assertEqual(closure["terminal_observations"], [])
            row = closure["runtime_closure"][0]
            self.assertEqual(row["Runtime status"], "Terminal")
            self.assertEqual(row["Completed worker handles"], "None dispatched")
            self.assertEqual(row["Remaining active handles"], "0")
            self.assertIn("verified current provider ledger shows no worker handles were activated",
                          row["Closure evidence or blocker"])
            self.assertIn("No worker handles were dispatched", result.stdout)
            self.assertIn("provider ledger verified; no worker handles were dispatched", result.stdout)
            self.assertNotIn("Prepared workers without an accepted result", result.stdout)
            self.assertIn("Delivery pending: before answering, run:\n", result.stderr)
            self.assertIn("--publish-response", result.stderr)
            published = subprocess.run([sys.executable, str(preparation.ROOT / "scripts/finalize_work_record.py"),
                "--packet", str(root / "finalization_packet.json"), "--publish-response", str(root / "handoff_response.md")],
                capture_output=True, text=True, timeout=30)
            self.assertEqual(published.returncode, 0, published.stdout + published.stderr)
            self.assertEqual(published.stdout, (root / "handoff_failure.md").read_text())
            self.assertEqual(json.loads((root / "handoff_delivery.json").read_text())["status"], "verified")

    def test_zero_dispatch_closure_rejects_unmapped_or_open_worker_activity(self):
        from scripts.worker_runtime_evidence import terminal_closure

        for mutate, error in (
            (lambda ledger: ledger["thread_mappings"].update({"/root/orphan": CHILD}),
             "runtime_zero_dispatch_has_worker_identity"),
            (lambda ledger: ledger["timing"].update({"open_worker_intervals": 1}),
             "runtime_zero_dispatch_has_open_worker_intervals"),
        ):
            with self.subTest(error=error), tempfile.TemporaryDirectory() as directory:
                fixture = self.fixture(directory, "techops_issue_remediation", "current_state_investigator")
                run, root, _, _, _, parent, *_ = fixture
                parent[:] = parent[:1]
                parent_path = root / "parent.jsonl"
                parent_path.write_text("\n".join(json.dumps(row) for row in parent) + "\n")
                ledger = read_runtime_events(parent_path, PARENT, run["runtime_evidence"]["run_started_at"])
                mutate(ledger)
                with self.assertRaisesRegex(ValueError, error):
                    terminal_closure(ledger)

    def test_zero_dispatch_closure_rejects_malformed_caller_audits(self):
        from scripts.planning_contracts import terminal_closure_dispatch_errors

        with tempfile.TemporaryDirectory() as directory:
            fixture = self.fixture(directory, "techops_issue_remediation", "current_state_investigator")
            run, root, _, _, _, parent, *_ = fixture
            parent[:] = parent[:1]
            parent_path = root / "parent.jsonl"
            parent_path.write_text("\n".join(json.dumps(row) for row in parent) + "\n")
            ledger = read_runtime_events(parent_path, PARENT, run["runtime_evidence"]["run_started_at"])
            Path(run["runtime_evidence"]["ledger"]).write_text(json.dumps(ledger))
            errors = terminal_closure_dispatch_errors(Path(run["finalization_packet"]), [], audits={})
            self.assertIn("terminal_zero_dispatch_evidence_invalid", errors)

    def test_failure_handoff_does_not_claim_a_terminal_receipt_for_other_dispatches(self):
        for stale_handle, stale_dispatch in (("/root/old_worker", False), ("/root/worker", True)):
            with self.subTest(stale_handle=stale_handle, stale_dispatch=stale_dispatch), tempfile.TemporaryDirectory() as directory:
                fixture = self.fixture(directory, "techops_issue_remediation", "current_state_investigator")
                run, root, _, time, _, _, _, _ = fixture
                _, ledger = self.export(fixture)
                Path(run["runtime_evidence"]["ledger"]).write_text(json.dumps(ledger))
                observation = {"Provider handle": stale_handle, "Provider status": "completed",
                    "Thread ID": "00000000-0000-0000-0000-000000000002", "Status source": "list_agents",
                    "Last dispatch at": time(0) if stale_dispatch else time(1), "Observed at": time(20)}
                from scripts.planning_contracts import terminal_closure_dispatch_errors
                errors = terminal_closure_dispatch_errors(Path(run["finalization_packet"]), [observation])
                self.assertIn("terminal_closure_worker_audit_stale" if stale_dispatch else
                              "terminal_closure_worker_handle_mismatch", errors)
                (root / "runtime_closure.json").write_text(json.dumps({"runtime_closure": [{
                    "Run or stage": "Current run", "Receipt owner": "Coordinator",
                    "Completed worker handles": stale_handle, "Runtime status": "Terminal",
                    "Remaining active handles": "0", "Closure evidence or blocker": "Old receipt"}],
                    "terminal_observations": [observation]}))
                status_path, _ = finalizer._finalization_status(Path(run["finalization_packet"]))
                status_path.write_text(json.dumps({"runtime_closure": "terminal", "validation_performed": False}))
                report = finalizer.failure_handoff(Path(run["finalization_packet"]), "Synthetic later failure")
                self.assertNotIn("provider closure verified for every activated handle", report)
                self.assertIn("runtime closure unverified", report)

    def test_failed_redispatch_still_requires_fresh_closure_and_cannot_accept_old_result(self):
        from scripts.provider_runtime import latest_worker_dispatch
        from scripts.worker_runtime_evidence import terminal_closure
        with tempfile.TemporaryDirectory() as directory:
            fixture = self.fixture(directory, "techops_issue_remediation", "current_state_investigator")
            run, root, role, time, event, parent, *_ = fixture
            parent.extend([
                event(20, "response_item", type="function_call", namespace="collaboration", name="followup_task",
                      call_id="failed-retry", arguments=json.dumps({"target": "/root/worker", "message": "Retry"})),
                event(21, "response_item", type="function_call_output", call_id="failed-retry",
                      output=json.dumps({"status": "failed", "error": "Synthetic dispatch failure"})),
                event(22, "response_item", type="function_call", namespace="collaboration", name="list_agents",
                      call_id="inventory", arguments="{}"),
                event(23, "response_item", type="function_call_output", call_id="inventory", output=json.dumps({
                    "agents": [{"agent_name": "/root/worker", "agent_status": {"completed": "Old task completed"}}]}))])
            (root / "parent.jsonl").write_text("\n".join(json.dumps(row) for row in parent) + "\n")
            ledger = read_runtime_events(root / "parent.jsonl", PARENT, run["runtime_evidence"]["run_started_at"])
            with self.assertRaisesRegex(ValueError, "latest_worker_dispatch_failed"):
                latest_worker_dispatch(ledger, "/root/worker")
            closure = terminal_closure(ledger)
            self.assertEqual(closure["terminal_observations"][0]["Last dispatch at"], time(20))
            ledger["inventories"][-1]["Observed at"] = time(19)
            with self.assertRaisesRegex(ValueError, "terminal_observation_stale"):
                terminal_closure(ledger)

    def test_started_worker_with_explicit_spawn_error_is_in_shipped_terminal_closure(self):
        with tempfile.TemporaryDirectory() as directory:
            fixture = self.fixture(directory, "techops_issue_remediation", "current_state_investigator")
            run, root, _, time, event, parent, *_ = fixture
            parent[3]["payload"]["output"] = json.dumps({"isError": True, "error": "Spawn failed after child start"})
            parent[:] = parent[:4]
            parent.extend([
                event(20, "response_item", type="function_call", namespace="collaboration", name="list_agents",
                      call_id="inventory", arguments="{}"),
                event(21, "response_item", type="function_call_output", call_id="inventory", output=json.dumps({
                    "agents": [{"agent_name": "/root/worker", "agent_status": {"failed": "Spawn failed"}}]})),
            ])
            parent_path = root / "parent.jsonl"
            parent_path.write_text("\n".join(json.dumps(row) for row in parent) + "\n")
            closure = root / "runtime_closure.json"
            result = subprocess.run([
                sys.executable, str(preparation.ROOT / "scripts/worker_runtime_evidence.py"),
                "--provider-session", str(parent_path), "--parent-thread-id", PARENT,
                "--started-at", run["runtime_evidence"]["run_started_at"],
                "--ledger", run["runtime_evidence"]["ledger"], "--closure", str(closure),
            ], capture_output=True, text=True, timeout=30)
            self.assertEqual(result.returncode, 0, result.stdout + result.stderr)

            receipt = json.loads(closure.read_text())
            self.assertEqual(receipt["runtime_closure"][0]["Completed worker handles"], "/root/worker")
            self.assertEqual(receipt["terminal_observations"][0]["Provider status"], "failed")
            self.assertEqual(receipt["terminal_observations"][0]["Last dispatch at"], time(1))
            ledger = json.loads(Path(run["runtime_evidence"]["ledger"]).read_text())
            self.assertEqual(ledger["events"], [])
            self.assertEqual(ledger["failed_dispatches"][0]["Provider handle"], "/root/worker")
            from scripts.planning_contracts import _worker_runtime_audit_errors
            errors = _worker_runtime_audit_errors({"runtime_audits": [],
                "terminal_observations": receipt["terminal_observations"]},
                root / "finalization_packet.json", set())
            self.assertNotIn("terminal_closure_worker_handle_mismatch", errors)

            failure = subprocess.run([
                sys.executable, str(preparation.ROOT / "scripts/finalize_work_record.py"),
                "--packet", str(root / "finalization_packet.json"), "--workflow-failure", "Synthetic control failure",
                "--provider-session", str(parent_path), "--parent-thread-id", PARENT,
            ], capture_output=True, text=True, timeout=30)
            self.assertEqual(failure.returncode, 2)
            failure_receipt = json.loads((root / "finalization_failure.json").read_text())
            self.assertEqual(failure_receipt["runtime_closure"], "terminal")
            saved_closure = json.loads(closure.read_text())
            self.assertEqual({row["Provider handle"] for row in saved_closure["terminal_observations"]},
                             {"/root/worker"})
            self.assertIn("provider closure verified for every activated handle", failure.stdout)
            self.assertNotIn("runtime closure unverified", failure.stdout)

    def test_failed_workers_have_rejected_fan_in_and_verified_inactive_closure(self):
        from scripts.worker_runtime_evidence import terminal_closure
        for status in ("failed", "stopped", "interrupted", "cancelled"):
            with self.subTest(status=status), tempfile.TemporaryDirectory() as directory:
                fixture = self.fixture(directory, "techops_issue_remediation", "current_state_investigator")
                run, root, role, time, event, parent, *_ = fixture
                parent.extend([
                    event(20, "response_item", type="function_call", namespace="collaboration", name="list_agents",
                          call_id="inventory", arguments="{}"),
                    event(21, "response_item", type="function_call_output", call_id="inventory", output=json.dumps({
                        "agents": [{"agent_name": "/root/worker", "agent_status": {status: "Synthetic inactive task"}}]}))])
                _, ledger = self.export(fixture)
                trace = export_worker_trace(ledger, root / "child.jsonl", role, run_id=run["run_id"], artifact_root=root)
                self.assertEqual(trace["audit"]["status"], "rejected")
                self.assertIn("fan_in_requires_completed_status:" + status, trace["audit"]["errors"])
                self.assertEqual(runtime.rejected_result_errors(trace, "/root/worker", time(5)), [])
                closure = terminal_closure(ledger)
                observations = closure["terminal_observations"]
                self.assertEqual(observations[0]["Provider status"], status)
                self.assertEqual(runtime.terminal_observation_errors(observations, ["/root/worker"], require_completed=False), [])
                self.assertTrue(runtime.terminal_observation_errors(observations, ["/root/worker"]))
                targeted = {**observations[0], "Status source": "read_thread", "Latest turn started at": time(5),
                            "Latest turn status": status, "Latest turn completed at": time(10), "Thread status": "idle"}
                self.assertEqual(runtime.terminal_observation_errors([targeted], ["/root/worker"], require_completed=False), [])
                self.assertTrue(runtime.terminal_observation_errors([targeted], ["/root/worker"]))
                targeted["Thread status"] = "running"
                self.assertTrue(runtime.terminal_observation_errors([targeted], ["/root/worker"], require_completed=False))
                targeted["Thread status"], targeted["Latest turn started at"] = "idle", time(1)
                self.assertTrue(runtime.terminal_observation_errors([targeted], ["/root/worker"], require_completed=False))

    def test_pending_closure_never_claims_provider_completion(self):
        from scripts.runtime_checks import terminal_observation_errors
        with tempfile.TemporaryDirectory() as directory:
            fixture = self.fixture(directory)
            run, root, *_ = fixture
            self.export(fixture)
            closure = root / "runtime_closure.json"
            arguments = [sys.executable, str(preparation.ROOT / "scripts/worker_runtime_evidence.py"),
                "--provider-session", str(root / "parent.jsonl"), "--parent-thread-id", PARENT,
                "--started-at", run["runtime_evidence"]["run_started_at"],
                "--ledger", run["runtime_evidence"]["ledger"], "--pending-closure", str(closure)]
            result = subprocess.run(arguments, capture_output=True, text=True)
            self.assertEqual(result.returncode, 0, result.stdout + result.stderr)
            receipt = json.loads(closure.read_text())
            self.assertEqual(receipt["runtime_closure"][0]["Runtime status"], "Pending")
            self.assertEqual(receipt["runtime_closure"][0]["Completed worker handles"], "Unknown")
            self.assertEqual(terminal_observation_errors(receipt.get("terminal_observations"), ["/root/worker"]),
                             ["terminal_observations_required"])
            before = closure.read_bytes()
            rejected = subprocess.run(arguments + ["--closure", str(closure)], capture_output=True, text=True)
            self.assertEqual(rejected.returncode, 2)
            self.assertEqual(closure.read_bytes(), before)
            outside = Path(directory) / "outside.json"
            rejected = subprocess.run(arguments[:-1] + [str(outside)], capture_output=True, text=True)
            self.assertEqual(rejected.returncode, 2)
            self.assertIn("runtime_closure_outside_current_run", rejected.stdout)
            self.assertFalse(outside.exists())
            receipt["runtime_closure"][0]["Runtime status"] = "Terminal"
            closure.write_text(json.dumps(receipt))
            before = closure.read_bytes()
            rejected = subprocess.run(arguments, capture_output=True, text=True)
            self.assertEqual(rejected.returncode, 2)
            self.assertIn("runtime_pending_closure_would_replace_evidence", rejected.stdout)
            self.assertEqual(closure.read_bytes(), before)
            receipt["runtime_closure"][0]["Runtime status"] = "Blocked"
            closure.write_text(json.dumps(receipt))
            before = closure.read_bytes()
            separate = root / "runtime_closure.pending.json"
            result = subprocess.run(arguments[:-1] + [str(separate)], capture_output=True, text=True)
            self.assertEqual(result.returncode, 0, result.stdout + result.stderr)
            self.assertEqual(closure.read_bytes(), before)
            self.assertEqual(json.loads(separate.read_text())["runtime_closure"][0]["Runtime status"], "Pending")

    def fixture(self, directory, playbook="feature_delivery", role="current_state_investigator", remediation=False,
                worker_model_mode=None):
        repository = Path(directory)
        inputs = repository / "inputs.json"
        inputs.write_text(json.dumps({"schema_version": 1, "status": "explicit", "inputs": [{
            "Input ID": "IN-001", "Input or artifact": "Supplied synthetic occurrence", "Source or path": "User",
            "Authority": "User", "Classification": "supplied occurrence", "Expected use": "Investigate", "Status": "Verified"}]}))
        spike_bounds = ({"primary_question": "How does the fixture process one input?",
                         "started_at": datetime.now().astimezone().isoformat()} if playbook == "technical_spike" else {})
        run = preparation.prepare_run(repository, "ITEM-1", playbook, None, False, input_manifest=inputs,
                                      worker_model_mode=worker_model_mode, **spike_bounds)
        root = Path(run["artifact_root"])
        if remediation:
            from scripts.review_evidence import PLAN_FIXTURE
            final = root / "finalization_packet.json"
            prior = json.loads(final.read_text())
            prior["identity"].update({"Lifecycle": "planning", "State": "ready_for_implementation",
                                      "Requested profile": "standard", "Workflow outcome": "completed"})
            final.write_text(json.dumps(prior))
            (root / "implementation_plan.md").write_text(PLAN_FIXTURE)
            (root / "runtime_closure.json").write_text(json.dumps({"runtime_closure": [{
                "Run or stage": "planning", "Receipt owner": "Coordinator",
                "Completed worker handles": "/root/handoff", "Runtime status": "Released",
                "Remaining active handles": "None",
                "Closure evidence or blocker": "Provider close confirmed release of /root/handoff"}]}))
            # This fixture isolates worker audits; shipped-command tests verify planning publication.
            with patch.object(preparation, "_verify_ready_planning"):
                run = preparation.prepare_run(repository, "ITEM-1", playbook, None, True,
                    input_manifest=Path(run["run_input_manifest"]["path"]), remediation_reentry=True,
                    approval_reference="Synthetic explicit user approval", worker_model_mode=worker_model_mode)
        packet = json.loads(Path(run["activation_packet_bundle"]["path"]).read_text())["packets"][role]
        result_contract = packet.get("worker_contract") or {}
        if result_contract.get("result_hash_required"):
            from scripts.merge_techops_result import _workers_for
            workers = _workers_for(json.loads((root / "role_bindings.json").read_text()))
            fields = json.loads((preparation.ROOT / "templates/finalization_packet.json").read_text())["worker_results"][0]
            result = {"run_id": run["run_id"], "worker_result": {
                **dict.fromkeys(fields, "Synthetic evidence blocker"),
                "Worker": workers[role][0], "Outcome": "complete"}}
            if playbook == "techops_issue_remediation" and role == "current_state_investigator":
                evidence_id = "E-ISS-SYN001"
                evidence_fields = json.loads((preparation.ROOT / "templates/finalization_packet.json").read_text())["evidence"][0]
                result["evidence"] = [{**dict.fromkeys(evidence_fields, "Synthetic fixture evidence"),
                                       "Evidence ID": evidence_id}]
                result["integration_decision"] = {"decision": "not_required", "reason": "Single fixture component",
                                                  "evidence_refs": evidence_id}
            if playbook == "techops_issue_remediation" and role == "dependency_analyst":
                evidence_id = "E-FP-SYN001"
                evidence_fields = json.loads((preparation.ROOT / "templates/finalization_packet.json").read_text())["evidence"][0]
                result["evidence"] = [{**dict.fromkeys(evidence_fields, "Synthetic fixture evidence"),
                                       "Evidence ID": evidence_id}]
                result["reproduction"] = {"status": "verified_by_evidence", "expected": "Expected fixture behavior",
                    "observed": "Observed fixture behavior", "check": "Inspect fixture", "environment": "Synthetic",
                    "revision": "Fixture baseline", "limitation": "No execution", "evidence_refs": evidence_id}
            if playbook == "techops_issue_remediation" and role == "solution_architect":
                evidence_id = "E-FD-SYN001"
                evidence_fields = json.loads((preparation.ROOT / "templates/finalization_packet.json").read_text())[
                    "evidence"][0]
                result["evidence"] = [{**dict.fromkeys(evidence_fields, "Synthetic fixture evidence"),
                                       "Evidence ID": evidence_id}]
                result["worker_result"]["Evidence / claim refs"] = evidence_id
                schema = json.loads((preparation.ROOT / "templates/finalization_packet.json").read_text())
                result["claims"] = [{**dict.fromkeys(schema["claims"][0], "Synthetic fixture"),
                                     "Claim ID": "CL-FD-SYN001", "Evidence refs": evidence_id}]
                result["decisions"] = [{**dict.fromkeys(schema["decisions"][0], "Synthetic fixture"),
                                        "Decision ID": "DE-FD-SYN001", "Claim refs": "CL-FD-SYN001"}]
                result["actions"] = [{**dict.fromkeys(schema["actions"][0], "Synthetic fixture"),
                                      "Action ID": "A-FD-SYN001", "Decision ref": "DE-FD-SYN001"}]
                result["techops_checks"] = [
                    {"Check": check, "Status": "not_applicable" if check == "history_reconciliation" else "passed",
                     "Evidence refs": evidence_id, "Detail": "Synthetic evidence for shared receipt acceptance"}
                    for check in runtime.TECHOPS_CHECKS]
            if result_contract.get("planning_disposition_required"):
                result.update(plan_readiness="awaiting_input", implementation_plan_action="omit")
            if result_contract.get("asset_inventory"):
                response_manifest = {}
            else:
                response_manifest = None
        contract = root / "activation.txt"
        # Test the receipt seam; lifecycle approval and stage gates have their own regression coverage.
        runtime.dispatch_message(packet, runtime.activation_message(packet, {"objective": "Inspect the supplied occurrence"}), contract)
        started = datetime.fromisoformat(run["prepared_at"].replace("Z", "+00:00"))
        time = lambda seconds: (started + timedelta(seconds=seconds)).isoformat()
        event = lambda seconds, kind, **payload: {"timestamp": time(seconds), "type": kind, "payload": payload}
        handle = "/root/worker"
        parent_rows = [event(0, "session_meta", id=PARENT),
            event(1, "response_item", type="function_call", namespace="collaboration", name="spawn_agent",
                  call_id="spawn", arguments=json.dumps({"task_name": "worker", "message": "opaque",
                    "fork_turns": "none", "model": packet["model"], "reasoning_effort": packet["effort"]})),
            event(1, "event_msg", item={"type": "SubAgentActivity", "kind": "started",
                                      "agent_path": handle, "agent_thread_id": CHILD}),
            event(2, "response_item", type="function_call_output", call_id="spawn", output=""),
            event(4, "event_msg", item={"type": "SubAgentActivity", "kind": "completed", "agent_path": handle}),
            event(5, "response_item", type="function_call", namespace="collaboration", name="followup_task",
                  call_id="followup", arguments=json.dumps({"target": handle, "message": "Publish the current result"})),
            event(6, "response_item", type="function_call_output", call_id="followup", output=""),
            event(10, "event_msg", item={"type": "SubAgentActivity", "kind": "completed", "agent_path": handle})]
        child_rows = [event(1, "session_meta", id=CHILD),
            event(2, "response_item", type="custom_tool_call", call_id="contract", name="exec",
                  input='const r = await tools.exec_command(' + json.dumps({"cmd": "cat " + str(contract)}) + '); text(r.output);'),
            event(3, "response_item", type="custom_tool_call_output", call_id="contract", output=contract.read_text()),
            event(5, "turn_context", turn_id="00000000-0000-0000-0000-000000000004",
                  model=packet["model"], effort=packet["effort"]),
            event(8, "response_item", type="custom_tool_call", call_id="current", name="exec",
                  input='await tools.exec_command({cmd:"pwd"})')]
        if result_contract.get("result_hash_required"):
            response = {"output": "Synthetic worker response.", "result": result}
            if response_manifest is not None:
                response["asset_manifest"] = response_manifest
            child_rows.append(event(9, "response_item", type="message", role="assistant", phase="final_answer",
                                    content=[{"type": "output_text", "text": json.dumps(response)}]))
        observation = {"Provider handle": handle, "Thread ID": CHILD, "Provider status": "idle",
            "Observed at": time(20), "Status source": "read_thread", "Latest turn started at": time(5),
            "Latest turn completed at": time(10), "Latest turn status": "completed", "Thread status": "idle"}
        return run, root, role, time, event, parent_rows, child_rows, observation

    def set_worker_response(self, fixture, result, output="Synthetic worker response."):
        child = fixture[6]
        response = {"output": output, "result": result}
        if fixture[0]["worker_contracts"][fixture[2]].get("asset_inventory"):
            response["asset_manifest"] = {}
        final = next(row for row in child if row.get("payload", {}).get("phase") == "final_answer")
        final["payload"]["content"] = [{"type": "output_text", "text": json.dumps(response)}]

    def export(self, fixture):
        run, root, role, time, event, parent_rows, child_rows, observation = fixture
        parent, child = root / "parent.jsonl", root / "child.jsonl"
        for path, rows in ((parent, parent_rows), (child, child_rows)):
            path.write_text("\n".join(json.dumps(row) for row in rows) + "\n")
        ledger = read_runtime_events(parent, PARENT, run["runtime_evidence"]["run_started_at"])
        trace = export_worker_trace(ledger, child, role, observation, run_id=run["run_id"], artifact_root=root)
        return trace, ledger

    def test_fan_in_accepts_completed_idle_turn_but_not_unfinished_turn(self):
        from scripts.planning_contracts import _worker_runtime_audit_errors
        with tempfile.TemporaryDirectory() as directory:
            fixture = self.fixture(directory)
            run, root, *_ = fixture
            trace, ledger = self.export(fixture)
            Path(run["runtime_evidence"]["ledger"]).write_text(json.dumps(ledger))
            path = root / "trace.json"
            path.write_text(json.dumps(trace))
            row = {**trace["status_observation"], "Worker": "current_state_investigator",
                   "Trace path": str(path)}
            packet = {"runtime_audits": [row]}
            errors = _worker_runtime_audit_errors(packet, root / "finalization_packet.json", {row["Worker"]})
            self.assertEqual(errors, [])
            row["Latest turn status"] = "inProgress"
            errors = _worker_runtime_audit_errors(packet, root / "finalization_packet.json", {row["Worker"]})
            self.assertIn("terminal_observation_latest_turn_not_completed:/root/worker", errors)
            row["Status source"] = "list_agents"
            errors = _worker_runtime_audit_errors(packet, root / "finalization_packet.json", {row["Worker"]})
            self.assertIn("fan_in_requires_completed_status:current_state_investigator", errors)

    def test_spike_requires_audited_results_and_reuses_the_accepted_context_on_continue(self):
        from scripts.merge_techops_result import merge_result
        from scripts.planning_contracts import technical_spike_dependency_errors
        with tempfile.TemporaryDirectory() as directory:
            fixture = self.fixture(directory, "technical_spike")
            run, root, role, _, event, _, child, _ = fixture
            child.insert(-1, event(8, "response_item", type="function_call", name="mcp__codex_apps__atlassian_getjiraissue",
                                   arguments=json.dumps({"issueIdOrKey": "ITEM-1"})))
            packet = root / "finalization_packet.json"
            bindings_path = root / "role_bindings.json"
            bindings = json.loads(bindings_path.read_text())
            investigator = "solution_architect"
            missing = ["technical_spike_upstream_result_required:spike-context"]
            bundle = run["activation_packet_bundle"]
            self.assertIn(missing[0], runtime.activation_packet_errors(Path(bundle["path"]), investigator, bundle["sha256"]))
            self.assertEqual(technical_spike_dependency_errors(packet, bindings, investigator), missing)
            (root / "spike_context.md").write_text("An unaccepted file must not unlock the investigator.")
            self.assertEqual(technical_spike_dependency_errors(packet, bindings, investigator), missing)
            trace, ledger = self.export(fixture)
            self.assertEqual(trace["audit"]["status"], "passed", trace["audit"])
            Path(run["runtime_evidence"]["ledger"]).write_text(json.dumps(ledger))
            trace_path = root / "context_trace.json"
            trace_path.write_text(json.dumps(trace))
            merge_result(packet, role, trace=trace_path)
            result = json.loads(packet.read_text())
            self.assertEqual(result["worker_results"][0]["Worker"], "spike-context")
            self.assertIn("work_item_read", result["workers"][0]["Tools"])
            self.assertEqual(runtime.activation_packet_errors(Path(bundle["path"]), investigator, bundle["sha256"]), [])
            self.assertEqual(technical_spike_dependency_errors(packet, bindings, "documenter"),
                             ["technical_spike_upstream_result_required:spike-investigation"])

            resumed = preparation.prepare_run(Path(directory), "ITEM-1", "technical_spike", None, True,
                input_manifest=root / "run_inputs.json", primary_question="How does the fixture process one input?",
                started_at=run["run_budget"]["started_at"])
            self.assertEqual(resumed["run_id"], run["run_id"])
            updated = json.loads(bindings_path.read_text())
            self.assertEqual(technical_spike_dependency_errors(packet, updated, investigator), [])
            (root / "spike_context.md").write_text("Changed after acceptance.")
            self.assertIn("technical_spike_upstream_output_changed:spike-context",
                          technical_spike_dependency_errors(packet, updated, investigator))

    def test_spike_stages_verified_fan_in_before_documenter_on_fresh_and_recovered_runs(self):
        from scripts.planning_contracts import TECHNICAL_SPIKE_WORKER_ROLES
        from scripts.stage_documenter_packet import stage

        stage_args = {"coordinator_model_effort": "Not exposed / Not exposed", "prompt_conformance": "pass"}
        required_stage = "technical_spike_packet_staging_required: run the prepared documenter_packet_stager"
        for (profile, goal), roles in TECHNICAL_SPIKE_WORKER_ROLES.items():
            objective = "execute_spike" if goal == "execute technical spike" else "review_spike"
            outcome = preparation.WORKFLOW_OUTCOMES["technical_spike"][objective]
            with self.subTest(profile=profile, objective=objective), tempfile.TemporaryDirectory() as directory, \
                 patch("scripts.planning_contracts._worker_runtime_audit_errors", side_effect=lambda *args, **kwargs: []):
                repository = Path(directory)
                args = {"primary_question": "How does the fixture process one input?", "execution_profile": profile,
                        "workflow_objective": objective, "requested_outcome": outcome,
                        "started_at": datetime.now().astimezone().isoformat()}
                run = preparation.prepare_run(repository, "ITEM-1", "technical_spike", None, False, **args,
                    input_data={"schema_version": 1, "status": "explicit", "inputs": [preparation._run_goal_row(outcome)]})
                root = Path(run["artifact_root"])
                packet_path = root / "finalization_packet.json"
                packet = json.loads(packet_path.read_text())
                self.assertEqual(packet["synchronization"], [])
                with self.assertRaisesRegex(ValueError, "technical_spike_upstream_result_required"):
                    stage(packet_path, **stage_args)
                accepted = {}
                packet["runtime_audits"] = []
                for worker, role in roles.items():
                    if worker == "handoff":
                        continue
                    contract = run["worker_contracts"][role]
                    output, result = Path(contract["output"]), Path(contract["result"])
                    output.write_text(f"Accepted {worker} output.\n")
                    row = {"Worker": worker, "Outcome": "complete"}
                    result.write_text(json.dumps({"run_id": run["run_id"], "worker_result": row}))
                    accepted.update({path: path.read_bytes() for path in (output, result)})
                    trace = root / f"{worker}.trace.json"
                    trace.write_text(json.dumps({"result_artifact": {"output_sha256": hashlib.sha256(accepted[output]).hexdigest()}}))
                    packet["workers"].append(row)
                    packet["worker_results"].append(row)
                    packet["runtime_audits"].append({"Worker": worker, "Trace path": str(trace)})
                packet_path.write_text(json.dumps(packet))
                bundle = run["activation_packet_bundle"]
                first_packets = json.loads(Path(bundle["path"]).read_text())["packets"]
                context = first_packets["current_state_investigator"]["worker_contract"]["instructions"]
                report = first_packets["documenter"]["worker_contract"]["instructions"]
                self.assertIn("observed screens and behaviors", context)
                self.assertIn("before activating `spike-context`", context)
                self.assertIn("acceptance criteria", context)
                self.assertIn("engineering questions", context)
                self.assertIn("named components", report)
                self.assertIn("copy the published report", report)
                self.assertNotIn("required_review_rows", first_packets["documenter"]["worker_contract"])
                for role, phrase in (("solution_architect", "smallest viable scope"),
                                     ("repository_integrator", "observable results"),
                                     ("reviewer", "simpler safe option")):
                    if role in roles.values():
                        self.assertIn(phrase, first_packets[role]["worker_contract"]["instructions"])
                self.assertIn("Before publishing", report)
                self.assertIn(required_stage, runtime.activation_packet_errors(Path(bundle["path"]), "documenter", bundle["sha256"]))
                self.assertEqual(set(stage(packet_path, **stage_args)["accepted_workers"]), set(roles) - {"handoff"})
                staged = json.loads(packet_path.read_text())
                self.assertEqual(staged["identity"]["Engineering outcome"], packet["identity"]["Engineering outcome"])
                self.assertEqual(runtime.activation_packet_errors(Path(bundle["path"]), "documenter", bundle["sha256"]), [])

                staged["synchronization"][0].pop("Barrier status")
                if profile == "standard" and objective == "execute_spike":
                    staged["synchronization"][0]["Stage"] = "Analytical fan-in"
                packet_path.write_text(json.dumps(staged))
                resumed = preparation.prepare_run(repository, "ITEM-1", "technical_spike", None, True, **args,
                                                  input_manifest=root / "run_inputs.json")
                self.assertEqual(resumed["run_id"], run["run_id"])
                bundle = resumed["activation_packet_bundle"]
                resumed_packets = json.loads(Path(bundle["path"]).read_text())["packets"]
                for role in roles.values():
                    self.assertEqual(resumed_packets[role]["worker_contract"]["instructions"],
                                     first_packets[role]["worker_contract"]["instructions"])
                self.assertIn(required_stage, runtime.activation_packet_errors(Path(bundle["path"]), "documenter", bundle["sha256"]))
                stage(packet_path, **stage_args)
                self.assertEqual(runtime.activation_packet_errors(Path(bundle["path"]), "documenter", bundle["sha256"]), [])
                self.assertEqual(len(json.loads(packet_path.read_text())["synchronization"]), 1)
                self.assertEqual({path: path.read_bytes() for path in accepted}, accepted)

                before = packet_path.read_bytes()
                output.write_text("Changed after acceptance.\n")
                with self.assertRaisesRegex(ValueError, "technical_spike_upstream_output_changed"):
                    stage(packet_path, **stage_args)
                self.assertEqual(packet_path.read_bytes(), before)

    def test_merger_reports_configured_worker_settings(self):
        from scripts.merge_techops_result import merge_result
        with tempfile.TemporaryDirectory() as directory:
            fixture = self.fixture(directory, "techops_issue_remediation", "current_state_investigator")
            run, root, role, *_ = fixture
            template = json.loads((preparation.ROOT / "templates/finalization_packet.json").read_text())
            self.set_worker_response(fixture, {"run_id": run["run_id"], "worker_result": {
                **dict.fromkeys(template["worker_results"][0], "Current evidence"),
                "Worker": "issue-evidence", "Outcome": "complete"},
                "evidence": [{**dict.fromkeys(template["evidence"][0], "Current evidence"), "Evidence ID": "E-ISS-1"}],
                "integration_decision": {"decision": "not_required", "reason": "Single component",
                                         "evidence_refs": "E-ISS-1"}})
            trace, ledger = self.export(fixture)
            Path(run["runtime_evidence"]["ledger"]).write_text(json.dumps(ledger))
            trace_path = root / "trace.json"
            trace_path.write_text(json.dumps(trace))
            packet_path = root / "finalization_packet.json"
            merge_result(packet_path, role, trace=trace_path)
            row = json.loads(packet_path.read_text())["workers"][0]
            self.assertEqual(row["Provider-observed model/effort"], "gpt-6.1-terra / high")
            self.assertEqual(row["Configured model/effort"], row["Provider-observed model/effort"])

    def test_merger_registers_passed_trace_with_result_atomically(self):
        from scripts.merge_techops_result import merge_result
        with tempfile.TemporaryDirectory() as directory:
            fixture = self.fixture(directory, "techops_issue_remediation", "current_state_investigator")
            run, root, role, *_ = fixture
            template = json.loads((preparation.ROOT / "templates/finalization_packet.json").read_text())
            self.set_worker_response(fixture, {"run_id": run["run_id"], "worker_result": {
                **dict.fromkeys(template["worker_results"][0], "Current evidence"),
                "Worker": "issue-evidence", "Outcome": "complete"},
                "evidence": [{**dict.fromkeys(template["evidence"][0], "Current evidence"), "Evidence ID": "E-ISS-1"}],
                "integration_decision": {"decision": "not_required", "reason": "Single component",
                                         "evidence_refs": "E-ISS-1"}})
            trace, ledger = self.export(fixture)
            Path(run["runtime_evidence"]["ledger"]).write_text(json.dumps(ledger))
            path = root / "trace.json"
            path.write_text(json.dumps(trace))
            packet_path = root / "finalization_packet.json"
            before = packet_path.read_bytes()
            trace["spawn"]["agent"] = "dependency_analyst"
            path.write_text(json.dumps(trace))
            with self.assertRaises(ValueError):
                merge_result(packet_path, role, trace=path)
            self.assertEqual(packet_path.read_bytes(), before)
            trace["spawn"]["agent"] = role
            path.write_text(json.dumps(trace))
            merge_result(packet_path, role, trace=path)
            packet = json.loads(packet_path.read_text())
            self.assertEqual(packet["runtime_audits"][0]["Worker"], "issue-evidence")
            self.assertEqual(packet["worker_results"][0]["Outcome"], "complete")
            merge_result(packet_path, role, trace=path)
            self.assertEqual(len(json.loads(packet_path.read_text())["runtime_audits"]), 1)

    def test_worker_collection_rejects_memory_citation_suffix(self):
        with tempfile.TemporaryDirectory() as directory:
            fixture = self.fixture(directory, "techops_issue_remediation", "current_state_investigator")
            run, root, role, *_ = fixture
            template = json.loads((preparation.ROOT / "templates/finalization_packet.json").read_text())
            self.set_worker_response(fixture, {"run_id": run["run_id"], "worker_result": {
                **dict.fromkeys(template["worker_results"][0], "Current evidence"),
                "Worker": "issue-evidence", "Outcome": "complete"},
                "evidence": [{**dict.fromkeys(template["evidence"][0], "Current evidence"), "Evidence ID": "E-ISS-1"}],
                "integration_decision": {"decision": "not_required", "reason": "Single component", "evidence_refs": "E-ISS-1"}})
            final = next(row for row in fixture[6] if row.get("payload", {}).get("phase") == "final_answer")
            final["payload"]["content"][0]["text"] += (
                "\n<oai-mem-citation>\n<citation_entries>\nraw_memories.md:1-2|note=[context]\n"
                "</citation_entries>\n<rollout_ids>\n</rollout_ids>\n</oai-mem-citation>")
            trace, _ = self.export(fixture)
            self.assertTrue(any(error.startswith("worker_final_response_json_invalid")
                                for error in trace["worker_response_errors"]))

    def test_wrong_worker_session_is_a_collector_error_and_correct_session_can_be_collected(self):
        from scripts import worker_runtime_evidence as collector
        with tempfile.TemporaryDirectory() as directory:
            fixture = self.fixture(directory, "techops_issue_remediation", "current_state_investigator")
            run, root, role, *_ = fixture
            self.export(fixture)
            ledger_path = Path(run["runtime_evidence"]["ledger"])
            observation_path = root / "observation.json"
            observation_path.write_text(json.dumps(fixture[7]))
            wrong_path, correct_path = root / "wrong.trace.json", root / "correct.trace.json"
            arguments = [str(preparation.ROOT / "scripts/worker_runtime_evidence.py"),
                "--provider-session", str(root / "parent.jsonl"), "--parent-thread-id", PARENT,
                "--started-at", run["runtime_evidence"]["run_started_at"], "--ledger", str(ledger_path),
                "--worker-session", str(root / "child.jsonl"), "--observation", str(observation_path),
                "--agent", "repository_integrator", "--trace", str(wrong_path)]
            output = io.StringIO()
            with patch.object(sys, "argv", arguments), redirect_stdout(output):
                self.assertEqual(collector.main(), 2)
            self.assertIn("worker_trace_role_mismatch:expected=repository_integrator;observed=" + role,
                          json.loads(output.getvalue())["reason"])
            self.assertFalse(wrong_path.exists())
            if ledger_path.exists():
                self.assertNotIn("repository_integrator", json.loads(ledger_path.read_text()).get("rejected_results", {}))
            arguments[arguments.index("--agent") + 1] = role
            arguments[arguments.index("--trace") + 1] = str(correct_path)
            output = io.StringIO()
            with patch.object(sys, "argv", arguments), redirect_stdout(output):
                self.assertEqual(collector.main(), 0, output.getvalue())
            self.assertEqual(json.loads(correct_path.read_text())["audit"]["status"], "passed")

    def test_previously_recorded_wrong_session_rejection_requires_verified_identity(self):
        from scripts import worker_runtime_evidence as collector
        with tempfile.TemporaryDirectory() as directory:
            fixture = self.fixture(directory, "techops_issue_remediation", "current_state_investigator")
            run, root, _, *_ = fixture
            original, ledger = self.export(fixture)
            wrong = json.loads(json.dumps(original))
            wrong["spawn"] = {"agent": "repository_integrator",
                              "provider_handle": original["spawn"]["provider_handle"], "thread_id": CHILD}
            wrong["audit"] = {"status": "rejected", "errors": ["provider_binding_not_delivered"]}
            path = root / "wrong.trace.json"
            path.write_text(json.dumps(wrong))
            receipt = {"trace": str(path), "sha256": hashlib.sha256(path.read_bytes()).hexdigest(),
                       "run_id": run["run_id"], "Provider handle": wrong["spawn"]["provider_handle"],
                       "Last dispatch at": wrong["last_dispatch_at"]}
            current = {"run_id": run["run_id"], "thread_id": "00000000-0000-0000-0000-000000000099",
                       "spawn": {"agent": "repository_integrator", "provider_handle": "/root/repo",
                                 "thread_id": "00000000-0000-0000-0000-000000000099"},
                       "last_dispatch_at": wrong["last_dispatch_at"], "audit": {"status": "passed", "errors": []}}
            ledger["thread_mappings"]["/root/repo"] = current["thread_id"]
            ledger["events"].append({"Provider handle": "/root/repo", "Operation": "spawn_agent",
                                     "Last dispatch at": current["last_dispatch_at"]})
            check = lambda: collector._misassigned_rejection(root, "repository_integrator", receipt, current, ledger, run["run_id"])
            self.assertTrue(check())
            saved = path.read_bytes()
            ledger_path = Path(run["runtime_evidence"]["ledger"])
            ledger_path.write_text(json.dumps({**ledger, "rejected_results": {"repository_integrator": receipt}}))
            observation_path = root / "observation.json"
            observation_path.write_text(json.dumps(fixture[7]))
            arguments = [str(preparation.ROOT / "scripts/worker_runtime_evidence.py"),
                "--provider-session", str(root / "parent.jsonl"), "--parent-thread-id", PARENT,
                "--started-at", run["runtime_evidence"]["run_started_at"], "--ledger", str(ledger_path),
                "--worker-session", str(root / "child.jsonl"), "--observation", str(observation_path),
                "--agent", "repository_integrator", "--trace", str(root / "correct.trace.json")]
            output = io.StringIO()
            with patch.object(sys, "argv", arguments), patch.object(collector, "read_runtime_events", return_value=ledger), \
                 patch.object(collector, "export_worker_trace", return_value=current), \
                 patch.object(collector, "register_worker_audit"), redirect_stdout(output):
                self.assertEqual(collector.main(), 0, output.getvalue())
            self.assertEqual(json.loads(ledger_path.read_text())["rejected_results"], {})
            self.assertEqual(path.read_bytes(), saved)
            current["thread_id"] = CHILD
            self.assertFalse(check())
            current["thread_id"] = "00000000-0000-0000-0000-000000000099"
            receipt["sha256"] = "0" * 64
            self.assertFalse(check())

    def test_wrong_session_with_recorded_dispatch_metadata_is_rejected_before_worker_audit(self):
        with tempfile.TemporaryDirectory() as directory:
            fixture = list(self.fixture(directory, "techops_issue_remediation", "current_state_investigator"))
            run, root, role, _, _, parent, *_ = fixture
            packet = json.loads(Path(run["activation_packet_bundle"]["path"]).read_text())["packets"][role]
            dispatch = root / "activation.txt"
            arguments = json.loads(parent[1]["payload"]["arguments"])
            arguments["message"] = runtime.dispatch_notice(packet, dispatch.read_text(), dispatch)
            parent[1]["payload"]["arguments"] = json.dumps(arguments)
            fixture[2] = "repository_integrator"
            with self.assertRaisesRegex(ValueError, "worker_trace_role_mismatch:expected=repository_integrator;observed=" + role):
                self.export(fixture)

    def test_collector_audit_registration_failure_does_not_reject_passed_worker(self):
        from scripts import worker_runtime_evidence as collector
        with tempfile.TemporaryDirectory() as directory:
            fixture = self.fixture(directory, "techops_issue_remediation", "current_state_investigator")
            run, root, role, *_ = fixture
            trace, _ = self.export(fixture)
            trace_path = root / "trace.json"
            trace_path.write_text(json.dumps(trace))
            packet_path = root / "finalization_packet.json"
            packet_before = packet_path.read_bytes()
            ledger_path = Path(run["runtime_evidence"]["ledger"])
            observation_path = root / "observation.json"
            observation_path.write_text(json.dumps(fixture[7]))
            arguments = [str(preparation.ROOT / "scripts/worker_runtime_evidence.py"),
                "--provider-session", str(root / "parent.jsonl"), "--parent-thread-id", PARENT,
                "--started-at", run["runtime_evidence"]["run_started_at"], "--ledger", str(ledger_path),
                "--worker-session", str(root / "child.jsonl"), "--observation", str(observation_path),
                "--agent", role, "--trace", str(trace_path)]
            output = io.StringIO()
            with patch.object(sys, "argv", arguments), \
                 patch.object(collector, "register_worker_audit", side_effect=ValueError("receipt_conflict")), \
                 redirect_stdout(output):
                self.assertEqual(collector.main(), 2)
            response = json.loads(output.getvalue())
            self.assertEqual(response["phase"], "coordinator_audit_registration")
            self.assertEqual(response["worker_trace_status"], "passed")
            self.assertEqual(response["worker_result_disposition"], "not_merged")
            self.assertEqual(response["required_action"],
                "correct_coordinator_receipt_then_retry_collection_or_merge")
            self.assertIn("receipt_conflict", response["reason"])
            self.assertEqual(json.loads(trace_path.read_text())["audit"]["status"], "passed")
            ledger = json.loads(ledger_path.read_text())
            self.assertNotIn(role, ledger.get("rejected_results", {}))
            self.assertEqual(packet_path.read_bytes(), packet_before)

            output = io.StringIO()
            with patch.object(sys, "argv", arguments), \
                 patch.object(collector, "register_worker_audit", side_effect=ValueError(
                     "parent_context_nonconformant:parent_unassigned_thread_discovery")), \
                 redirect_stdout(output):
                self.assertEqual(collector.main(), 2)
            response = json.loads(output.getvalue())
            self.assertEqual(response["phase"], "parent_context_nonconformant")
            self.assertEqual(response["required_action"], "terminate_invocation_with_workflow_failure")
            self.assertEqual(response["worker_trace_status"], "passed")
            self.assertEqual(json.loads(trace_path.read_text())["audit"]["status"], "passed")
            self.assertNotIn(role, json.loads(ledger_path.read_text()).get("rejected_results", {}))
            self.assertEqual(packet_path.read_bytes(), packet_before)

    def test_collector_recovery_guard_is_not_reported_as_audit_failure(self):
        from scripts import worker_runtime_evidence as collector
        with tempfile.TemporaryDirectory() as directory:
            fixture = self.fixture(directory, "techops_issue_remediation", "current_state_investigator")
            run, root, role, *_ = fixture
            trace, _ = self.export(fixture)
            trace_path = root / "trace.json"
            trace_path.write_text(json.dumps(trace))
            packet_path = root / "finalization_packet.json"
            ledger_path = Path(run["runtime_evidence"]["ledger"])
            observation_path = root / "observation.json"
            observation_path.write_text(json.dumps(fixture[7]))
            arguments = [str(preparation.ROOT / "scripts/worker_runtime_evidence.py"),
                "--provider-session", str(root / "parent.jsonl"), "--parent-thread-id", PARENT,
                "--started-at", run["runtime_evidence"]["run_started_at"], "--ledger", str(ledger_path),
                "--worker-session", str(root / "child.jsonl"), "--observation", str(observation_path),
                "--agent", role, "--trace", str(trace_path)]
            output = io.StringIO()
            with patch.object(sys, "argv", arguments), \
                 patch.object(collector, "register_worker_audit",
                    side_effect=ValueError("worker_result_recovery_authorization_required:" + role)), \
                 redirect_stdout(output):
                self.assertEqual(collector.main(), 2)
            response = json.loads(output.getvalue())
            self.assertEqual(response["phase"], "worker_recovery_gate")
            self.assertEqual(response["worker_trace_status"], "passed")
            self.assertEqual(response["worker_result_disposition"], "not_merged")
            self.assertEqual(response["required_action"], "complete_bounded_recovery_before_merging")
            self.assertIn("worker_result_recovery_authorization_required", response["reason"])
            self.assertEqual(json.loads(trace_path.read_text())["audit"]["status"], "passed")

    def test_feature_asset_manifest_is_published_from_the_read_only_worker_response(self):
        from scripts.merge_techops_result import merge_result
        with tempfile.TemporaryDirectory() as directory:
            fixture = self.fixture(directory, "feature_delivery", "current_state_investigator")
            run, root, role, *_ = fixture
            manifest_path = Path(run["worker_contracts"][role]["asset_inventory"]["output"])
            self.assertFalse(manifest_path.exists())
            trace, ledger = self.export(fixture)
            Path(run["runtime_evidence"]["ledger"]).write_text(json.dumps(ledger))
            trace_path = root / "trace.json"
            trace_path.write_text(json.dumps(trace))
            merge_result(Path(run["finalization_packet"]), role, trace=trace_path)
            self.assertEqual(json.loads(manifest_path.read_text()), {})

    def test_prepared_planning_lifecycle_enforces_permissions_even_after_packet_edit(self):
        for playbook, role in (("techops_issue_remediation", "current_state_investigator"),
                               ("sentry_issue_remediation", "sentry_current_state_investigator"),
                               ("feature_delivery", "current_state_investigator")):
            with self.subTest(playbook=playbook), tempfile.TemporaryDirectory() as directory:
                fixture = self.fixture(directory, playbook, role)
                run, root, _, _, event, _, child, _ = fixture
                packet_path = Path(run["finalization_packet"])
                packet = json.loads(packet_path.read_text())
                self.assertEqual(packet["identity"]["Lifecycle"], "planning")
                child.append(event(9, "response_item", type="function_call", name="exec_command",
                    call_id="test", arguments=json.dumps({"cmd": "pytest -q", "workdir": str(Path(directory))})))
                trace, _ = self.export(fixture)
                self.assertTrue(any("not_authorized" in error for error in trace["audit"]["errors"]))
                packet["identity"]["Lifecycle"] = "remediation"
                packet_path.write_text(json.dumps(packet))
                self.assertTrue(any(error.startswith("prepared_lifecycle_mismatch:expected=planning;received=remediation")
                                    for error in runtime.prepared_package_errors(root)))
                trace, _ = self.export(fixture)
                self.assertTrue(any("lifecycle" in error for error in trace["audit"]["errors"]))
                self.assertTrue(any("not_authorized" in error for error in trace["audit"]["errors"]))
                bundle = run["activation_packet_bundle"]
                self.assertTrue(any(error.startswith("worker_lifecycle_mismatch") for error in
                    runtime.activation_packet_errors(Path(bundle["path"]), role, bundle["sha256"])))

    def test_collector_registers_documenter_audit_without_coordinator_packet_edits(self):
        for playbook in ("feature_delivery", "techops_issue_remediation"):
            with self.subTest(playbook=playbook), tempfile.TemporaryDirectory() as directory:
                fixture = self.fixture(directory, playbook, "documenter")
                run, root, role, *_ = fixture
                trace, _ = self.export(fixture)
                observation = root / "observation.json"
                observation.write_text(json.dumps(trace["status_observation"]))
                command = [sys.executable, str(preparation.ROOT / "scripts/worker_runtime_evidence.py"),
                    "--provider-session", str(root / "parent.jsonl"), "--parent-thread-id", PARENT,
                    "--started-at", run["runtime_evidence"]["run_started_at"],
                    "--ledger", run["runtime_evidence"]["ledger"], "--worker-session", str(root / "child.jsonl"),
                    "--observation", str(observation), "--agent", role, "--trace", str(root / "trace.json")]
                packet_path = Path(run["finalization_packet"])
                before = json.loads(packet_path.read_text())
                wrong = command.copy()
                wrong[wrong.index("--ledger") + 1] = str(root / "wrong.json")
                result = subprocess.run(wrong, capture_output=True, text=True)
                self.assertEqual(result.returncode, 2)
                self.assertIn("runtime_dispatch_ledger_mismatch:expected=", result.stdout)
                self.assertFalse((root / "wrong.json").exists())
                self.assertEqual(json.loads(packet_path.read_text()), before)
                wrong = command.copy()
                start = datetime.fromisoformat(run["runtime_evidence"]["run_started_at"].replace("Z", "+00:00"))
                wrong[wrong.index("--started-at") + 1] = (start - timedelta(seconds=1)).isoformat()
                result = subprocess.run(wrong, capture_output=True, text=True)
                self.assertEqual(result.returncode, 2)
                self.assertIn("runtime_dispatch_run_start_mismatch:expected=", result.stdout)
                self.assertFalse(Path(run["runtime_evidence"]["ledger"]).exists())
                command[command.index("--started-at") + 1] = start.isoformat()
                for _ in range(2):
                    result = subprocess.run(command, capture_output=True, text=True)
                    self.assertEqual(result.returncode, 0, result.stdout + result.stderr)
                    packet = json.loads(packet_path.read_text())
                    self.assertEqual([row["Worker"] for row in packet["runtime_audits"]], ["handoff"])
                    self.assertEqual({key: value for key, value in packet.items() if key != "runtime_audits"},
                                     {key: value for key, value in before.items() if key != "runtime_audits"})

    def test_malformed_result_is_a_rejected_trace_eligible_for_bounded_recovery(self):
        from scripts import worker_runtime_evidence as collector
        with tempfile.TemporaryDirectory() as directory:
            fixture = self.fixture(directory, "techops_issue_remediation", "dependency_analyst")
            run, root, role, *_ = fixture
            self.set_worker_response(fixture, {"run_id": run["run_id"]})
            trace, ledger = self.export(fixture)
            Path(run["runtime_evidence"]["ledger"]).write_text(json.dumps(ledger))
            self.assertEqual(trace["audit"]["status"], "rejected")
            self.assertTrue(any("worker_result_summary_schema_invalid" in error
                                for error in trace["audit"]["errors"]))
            self.assertEqual(runtime.rejected_result_errors(trace, trace["spawn"]["provider_handle"],
                                                          trace["last_dispatch_at"]), [])
            observation = root / "observation.json"
            observation.write_text(json.dumps(fixture[7]))
            requested = root / "rejected.trace.json"
            previous = json.dumps({"run_id": "prior-run", "audit": {"status": "passed"}})
            requested.write_text(previous)
            arguments = [str(preparation.ROOT / "scripts/worker_runtime_evidence.py"),
                "--provider-session", str(root / "parent.jsonl"), "--parent-thread-id", PARENT,
                "--started-at", run["runtime_evidence"]["run_started_at"], "--ledger", run["runtime_evidence"]["ledger"],
                "--worker-session", str(root / "child.jsonl"), "--observation", str(observation),
                "--agent", role, "--trace", str(requested)]
            output = io.StringIO()
            with patch.object(sys, "argv", arguments), patch.object(collector, "read_runtime_events", return_value=ledger), \
                 patch.object(collector, "export_worker_trace", return_value=trace), redirect_stdout(output):
                self.assertEqual(collector.main(), 2, output.getvalue())
            rejection = json.loads(output.getvalue())
            guidance = rejection["recovery_required"]
            self.assertEqual(guidance["rejected_trace"], rejection["trace"])
            self.assertNotEqual(Path(rejection["trace"]), requested)
            self.assertEqual(json.loads(Path(rejection["trace"]).read_text()), trace)
            self.assertEqual(requested.read_text(), previous)
            self.assertEqual(guidance["agent"], role)
            self.assertEqual(guidance["provider_handle"], trace["spawn"]["provider_handle"])
            self.assertIn("corrected activation", guidance["next_action"])
            packet_path = Path(run["finalization_packet"])
            packet = json.loads(packet_path.read_text())
            packet["activation_repairs"] = {role: {"Attempt": 1}}
            packet_path.write_text(json.dumps(packet))
            output = io.StringIO()
            with patch.object(sys, "argv", arguments), patch.object(collector, "read_runtime_events", return_value=ledger), \
                 patch.object(collector, "export_worker_trace", return_value=trace), redirect_stdout(output):
                self.assertEqual(collector.main(), 2, output.getvalue())
            self.assertNotIn("recovery_required", json.loads(output.getvalue()))

    def test_missing_result_is_a_rejected_trace_eligible_for_bounded_recovery(self):
        with tempfile.TemporaryDirectory() as directory:
            fixture = self.fixture(directory, "techops_issue_remediation", "dependency_analyst")
            run, root, role, *_ = fixture
            child = fixture[6]
            child[:] = [row for row in child if row.get("payload", {}).get("phase") != "final_answer"]
            trace, ledger = self.export(fixture)
            Path(run["runtime_evidence"]["ledger"]).write_text(json.dumps(ledger))
            self.assertEqual(trace["audit"]["status"], "rejected")
            self.assertIn("worker_final_response_missing:" + role, trace["audit"]["errors"])
            self.assertEqual(runtime.rejected_result_errors(trace, trace["spawn"]["provider_handle"],
                                                          trace["last_dispatch_at"]), [])
            rejected = root / "missing_result_trace.json"
            rejected.write_text(json.dumps(trace))
            for status, expected in (("completed", 0), ("running", 2)):
                checked = subprocess.run([sys.executable, str(preparation.ROOT / "scripts/validate_worker_runtime.py"),
                    "--transition", "replace", "--provider-status", status, "--rejected-trace", str(rejected),
                    "--provider-handle", trace["spawn"]["provider_handle"],
                    "--last-dispatch-at", trace["last_dispatch_at"]], capture_output=True, text=True)
                self.assertEqual(checked.returncode, expected, checked.stdout + checked.stderr)
            notice = runtime.dispatch_notice({"required_prefix": "Coordinator initialization: complete",
                "agent": role, "model": "model", "effort": "high", "run_id": run["run_id"]},
                "instructions", root / "activation.txt")
            self.assertIn("continue in this same turn through the full typed assignment", notice)
            self.assertIn("A bootstrap acknowledgment is not completion", notice)

    def test_prepared_roles_keep_binding_and_pass_their_finalizer_audit_seam(self):
        for playbook, roles in CASES.items():
            for role in roles:
                with self.subTest(playbook=playbook, role=role), tempfile.TemporaryDirectory() as directory:
                    fixture = self.fixture(directory, playbook, role)
                    trace, ledger = self.export(fixture)
                    run, root, _, time, *_ = fixture
                    self.assertEqual(trace["audit"], {"status": "passed", "errors": []})
                    self.assertNotIn("activation_packet_delivered", trace["spawn"])
                    self.assertEqual(trace["last_dispatch_at"], time(5))
                    self.assertEqual(len(trace["tool_trace"]), 3)
                    trace_path = root / "trace.json"
                    trace_path.write_text(json.dumps(trace))
                    Path(run["runtime_evidence"]["ledger"]).write_text(json.dumps(ledger))
                    if playbook == "sentry_issue_remediation":
                        audited = subprocess.run([sys.executable, "-c",
                            "import json,sys; from finalize_sentry_planning import _trace_audit; "
                            "print(json.dumps(_trace_audit(json.loads(sys.argv[1]),json.loads(sys.argv[2]))))",
                            json.dumps({role: trace["spawn"]["provider_handle"]}), json.dumps([role + "=" + str(trace_path)])],
                            cwd=Path(__file__).resolve().parents[1] / "scripts", capture_output=True, text=True)
                        self.assertEqual(audited.returncode, 0, audited.stdout + audited.stderr)
                        self.assertEqual(json.loads(audited.stdout)["workers"][role], "passed")
                    else:
                        Path(run["runtime_evidence"]["ledger"]).write_text(json.dumps(ledger))
                        row = {**trace["status_observation"], "Provider status": "completed",
                               "Worker": role, "Trace path": str(trace_path)}
                        self.assertEqual(finalizer._worker_runtime_audit_errors({"runtime_audits": [row]},
                                         root / "finalization_packet.json", {role}), [])
                        contract = run.get("worker_contracts", {}).get(role, {})
                        worker = contract.get("worker") or contract.get("worker_id")
                        if worker:
                            row["Worker"] = worker
                            self.assertEqual(finalizer._worker_runtime_audit_errors({"runtime_audits": [row]},
                                             root / "finalization_packet.json", {worker}), [])
                        if contract.get("result_hash_required"):
                            output = Path(trace["result_artifact"]["path"])
                            output.write_text(output.read_text() + "\n")
                            errors = finalizer._worker_runtime_audit_errors({"runtime_audits": [row]},
                                root / "finalization_packet.json", {row["Worker"]})
                            self.assertIn("worker_result_artifact_changed:" + role, errors)

    def test_closure_accounts_for_rejected_spawn_without_accepting_its_analysis(self):
        with tempfile.TemporaryDirectory() as directory:
            fixture = self.fixture(directory)
            run, root, role, time, event, parent, _, _ = fixture
            rejected_child = "00000000-0000-0000-0000-000000000099"
            parent.extend([
                event(11, "response_item", type="function_call", namespace="collaboration", name="spawn_agent",
                      call_id="rejected", arguments=json.dumps({"task_name": "rejected"})),
                event(12, "event_msg", item={"type": "SubAgentActivity", "kind": "started",
                      "agent_path": "/root/rejected", "agent_thread_id": rejected_child}),
                event(13, "response_item", type="function_call_output", call_id="rejected", output=""),
                event(14, "event_msg", item={"type": "SubAgentActivity", "kind": "completed",
                      "agent_path": "/root/rejected"})])
            trace, ledger = self.export(fixture)
            Path(run["runtime_evidence"]["ledger"]).write_text(json.dumps(ledger))
            trace_path = root / "accepted_trace.json"
            trace_path.write_text(json.dumps(trace))
            accepted = {**trace["status_observation"], "Provider status": "completed", "Worker": role,
                        "Trace path": str(trace_path)}
            packet = {"runtime_audits": [accepted], "terminal_observations": [accepted]}
            errors = finalizer._worker_runtime_audit_errors(packet, root / "finalization_packet.json", {role})
            self.assertIn("terminal_closure_worker_handle_mismatch", errors)
            rejected = {**accepted, "Provider handle": "/root/rejected", "Thread ID": rejected_child,
                        "Last dispatch at": time(11), "Latest turn started at": time(11),
                        "Latest turn completed at": time(14)}
            packet["terminal_observations"].append(rejected)
            self.assertEqual(finalizer._worker_runtime_audit_errors(packet, root / "finalization_packet.json", {role}), [])
            rejected["Last dispatch at"] = time(0)
            self.assertIn("terminal_closure_worker_audit_stale", finalizer._worker_runtime_audit_errors(
                packet, root / "finalization_packet.json", {role}))

    def test_native_inventory_exports_selected_worker_without_manual_timestamps(self):
        for playbook in CASES:
            with self.subTest(playbook=playbook), tempfile.TemporaryDirectory() as directory:
                fixture = self.fixture(directory, playbook, CASES[playbook][0])
                run, root, role, time, event, parent, _, _ = fixture
                parent.extend([
                    event(20, "response_item", type="function_call", namespace="collaboration", name="list_agents",
                          call_id="inventory", arguments="{}"),
                    event(21, "response_item", type="function_call_output", call_id="inventory", output=json.dumps({
                        "agents": [{"agent_name": "/root/worker", "agent_status": {"completed": "Done"}},
                                   {"agent_name": "/root/other", "agent_status": "running"}]}))])
                _, ledger = self.export(fixture)
                trace = export_worker_trace(ledger, root / "child.jsonl", role, run_id=run["run_id"], artifact_root=root)
                self.assertEqual(trace["audit"], {"status": "passed", "errors": []})
                self.assertEqual(trace["status_observation"]["Observed at"], time(21))
                self.assertEqual(trace["status_observation"]["Status source"], "list_agents")
                result = subprocess.run([sys.executable, str(preparation.ROOT / "scripts/worker_runtime_evidence.py"),
                    "--provider-session", str(root / "parent.jsonl"), "--parent-thread-id", PARENT,
                    "--started-at", run["runtime_evidence"]["run_started_at"], "--ledger", run["runtime_evidence"]["ledger"],
                    "--worker-session", str(root / "child.jsonl"), "--agent", role,
                    "--trace", str(root / "native_trace.json")], capture_output=True, text=True)
                self.assertEqual(result.returncode, 0, result.stdout + result.stderr)
                self.assertEqual(json.loads((root / "native_trace.json").read_text())["audit"]["status"], "passed")

    def test_dispatch_validation_and_failure_closure_reject_a_different_parent_source(self):
        from scripts.worker_runtime_evidence import dispatch_audit_errors
        with tempfile.TemporaryDirectory() as directory:
            fixture = self.fixture(directory, "techops_issue_remediation", "current_state_investigator")
            run, root, *_ = fixture
            _, ledger = self.export(fixture)
            bindings_path = root / "role_bindings.json"
            bindings = json.loads(bindings_path.read_text())
            bindings["parent_context"] = {"parent_thread_id": PARENT, "provider_session": str(root / "parent.jsonl")}
            bindings_path.write_text(json.dumps(bindings))
            path = Path(run["runtime_evidence"]["ledger"])
            alternate = root / "alternate.jsonl"
            alternate.write_bytes((root / "parent.jsonl").read_bytes())
            ledger["provider_session"] = str(alternate)
            path.write_text(json.dumps(ledger))
            before = path.read_bytes()
            errors = dispatch_audit_errors({"runtime_audits": []}, root / "finalization_packet.json")
            self.assertTrue(any("runtime_dispatch_provider_session_mismatch" in error for error in errors))
            self.assertEqual(finalizer.collect_failure_closure(root / "finalization_packet.json"), "unverified")
            self.assertEqual(path.read_bytes(), before)
            closure = json.loads((root / "runtime_closure.json").read_text())
            self.assertEqual(closure["runtime_closure"][0]["Runtime status"], "Blocked")
            self.assertIn("runtime_dispatch_provider_session_mismatch", closure["runtime_closure"][0]["Closure evidence or blocker"])

    def test_failure_closure_preserves_rejected_worker_receipts(self):
        with tempfile.TemporaryDirectory() as directory:
            fixture = self.fixture(directory, "techops_issue_remediation", "current_state_investigator")
            run, root, *_ = fixture
            _, ledger = self.export(fixture)
            trace = root / "rejected.json"
            trace.write_text('{"audit":{"status":"rejected"}}\n')
            receipt = {"trace": str(trace), "run_id": run["run_id"],
                       "sha256": hashlib.sha256(trace.read_bytes()).hexdigest(),
                       "Provider handle": "/root/worker", "Last dispatch at": run["runtime_evidence"]["run_started_at"]}
            ledger["rejected_results"] = {"current_state_investigator": receipt}
            path = Path(run["runtime_evidence"]["ledger"])
            path.write_text(json.dumps(ledger))
            finalizer.collect_failure_closure(root / "finalization_packet.json")
            self.assertEqual(json.loads(path.read_text())["rejected_results"], ledger["rejected_results"])
            trace.write_text("changed")
            before = path.read_bytes()
            self.assertEqual(finalizer.collect_failure_closure(root / "finalization_packet.json"), "unverified")
            self.assertEqual(path.read_bytes(), before)

    def test_workflow_failure_collects_closure_from_every_native_handle(self):
        for status in ({"completed": "Done"}, {"failed": "Synthetic worker failure"}, "running"):
            with self.subTest(status=status), tempfile.TemporaryDirectory() as directory:
                fixture = self.fixture(directory, "techops_issue_remediation", "current_state_investigator")
                run, root, role, time, event, parent, _, _ = fixture
                parent.extend([
                    event(20, "response_item", type="function_call", namespace="collaboration", name="spawn_agent",
                        call_id="rejected", arguments=json.dumps({"task_name": "rejected"})),
                    event(20, "event_msg", item={"type": "SubAgentActivity", "kind": "started",
                        "agent_path": "/root/rejected", "agent_thread_id": "00000000-0000-0000-0000-000000000003"}),
                    event(21, "response_item", type="function_call", namespace="collaboration", name="list_agents",
                        call_id="inventory", arguments="{}"),
                    event(22, "response_item", type="function_call_output", call_id="inventory", output=json.dumps({
                        "agents": [{"agent_name": "/root/worker", "agent_status": status},
                                   {"agent_name": "/root/rejected", "agent_status": {"completed": "Rejected"}}]}))])
                _, ledger = self.export(fixture)
                Path(run["runtime_evidence"]["ledger"]).write_text(json.dumps(ledger))
                result = subprocess.run([sys.executable, str(preparation.ROOT / "scripts/finalize_work_record.py"),
                    "--packet", str(root / "finalization_packet.json"), "--workflow-failure", "Synthetic control failure"],
                    capture_output=True, text=True)
                self.assertEqual(result.returncode, 2, result.stdout + result.stderr)
                closure = json.loads((root / "runtime_closure.json").read_text())
                receipt = json.loads((root / "finalization_failure.json").read_text())
                if isinstance(status, dict):
                    self.assertEqual(receipt["runtime_closure"], "terminal")
                    self.assertEqual({row["Provider handle"] for row in closure["terminal_observations"]},
                                     {"/root/worker", "/root/rejected"})
                    self.assertIn("provider closure verified for every activated handle", result.stdout)
                    self.assertIn("runtime terminal", result.stdout)
                    self.assertNotIn("runtime closure unverified", result.stdout)
                    for missing in (False, True):
                        (root / "runtime_closure.json").write_text("not valid JSON")
                        if missing:
                            (root / "runtime_closure.json").unlink()
                        report = finalizer.failure_handoff(root / "finalization_packet.json", "Synthetic failure")
                        self.assertIn("runtime closure unverified", report)
                        self.assertNotIn("provider closure verified", report)
                else:
                    self.assertEqual(receipt["runtime_closure"], "unverified")
                    self.assertEqual(closure["runtime_closure"][0]["Runtime status"], "Blocked")
                    self.assertNotIn("terminal_observations", closure)

    def test_native_inventory_never_uses_an_older_terminal_status(self):
        for problem in ("absent", "missing", "active", "stale", "unmapped"):
            with self.subTest(problem=problem), tempfile.TemporaryDirectory() as directory:
                fixture = self.fixture(directory)
                run, root, role, time, *_ = fixture
                _, ledger = self.export(fixture)
                completed = {"Observed at": time(20), "raw_response": {"agents": [
                    {"agent_name": "/root/worker", "agent_status": {"completed": "Done"}}]}}
                latest = json.loads(json.dumps(completed))
                if problem == "missing": latest["raw_response"]["agents"] = []
                if problem == "active": latest["raw_response"]["agents"][0]["agent_status"] = "running"
                if problem == "stale": latest["Observed at"] = time(0)
                ledger["inventories"] = [] if problem == "absent" else [completed, latest]
                if problem == "unmapped": ledger["thread_mappings"] = {}
                with self.assertRaises(ValueError):
                    export_worker_trace(ledger, root / "child.jsonl", role, run_id=run["run_id"], artifact_root=root)

    def test_explicit_incomplete_receipt_is_not_silently_repaired(self):
        with tempfile.TemporaryDirectory() as directory:
            fixture = self.fixture(directory)
            run, root, role, time, *_ = fixture
            _, ledger = self.export(fixture)
            ledger["inventories"] = [{"Observed at": time(20), "raw_response": {"agents": [
                {"agent_name": "/root/worker", "agent_status": {"completed": "Done"}}]}}]
            observation = dict(fixture[-1])
            del observation["Observed at"]
            with self.assertRaisesRegex(ValueError, "terminal_observation_timestamp_invalid"):
                export_worker_trace(ledger, root / "child.jsonl", role, observation,
                                    run_id=run["run_id"], artifact_root=root)

    def test_ordinary_result_joins_spawn_handle_without_a_message(self):
        for playbook in CASES:
            with self.subTest(playbook=playbook), tempfile.TemporaryDirectory() as directory:
                fixture = self.fixture(directory, playbook, CASES[playbook][0])
                _, _, _, time, _, parent, _, status = fixture
                del parent[5:]
                status["Latest turn started at"] = time(5)
                trace, ledger = self.export(fixture)
                self.assertEqual(len(ledger["events"]), 1)
                self.assertEqual(trace["last_dispatch_at"], time(1))
                self.assertEqual(trace["spawn"]["provider_handle"], "/root/worker")
                self.assertEqual(trace["audit"], {"status": "passed", "errors": []})

    def test_unconsumed_handle_message_does_not_reuse_spawn_completion(self):
        with tempfile.TemporaryDirectory() as directory:
            fixture = self.fixture(directory, "techops_issue_remediation")
            _, _, _, time, _, parent, _, status = fixture
            parent[5]["payload"].update(name="send_message", arguments=json.dumps({
                "target": "/root/worker", "message": "Your provider handle is /root/worker"}))
            status["Latest turn started at"] = time(1)
            with self.assertRaisesRegex(ValueError, "terminal_observation_latest_turn_stale"):
                self.export(fixture)

    def test_native_delivery_allows_in_turn_message_only_with_matching_evidence(self):
        with tempfile.TemporaryDirectory() as directory:
            fixture = self.fixture(directory, "techops_issue_remediation")
            run, root, role, time, event, parent, child, status = fixture
            message = "A correction delivered while the worker is active"
            parent[5]["payload"].update(name="send_message", arguments=json.dumps({
                "target": "/root/worker", "message": message}))
            status.update({"Latest turn started at": time(1),
                           "Latest turn ID": "00000000-0000-0000-0000-000000000004"})
            child[3]["timestamp"] = time(1)
            delivered = event(6, "response_item", type="agent_message", author="/root",
                              recipient="/root/worker", content=[{"type": "encrypted_content", "encrypted_content": message}])
            child.insert(4, delivered)
            trace, ledger = self.export(fixture)
            self.assertEqual(trace["audit"], {"status": "passed", "errors": []})
            self.assertTrue(trace["status_observation"]["Dispatch consumption evidence"].startswith("native-message:"))
            Path(run["runtime_evidence"]["ledger"]).write_text(json.dumps(ledger))
            self.assertEqual(runtime.trace_identity_errors(trace, root, role, "/root/worker", CHILD), [])
            forged = json.loads(json.dumps(trace))
            forged["delivery_ledger"]["parent_thread_id"] = CHILD
            self.assertIn("worker_dispatch_consumption_origin_mismatch:" + role,
                          runtime.trace_identity_errors(forged, root, role, "/root/worker", CHILD))
            for change in ("content", "recipient", "turn", "after_answer"):
                with self.subTest(change=change):
                    altered = json.loads(json.dumps(delivered))
                    if change == "content": altered["payload"]["content"][0]["encrypted_content"] = "different"
                    if change == "recipient": altered["payload"]["recipient"] = "/root/other"
                    if change == "turn": altered["timestamp"] = time(11)
                    if change == "after_answer": child[-1]["timestamp"] = time(5)
                    child[4] = altered
                    with self.assertRaisesRegex(ValueError, "terminal_observation_latest_turn_stale"):
                        self.export(fixture)
                    child[4] = delivered
                    child[-1]["timestamp"] = time(9)
            child[4]["payload"]["content"][0]["encrypted_content"] = "tampered"
            fixture[1].joinpath("child.jsonl").write_text("\n".join(json.dumps(row) for row in child) + "\n")
            self.assertIn("worker_dispatch_consumption_unverified", runtime.trace_errors(trace, require_freshness=True))

    def test_verified_delivery_ledger_only_exempts_the_bound_session(self):
        current = "/Users/example/.codex/sessions/current.jsonl"
        other = "/Users/example/.codex/sessions/other.jsonl"
        trace = {"tool_trace": [], "delivery_ledger": {"provider_session": current}}
        self.assertIn("forbidden_context_reference:session_log", runtime.context_trace_errors(trace))
        self.assertEqual(runtime.context_trace_errors(trace, verified_delivery_paths=(current,)), [])
        trace["delivery_ledger"]["identity_sessions"] = [other]
        self.assertIn("forbidden_context_reference:session_log",
                      runtime.context_trace_errors(trace, verified_delivery_paths=(current,)))

    def test_inactive_worker_after_in_turn_message_is_closable_but_not_accepted(self):
        from scripts.worker_runtime_evidence import terminal_closure
        with tempfile.TemporaryDirectory() as directory:
            fixture = self.fixture(directory, "techops_issue_remediation")
            run, root, _, time, _, _, _, status = fixture
            _, ledger = self.export(fixture)
            handle = "/root/worker"
            ledger["events"].append({"Operation": "send_message", "Provider handle": handle,
                                     "Last dispatch at": time(7)})
            ledger["inventories"] = []
            observation = {**status, "Provider status": "idle", "Status source": "read_thread",
                           "Last dispatch at": time(7), "Latest turn started at": time(1),
                           "Latest turn completed at": time(10)}
            ledger["status_probes"] = [{"Provider handle": handle, "Attempted at": time(19),
                "Observed at": time(20), "terminal_observation": observation}]
            receipt = terminal_closure(ledger)
            row = receipt["terminal_observations"][0]
            self.assertEqual(row["Last dispatch operation"], "send_message")
            self.assertTrue(runtime.terminal_observation_errors([row], [handle]))
            from scripts.planning_contracts import terminal_closure_dispatch_errors
            Path(run["runtime_evidence"]["ledger"]).write_text(json.dumps(ledger))
            self.assertEqual(terminal_closure_dispatch_errors(root / "finalization_packet.json", [row]), [])
            forged = {**row, "Latest turn completed at": time(11)}
            self.assertIn("terminal_closure_native_observation_mismatch",
                          terminal_closure_dispatch_errors(root / "finalization_packet.json", [forged]))
            ledger["events"][-1]["Operation"] = "followup_task"
            Path(run["runtime_evidence"]["ledger"]).write_text(json.dumps(ledger))
            self.assertIn("terminal_closure_worker_operation_mismatch",
                          terminal_closure_dispatch_errors(root / "finalization_packet.json", [row]))
            ledger["events"][-1]["Operation"] = "send_message"
            observation["Latest turn completed at"] = time(6)
            row = terminal_closure(ledger)["terminal_observations"][0]
            self.assertIn("terminal_observation_latest_turn_stale:/root/worker",
                          runtime.terminal_observation_errors([row], [handle]))
            for operation, completed, state in (("followup_task", time(10), "idle"),
                                                 ("send_message", time(10), "active")):
                with self.subTest(operation=operation, completed=completed, state=state):
                    ledger["events"][-1]["Operation"] = operation
                    observation["Latest turn completed at"] = completed
                    observation["Thread status"] = state
                    with self.assertRaises(ValueError):
                        terminal_closure(ledger)

    def test_in_turn_correction_retains_pre_correction_context(self):
        with tempfile.TemporaryDirectory() as directory:
            fixture = self.fixture(directory)
            _, _, _, _, event, parent, child, status = fixture
            parent[4] = event(5, "response_item", type="function_call", namespace="collaboration", name="send_message",
                              arguments=json.dumps({"target": "/root/worker", "message": "Correct the output"}))
            del parent[5:7]
            child.insert(3, event(4, "response_item", type="custom_tool_call", name="exec",
                                 input='await tools.exec_command({cmd:"cat /repo/.codex/memories/raw_memories.md"})'))
            child[3]["timestamp"] = fixture[3](1)
            status.update({"Latest turn started at": fixture[3](1), "Dispatch consumed": True,
                           "Dispatch consumption evidence": "Corrected artifact write and validation after dispatch"})
            trace, _ = self.export(fixture)
            self.assertIn("forbidden_context_reference:memory_path", trace["audit"]["errors"])

    def test_previous_instruction_output_is_audited_after_contract_change(self):
        with tempfile.TemporaryDirectory() as directory:
            fixture = self.fixture(directory)
            run, root, role, _, event, parent, child, _ = fixture
            packet = json.loads(Path(run["activation_packet_bundle"]["path"]).read_text())["packets"][role]
            changed = root / "activation_changed.txt"
            notice = runtime.dispatch_message(packet, runtime.activation_message(packet, {"objective": "Correct output"}), changed)
            args = json.loads(parent[5]["payload"]["arguments"])
            args["message"] = notice
            parent[5]["payload"]["arguments"] = json.dumps(args)
            child.extend([event(9, "response_item", type="custom_tool_call", name="exec", call_id="new",
                input='await tools.exec_command(' + json.dumps({"cmd": "cat " + str(changed)}) + ')'),
                event(9, "response_item", type="custom_tool_call_output", call_id="new", output=changed.read_text())])
            self.assertEqual(self.export(fixture)[0]["audit"]["status"], "passed")
            child[2]["payload"]["output"] += "\n/Users/example/.codex/memories/raw_memories.md\n"
            self.assertIn("forbidden_context_reference:memory_path", self.export(fixture)[0]["audit"]["errors"])

    def test_prepared_trace_cannot_satisfy_another_role_or_identity(self):
        with tempfile.TemporaryDirectory() as directory:
            fixture = self.fixture(directory)
            trace, ledger = self.export(fixture)
            run, root, *_ = fixture
            path = root / "trace.json"
            path.write_text(json.dumps(trace))
            Path(run["runtime_evidence"]["ledger"]).write_text(json.dumps(ledger))
            row = {**trace["status_observation"], "Provider status": "completed", "Worker": "reviewer", "Trace path": str(path)}
            errors = finalizer._worker_runtime_audit_errors({"runtime_audits": [row]}, root / "finalization_packet.json", {"reviewer"})
            self.assertIn("worker_trace_role_mismatch:reviewer", errors)
            for field, value, error in (("run_id", "other-run", "run"), ("thread_id", PARENT, "thread")):
                with self.subTest(field=field):
                    changed = {**trace, field: value}
                    self.assertIn("worker_trace_" + error + "_mismatch:" + fixture[2],
                        runtime.trace_identity_errors(changed, root, fixture[2], "/root/worker", CHILD))
            self.assertIn("worker_trace_handle_mismatch:" + fixture[2],
                runtime.trace_identity_errors(trace, root, fixture[2], "/root/other"))

    def test_sentry_publication_audit_rejects_wrong_role_and_failed_latest_dispatch(self):
        with tempfile.TemporaryDirectory() as directory:
            fixture = self.fixture(directory, "sentry_issue_remediation", "sentry_current_state_investigator")
            trace, ledger = self.export(fixture)
            run, root, role, *_ = fixture
            path = root / "trace.json"
            path.write_text(json.dumps(trace))
            Path(run["runtime_evidence"]["ledger"]).write_text(json.dumps(ledger))
            def audit(worker, handle="/root/worker"):
                return subprocess.run([sys.executable, "-c",
                    "import sys; from finalize_sentry_planning import _trace_audit; "
                    "_trace_audit({sys.argv[1]:sys.argv[2]}, [sys.argv[1]+'='+sys.argv[3]])",
                    worker, handle, str(path)], cwd=Path(__file__).resolve().parents[1] / "scripts",
                    capture_output=True, text=True)
            self.assertIn("worker_trace_role_mismatch", audit("fix-design").stderr)
            self.assertIn("worker_trace_handle_mismatch", audit("evidence-topology", "/root/other").stderr)
            stale_observation = {**trace["status_observation"], "Last dispatch at": fixture[3](1)}
            closure_path = root / "runtime_closure.json"
            closure_path.write_text(json.dumps({"runtime_closure": [{"Runtime status": "Terminal"}],
                "terminal_observations": [stale_observation]}))
            self.assertIn("runtime_audit_dispatch_mismatch", audit("evidence-topology").stderr)
            closure_path.unlink()
            fixture[5][6]["payload"]["output"] = json.dumps({"error": "correction rejected"})
            parent_path = root / "parent.jsonl"
            parent_path.write_text("\n".join(json.dumps(row) for row in fixture[5]) + "\n")
            ledger = read_runtime_events(parent_path, PARENT, run["runtime_evidence"]["run_started_at"])
            Path(run["runtime_evidence"]["ledger"]).write_text(json.dumps(ledger))
            self.assertIn("latest_worker_dispatch_failed", audit("evidence-topology").stderr)

    def test_approved_feature_remediation_roles_pass_shared_finalizer_audit(self):
        for role in ("implementer", "reviewer", "tester", "documenter"):
            with self.subTest(role=role), tempfile.TemporaryDirectory() as directory:
                fixture = self.fixture(directory, role=role, remediation=True)
                trace, ledger = self.export(fixture)
                run, root, *_ = fixture
                packet = json.loads((root / "finalization_packet.json").read_text())
                self.assertEqual(packet["identity"]["Lifecycle"], "remediation")
                trace_path = root / "trace.json"
                trace_path.write_text(json.dumps(trace))
                Path(run["runtime_evidence"]["ledger"]).write_text(json.dumps(ledger))
                audit = {**trace["status_observation"], "Provider status": "completed",
                         "Worker": role, "Trace path": str(trace_path)}
                self.assertEqual(finalizer._worker_runtime_audit_errors({"runtime_audits": [audit]},
                    root / "finalization_packet.json", {role}), [])

    def test_prepared_closure_requires_a_receipt_and_exact_handles(self):
        with tempfile.TemporaryDirectory() as directory:
            root = self.fixture(directory, "sentry_issue_remediation", "sentry_current_state_investigator")[1]
            path = root / "runtime_closure.json"
            def validate():
                return subprocess.run([sys.executable, "-c",
                    "import sys; from pathlib import Path; from finalize_sentry_planning import _released_closure; "
                    "_released_closure(Path(sys.argv[1]), ['/root/worker'])", str(path)],
                    cwd=Path(__file__).resolve().parents[1] / "scripts", capture_output=True, text=True)
            self.assertIn("prepared_runtime_closure_receipt_required", validate().stderr)
            row = {"Completed worker handles": "/root/worker_extra", "Runtime status": "Released", "Remaining active handles": "0"}
            path.write_text(json.dumps({"runtime_closure": [row]}))
            self.assertNotEqual(validate().returncode, 0)
            row["Completed worker handles"] = "/root/worker"
            path.write_text(json.dumps({"runtime_closure": [row, "malformed"]}))
            self.assertNotEqual(validate().returncode, 0)
            path.write_text(json.dumps({"runtime_closure": [row]}))
            self.assertEqual(validate().returncode, 0)

    def test_message_delivery_does_not_start_an_idle_worker_interval(self):
        for operation, expected_seconds in (("send_message", 3), ("followup_task", 8)):
            with self.subTest(operation=operation), tempfile.TemporaryDirectory() as directory:
                fixture = self.fixture(directory)
                fixture[5][5]["payload"]["name"] = operation
                parent = fixture[1] / "parent.jsonl"
                parent.write_text("\n".join(json.dumps(row) for row in fixture[5]) + "\n")
                ledger = read_runtime_events(parent, PARENT, fixture[0]["runtime_evidence"]["run_started_at"])
                self.assertEqual(ledger["timing"]["worker_active_seconds"], expected_seconds)
                self.assertEqual(ledger["events"][-1]["Operation"], operation)

    def test_failed_in_turn_message_blocks_acceptance(self):
        with tempfile.TemporaryDirectory() as directory:
            fixture = self.fixture(directory)
            fixture[5][5]["payload"]["name"] = "send_message"
            fixture[5][6]["payload"]["output"] = json.dumps({"error": "message rejected"})
            with self.assertRaisesRegex(ValueError, "latest_worker_dispatch_failed"):
                self.export(fixture)

    def test_late_followup_error_preserves_observed_active_child(self):
        with tempfile.TemporaryDirectory() as directory:
            fixture = self.fixture(directory)
            fixture[5][6]["payload"]["output"] = json.dumps({"error": "followup rejected"})
            fixture[5].insert(6, fixture[4](5, "event_msg", item={"type": "SubAgentActivity", "kind": "started",
                "agent_path": "/root/worker", "agent_thread_id": CHILD}))
            fixture[5].pop()
            with self.assertRaisesRegex(ValueError, "latest_worker_dispatch_failed"):
                self.export(fixture)
            ledger = read_runtime_events(fixture[1] / "parent.jsonl", PARENT,
                                         fixture[0]["runtime_evidence"]["run_started_at"])
            self.assertEqual(ledger["timing"]["open_worker_intervals"], 1)

    def test_late_explicit_spawn_error_is_not_hidden_by_identity(self):
        with tempfile.TemporaryDirectory() as directory:
            fixture = self.fixture(directory)
            fixture[5][3]["payload"]["output"] = json.dumps({"isError": True, "error": "spawn rejected"})
            fixture[5][:] = fixture[5][:5]
            with self.assertRaisesRegex(ValueError, "worker_trace_dispatch_unavailable"):
                self.export(fixture)
            parent = fixture[1] / "parent.jsonl"
            ledger = read_runtime_events(parent, PARENT, fixture[0]["runtime_evidence"]["run_started_at"])
            self.assertEqual(ledger["events"], [])
            self.assertEqual(ledger["failed_dispatches"][0]["Provider handle"], "/root/worker")
            self.assertEqual(ledger["thread_mappings"]["/root/worker"], CHILD)

    def test_historical_recovery_verifies_original_parent_without_allowing_live_acceptance(self):
        from scripts.worker_runtime_evidence import dispatch_audit_errors
        with tempfile.TemporaryDirectory() as directory:
            fixture = self.fixture(directory)
            run, root, *_ = fixture
            _, ledger = self.export(fixture)
            Path(run["runtime_evidence"]["ledger"]).write_text(json.dumps(ledger))
            packet_path = root / "finalization_packet.json"
            bindings_path = root / "role_bindings.json"
            bindings = json.loads(bindings_path.read_text())
            bindings["parent_context"] = {"parent_thread_id": PARENT, "provider_session": str(root / "parent.jsonl")}
            bindings_path.write_text(json.dumps(bindings))
            with patch.dict("os.environ", {"CODEX_THREAD_ID": "00000000-0000-0000-0000-000000000099"}):
                self.assertTrue(dispatch_audit_errors({"runtime_audits": []}, packet_path, closure_only=True))
                self.assertEqual(dispatch_audit_errors({"runtime_audits": []}, packet_path, closure_only=True,
                                                       historical_recovery=True), [])
                self.assertIn("historical_recovery_requires_closure_only", " ".join(
                    dispatch_audit_errors({"runtime_audits": []}, packet_path, historical_recovery=True)))
                source = root / "parent.jsonl"
                lines = source.read_text().splitlines()
                header = json.loads(lines[0])
                header["payload"]["id"] = CHILD
                source.write_text(json.dumps(header) + "\n" + "\n".join(lines[1:]) + "\n")
                self.assertIn("provider_session_parent_mismatch", " ".join(
                    dispatch_audit_errors({"runtime_audits": []}, packet_path, closure_only=True,
                                          historical_recovery=True)))

    def test_historical_recovery_allows_only_later_terminal_status_observations(self):
        from scripts import worker_runtime_evidence as evidence
        with tempfile.TemporaryDirectory() as directory:
            fixture = self.fixture(directory)
            run, root, *_ = fixture
            _, saved = self.export(fixture)
            Path(run["runtime_evidence"]["ledger"]).write_text(json.dumps(saved))
            packet_path = root / "finalization_packet.json"
            snapshot = root / "failure_snapshot.json"
            snapshot.write_text("saved packet")
            digest = hashlib.sha256(snapshot.read_bytes()).hexdigest()
            failure = {"status": "failed", "runtime_closure": "terminal", "run_id": run["run_id"], "packet_snapshot": str(snapshot),
                       "packet_sha256": digest, "snapshot_sha256": digest, "observed_at": "2030-01-01T00:00:00Z"}
            (root / "finalization_failure.json").write_text(json.dumps(failure))
            current = {**saved, "inventories": [*saved["inventories"], {"Observed at": "2030-01-02T00:00:00Z"}]}
            with patch.object(evidence, "validate_prepared_provider_source"), \
                 patch.object(evidence, "read_runtime_events", return_value=current), \
                 patch.object(evidence, "_native_terminal_observations", return_value=[]):
                args = ({"runtime_audits": []}, packet_path)
                self.assertEqual(evidence.dispatch_audit_errors(*args, closure_only=True, historical_recovery=True), [])
                self.assertTrue(evidence.dispatch_audit_errors(*args, closure_only=True))
                current["events"] = [*saved["events"], {"Operation": "spawn_agent"}]
                self.assertTrue(evidence.dispatch_audit_errors(*args, closure_only=True, historical_recovery=True))
                current["events"] = saved["events"]
                with patch.object(evidence, "_native_terminal_observations", side_effect=ValueError("active worker")):
                    self.assertTrue(evidence.dispatch_audit_errors(*args, closure_only=True, historical_recovery=True))
                snapshot.write_text("tampered")
                self.assertTrue(evidence.dispatch_audit_errors(*args, closure_only=True, historical_recovery=True))

    def test_failed_required_followup_blocks_export_and_finalizer(self):
        with tempfile.TemporaryDirectory() as directory:
            fixture = self.fixture(directory)
            run, root, role, time, *_ = fixture
            fixture[5][6]["payload"]["output"] = json.dumps({"isError": True, "error": "correction rejected"})
            with self.assertRaisesRegex(ValueError, "latest_worker_dispatch_failed"):
                self.export(fixture)
            ledger = read_runtime_events(root / "parent.jsonl", PARENT, run["runtime_evidence"]["run_started_at"])
            Path(run["runtime_evidence"]["ledger"]).write_text(json.dumps(ledger))
            from scripts.worker_runtime_evidence import dispatch_audit_errors
            packet = {"runtime_audits": [{"Provider handle": "/root/worker", "Last dispatch at": time(1)}]}
            self.assertIn("latest_worker_dispatch_failed", " ".join(dispatch_audit_errors(packet, root / "finalization_packet.json")))
            stale = {**ledger, "failed_dispatches": []}
            Path(run["runtime_evidence"]["ledger"]).write_text(json.dumps(stale))
            self.assertIn("runtime_dispatch_ledger_stale", " ".join(dispatch_audit_errors(packet, root / "finalization_packet.json")))

    def test_plain_text_collab_thread_limit_is_a_failed_dispatch(self):
        with tempfile.TemporaryDirectory() as directory:
            fixture = self.fixture(directory)
            run, root, _, time, *_ = fixture
            fixture[5][6]["payload"]["output"] = "collab tool failed: agent thread limit reached"
            with self.assertRaisesRegex(ValueError, "latest_worker_dispatch_failed"):
                self.export(fixture)
            ledger = read_runtime_events(root / "parent.jsonl", PARENT, run["runtime_evidence"]["run_started_at"])
            self.assertEqual(len(ledger["failed_dispatches"]), 1)
            self.assertEqual(ledger["failed_dispatches"][0]["Operation"], "followup_task")
            self.assertFalse(any(row["Last dispatch at"] == time(5) for row in ledger["events"]))

    def test_successful_retry_supersedes_failed_followup(self):
        with tempfile.TemporaryDirectory() as directory:
            fixture = self.fixture(directory)
            fixture[5][6]["payload"]["output"] = json.dumps({"error": "followup rejected"})
            event = fixture[4]
            fixture[5].insert(7, event(7, "response_item", type="function_call", namespace="collaboration",
                name="followup_task", call_id="retry", arguments=json.dumps({"target": "/root/worker", "message": "Retry correction"})))
            fixture[5].insert(8, event(8, "response_item", type="function_call_output", call_id="retry", output=""))
            binding = json.loads((fixture[1] / "role_bindings.json").read_text())["bindings"][fixture[2]]
            fixture[6].insert(4, event(7, "turn_context", turn_id="00000000-0000-0000-0000-000000000005",
                                       model=binding["model"], effort=binding["effort"]))
            fixture[7]["Latest turn started at"] = fixture[3](7)
            trace, ledger = self.export(fixture)
            self.assertEqual(len(ledger["failed_dispatches"]), 1)
            self.assertEqual(trace["audit"]["status"], "passed")
            self.assertEqual(trace["last_dispatch_at"], fixture[3](7))

    def test_fresh_replacement_is_not_blocked_by_the_old_failed_followup(self):
        with tempfile.TemporaryDirectory() as directory:
            fixture = self.fixture(directory)
            run, root, role, time, event, parent, child, _ = fixture
            parent[6]["payload"]["output"] = json.dumps({"error": "correction rejected"})
            replacement = "/root/replacement"
            thread = "00000000-0000-0000-0000-000000000003"
            parent.extend([event(11, "response_item", type="function_call", namespace="collaboration", name="spawn_agent",
                arguments=json.dumps({"task_name": "replacement", "message": "fresh assignment", "fork_turns": "none",
                    "model": json.loads((root / "role_bindings.json").read_text())["bindings"][role]["model"],
                    "reasoning_effort": json.loads((root / "role_bindings.json").read_text())["bindings"][role]["effort"]})),
                event(12, "event_msg", item={"type": "SubAgentActivity", "kind": "started",
                    "agent_path": replacement, "agent_thread_id": thread}),
                event(17, "event_msg", item={"type": "SubAgentActivity", "kind": "completed", "agent_path": replacement})])
            path = root / "parent.jsonl"
            path.write_text("\n".join(json.dumps(row) for row in parent) + "\n")
            ledger = read_runtime_events(path, PARENT, run["runtime_evidence"]["run_started_at"])
            Path(run["runtime_evidence"]["ledger"]).write_text(json.dumps(ledger))
            fresh = root / "replacement.jsonl"
            child[0]["payload"]["id"] = thread
            for row in child:
                row["timestamp"] = time(13)
            child[3]["timestamp"] = time(13)
            fresh.write_text("\n".join(json.dumps(row) for row in child) + "\n")
            observation = {**fixture[7], "Provider handle": replacement, "Thread ID": thread,
                "Latest turn started at": time(13), "Latest turn completed at": time(17)}
            trace = export_worker_trace(ledger, fresh, role, observation, run_id=run["run_id"], artifact_root=root)
            trace_path = root / "replacement.trace.json"
            trace_path.write_text(json.dumps(trace))
            row = {**trace["status_observation"], "Provider status": "completed", "Worker": role, "Trace path": str(trace_path)}
            self.assertEqual(finalizer._worker_runtime_audit_errors({"runtime_audits": [row]},
                root / "finalization_packet.json", {role}), [])
            self.assertEqual(len(ledger["failed_dispatches"]), 1)

    def test_latest_changed_contract_must_be_read_even_with_delivery_flag(self):
        with tempfile.TemporaryDirectory() as directory:
            fixture = self.fixture(directory)
            run, root, role, time, event, parent, child, status = fixture
            packet = json.loads(Path(run["activation_packet_bundle"]["path"]).read_text())["packets"][role]
            changed = root / "activation_changed.txt"
            notice = runtime.dispatch_message(packet, runtime.activation_message(packet, {"objective": "Validate changed output"}), changed)
            args = json.loads(parent[5]["payload"]["arguments"])
            args["message"] = notice
            parent[5]["payload"]["arguments"] = json.dumps(args)
            status["Binding evidence"] = {"activation_packet_delivered": True}
            trace, _ = self.export(fixture)
            self.assertIn("provider_binding_not_delivered", trace["audit"]["errors"])
            child.extend([event(9, "response_item", type="custom_tool_call", name="exec", call_id="new-contract",
                                input='await tools.exec_command(' + json.dumps({"cmd": "cat " + str(changed)}) + ')'),
                          event(9, "response_item", type="custom_tool_call_output", call_id="new-contract",
                                output=changed.read_text())])
            trace, _ = self.export(fixture)
            self.assertEqual(trace["audit"], {"status": "passed", "errors": []})
            self.assertEqual(trace["spawn"]["dispatch_file"], str(changed))

    def test_stale_completion_cannot_resolve_an_empty_acknowledgement(self):
        with tempfile.TemporaryDirectory() as directory:
            fixture = self.fixture(directory)
            fixture[7].update({"Latest turn started at": fixture[3](1), "Latest turn completed at": fixture[3](4)})
            with self.assertRaisesRegex(ValueError, "terminal_observation_latest_turn_stale"):
                self.export(fixture)


if __name__ == "__main__":
    unittest.main()
