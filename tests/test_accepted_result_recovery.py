"""Exercise recovery bounds without altering an actual TechOps run."""

import hashlib
import json
import shlex
import tempfile
import unittest
from pathlib import Path
from unittest.mock import patch

from scripts import accepted_result_recovery as recovery


class AcceptedResultRecovery(unittest.TestCase):
    def setUp(self):
        directory = tempfile.TemporaryDirectory()
        self.addCleanup(directory.cleanup)
        self.root = Path(directory.name)
        self.role = "current_state_investigator"
        self.handle = "/root/issue"
        self.old_time = "2026-11-02T19:00:00Z"
        self.new_time = "2026-11-02T20:00:00Z"
        self.worker = {"Worker": "issue-evidence", "Outcome": "complete"}
        self.write("result.json", {"run_id": "ITEM-1", "worker_result": self.worker})
        (self.root / "output.md").write_text("Accepted evidence")
        self.write("staged.json", {"run_id": "ITEM-1", "worker_result": self.worker})
        (self.root / "staged.md").write_text("Accepted evidence")
        self.write("trace.json", {"last_dispatch_at": self.old_time, "result_artifact": {
            "path": str(self.root / "staged.json"), "sha256": recovery.digest(self.root / "staged.json"),
            "output_path": str(self.root / "staged.md"), "output_sha256": recovery.digest(self.root / "staged.md")}})
        audit = {"Worker": "issue-evidence", "Provider handle": self.handle, "Thread ID": "child",
                 "Trace path": str(self.root / "trace.json"), "Last dispatch at": self.old_time}
        packet = {"identity": {"Run ID": "ITEM-1", "Lifecycle": "planning"},
                  "worker_results": [self.worker], "runtime_audits": [audit]}
        self.write("snapshot.json", packet)
        self.write("finalization_packet.json", packet)
        snapshot_hash = recovery.digest(self.root / "snapshot.json")
        self.write("finalization_failure.json", {"status": "failed", "stage": "workflow", "reported_by": "Coordinator",
            "run_id": "ITEM-1", "runtime_closure": "terminal", "packet_snapshot": str(self.root / "snapshot.json"),
            "snapshot_sha256": snapshot_hash, "packet_sha256": snapshot_hash})
        self.write("role_bindings.json", {"playbook": "techops_issue_remediation", "lifecycle": "planning",
            "handoff_recovery": {"run_id": "ITEM-1", "failure_sha256": recovery.digest(self.root / "finalization_failure.json")},
            "worker_contracts": {self.role: {"worker_id": "issue-evidence", "output": str(self.root / "output.md"),
                                             "result": str(self.root / "result.json")}}})
        self.write("runtime_dispatches.json", {"thread_mappings": {self.handle: "child"},
            "events": [{"Provider handle": self.handle, "Operation": "followup_task", "Last dispatch at": self.new_time}]})
        self.write("runtime_closure.json", {"terminal_observations": [{"Provider handle": self.handle,
            "Provider status": "idle", "Last dispatch at": self.new_time}]})
        for target in ("scripts.runtime_checks.trace_errors", "scripts.runtime_checks.trace_identity_errors",
                       "scripts.runtime_checks.terminal_observation_errors",
                       "scripts.planning_contracts.terminal_closure_dispatch_errors",
                       "scripts.worker_runtime_evidence.dispatch_audit_errors"):
            mock = patch(target, return_value=[])
            mock.start()
            self.addCleanup(mock.stop)

    def write(self, name, value):
        (self.root / name).write_text(json.dumps(value))

    def read(self, name):
        return json.loads((self.root / name).read_text())

    def authorize(self):
        return recovery.authorize(self.root, self.role, self.handle, "idle")

    def test_quarantined_accepted_artifacts_require_matching_authenticated_trace(self):
        bindings = self.read("role_bindings.json")
        bindings["worker_contracts"][self.role]["result_hash_required"] = True
        self.write("role_bindings.json", bindings)
        trace = self.read("trace.json")
        trace.update({"run_id": "ITEM-1", "worker": self.role, "thread_id": "child",
                      "spawn": {"provider_handle": self.handle}, "audit": {"status": "passed"}})
        self.write("trace.json", trace)
        (self.root / "result.json").rename(self.root / "result.rejected.json")
        (self.root / "output.md").rename(self.root / "output.rejected.md")
        with patch("scripts.runtime_checks.result_artifact_errors", return_value=[]):
            artifacts = recovery.quarantined_accepted_artifacts(self.root)
            self.assertEqual(artifacts[self.root / "result.json"], (self.root / "staged.json").read_bytes())
            self.assertEqual(artifacts[self.root / "output.md"], b"Accepted evidence")
            for path, data in artifacts.items():
                path.write_bytes(data)
            self.assertEqual(recovery.quarantined_accepted_artifacts(self.root), artifacts)
            (self.root / "result.json").unlink()
            (self.root / "result.rejected.json").write_text("tampered")
            with self.assertRaisesRegex(ValueError, "accepted_artifact_evidence_unverified"):
                recovery.quarantined_accepted_artifacts(self.root)

    def test_terminal_handoff_recovery_requires_native_failure_and_closed_workers(self):
        bindings = self.read("role_bindings.json")
        bindings["worker_contracts"][self.role]["result_hash_required"] = True
        parent = self.root / "parent.jsonl"
        package = self.root / "package"
        bindings.update({"run_id": "ITEM-1", "parent_context": {"provider_session": str(parent), "parent_thread_id": "parent", "turn_id": "turn"},
                         "framework_package": {"root": str(package)}})
        self.write("role_bindings.json", bindings)
        trace = self.read("trace.json")
        trace.update({"run_id": "ITEM-1", "worker": self.role, "thread_id": "child",
                      "spawn": {"provider_handle": self.handle}, "audit": {"status": "passed"}})
        self.write("trace.json", trace)
        (self.root / "result.json").rename(self.root / "result.rejected.json")
        (self.root / "output.md").rename(self.root / "output.rejected.md")
        failure = self.read("finalization_failure.json")
        failure.update({"errors": ["worker_result_source_missing:issue-evidence"], "observed_at": "2026-11-02T20:00:00Z"})
        self.write("finalization_failure.json", failure)
        ledger = self.read("runtime_dispatches.json")
        ledger["timing"] = {"open_worker_intervals": 0}
        self.write("runtime_dispatches.json", ledger)
        observations = self.read("runtime_closure.json")["terminal_observations"]
        command = ["bash", "-lc", "python3 " + str(package / "scripts/finalize_work_record.py")
                   + " --packet " + str((self.root / "finalization_packet.json").resolve())
                   + " --workflow-failure worker_result_source_missing:issue-evidence"]
        rows = [{"type": "session_meta", "payload": {"id": "parent"}},
                {"type": "turn_context", "payload": {"turn_id": "turn"}},
                {"type": "event_msg", "timestamp": "2026-11-02T20:00:01Z", "payload": {"type": "item_completed",
                 "item": {"type": "CommandExecution", "command": command, "status": "failed", "exit_code": 2}}}]
        parent.write_text("".join(json.dumps(row) + "\n" for row in rows))
        with patch("scripts.runtime_checks.result_artifact_errors", return_value=[]), \
             patch("scripts.worker_runtime_evidence._native_terminal_observations", return_value=observations):
            result = recovery.terminal_handoff_recovery(self.root)
            self.assertEqual(result["terminal_at"], "2026-11-02T20:00:01Z")
            self.assertEqual(len(result["artifacts"]), 2)
            rows[-1]["payload"]["item"]["exit_code"] = 0
            parent.write_text("".join(json.dumps(row) + "\n" for row in rows))
            with self.assertRaisesRegex(ValueError, "accepted_artifact_failure_unverified"):
                recovery.terminal_handoff_recovery(self.root)

            bindings.update(lifecycle="planning", documenter_packet_stager="stager")
            self.write("role_bindings.json", bindings)
            reason = "finalization_contract_failure: missing handoff evidence"
            failure["errors"] = [reason]
            self.write("finalization_failure.json", failure)
            rows[-1]["payload"]["item"].update(exit_code=2, command=["bash", "-lc", shlex.join([
                "python3", str(package / "scripts/finalize_work_record.py"), "--packet",
                str((self.root / "finalization_packet.json").resolve()), "--workflow-failure", reason])])
            parent.write_text("".join(json.dumps(row) + "\n" for row in rows))
            with patch("scripts.validate_worker_runtime.documenter_correction_snapshot") as checkpoint:
                checkpoint.return_value = None
                with self.assertRaisesRegex(ValueError, "terminal_handoff_correction_unverified"):
                    recovery.terminal_handoff_recovery(self.root)
                checkpoint.return_value = self.root / "snapshot.json"
                self.assertEqual(recovery.terminal_handoff_recovery(self.root)["handoff_input"], self.read("snapshot.json"))
                self.write("role_bindings.json", {**bindings, "handoff_correction_resumed": True})
                with self.assertRaisesRegex(ValueError, "terminal_handoff_correction_unverified"):
                    recovery.terminal_handoff_recovery(self.root)

            bindings.update(playbook="feature_delivery", lifecycle="remediation", source_checkout=str(self.root))
            self.write("role_bindings.json", bindings)
            packet_path = self.root / "finalization_packet.json"
            packet = self.read(packet_path.name)
            packet["identity"].update({"Lifecycle": "remediation",
                                      "Playbook / version": "playbooks/feature_delivery.md / 0.5.39",
                                      "Requested profile": "standard",
                                      "Prompt template / revision / conformance": "template / 1 / pass"})
            packet["worker_results"] = [{"Worker": worker, "Outcome": outcome} for worker, outcome in
                                        (("implement", "complete"), ("review", "complete"), ("validate", "blocked"))]
            self.write(packet_path.name, packet)
            self.write("snapshot.json", packet)
            reason = "feature_delivery_worker_not_complete:validate; missing deployed test access"
            digest = recovery.digest(packet_path)
            failure.update(errors=[reason], snapshot_sha256=digest, packet_sha256=digest)
            self.write("finalization_failure.json", failure)
            rows[-1]["payload"]["item"].update(exit_code=2, command=["bash", "-lc", shlex.join([
                "python3", str(package / "scripts/finalize_work_record.py"), "--packet", str(packet_path.resolve()),
                "--workflow-failure", reason])])
            parent.write_text("".join(json.dumps(row) + "\n" for row in rows))
            (self.root / "validation_report.md").write_text("blocked deployed check")
            (self.root / "code_review.md").write_text("accepted candidate")
            from scripts.stage_documenter_packet import stage
            with patch("scripts.merge_techops_result.merged_result_errors", return_value=[]), \
                 patch("scripts.review_evidence.validation_report_errors", return_value=[]) as verify:
                self.assertEqual(recovery.terminal_handoff_recovery(self.root)["artifacts"], {})
                self.assertEqual(self.read(packet_path.name), packet)
                verify.return_value = ["candidate changed"]
                with self.assertRaisesRegex(ValueError, "terminal_handoff_delivery_evidence_unverified"):
                    recovery.terminal_handoff_recovery(self.root)
            with patch("scripts.runtime_checks.prepared_package_errors", return_value=[]), \
                 patch("scripts.planning_contracts._feature_delivery_remediation_errors", return_value=[]):
                result = stage(packet_path, coordinator_model_effort="test", prompt_conformance="pass",
                               engineering_outcome="partially_solved")
                self.assertEqual(result["state"], "blocked")
                identity = self.read(packet_path.name)["identity"]
                self.assertEqual(identity["Engineering state"], "implemented")
                self.assertEqual(identity["Engineering outcome"], "partially_solved")

            bindings.update(playbook="technical_spike", lifecycle="planning", worker_result_merger="merger")
            self.write("role_bindings.json", bindings)
            rejected = self.root / "trace.json"
            digest = recovery.digest(rejected)
            packet["activation_repairs"] = {"documenter": {"Rejected trace SHA256": digest}}
            self.write(packet_path.name, packet)
            self.write("snapshot.json", packet)
            ledger["rejected_results"] = {"documenter": {"trace": str(rejected), "run_id": "ITEM-1", "sha256": digest}}
            self.write("runtime_dispatches.json", ledger)
            reason = recovery.SPIKE_HANDOFF_DELIVERY_FAILURE
            digest = recovery.digest(packet_path)
            failure.update(errors=[reason], snapshot_sha256=digest, packet_sha256=digest)
            self.write("finalization_failure.json", failure)
            rows[-1]["payload"]["item"]["command"][-1] = shlex.join([
                "python3", str(package / "scripts/finalize_work_record.py"), "--packet", str(packet_path.resolve()),
                "--workflow-failure", reason])
            parent.write_text("".join(json.dumps(row) + "\n" for row in rows))
            with patch("scripts.planning_contracts.technical_spike_dependency_errors", return_value=[]) as verify:
                self.assertTrue(recovery.terminal_handoff_recovery(self.root)["retry_handoff"])
                self.assertEqual(self.read(packet_path.name), packet)
                verify.return_value = ["accepted output changed"]
                with self.assertRaisesRegex(ValueError, "terminal_spike_handoff_evidence_unverified"):
                    recovery.terminal_handoff_recovery(self.root)

    def test_recovery_reopens_source_guard_failure_only_after_matching_package_refresh(self):
        packet = self.read("finalization_packet.json")
        packet["identity"].update({"Lifecycle": "remediation", "Framework commit / status": "old / Clean",
                                   "Plugin package / version": "framework / old"})
        self.write("snapshot.json", packet)
        digest = recovery.digest(self.root / "snapshot.json")
        reason = recovery.CANDIDATE_SOURCE_GUARD_FAILURE + "; source change was blocked"
        failure = self.read("finalization_failure.json")
        failure.update(errors=[reason], observed_at=self.new_time, snapshot_sha256=digest, packet_sha256=digest)
        self.write("finalization_failure.json", failure)
        packet["identity"].update({"Framework commit / status": "new / Clean", "Plugin package / version": "framework / new"})
        self.write("finalization_packet.json", packet)
        parent = self.root / "parent.jsonl"
        old_finalizer = self.root / "old" / "scripts" / "finalize_work_record.py"
        command = ["bash", "-lc", shlex.join(["python3", str(old_finalizer), "--packet",
                   str((self.root / "finalization_packet.json").resolve()), "--workflow-failure", reason])]
        rows = [{"type": "session_meta", "payload": {"id": "parent"}},
                {"type": "turn_context", "payload": {"turn_id": "failed-turn"}},
                {"type": "event_msg", "timestamp": "2026-11-02T20:00:01Z", "payload": {"type": "item_completed",
                 "item": {"type": "CommandExecution", "command": command, "status": "failed", "exit_code": 2}}}]
        parent.write_text("".join(json.dumps(row) + "\n" for row in rows))
        self.write("role_bindings.json", {"run_id": "ITEM-1", "lifecycle": "remediation",
                   "parent_context": {"provider_session": str(parent), "parent_thread_id": "parent", "turn_id": "resumed-turn"},
                   "framework_package": {"root": str(self.root / "new")}})
        ledger = self.read("runtime_dispatches.json")
        ledger["timing"] = {"open_worker_intervals": 0}
        self.write("runtime_dispatches.json", ledger)
        observations = self.read("runtime_closure.json")["terminal_observations"]
        with patch("scripts.worker_runtime_evidence._native_terminal_observations", return_value=observations), \
             patch.object(recovery, "_candidate_guard_finalizer", return_value=old_finalizer) as verify:
            result = recovery.terminal_handoff_recovery(self.root)
            self.assertEqual(result["terminal_at"], "2026-11-02T20:00:01Z")
            self.assertEqual(json.loads(result["failure_bytes"]), failure)
            packet["identity"]["Lifecycle"] = "planning"
            self.write("finalization_packet.json", packet)
            with self.assertRaisesRegex(ValueError, "accepted_artifact_failure_unverified"):
                recovery.terminal_handoff_recovery(self.root)
            packet["identity"]["Lifecycle"] = "remediation"
            self.write("finalization_packet.json", packet)
            verify.side_effect = ValueError("terminal_candidate_source_guard_unverified")
            with self.assertRaisesRegex(ValueError, "terminal_candidate_source_guard_unverified"):
                recovery.terminal_handoff_recovery(self.root)

    def test_recollects_rejected_response_only_with_different_verified_assignment(self):
        packet = (self.root / "finalization_packet.json").resolve()
        trace_path = self.root / "rejected.json"
        role = "reviewer"
        invalid = "worker_final_response_submission_invalid:" + role
        trace = {"run_id": "ITEM-1", "thread_id": "child", "last_dispatch_at": self.new_time,
                 "audit": {"status": "rejected", "errors": [invalid, "worker_fan_in_rejected"]},
                 "spawn": {"provider_handle": self.handle, "dispatch_file": str(self.root / "older.txt")},
                 "trace_retrieval": str(self.root / "child.jsonl"),
                 "status_observation": {"Observed at": self.new_time, "Latest turn ID": "new-turn"}}
        self.write(trace_path.name, trace)
        receipt = {"trace": str(trace_path), "sha256": recovery.digest(trace_path), "run_id": "ITEM-1",
                   "Provider handle": self.handle, "Last dispatch at": self.new_time}
        ledger = {"rejected_results": {role: receipt}, "thread_mappings": {self.handle: "child"}}
        proof = {"binding_agent": role, "dispatch_file": str(self.root / "current.txt")}
        builder = self.root / "package" / "scripts" / "prepare_worker_response.py"
        reason = "reviewer result rejected: " + invalid
        self.assertEqual(recovery.terminal_handoff_recovery_reason([reason + "; activation_repair_limit_reached"]), reason)
        with patch("scripts.runtime_checks.observed_dispatch_binding", return_value=proof), \
             patch("scripts.runtime_checks.worker_response_builder", return_value=builder), \
             patch("scripts.worker_runtime_evidence.worker_final_response", return_value="validated") as validate:
            finalizer = recovery._rejected_submission_finalizer(packet, role, ledger)
            self.assertEqual(finalizer, builder.with_name("finalize_work_record.py"))
            self.assertEqual(validate.call_args.kwargs["turn_id"], "new-turn")
            proof["dispatch_file"] = trace["spawn"]["dispatch_file"]
            with self.assertRaisesRegex(ValueError, "terminal_worker_submission_unverified"):
                recovery._rejected_submission_finalizer(packet, role, ledger)

    def test_reopens_merge_failure_only_for_current_registered_followup(self):
        role, worker, thread = "reviewer", "review", "child"
        trace_path = self.root / "recollected.json"
        self.write(trace_path.name, {"audit": {"status": "passed", "errors": []}, "last_dispatch_at": self.new_time})
        packet = {"runtime_audits": [{"Worker": worker, "Trace path": str(trace_path), "Provider handle": self.handle,
                                      "Thread ID": thread, "Last dispatch at": self.new_time}], "activation_repairs": {role: {}}}
        bindings = {"worker_contracts": {role: {"worker": worker}}}
        ledger = {"thread_mappings": {self.handle: thread}, "events": [
            {"Provider handle": self.handle, "Operation": "followup_task", "Last dispatch at": self.new_time}]}
        reason = "reviewer_recollection_merge_blocked:provider_binding_not_delivered"
        self.assertEqual(recovery.terminal_handoff_recovery_reason([reason]), reason)
        self.assertEqual(recovery.terminal_handoff_recovery_reason([reason + ":other"]), "")
        with patch("scripts.runtime_checks._followup_after_completed_repair", return_value=True) as repaired, \
             patch("scripts.runtime_checks.trace_errors", return_value=[]), \
             patch("scripts.runtime_checks.trace_identity_errors", return_value=[]):
            recovery._verify_registered_binding(self.root.resolve(), packet, bindings, ledger, role)
            repaired.return_value = False
            with self.assertRaisesRegex(ValueError, "terminal_registered_binding_unverified"):
                recovery._verify_registered_binding(self.root.resolve(), packet, bindings, ledger, role)
            repaired.return_value = True
            ledger["events"].append({"Provider handle": self.handle, "Operation": "followup_task",
                                     "Last dispatch at": "2026-12-29T22:00:00Z"})
            with self.assertRaisesRegex(ValueError, "terminal_registered_binding_unverified"):
                recovery._verify_registered_binding(self.root.resolve(), packet, bindings, ledger, role)

    def test_planned_outcome_recovery_requires_the_recorded_failed_stage_and_packet(self):
        reason = "complete solution required outcome remains planned in row 1"
        workflow_failure = "delivery staging failed: " + reason
        parent = self.root / "parent.jsonl"
        package = self.root / "package" / "scripts"
        packet_path = (self.root / "finalization_packet.json").resolve()
        packet = self.read(packet_path.name)
        packet["identity"].update({"Title": "Delivery – local evidence",
                                   "Framework commit / status": "test / Clean", "Plugin package / version": "test / 1"})
        self.write("snapshot.json", packet)
        packet_path.write_text(json.dumps(packet, ensure_ascii=False) + "\n")
        bindings = self.read("role_bindings.json")
        bindings.update(run_id="ITEM-1", framework_package={"root": str(package.parent)},
                        parent_context={"provider_session": str(parent), "parent_thread_id": "parent", "turn_id": "turn"})
        self.write("role_bindings.json", bindings)
        failure = self.read("finalization_failure.json")
        failure.update(errors=[workflow_failure], observed_at=self.new_time,
                       snapshot_sha256=recovery.digest(self.root / "snapshot.json"), packet_sha256=recovery.digest(packet_path))
        self.write("finalization_failure.json", failure)
        ledger = self.read("runtime_dispatches.json")
        ledger["timing"] = {"open_worker_intervals": 0}
        self.write("runtime_dispatches.json", ledger)
        rows = [{"type": "session_meta", "payload": {"id": "parent"}},
                {"type": "turn_context", "payload": {"turn_id": "turn"}}]

        def failed_command(tool, at, arguments, output=""):
            command = shlex.join(["python3", str(package / tool), "--packet", str(packet_path), *arguments])
            return {"type": "event_msg", "timestamp": at, "payload": {"type": "item_completed",
                "item": {"type": "CommandExecution", "command": ["bash", "-lc", command], "status": "failed",
                         "exit_code": 2, "aggregated_output": output}}}

        rows += [failed_command("stage_documenter_packet.py", "2026-11-02T19:59:58Z",
                                ["--coordinator-model-effort", "fixture", "--prompt-conformance", "pass",
                                 "--engineering-outcome", "solved"], json.dumps({"status": "blocked", "reason": reason})),
                 failed_command("finalize_work_record.py", "2026-11-02T20:00:01Z",
                                ["--workflow-failure", workflow_failure])]
        parent.write_text("".join(json.dumps(row) + "\n" for row in rows))
        observations = self.read("runtime_closure.json")["terminal_observations"]
        with patch.object(recovery, "_verify_planned_outcome_staging") as verify, \
             patch("scripts.worker_runtime_evidence._native_terminal_observations", return_value=observations):
            self.assertEqual(recovery.terminal_handoff_recovery(self.root)["terminal_at"], "2026-11-02T20:00:01Z")
            self.assertEqual(verify.call_args.args[-1], [reason])
            rows[-2]["payload"]["item"]["aggregated_output"] = json.dumps({"status": "blocked", "reason": "unrelated"})
            parent.write_text("".join(json.dumps(row) + "\n" for row in rows))
            with self.assertRaisesRegex(ValueError, "accepted_artifact_failure_unverified"):
                recovery.terminal_handoff_recovery(self.root)

    def test_authorizes_only_terminal_bound_accepted_result_once(self):
        grant = self.authorize()
        self.assertEqual(grant["handle"], self.handle)
        packet = self.read("finalization_packet.json")
        packet["accepted_result_refreshes"] = {self.role: grant}
        self.write("finalization_packet.json", packet)
        with self.assertRaisesRegex(ValueError, "limit_reached"):
            self.authorize()

    def test_rejects_changed_failure_snapshot_result_trace_and_status(self):
        cases = [("finalization_failure.json", lambda p: p.write_text("{}")),
                 ("snapshot.json", lambda p: p.write_text("{}")),
                 ("result.json", lambda p: p.write_text("{}")),
                 ("trace.json", lambda p: p.write_text("{}")),
                 ("runtime_closure.json", lambda p: p.write_text('{"terminal_observations": []}'))]
        for name, mutate in cases:
            with self.subTest(name=name):
                path = self.root / name
                original = path.read_bytes()
                mutate(path)
                with self.assertRaises(ValueError):
                    self.authorize()
                path.write_bytes(original)

    def test_rejects_wrong_role_handle_or_nonterminal_state(self):
        for role, handle, status in [("implementer", self.handle, "idle"),
                                      (self.role, "/root/other", "idle"),
                                      (self.role, self.handle, "running")]:
            with self.subTest(role=role, handle=handle, status=status), self.assertRaises(ValueError):
                recovery.authorize(self.root, role, handle, status)

    def test_rejects_missing_or_changed_attestation_and_changed_result(self):
        grant = self.authorize()
        content = "guarded assignment"
        grant["dispatch_sha256"] = hashlib.sha256(content.encode()).hexdigest()
        packet = self.read("finalization_packet.json")
        packet["accepted_result_refreshes"] = {self.role: grant}
        self.write("finalization_packet.json", packet)
        self.write("new.json", self.read("staged.json"))
        (self.root / "new.md").write_text("Accepted evidence")
        response = {"run_id": "ITEM-1", "thread_id": "child", "spawn": {"provider_handle": self.handle},
                    "last_dispatch_at": "2026-11-02T21:00:00Z", "result_artifact": {
                        "path": str(self.root / "new.json"), "output_path": str(self.root / "new.md")}}
        with patch("scripts.runtime_checks._verified_dispatch_content", return_value=content):
            with self.assertRaisesRegex(ValueError, "unattested"):
                recovery.verify_response(self.root, self.role, response)
            (self.root / "new.md").write_text("Accepted evidence\n\n" + recovery.ATTESTATION)
            recovery.verify_response(self.root, self.role, response)
            # The collector may safely revalidate after the merger publishes the attested output.
            (self.root / "output.md").write_text((self.root / "new.md").read_text())
            recovery.verify_response(self.root, self.role, response)
            self.write("new.json", {"run_id": "ITEM-1", "changed": True})
            with self.assertRaisesRegex(ValueError, "unattested"):
                recovery.verify_response(self.root, self.role, response)
        with patch("scripts.runtime_checks._verified_dispatch_content", return_value="changed"):
            with self.assertRaisesRegex(ValueError, "dispatch_mismatch"):
                recovery.verify_response(self.root, self.role, response)


if __name__ == "__main__":
    unittest.main()
