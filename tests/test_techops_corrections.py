"""Regressions for native status reads and TechOps blocked publication."""

import copy
import hashlib
import json
import io
import os
import subprocess
from contextlib import redirect_stdout
from unittest.mock import patch
import sys
import tempfile
import unittest
from pathlib import Path

from scripts import finalize_work_record as finalizer
from scripts import validate_worker_runtime as runtime
from scripts import prepare_run as prepare
from scripts import planning_contracts
from tests.worker_response_support import stage_worker_response


class TechOpsCorrections(unittest.TestCase):
    def test_recovery_preserves_first_planning_archive_only_when_plan_is_unchanged(self):
        with tempfile.TemporaryDirectory() as directory:
            root = Path(directory).resolve()
            archive = root / "runs" / "planning-run"
            archive.mkdir(parents=True)
            plan = archive / "implementation_plan.md"
            plan.write_text("Approved plan")
            digest = hashlib.sha256(plan.read_bytes()).hexdigest()
            planning = {"identity": {"Run ID": "planning-run", "Lifecycle": "planning",
                        "State": "ready_for_implementation", "Workflow outcome": "completed"},
                        "worker_results": [{"Worker": "issue-evidence"}], "claims": [{"Claim ID": "CL-1"}]}
            packet = archive / "finalization_packet.json"
            packet.write_text(json.dumps(planning))
            (archive / "archive_manifest.json").write_text(json.dumps({"run_id": "planning-run", "files": [
                {"path": "finalization_packet.json", "snapshot": packet.name, "sha256": hashlib.sha256(packet.read_bytes()).hexdigest()},
                {"path": "implementation_plan.md", "snapshot": plan.name, "sha256": digest}]}))
            prior = {"reentry": {"Prior run ID": "planning-run", "Prior artifacts": str(archive),
                "Approved plan SHA256": digest, "Approval reference": "approved"}, "claims": [{"Claim ID": "CL-1"}]}
            self.assertEqual(prepare._verified_recovery_planning(root, prior), planning)
            plan.write_text("Changed")
            with self.assertRaisesRegex(ValueError, "prior_archive_invalid"):
                prepare._verified_recovery_planning(root, prior)

    def test_recovery_follows_unchanged_plan_across_separately_approved_reentries(self):
        with tempfile.TemporaryDirectory() as directory:
            root = Path(directory).resolve()
            plan_archive = root / "runs" / "planning"
            delivery_archive = root / "runs" / "delivery"
            plan_archive.mkdir(parents=True)
            delivery_archive.mkdir(parents=True)
            plan = plan_archive / "implementation_plan.md"
            plan.write_text("Approved plan")
            digest = hashlib.sha256(plan.read_bytes()).hexdigest()
            planning = {"identity": {"Run ID": "planning", "Lifecycle": "planning",
                        "State": "ready_for_implementation", "Workflow outcome": "completed"},
                        "worker_results": [{"Worker": "context"}], "claims": [{"Claim ID": "CL-1"}]}
            first = {"identity": {"Run ID": "delivery", "Lifecycle": "remediation"}, "worker_results": [],
                     "reentry": {"Prior run ID": "planning", "Prior artifacts": str(plan_archive),
                                 "Approved plan SHA256": digest, "Approval reference": "First approval"}}
            def archive(path, run_id, packet, with_plan=False):
                packet_path = path / "finalization_packet.json"
                packet_path.write_text(json.dumps(packet))
                files = [{"path": packet_path.name, "snapshot": packet_path.name,
                          "sha256": hashlib.sha256(packet_path.read_bytes()).hexdigest()}]
                if with_plan:
                    files.append({"path": plan.name, "snapshot": plan.name, "sha256": digest})
                (path / "archive_manifest.json").write_text(json.dumps({"run_id": run_id, "files": files}))
            archive(plan_archive, "planning", planning, True)
            archive(delivery_archive, "delivery", first)
            prior = {"reentry": {"Prior run ID": "delivery", "Prior artifacts": str(delivery_archive),
                                 "Approved plan SHA256": digest, "Approval reference": "Second approval"},
                     "claims": planning["claims"]}
            self.assertEqual(prepare._verified_recovery_planning(root, prior), planning)
            first["reentry"]["Approval reference"] = ""
            archive(delivery_archive, "delivery", first)
            with self.assertRaisesRegex(ValueError, "prior_archive_invalid"):
                prepare._verified_recovery_planning(root, prior)

    def test_reviewed_checkout_recovery_rejects_changed_or_unreviewed_files(self):
        from scripts.review_evidence import delivery_evidence_fixture, PLAN_FIXTURE
        with tempfile.TemporaryDirectory() as directory:
            root = Path(directory).resolve()
            repository, review, _ = delivery_evidence_fixture(root)
            (root / "role_bindings.json").write_text(json.dumps({"source_checkout": str(repository)}))
            (root / "code_review.md").write_text(review)
            (root / "implementation_plan.md").write_text(PLAN_FIXTURE)
            trace = root / "review.trace.json"
            trace.write_text(json.dumps({"result_artifact": {"output_sha256": hashlib.sha256(review.encode()).hexdigest()}}))
            prior = {"identity": {"Run ID": "run"}, "runtime_audits": [{"Worker": "review", "Trace path": str(trace)}]}
            result = prepare._recover_reviewed_checkout_candidate(root, prior, repository)
            self.assertEqual(set(result["files"]), {"asset.py"})
            self.assertTrue(result["source_already_present"])
            (repository / "unreviewed.txt").write_text("unreviewed")
            with self.assertRaisesRegex(ValueError, "candidate_changed_paths_mismatch"):
                prepare._recover_reviewed_checkout_candidate(root, prior, repository)
            (repository / "unreviewed.txt").unlink()
            (repository / "asset.py").write_text("changed after review")
            with self.assertRaisesRegex(ValueError, "candidate_review_fingerprint_invalid"):
                prepare._recover_reviewed_checkout_candidate(root, prior, repository)

    def test_undispatched_tester_recovery_requires_exact_receipts_and_no_new_worker(self):
        with tempfile.TemporaryDirectory() as directory:
            root = Path(directory).resolve()
            dispatch = root / "recovery.txt"
            dispatch.write_text("guarded assignment")
            digest = hashlib.sha256(dispatch.read_bytes()).hexdigest()
            receipt = {"sha256": "rejected", "Provider handle": "/root/tester", "Last dispatch at": "2026-11-02T20:00:00Z"}
            prior = {"identity": {"Run ID": "run"}, "runtime_audits": [
                {"Worker": "implement", "Provider handle": "/root/implement"},
                {"Worker": "review", "Provider handle": "/root/review"}],
                "activation_repairs": {"tester": {"Attempt": 1, "Rejected trace SHA256": "rejected",
                    "Provider handle": "/root/tester", "Last dispatch at": receipt["Last dispatch at"],
                    "Corrected dispatch SHA256": digest}}}
            ledger = {"rejected_results": {"tester": receipt}, "thread_mappings": {
                "/root/implement": "i", "/root/review": "r", "/root/tester": "t"},
                "events": [{"Provider handle": "/root/tester", "Last dispatch at": receipt["Last dispatch at"]}]}
            (root / "activation_receipts.json").write_text(json.dumps({dispatch.name: {
                "sha256": digest, "agent": "tester", "run_id": "run"}}))
            errors = ["tester result rejected; replacement not dispatched"]
            with patch.object(runtime, "_defer_downstream_rejection", return_value=True):
                self.assertTrue(prepare._undispatched_tester_recovery(root, prior, ledger, errors))
                changes = []
                extra = copy.deepcopy(ledger); extra["thread_mappings"]["/root/replacement"] = "new"; changes.append(extra)
                extra = copy.deepcopy(ledger); extra["failed_dispatches"] = [{"Provider handle": "/root/other"}]; changes.append(extra)
                extra = copy.deepcopy(ledger); extra["events"].append({"Provider handle": "/root/tester", "Last dispatch at": "2026-11-02T20:01:00Z"}); changes.append(extra)
                for changed in changes:
                    self.assertFalse(prepare._undispatched_tester_recovery(root, prior, changed, errors))
                self.assertFalse(prepare._undispatched_tester_recovery(root, prior, ledger, ["unrelated failure"]))
                dispatch.write_text("changed")
                self.assertFalse(prepare._undispatched_tester_recovery(root, prior, ledger, errors))

    def test_prepared_planning_contracts_explain_and_validate_role_specific_results(self):
        with tempfile.TemporaryDirectory() as directory:
            run = prepare.prepare_run(Path(directory), "FIELDS-1", "techops_issue_remediation", None, False)
            bindings = json.loads(Path(run["role_binding_manifest"]).read_text())
            packets = json.loads(Path(run["activation_packet_bundle"]["path"]).read_text())["packets"]
            self.assertEqual(packets["current_state_investigator"]["provider_tool_mapping"]["runtime_observe"],
                             bindings["provider_tool_mapping"]["runtime_observe"])
            for role, fields in {
                "current_state_investigator": ("result.integration_decision",),
                "dependency_analyst": ("result.reproduction",),
                "solution_architect": ("result.techops_checks", "result.plan_readiness", "result.implementation_plan_action"),
            }.items():
                with self.subTest(role=role):
                    contract = bindings["worker_contracts"][role]
                    self.assertTrue(Path(contract["response_builder"]).is_file())
                    for field in fields:
                        self.assertIn(field, contract["result_instructions"])
                    self.assertIn(f"--agent {role} --response-stdin", contract["result_instructions"])
                    self.assertIn(run["finalization_packet"], contract["result_instructions"])

    def test_post_delivery_context_recovery_requires_verified_failure_and_unchanged_evidence(self):
        with tempfile.TemporaryDirectory() as directory:
            root = Path(directory).resolve()
            plan = root / "implementation_plan.md"
            plan.write_text("approved")
            prior = {"identity": {"Run ID": "run", "Lifecycle": "remediation"},
                "reentry": {"Approval reference": "approved", "Approved plan": str(plan),
                            "Approved plan SHA256": hashlib.sha256(plan.read_bytes()).hexdigest()},
                "worker_results": [{"Worker": "implement", "Outcome": "complete"},
                                   {"Worker": "review", "Outcome": "complete"},
                                   {"Worker": "validate", "Outcome": "blocked"}]}
            data = json.dumps(prior).encode()
            snapshot = root / "snapshot.json"
            snapshot.write_bytes(data)
            digest = hashlib.sha256(data).hexdigest()
            failure = {"status": "failed", "stage": "workflow", "reported_by": "Coordinator",
                "runtime_closure": "terminal", "run_id": "run", "packet_snapshot": str(snapshot),
                "snapshot_sha256": digest, "packet_sha256": digest,
                "errors": ["final work record blocked: parent context is nonconformant: memory_path"]}
            failure_path = root / "finalization_failure.json"
            failure_path.write_text(json.dumps(failure))
            (root / "role_bindings.json").write_text(json.dumps({"parent_context": {
                "provider_session": "session", "input_paths": [], "parent_thread_id": "parent", "turn_id": "turn"},
                "runtime_evidence": {}}))
            ledger_path = root / "runtime_dispatches.json"
            ledger = {"thread_mappings": {"/root/worker": "worker"}, "timing": {"open_worker_intervals": 0}}
            ledger_path.write_text(json.dumps(ledger))
            observations = [{"Provider handle": "/root/worker"}]
            closure = {"terminal_observations": observations}
            context = {"status": "rejected", "errors": ["forbidden_context_reference:memory_path"], "turn_id": "turn"}
            candidate, planning = {"status": "unaccepted"}, {"claims": ["retained"]}
            with patch("scripts.provider_runtime.parent_context_audit", return_value=context) as audit, \
                 patch.object(planning_contracts, "terminal_closure_dispatch_errors", return_value=[]), \
                 patch.object(planning_contracts, "_worker_runtime_audit_errors", return_value=[]) as worker_audit, \
                 patch("scripts.merge_techops_result.merged_result_errors", return_value=[]), \
                 patch("scripts.worker_runtime_evidence.dispatch_audit_errors", return_value=[]), \
                 patch("scripts.worker_runtime_evidence._native_terminal_observations", return_value=observations), \
                 patch.object(prepare, "_recover_current_accepted_candidate", return_value=candidate), \
                 patch.object(prepare, "_verified_recovery_planning", return_value=planning):
                self.assertEqual(prepare._recover_post_delivery_context_failure(root, prior, closure, root), (candidate, planning))
                reviewed = copy.deepcopy(prior)
                reviewed["worker_results"].pop()
                reviewed_bytes = json.dumps(reviewed).encode()
                snapshot.write_bytes(reviewed_bytes)
                reviewed_hash = hashlib.sha256(reviewed_bytes).hexdigest()
                failure.update(snapshot_sha256=reviewed_hash, packet_sha256=reviewed_hash,
                    errors=["correction_blocked:parent_context_nonconformant:forbidden_context_reference:memory_path"])
                failure_path.write_text(json.dumps(failure))
                self.assertEqual(prepare._recover_post_delivery_context_failure(root, reviewed, closure, root), (candidate, planning))
                failure["errors"] = ["tester result rejected before replacement was dispatched"]
                failure_path.write_text(json.dumps(failure))
                ledger["rejected_results"] = {"tester": {}}
                ledger_path.write_text(json.dumps(ledger))
                audit.return_value = {"status": "passed", "errors": [], "turn_id": "turn"}
                with patch.object(prepare, "_undispatched_tester_recovery", return_value=True), \
                     patch.object(runtime, "_defer_downstream_rejection", return_value=True), \
                     patch.object(prepare, "_recover_reviewed_checkout_candidate", return_value=candidate):
                    self.assertEqual(prepare._recover_post_delivery_context_failure(root, reviewed, closure, root), (candidate, planning))
                with patch.object(prepare, "_undispatched_tester_recovery", return_value=False):
                    with self.assertRaisesRegex(ValueError, "remediation_recovery_evidence_unverified"):
                        prepare._recover_post_delivery_context_failure(root, reviewed, closure, root)
                ledger.pop("rejected_results")
                ledger_path.write_text(json.dumps(ledger))
                snapshot.write_bytes(data)
                failure.update(snapshot_sha256=digest, packet_sha256=digest,
                    errors=["final work record blocked: parent context is nonconformant: memory_path"])
                failure_path.write_text(json.dumps(failure))
                audit.return_value = {"status": "passed", "errors": [], "turn_id": "turn"}
                with self.assertRaisesRegex(ValueError, "remediation_recovery_evidence_unverified"):
                    prepare._recover_post_delivery_context_failure(root, prior, closure, root)
                failure["errors"] = ["parent_context_nonconformant:parent_tool_arguments_unavailable"]
                failure_path.write_text(json.dumps(failure))
                with patch.object(prepare, "_verified_historical_tester_guard_parser_rejection", return_value=True):
                    self.assertEqual(prepare._recover_post_delivery_context_failure(root, prior, closure, root), (candidate, planning))
                with patch.object(prepare, "_verified_historical_tester_guard_parser_rejection", return_value=False):
                    with self.assertRaisesRegex(ValueError, "remediation_recovery_evidence_unverified"):
                        prepare._recover_post_delivery_context_failure(root, prior, closure, root)
                failure["errors"] = ["final work record blocked: parent context is nonconformant: memory_path"]
                failure_path.write_text(json.dumps(failure))
                audit.return_value = context
                worker_audit.return_value = ["tampered trace"]
                with self.assertRaisesRegex(ValueError, "remediation_recovery_evidence_unverified"):
                    prepare._recover_post_delivery_context_failure(root, prior, closure, root)
                worker_audit.return_value = []
                ledger["rejected_results"] = {"tester": {}}
                ledger_path.write_text(json.dumps(ledger))
                with self.assertRaisesRegex(ValueError, "remediation_recovery_evidence_unverified"):
                    prepare._recover_post_delivery_context_failure(root, prior, closure, root)
                failure.update(runtime_closure="unverified", errors=["parent_unassigned_thread_read:unknown"])
                failure_path.write_text(json.dumps(failure))
                audit.return_value = {"status": "rejected", "errors": ["parent_unassigned_thread_read:unknown"], "turn_id": "turn"}
                with patch.object(runtime, "_defer_downstream_rejection", return_value=True):
                    self.assertEqual(prepare._recover_post_delivery_context_failure(root, prior, closure, root), (candidate, planning))
                with patch.object(runtime, "_defer_downstream_rejection", return_value=False):
                    with self.assertRaisesRegex(ValueError, "remediation_recovery_evidence_unverified"):
                        prepare._recover_post_delivery_context_failure(root, prior, closure, root)
                ledger_path.write_text(json.dumps({"thread_mappings": {"/root/worker": "worker"}, "timing": {"open_worker_intervals": 0}}))
                plan.write_text("changed")
                with self.assertRaisesRegex(ValueError, "remediation_recovery_plan_changed"):
                    prepare._recover_post_delivery_context_failure(root, prior, closure, root)

    def test_historical_parser_rejection_requires_exact_native_guard_evidence(self):
        with tempfile.TemporaryDirectory() as directory:
            root = Path(directory).resolve()
            bundle = root / "worker_activation_packets.json"
            bundle.write_text("bundle")
            digest = hashlib.sha256(bundle.read_bytes()).hexdigest()
            session = root / "session.jsonl"
            guard = "/framework/scripts/validate_worker_runtime.py"
            bindings = {"worker_runtime_guard": guard, "parent_context": {"provider_session": str(session),
                        "parent_thread_id": "parent", "turn_id": "turn"}}
            command = (f"python3 {guard} --activation-packet-bundle {bundle} --expected-agent tester "
                       f"--expected-bundle-sha256 {digest} --assignment {root}/assignment --dispatch-file {root}/dispatch")
            events = [{"type": "session_meta", "payload": {"id": "parent"}},
                      {"type": "turn_context", "payload": {"turn_id": "turn"}},
                      {"type": "event_msg", "payload": {"type": "item_completed", "item": {
                          "type": "CommandExecution", "status": "failed", "exit_code": 2,
                          "command": ["/bin/bash", "-lc", command],
                          "aggregated_output": json.dumps({"status": "blocked", "errors": [
                              "parent_context_nonconformant:parent_tool_arguments_unavailable"]})}}}]
            def verify(rows):
                session.write_text("".join(json.dumps(row) + "\n" for row in rows))
                return prepare._verified_historical_tester_guard_parser_rejection(root, bindings)
            self.assertTrue(verify(events))
            for change in ("thread", "turn", "guard", "role", "hash", "output", "status"):
                rows = copy.deepcopy(events)
                item = rows[2]["payload"]["item"]
                if change == "thread": rows[0]["payload"]["id"] = "other"
                elif change == "turn": rows[1]["payload"]["turn_id"] = "other"
                elif change == "guard": item["command"][2] = command.replace(guard, "/other/guard")
                elif change == "role": item["command"][2] = command.replace("--expected-agent tester", "--expected-agent reviewer")
                elif change == "hash": item["command"][2] = command.replace(digest, "0" * 64)
                elif change == "output": item["aggregated_output"] = '{"status":"blocked","errors":["other"]}'
                else: item["status"] = "completed"
                with self.subTest(change=change): self.assertFalse(verify(rows))
            combined = ["parent_context_nonconformant:forbidden_context_reference:memory_path",
                        "delivery_dependency_not_accepted:tester"]
            rows = copy.deepcopy(events)
            item = rows[2]["payload"]["item"]
            item["command"][2] = command.replace(f" --dispatch-file {root}/dispatch", "")
            item["aggregated_output"] = json.dumps({"status": "blocked", "errors": combined})
            session.write_text("".join(json.dumps(row) + "\n" for row in rows))
            self.assertTrue(prepare._verified_historical_tester_guard_rejection(root, bindings, combined))
            self.assertFalse(prepare._verified_historical_tester_guard_rejection(root, bindings, combined[:1]))

    def test_invalid_techops_goal_provenance_stops_before_creating_run_artifacts(self):
        with tempfile.TemporaryDirectory() as directory:
            root = Path(directory)
            manifest = root / "inputs.json"
            manifest.write_text(json.dumps({"schema_version": 1, "status": "explicit", "inputs": [{
                "Input ID": "RUN-GOAL-001", "Input or artifact": "Requested outcome: implementation_plan",
                "Source or path": "Current user request in this Codex App chat",
                "Authority": "Explicit user outcome", "Classification": "requested outcome",
                "Expected use": "Validate playbook and objective selection", "Status": "Registered",
            }]}))
            with self.assertRaisesRegex(ValueError, "run_goal_provenance_conflict:RUN-GOAL-001"):
                prepare.prepare_run(
                    root, "ECHO-2806", "techops_issue_remediation", None, False,
                    input_manifest=manifest, workflow_objective="implementation_planning",
                    requested_outcome="implementation_plan",
                )
            self.assertFalse((root / ".thoughts" / "ECHO-2806").exists())

    def test_owner_can_repair_references_without_rewriting_accepted_findings(self):
        from scripts.merge_techops_result import validated_result
        with tempfile.TemporaryDirectory() as directory:
            run = prepare.prepare_run(Path(directory), "LINK-1", "techops_issue_remediation", None, False)
            packet = json.loads(Path(run["finalization_packet"]).read_text())
            bindings = json.loads(Path(run["role_binding_manifest"]).read_text())
            template = json.loads((prepare.ROOT / "templates/finalization_packet.json").read_text())
            result = {"run_id": packet["identity"]["Run ID"], "worker_result": {
                **dict.fromkeys(template["worker_results"][0], "Current evidence"),
                "Worker": "issue-evidence", "Outcome": "complete"},
                "integration_decision": {"decision": "not_required", "reason": "One component", "evidence_refs": "E-ISS-1"}}
            for table, key, identity in (("evidence", "Evidence ID", "E-ISS-1"),
                                         ("claims", "Claim ID", "CL-ISS-1"),
                                         ("decisions", "Decision ID", "DE-ISS-1"),
                                         ("actions", "Action ID", "A-ISS-1")):
                result[table] = [{**dict.fromkeys(template[table][0], "Observed"), key: identity}]
            for table, field, reference in (("claims", "Evidence refs", "E-ISS-1"),
                                             ("decisions", "Claim refs", "CL-ISS-1"),
                                             ("actions", "Decision ref", "DE-ISS-1")):
                result[table][0][field] = reference
            for table, key in (("evidence", "Evidence ID"), ("claims", "Claim ID"),
                               ("decisions", "Decision ID")):
                second = {**result[table][0], key: result[table][0][key].replace("-1", "-2")}
                result[table].append(second)
            packet = validated_result(packet, result, bindings, "current_state_investigator")
            revised_result = copy.deepcopy(result)
            for table in ("evidence", "claims", "decisions", "actions"):
                revised_result[table][0]["Status"] = "superseded"
            revised = validated_result(packet, revised_result, bindings, "current_state_investigator")
            for table in ("evidence", "claims", "decisions", "actions"):
                self.assertEqual(revised[table][0]["Status"], "superseded")
                self.assertEqual({k: v for k, v in revised[table][0].items() if k != "Status"},
                                 {k: v for k, v in packet[table][0].items() if k != "Status"})
            for table, field, key in (("claims", "Evidence refs", "Claim ID"),
                                      ("decisions", "Claim refs", "Decision ID"),
                                      ("actions", "Decision ref", "Action ID")):
                with self.subTest(table=table):
                    corrected = copy.deepcopy(result)
                    corrected[table][0][field] = corrected[table][0][field].replace("-1", "-2")
                    revised = validated_result(packet, corrected, bindings, "current_state_investigator")
                    row = next(r for r in revised[table] if r[key] == corrected[table][0][key])
                    self.assertEqual(row[field], corrected[table][0][field])
                    other = next(k for k in corrected[table][0] if k not in {key, field})
                    corrected[table][0][other] = "Rewritten finding"
                    with self.assertRaisesRegex(ValueError, "worker_result_row_conflict"):
                        validated_result(packet, corrected, bindings, "current_state_investigator")
                    corrected = copy.deepcopy(result)
                    corrected[table][0][key] = corrected[table][0][key].replace("-ISS-", "-FD-")
                    with self.assertRaisesRegex(ValueError, "worker_result_row_invalid"):
                        validated_result(packet, corrected, bindings, "current_state_investigator")

    def test_claim_evidence_refs_cannot_use_input_ids(self):
        from scripts.merge_techops_result import validated_result
        with tempfile.TemporaryDirectory() as directory:
            run = prepare.prepare_run(Path(directory), "REF-1", "techops_issue_remediation", None, False)
            packet = json.loads(Path(run["finalization_packet"]).read_text())
            bindings = json.loads(Path(run["role_binding_manifest"]).read_text())
            template = json.loads((prepare.ROOT / "templates/finalization_packet.json").read_text())
            result = {"run_id": packet["identity"]["Run ID"], "worker_result": {
                **dict.fromkeys(template["worker_results"][0], "Current evidence"),
                "Worker": "issue-evidence", "Outcome": "complete"}, "claims": [{
                    **dict.fromkeys(template["claims"][0], "Observed"),
                    "Claim ID": "CL-ISS-1", "Evidence refs": "CL-ISS-1"}]}
            result["claims"][0]["Evidence refs"] = "IN-001"
            with self.assertRaisesRegex(ValueError, "worker_result_reference_type_invalid"):
                validated_result(packet, result, bindings, "current_state_investigator")

    def test_analytical_references_must_use_the_correct_record_type(self):
        from scripts.merge_techops_result import validated_result
        with tempfile.TemporaryDirectory() as directory:
            run = prepare.prepare_run(Path(directory), "REF-2", "techops_issue_remediation", None, False)
            packet = json.loads(Path(run["finalization_packet"]).read_text())
            bindings = json.loads(Path(run["role_binding_manifest"]).read_text())
            self.assertIn("Claims Evidence refs accepts only E-* evidence IDs",
                          bindings["worker_contracts"]["current_state_investigator"]["result_instructions"])
            template = json.loads((prepare.ROOT / "templates/finalization_packet.json").read_text())
            result = {"run_id": packet["identity"]["Run ID"], "worker_result": {
                **dict.fromkeys(template["worker_results"][0], "Current evidence"),
                "Worker": "issue-evidence", "Outcome": "complete"}}
            result["integration_decision"] = {"decision": "not_required", "reason": "One component", "evidence_refs": "E-ISS-1"}
            rows = {}
            for table, key, identity in (("evidence", "Evidence ID", "E-ISS-1"),
                                         ("claims", "Claim ID", "CL-ISS-1"),
                                         ("decisions", "Decision ID", "DE-ISS-1"),
                                         ("actions", "Action ID", "A-ISS-1")):
                rows[table] = {**dict.fromkeys(template[table][0], "Observed"), key: identity}
                result[table] = [rows[table]]
            rows["claims"]["Evidence refs"] = "E-ISS-1"
            rows["decisions"]["Claim refs"] = "CL-ISS-1"
            rows["actions"]["Decision ref"] = "DE-ISS-1"
            with self.subTest(kind="valid"):
                validated_result(packet, result, bindings, "current_state_investigator")
            for table, field, invalid in (("claims", "Evidence refs", "CL-ISS-1"),
                                          ("decisions", "Claim refs", "DE-ISS-1"),
                                          ("actions", "Decision ref", "A-ISS-1")):
                with self.subTest(field=field):
                    rows[table][field] = invalid
                    with self.assertRaises(ValueError) as raised:
                        validated_result(packet, result, bindings, "current_state_investigator")
                    target = {"claims": "evidence", "decisions": "claims", "actions": "decisions"}[table]
                    identity = rows[table][{"claims": "Claim ID", "decisions": "Decision ID",
                                            "actions": "Action ID"}[table]]
                    self.assertIn(
                        f"worker_result_reference_type_invalid:{table}:{identity}:{field}:{invalid}:expected_{target}_id",
                        str(raised.exception))
                    rows[table][field] = {"claims": "E-ISS-1", "decisions": "CL-ISS-1",
                                          "actions": "DE-ISS-1"}[table]

            result["decisions"].append({**rows["decisions"], "Decision ID": "DE-ISS-2"})
            for references in ("", "DE-ISS-1 DE-ISS-2"):
                with self.subTest(action_decisions=references):
                    rows["actions"]["Decision ref"] = references
                    with self.assertRaisesRegex(ValueError, "worker_result_action_requires_one_decision:A-ISS-1"):
                        validated_result(packet, result, bindings, "current_state_investigator")

    def test_normalization_preserves_user_evidence_and_its_reasoning_links(self):
        evidence = [{"Evidence ID": f"E-SCOPE-{index}", "Source": source,
                     "Summary": "User-reported behavior or authoritative scope", "Status": "supplied"}
                    for index, source in enumerate(("Current user decision", "Current user clarification",
                                                    "User request: reported failure", "Clean-run constraint"), 1)]
        packet = {"evidence": copy.deepcopy(evidence),
                  "claims": [{"Claim ID": "CL-SCOPE-1", "Evidence refs": "E-SCOPE-1 E-SCOPE-2 E-SCOPE-3"}]}
        original = copy.deepcopy(packet)
        finalizer._normalize_packet(packet, {"runtime_closure": []})
        self.assertEqual(packet["evidence"], evidence)
        self.assertEqual(packet["claims"], original["claims"])

    def test_merger_rejects_edits_after_result_audit(self):
        from scripts.merge_techops_result import merge_result
        with tempfile.TemporaryDirectory() as directory:
            root = Path(directory)
            inputs = root / "inputs.json"
            inputs.write_text(json.dumps({"inputs": [{"Input ID": "IN-001", "Input or artifact": "Current issue",
                "Source or path": "User", "Authority": "User", "Status": "Verified"}]}))
            run = prepare.prepare_run(root, "HASH-1", "techops_issue_remediation", None, False, input_manifest=inputs)
            packet_path = Path(run["finalization_packet"])
            packet = json.loads(packet_path.read_text())
            template = json.loads((prepare.ROOT / "templates/finalization_packet.json").read_text())
            result = {"run_id": packet["identity"]["Run ID"], "worker_result": {
                **dict.fromkeys(template["worker_results"][0], "Current evidence"),
                "Worker": "issue-evidence", "Outcome": "complete"}, "evidence": [
                    {**dict.fromkeys(template["evidence"][0], "Observed"), "Evidence ID": "E-ISS-1"}],
                "integration_decision": {"decision": "not_required", "reason": "One component", "evidence_refs": "E-ISS-1"}}
            trace, exported = stage_worker_response(run, "current_state_investigator", result)
            source = Path(exported["result_artifact"]["path"])
            merge_result(packet_path, "current_state_investigator", trace=trace)
            before = packet_path.read_bytes()
            result["worker_result"]["Confidence"] = "Coordinator rewrite"
            source.write_text(json.dumps(result))
            with self.assertRaisesRegex(ValueError, "worker_result_artifact_changed"):
                merge_result(packet_path, "current_state_investigator", trace=trace)
            self.assertEqual(packet_path.read_bytes(), before)
            packet["runtime_audits"] = []
            packet_path.write_text(json.dumps(packet))
            Path(run["runtime_evidence"]["ledger"]).write_text("{}")
            before = packet_path.read_bytes()
            with self.assertRaisesRegex(ValueError, "worker_result_trace_required"):
                merge_result(packet_path, "current_state_investigator")
            self.assertEqual(packet_path.read_bytes(), before)

    def test_merger_accepts_execution_repository_relative_trace_path(self):
        from scripts.merge_techops_result import merge_result
        with tempfile.TemporaryDirectory() as directory:
            root = Path(directory)
            inputs = root / "inputs.json"
            inputs.write_text(json.dumps({"inputs": [{"Input ID": "IN-001", "Input or artifact": "Current issue",
                "Source or path": "User", "Authority": "User", "Status": "Verified"}]}))
            run = prepare.prepare_run(root, "TRACE-PATH-1", "techops_issue_remediation", None, False,
                                      input_manifest=inputs)
            packet_path = Path(run["finalization_packet"])
            packet = json.loads(packet_path.read_text())
            template = json.loads((prepare.ROOT / "templates/finalization_packet.json").read_text())
            result = {"run_id": packet["identity"]["Run ID"], "worker_result": {
                **dict.fromkeys(template["worker_results"][0], "Current evidence"),
                "Worker": "issue-evidence", "Outcome": "complete"}, "evidence": [
                    {**dict.fromkeys(template["evidence"][0], "Observed"), "Evidence ID": "E-ISS-1"}],
                "integration_decision": {"decision": "not_required", "reason": "One component", "evidence_refs": "E-ISS-1"}}
            trace_path, _ = stage_worker_response(run, "current_state_investigator", result)
            repository_relative_trace = trace_path.resolve().relative_to(root.resolve())
            previous_cwd = Path.cwd()
            try:
                os.chdir(root)
                merge_result(packet_path, "current_state_investigator", trace=repository_relative_trace)
            finally:
                os.chdir(previous_cwd)

            packet = json.loads(packet_path.read_text())
            self.assertIn("issue-evidence", {row["Worker"] for row in packet["runtime_audits"]})

    def test_techops_worker_row_uses_provider_activation_metadata_without_child_turn_context(self):
        from scripts.merge_techops_result import merge_result

        with tempfile.TemporaryDirectory() as directory:
            root = Path(directory)
            inputs = root / "inputs.json"
            inputs.write_text(json.dumps({"inputs": [{"Input ID": "IN-001", "Input or artifact": "Current issue",
                "Source or path": "User", "Authority": "User", "Status": "Verified"}]}))
            run = prepare.prepare_run(root, "HASH-METADATA", "techops_issue_remediation", None, False,
                                      input_manifest=inputs)
            binding = run["bindings"]["current_state_investigator"]
            observed = f"{binding['model']} / {binding['effort']}"
            packet_path = Path(run["finalization_packet"])
            packet = json.loads(packet_path.read_text())
            template = json.loads((prepare.ROOT / "templates/finalization_packet.json").read_text())
            result = {"run_id": packet["identity"]["Run ID"], "worker_result": {
                **dict.fromkeys(template["worker_results"][0], "Current evidence"),
                "Worker": "issue-evidence", "Outcome": "complete",
                "Actual model/effort": observed}, "evidence": [
                    {**dict.fromkeys(template["evidence"][0], "Observed"), "Evidence ID": "E-ISS-1"}],
                "integration_decision": {"decision": "not_required", "reason": "One component", "evidence_refs": "E-ISS-1"}}
            trace_path, trace = stage_worker_response(run, "current_state_investigator", result,
                                                      include_runtime_configuration=False)
            self.assertIsNone(trace["runtime_configurations"][0]["model"])
            self.assertIsNone(trace["runtime_configurations"][0]["effort"])
            self.assertEqual(trace["activation_metadata"], {"model": binding["model"], "effort": binding["effort"]})
            merge_result(packet_path, "current_state_investigator", trace=trace_path)
            packet = json.loads(packet_path.read_text())
            worker = next(row for row in packet["workers"] if row["Worker"] == "issue-evidence")
            self.assertEqual(worker["Provider-observed model/effort"], observed)

    def test_techops_pre_release_rejects_nonterminal_planning_identity(self):
        packet = {"identity": {"Playbook / version": "playbooks/techops_issue_remediation.md / 0.5.33",
                               "Lifecycle": "planning", "State": "handoff", "Workflow outcome": "incomplete"}}
        with self.assertRaisesRegex(ValueError, "TechOps planning Workflow outcome must be in_progress"):
            finalizer._validate_pre_release_state(packet)
        packet["identity"].update({"State": "ready_for_implementation", "Workflow outcome": "completed"})
        finalizer._validate_pre_release_state(packet)

    def test_packet_cannot_rewrite_accepted_worker_reasoning(self):
        from scripts.merge_techops_result import merged_result_errors
        with tempfile.TemporaryDirectory() as directory:
            root = Path(directory)
            source = root / "failure_path_result.json"
            original = {"claims": [{"Claim ID": "CL-FP-1", "Evidence refs": "E-FP-1", "Claim": "First line\nNext | line"}],
                        "evidence": [], "decisions": [], "actions": []}
            source.write_text(json.dumps(original))
            manifest = {"worker_contracts": {"dependency_analyst": {"result": str(source)}}}
            packet = {**copy.deepcopy(original), "worker_results": [{"Worker": "failure-path", "Outcome": "complete"}]}
            self.assertEqual(merged_result_errors(packet, manifest, root), [])
            rendered = copy.deepcopy(packet)
            rendered["claims"][0]["Claim"] = "First line<br>Next | line"
            self.assertEqual(merged_result_errors(rendered, manifest, root, table_projection=True), [])
            self.assertTrue(merged_result_errors(rendered, manifest, root))
            rendered["claims"][0]["Evidence refs"] += " E-FD-1"
            self.assertTrue(merged_result_errors(rendered, manifest, root, table_projection=True))
            packet["claims"][0]["Evidence refs"] += " E-FD-1"
            self.assertIn("worker_owned_record_changed:failure-path:claims:CL-FP-1",
                          merged_result_errors(packet, manifest, root))
            source.unlink()
            self.assertIn("worker_result_source_missing:failure-path", merged_result_errors(packet, manifest, root))

    def test_failed_techops_handoff_requires_prepared_bounded_continuation(self):
        with tempfile.TemporaryDirectory() as directory:
            repository = Path(directory)
            inputs = repository / "inputs.json"
            inputs.write_text(json.dumps({"inputs": [{"Input ID": "I-001", "Input or artifact": "Issue",
                "Source or path": "User", "Authority": "User", "Status": "Verified"}]}))
            run = prepare.prepare_run(repository, "ISSUE-1", "techops_issue_remediation", None, False,
                                      input_manifest=inputs)
            root = Path(run["artifact_root"])
            packet_path = root / "finalization_packet.json"
            packet = json.loads(packet_path.read_text())
            packet["identity"]["Lifecycle"] = "planning"
            packet_path.write_text(json.dumps(packet))
            failure = root / "finalization_failure.json"
            failure.write_text(json.dumps({"status": "failed", "stage": "workflow", "run_id": run["run_id"]}))
            def errors(run, digest="a" * 64):
                bundle = run["activation_packet_bundle"]
                return runtime.activation_packet_errors(Path(bundle["path"]), "documenter", bundle["sha256"],
                                                        rejected_trace_sha256=digest)
            self.assertIn("worker_activation_requires_planning_recovery", errors(run))
            continued = prepare.prepare_run(repository, "ISSUE-1", "techops_issue_remediation", None, True,
                                            input_manifest=inputs)
            self.assertEqual(continued["run_id"], run["run_id"])
            self.assertNotIn("worker_activation_requires_planning_recovery", errors(continued))
            self.assertIn("techops_pre_handoff_workers_incomplete", errors(continued))
            self.assertIn("worker_activation_requires_planning_recovery", errors(continued, None))
            failure.write_text(json.dumps({"status": "failed", "stage": "workflow", "run_id": "other"}))
            self.assertIn("worker_activation_requires_planning_recovery", errors(continued))
            failure.write_text(json.dumps({"status": "failed", "stage": "workflow", "run_id": run["run_id"],
                                           "attempt_count": 2}))
            with self.assertRaisesRegex(ValueError, "exhausted_attempts"):
                prepare.prepare_run(repository, "ISSUE-1", "techops_issue_remediation", None, True,
                                    input_manifest=inputs)
            self.assertIn("worker_activation_requires_planning_recovery", errors(continued))

    def test_unactivated_remediation_recovery_requires_matching_native_evidence(self):
        with tempfile.TemporaryDirectory() as directory:
            root = Path(directory)
            plan = root / "implementation_plan.md"
            plan.write_text("approved plan")
            reentry = {"Prior run ID": "planning", "Approval reference": "approved",
                       "Approved plan": str(plan.resolve()), "Approved plan SHA256": hashlib.sha256(plan.read_bytes()).hexdigest()}
            packet = {"identity": {"Run ID": "delivery", "Lifecycle": "remediation"}, "reentry": reentry,
                      "workers": [], "worker_results": [], "runtime_audits": []}
            (root / "finalization_packet.json").write_text(json.dumps(packet))
            snapshot = root / "finalization_snapshot.json"
            snapshot.write_text(json.dumps(packet))
            failure = {"status": "failed", "stage": "workflow", "run_id": "delivery",
                       "errors": ["remediation_not_activated"], "runtime_closure": "terminal",
                       "reported_by": "Coordinator", "packet_snapshot": str(snapshot),
                       "snapshot_sha256": hashlib.sha256(snapshot.read_bytes()).hexdigest(),
                       "packet_sha256": hashlib.sha256(snapshot.read_bytes()).hexdigest()}
            failure_path = root / "finalization_failure.json"
            failure_path.write_text(json.dumps(failure))
            ledger = {"events": [], "failed_dispatches": [], "thread_mappings": {}}
            ledger_path = root / "runtime_dispatches.json"
            ledger_path.write_text(json.dumps(ledger))
            closure = {"runtime_closure": [{"Runtime status": "Terminal", "Remaining active handles": "0",
                                            "Completed worker handles": "None dispatched"}]}
            (root / "runtime_closure.json").write_text(json.dumps(closure))
            bindings = {"playbook": "techops_issue_remediation", "run_id": "delivery", "runtime_evidence": {"ledger": "bound"}}
            with patch("scripts.worker_runtime_evidence.dispatch_audit_errors", return_value=[]):
                self.assertEqual(prepare._recover_unactivated_remediation(root, bindings),
                                 (failure_path, failure_path.read_bytes(), (root / "runtime_closure.json").read_bytes()))
                wrapped = ("remediation_not_activated: parent_context_nonconformant:"
                           "forbidden_context_reference:archived_artifact; audit mentioned sentence punctuation")
                failure_path.write_text(json.dumps({**failure, "errors": [wrapped]}))
                self.assertIsNotNone(prepare._recover_unactivated_remediation(root, bindings))
                for invalid in (wrapped + "; delivery_dependency_not_accepted:tester",
                                wrapped.replace("archived_artifact", "archived_artifact_extra")):
                    failure_path.write_text(json.dumps({**failure, "errors": [invalid]}))
                    self.assertIsNone(prepare._recover_unactivated_remediation(root, bindings))
                failure_path.write_text(json.dumps({**failure, "errors": [wrapped]}))
                for changed in ({**ledger, "events": [{"Operation": "spawn_agent"}]},
                                {**ledger, "failed_dispatches": [{}]}, {**ledger, "thread_mappings": {"x": "y"}}):
                    ledger_path.write_text(json.dumps(changed))
                    self.assertIsNone(prepare._recover_unactivated_remediation(root, bindings))
                ledger_path.write_text(json.dumps(ledger))
                plan.write_text("changed plan")
                self.assertIsNone(prepare._recover_unactivated_remediation(root, bindings))
                plan.write_text("approved plan")
                failure_path.write_text(json.dumps({**failure, "errors": ["different_failure"]}))
                self.assertIsNone(prepare._recover_unactivated_remediation(root, bindings))
                failure_path.write_text(json.dumps({**failure, "snapshot_sha256": "bad"}))
                self.assertIsNone(prepare._recover_unactivated_remediation(root, bindings))
                failure_path.write_text(json.dumps({**failure, "attempt_count": 2}))
                self.assertIsNone(prepare._recover_unactivated_remediation(root, bindings))
                failure_path.write_text(json.dumps(failure))
                (root / "runtime_closure.json").write_text(json.dumps({"runtime_closure": [{
                    "Runtime status": "Blocked", "Remaining active handles": "Unknown"}]}))
                self.assertIsNone(prepare._recover_unactivated_remediation(root, bindings))
                (root / "runtime_closure.json").write_text(json.dumps(closure))
                retry_failure = {**failure, "errors": ["worker_activation_requires_planning_recovery"],
                                 "historical_errors": ["remediation_not_activated"]}
                failure_path.write_text(json.dumps(retry_failure))
                self.assertIsNotNone(prepare._recover_unactivated_remediation(root, bindings))
                failure_path.write_text(json.dumps({**retry_failure, "historical_errors": ["other"]}))
                self.assertIsNone(prepare._recover_unactivated_remediation(root, bindings))
            failure_path.write_text(json.dumps(failure))
            with patch("scripts.worker_runtime_evidence.dispatch_audit_errors", return_value=["stale"]):
                with self.assertRaisesRegex(ValueError, "remediation_recovery_evidence_unverified:stale"):
                    prepare._recover_unactivated_remediation(root, bindings)

    def test_failed_delivery_recovery_requires_terminal_workers_and_unchanged_checkout(self):
        with tempfile.TemporaryDirectory() as directory:
            repository = Path(directory).resolve()
            for args in (("init", "-q"), ("config", "user.name", "Fixture"),
                         ("config", "user.email", "fixture@example.invalid")):
                subprocess.run(["git", "-C", str(repository), *args], check=True, capture_output=True)
            (repository / ".gitignore").write_text(".thoughts/\n")
            (repository / "source.txt").write_text("original\n")
            subprocess.run(["git", "-C", str(repository), "add", "."], check=True)
            subprocess.run(["git", "-C", str(repository), "commit", "-qm", "baseline"], check=True)
            revision = subprocess.check_output(["git", "-C", str(repository), "rev-parse", "HEAD"], text=True).strip()
            root = repository / ".thoughts" / "ISSUE-1"
            root.mkdir(parents=True)
            plan = root / "implementation_plan.md"
            plan.write_text("approved plan")
            reentry = {"Prior run ID": "planning", "Approval reference": "approved", "Approved plan": str(plan),
                       "Approved plan SHA256": hashlib.sha256(plan.read_bytes()).hexdigest()}
            packet = {"identity": {"Run ID": "delivery", "Lifecycle": "remediation"}, "reentry": reentry,
                      "workers": [], "worker_results": [], "runtime_audits": [], "repositories": [{
                          "Repository role": "Execution repository", "Resolved path": str(repository),
                          "Full revision": revision}]}
            (root / "finalization_packet.json").write_text(json.dumps(packet))
            snapshot = root / "finalization_snapshot.json"
            snapshot.write_text(json.dumps(packet))
            digest = hashlib.sha256(snapshot.read_bytes()).hexdigest()
            failure = {"status": "failed", "stage": "workflow", "reported_by": "Coordinator", "run_id": "delivery",
                       "errors": ["remediation_not_activated:expected_matching_active_profile_and_in_progress_state"],
                       "runtime_closure": "terminal", "packet_snapshot": str(snapshot),
                       "snapshot_sha256": digest, "packet_sha256": digest}
            (root / "finalization_failure.json").write_text(json.dumps(failure))
            ledger = {"thread_mappings": {"/root/implement": "thread"}, "timing": {"open_worker_intervals": 0}}
            (root / "runtime_dispatches.json").write_text(json.dumps(ledger))
            observations = [{"Provider handle": "/root/implement", "Provider status": "interrupted"}]
            closure = {"terminal_observations": observations}
            with patch("scripts.planning_contracts.terminal_closure_dispatch_errors", return_value=[]), \
                 patch("scripts.worker_runtime_evidence.dispatch_audit_errors", return_value=[]), \
                 patch("scripts.worker_runtime_evidence._native_terminal_observations", return_value=observations):
                self.assertIsNone(prepare._recover_failed_remediation(root, packet, closure))
                (repository / "source.txt").write_text("changed\n")
                with self.assertRaisesRegex(ValueError, "remediation_recovery_checkout_changed"):
                    prepare._recover_failed_remediation(root, packet, closure)
                (repository / "source.txt").write_text("original\n")
                (root / "runtime_dispatches.json").write_text(json.dumps({**ledger, "timing": {"open_worker_intervals": 1}}))
                with self.assertRaisesRegex(ValueError, "remediation_recovery_evidence_unverified"):
                    prepare._recover_failed_remediation(root, packet, closure)

                archive = root / "runs" / "planning"
                archive.mkdir(parents=True)
                reentry["Prior artifacts"] = str(archive)
                saved = json.dumps(packet).encode()
                (archive / "finalization_packet.json").write_bytes(saved)
                (archive / "archive_manifest.json").write_text(json.dumps({"run_id": "planning", "files": [{
                    "path": "finalization_packet.json", "sha256": hashlib.sha256(saved).hexdigest()}]}))
                archive_error = "parent_context_nonconformant:forbidden_context_reference:archived_artifact"
                snapshot.write_text(json.dumps(packet))
                digest = hashlib.sha256(snapshot.read_bytes()).hexdigest()
                (root / "finalization_failure.json").write_text(json.dumps({**failure, "errors": [archive_error],
                    "snapshot_sha256": digest, "packet_sha256": digest}))
                (root / "runtime_dispatches.json").write_text(json.dumps(ledger))
                (root / "role_bindings.json").write_text("{}")
                with self.assertRaisesRegex(ValueError, "remediation_recovery_evidence_unverified"):
                    prepare._recover_failed_remediation(root, packet, closure, source_checkout=repository)
                with patch.object(prepare, "_blocked_before_candidate", return_value=True):
                    self.assertIsNone(prepare._recover_failed_remediation(root, packet, closure, source_checkout=repository))
                    (repository / "source.txt").write_text("partial edit\n")
                    with self.assertRaisesRegex(ValueError, "remediation_recovery_checkout_changed"):
                        prepare._recover_failed_remediation(root, packet, closure, source_checkout=repository)
                    (repository / "source.txt").write_text("original\n")
                packet["runtime_audits"] = [{"Provider handle": "/root/implement"}]
                snapshot.write_text(json.dumps(packet))
                digest = hashlib.sha256(snapshot.read_bytes()).hexdigest()
                failure.update({"errors": ["parent_context_nonconformant:parent_tool_arguments_unavailable"],
                                "snapshot_sha256": digest, "packet_sha256": digest})
                (root / "finalization_failure.json").write_text(json.dumps(failure))
                (root / "runtime_dispatches.json").write_text(json.dumps(ledger))
                (root / "role_bindings.json").write_text(json.dumps({"recovered_candidate": {"source_already_present": True}}))
                candidate = {"status": "unaccepted"}
                with patch.object(prepare, "_recover_preserved_candidate", return_value=candidate):
                    self.assertEqual(prepare._recover_failed_remediation(root, packet, closure, source_checkout=repository), candidate)
                    failure["runtime_closure"] = "unverified"
                    (root / "finalization_failure.json").write_text(json.dumps(failure))
                    self.assertEqual(prepare._recover_failed_remediation(root, packet, closure, source_checkout=repository), candidate)
                    with self.assertRaisesRegex(ValueError, "remediation_recovery_evidence_unverified"):
                        prepare._recover_failed_remediation(root, packet, {"terminal_observations": []}, source_checkout=repository)
                    packet["runtime_audits"][0]["Provider handle"] = "/root/other"
                    with self.assertRaisesRegex(ValueError, "remediation_recovery_evidence_unverified"):
                        prepare._recover_failed_remediation(root, packet, closure, source_checkout=repository)

    def test_terminal_delivery_recovery_preserves_only_proven_planning_evidence(self):
        with tempfile.TemporaryDirectory() as directory:
            root = Path(directory).resolve()
            plan = root / "implementation_plan.md"
            plan.write_text("approved plan")
            archive = root / "runs" / "planning"
            archive.mkdir(parents=True)
            tables = (("claims", "Claim ID"), ("actions", "Action ID"),
                      ("decisions", "Decision ID"), ("evidence", "Evidence ID"))
            planning = {"work_item": {"ID": "ITEM-1"}, "techops_checks": {}, "reproduction": {},
                        "integration_decision": {}, "playbook_selection": {}}
            implementation = {}
            for table, key in tables:
                planning[table] = [{key: "planning-" + table, "value": "preserved"}]
                implementation[table] = [{key: "implementation-" + table, "value": "verified"}]
            archived = json.dumps(planning).encode()
            (archive / "finalization_packet.json").write_bytes(archived)
            (archive / "archive_manifest.json").write_text(json.dumps({"run_id": "planning", "files": [{
                "path": "finalization_packet.json", "snapshot": "finalization_packet.json",
                "sha256": hashlib.sha256(archived).hexdigest()}]}))
            packet = {**copy.deepcopy(planning), "identity": {"Run ID": "delivery", "Lifecycle": "remediation"},
                "reentry": {"Prior run ID": "planning", "Prior artifacts": str(archive),
                            "Approval reference": "approved", "Approved plan": str(plan),
                            "Approved plan SHA256": hashlib.sha256(plan.read_bytes()).hexdigest()},
                "workers": [{"Worker": "implement"}], "worker_results": [{"Worker": "implement", "Outcome": "complete"}]}
            for table, _ in tables:
                packet[table].extend(copy.deepcopy(implementation[table]))
            result_path = root / "implement_result.json"
            result_path.write_text(json.dumps(implementation))
            (root / "role_bindings.json").write_text(json.dumps({"worker_contracts": {
                "implementer": {"result": str(result_path)}}}))
            snapshot = root / "failure_snapshot.json"
            failure_path = root / "finalization_failure.json"
            def save_failure(value):
                snapshot.write_text(json.dumps(value))
                digest = hashlib.sha256(snapshot.read_bytes()).hexdigest()
                failure_path.write_text(json.dumps({"status": "failed", "stage": "workflow", "reported_by": "Coordinator",
                    "runtime_closure": "unverified", "run_id": "delivery", "packet_snapshot": str(snapshot),
                    "snapshot_sha256": digest, "packet_sha256": digest,
                    "errors": ["worker_activation_rejected_result_pending:tester"]}))
            save_failure(packet)
            ledger = {"thread_mappings": {"/root/tester": "id"}, "rejected_results": {"tester": {}},
                      "timing": {"open_worker_intervals": 0}}
            (root / "runtime_dispatches.json").write_text(json.dumps(ledger))
            observations = [{"Provider handle": "/root/tester"}]
            closure = {"terminal_observations": observations}
            candidate = {"status": "unaccepted", "files": {"test.py": "digest"}}
            with patch.object(runtime, "_defer_downstream_rejection", return_value=True), \
                 patch.object(planning_contracts, "terminal_closure_dispatch_errors", return_value=[]), \
                 patch("scripts.worker_runtime_evidence.dispatch_audit_errors", return_value=[]), \
                 patch("scripts.worker_runtime_evidence._native_terminal_observations", return_value=observations), \
                 patch.object(prepare, "_recover_accepted_candidate", return_value=candidate):
                recovered, saved = prepare._recover_terminal_accepted_remediation(root, packet, closure, root)
                self.assertEqual(recovered, candidate)
                self.assertEqual(saved, planning)
                changed = copy.deepcopy(packet)
                changed["claims"][0]["value"] = "tampered"
                save_failure(changed)
                with self.assertRaisesRegex(ValueError, "remediation_recovery_accepted_evidence_changed"):
                    prepare._recover_terminal_accepted_remediation(root, changed, closure, root)
                changed = copy.deepcopy(packet)
                changed["evidence"].append({"Evidence ID": "unowned", "value": "extra"})
                save_failure(changed)
                with self.assertRaisesRegex(ValueError, "remediation_recovery_accepted_evidence_changed"):
                    prepare._recover_terminal_accepted_remediation(root, changed, closure, root)
                save_failure(packet)
                with patch.object(runtime, "_defer_downstream_rejection", return_value=False):
                    with self.assertRaisesRegex(ValueError, "remediation_recovery_evidence_unverified"):
                        prepare._recover_terminal_accepted_remediation(root, packet, closure, root)
                with patch("scripts.worker_runtime_evidence._native_terminal_observations", return_value=[]):
                    with self.assertRaisesRegex(ValueError, "remediation_recovery_evidence_unverified"):
                        prepare._recover_terminal_accepted_remediation(root, packet, closure, root)

    def test_terminal_reviewer_recovery_preserves_planning_and_rejects_tampering(self):
        with tempfile.TemporaryDirectory() as directory:
            root = Path(directory).resolve()
            plan = root / "implementation_plan.md"
            plan.write_text("approved plan")
            digest = hashlib.sha256(plan.read_bytes()).hexdigest()
            archive = root / "runs" / "planning"
            archive.mkdir(parents=True)
            planning = {"identity": {"Run ID": "planning", "Lifecycle": "planning",
                                     "State": "ready_for_implementation", "Workflow outcome": "completed"},
                        "work_item": {"ID": "ITEM-1"}, "techops_checks": {}, "reproduction": {},
                        "integration_decision": {}, "playbook_selection": {}, "worker_results": [],
                        "claims": [{"Claim ID": "CL-1", "value": "verified"}],
                        "actions": [], "decisions": [], "evidence": []}
            data = json.dumps(planning).encode()
            (archive / "finalization_packet.json").write_bytes(data)
            (archive / "implementation_plan.md").write_bytes(plan.read_bytes())
            (archive / "archive_manifest.json").write_text(json.dumps({"run_id": "planning", "files": [
                {"path": "finalization_packet.json", "snapshot": "finalization_packet.json",
                 "sha256": hashlib.sha256(data).hexdigest()},
                {"path": "implementation_plan.md", "snapshot": "implementation_plan.md", "sha256": digest}]}))
            packet = {**copy.deepcopy(planning), "identity": {"Run ID": "delivery", "Lifecycle": "remediation"},
                      "reentry": {"Prior run ID": "planning", "Prior artifacts": str(archive), "Approval reference": "approved",
                                  "Approved plan": str(plan), "Approved plan SHA256": digest},
                      "worker_results": [{"Worker": "implement", "Outcome": "complete"}]}
            trace = {"run_id": "delivery", "worker": "reviewer", "thread_id": "thread", "last_dispatch_at": "time",
                     "spawn": {"provider_handle": "/root/review"},
                     "audit": {"errors": ["worker_fan_in_rejected", "forbidden_context_reference:memory_path"]}}
            trace_path = root / "trace_review.json"
            trace_path.write_text(json.dumps(trace))
            pending = {"trace": str(trace_path), "run_id": "delivery", "sha256": hashlib.sha256(trace_path.read_bytes()).hexdigest(),
                       "Provider handle": "/root/review", "Last dispatch at": "time"}
            ledger = {"thread_mappings": {"/root/review": "thread"}, "rejected_results": {"reviewer": pending},
                      "timing": {"open_worker_intervals": 0}}
            (root / "runtime_dispatches.json").write_text(json.dumps(ledger))
            observations = [{"Provider handle": "/root/review", "Provider status": "idle",
                             "Status source": "read_thread", "Thread status": "idle",
                             "Latest turn status": "completed", "Thread ID": "thread",
                             "Last dispatch at": "time"}]
            closure = {"terminal_observations": observations}
            def save(value):
                frozen = json.dumps(value).encode()
                (root / "finalization_packet.json").write_bytes(frozen)
                snapshot = root / "snapshot.json"
                snapshot.write_bytes(frozen)
                h = hashlib.sha256(frozen).hexdigest()
                failure = {"status": "failed", "stage": "workflow", "reported_by": "Coordinator", "runtime_closure": "terminal",
                           "run_id": "delivery", "packet_snapshot": str(snapshot), "snapshot_sha256": h, "packet_sha256": h,
                           "errors": ["delivery_dependency_unverified:reviewer;runtime_audit_dispatch_mismatch:review;forbidden_context_reference:memory_path"]}
                (root / "finalization_failure.json").write_text(json.dumps(failure))
            save(packet)
            candidate = {"status": "unaccepted", "files": {"test.py": "hash"}}
            with patch("scripts.runtime_checks._verified_dispatch_content", return_value="verified"), \
                 patch("scripts.runtime_checks.trace_errors", return_value=["worker_fan_in_rejected"]), \
                 patch.object(planning_contracts, "terminal_closure_dispatch_errors", return_value=[]), \
                 patch("scripts.worker_runtime_evidence.dispatch_audit_errors", return_value=[]), \
                 patch("scripts.worker_runtime_evidence._native_terminal_observations", return_value=observations), \
                 patch.object(prepare, "_recover_current_accepted_candidate", return_value=candidate):
                result, saved = prepare._recover_terminal_reviewer_failure(root, packet, closure, root)
                self.assertEqual((result, saved), (candidate, planning))
                observations[0]["Latest turn status"] = "in_progress"
                with self.assertRaisesRegex(ValueError, "remediation_recovery_evidence_unverified"):
                    prepare._recover_terminal_reviewer_failure(root, packet, closure, root)
                observations[0]["Latest turn status"] = "completed"
                observations[0]["Provider status"] = "completed"
                failure_path = root / "finalization_failure.json"
                failure = json.loads(failure_path.read_text())
                failure["runtime_closure"] = "unverified"
                failure["errors"] = [prepare._REVIEWER_REPLACEMENT_CONTEXT_FAILURE]
                failure_path.write_text(json.dumps(failure))
                rejected = {**trace, "audit": {"status": "rejected", "errors": [
                    "worker_fan_in_rejected", "forbidden_context_reference:memory_path"]}}
                trace_path.write_text(json.dumps(rejected))
                ledger["rejected_results"]["reviewer"]["sha256"] = hashlib.sha256(trace_path.read_bytes()).hexdigest()
                (root / "runtime_dispatches.json").write_text(json.dumps(ledger))
                self.assertTrue(prepare._verified_reviewer_replacement_context_failure(root))
                self.assertTrue(prepare._can_defer_reviewer_parent_audit(
                    root, {"status": "rejected", "errors": ["parent_tool_arguments_unavailable"]}, True))
                with patch.object(planning_contracts, "terminal_closure_dispatch_errors", return_value=["stale"]):
                    with self.assertRaisesRegex(ValueError, "remediation_recovery_evidence_unverified"):
                        prepare._recover_terminal_reviewer_failure(root, packet, closure, root)
                with patch("scripts.runtime_checks.trace_errors", return_value=[
                    "worker_fan_in_rejected", "forbidden_context_reference:memory_path"]):
                    result, saved = prepare._recover_terminal_reviewer_failure(root, packet, closure, root)
                    self.assertEqual((result, saved), (candidate, planning))
                with patch("scripts.runtime_checks.trace_errors", return_value=[
                    "worker_fan_in_rejected", "forbidden_context_reference:archived_artifact"]):
                    with self.assertRaisesRegex(ValueError, "remediation_recovery_evidence_unverified"):
                        prepare._recover_terminal_reviewer_failure(root, packet, closure, root)
                failure["errors"] = [prepare._REVIEWER_REPLACEMENT_CONTEXT_FAILURE + " extra"]
                failure_path.write_text(json.dumps(failure))
                self.assertFalse(prepare._verified_reviewer_replacement_context_failure(root))
                self.assertFalse(prepare._can_defer_reviewer_parent_audit(
                    root, {"status": "rejected", "errors": ["parent_tool_arguments_unavailable"]}, True))
                save(packet)
                trace_path.write_text(json.dumps(trace))
                ledger["rejected_results"]["reviewer"]["sha256"] = hashlib.sha256(trace_path.read_bytes()).hexdigest()
                (root / "runtime_dispatches.json").write_text(json.dumps(ledger))
                changed = copy.deepcopy(packet)
                changed["claims"][0]["value"] = "tampered"
                save(changed)
                with self.assertRaisesRegex(ValueError, "remediation_recovery_accepted_evidence_changed"):
                    prepare._recover_terminal_reviewer_failure(root, changed, closure, root)
                save(packet)
                rejected = {**trace, "audit": {"status": "rejected", "errors": [
                    "worker_fan_in_rejected", "forbidden_context_reference:archived_artifact"]}}
                trace_path.write_text(json.dumps(rejected))
                ledger["rejected_results"]["reviewer"]["sha256"] = hashlib.sha256(trace_path.read_bytes()).hexdigest()
                (root / "runtime_dispatches.json").write_text(json.dumps(ledger))
                failure_path = root / "finalization_failure.json"
                failure = json.loads(failure_path.read_text())
                failure["errors"] = ["parent_context_nonconformant:forbidden_context_reference:archived_artifact"]
                failure_path.write_text(json.dumps(failure))
                with patch("scripts.runtime_checks.trace_errors", return_value=rejected["audit"]["errors"]):
                    result, saved = prepare._recover_terminal_reviewer_failure(root, packet, closure, root)
                    self.assertEqual((result, saved), (candidate, planning))
                    rejected["audit"]["status"] = "passed"
                    trace_path.write_text(json.dumps(rejected))
                    ledger["rejected_results"]["reviewer"]["sha256"] = hashlib.sha256(trace_path.read_bytes()).hexdigest()
                    (root / "runtime_dispatches.json").write_text(json.dumps(ledger))
                    with self.assertRaisesRegex(ValueError, "remediation_recovery_evidence_unverified"):
                        prepare._recover_terminal_reviewer_failure(root, packet, closure, root)
                trace_path.write_text("tampered")
                with self.assertRaisesRegex(ValueError, "remediation_recovery_evidence_unverified"):
                    prepare._recover_terminal_reviewer_failure(root, packet, closure, root)
                observations[0]["Last dispatch at"] = "2026-10-01T00:00:00Z"
                passed = {**trace, "audit": {"status": "passed", "errors": []},
                          "last_dispatch_at": observations[0]["Last dispatch at"],
                          "status_observation": {**observations[0], "Status source": "list_agents",
                                                 "Observed at": "2026-10-01T00:00:01Z"}}
                trace_path.write_text(json.dumps(passed))
                ledger.pop("rejected_results")
                (root / "runtime_dispatches.json").write_text(json.dumps(ledger))
                with patch("scripts.runtime_checks.trace_errors", return_value=[]):
                    refreshed = root / "trace_review_refresh.json"
                    refreshed.write_text(json.dumps({**passed, "status_observation": {
                        **passed["status_observation"], "Observed at": "2026-10-01T00:00:02Z"}}))
                    result, saved = prepare._recover_terminal_unmerged_review(root, packet, closure, root)
                    self.assertEqual((result, saved), (candidate, planning))
                    refreshed.unlink()
                    trace_path.unlink()
                    result, saved = prepare._recover_terminal_unmerged_review(root, packet, closure, root)
                    self.assertEqual((result, saved), (candidate, planning))
                    reviewed = copy.deepcopy(packet)
                    reviewed["worker_results"].append({"Worker": "reviewer", "Outcome": "complete"})
                    save(reviewed)
                    with self.assertRaisesRegex(ValueError, "remediation_recovery_evidence_unverified"):
                        prepare._recover_terminal_unmerged_review(root, reviewed, closure, root)
                    save(packet)
                    failure = json.loads(failure_path.read_text())
                    failure["errors"] = ["parent_context_nonconformant:forbidden_context_reference:archived_artifact"]
                    failure_path.write_text(json.dumps(failure))
                    trace_path.write_text(json.dumps(passed))
                    passed["worker"] = "review"
                    trace_path.write_text(json.dumps(passed))
                    self.assertEqual(prepare._recover_terminal_unmerged_review(root, packet, closure, root),
                                     (candidate, planning))
                    with patch("scripts.runtime_checks.trace_errors", return_value=["worker_fan_in_rejected"]):
                        with self.assertRaisesRegex(ValueError, "remediation_recovery_evidence_unverified"):
                            prepare._recover_terminal_unmerged_review(root, packet, closure, root)
                    passed["thread_id"] = "other"
                    trace_path.write_text(json.dumps(passed))
                    with self.assertRaisesRegex(ValueError, "remediation_recovery_evidence_unverified"):
                        prepare._recover_terminal_unmerged_review(root, packet, closure, root)

    def test_predispatch_context_recovery_requires_no_workers_and_proven_candidate(self):
        with tempfile.TemporaryDirectory() as directory:
            root = Path(directory).resolve()
            plan = root / "implementation_plan.md"
            plan.write_text("approved plan")
            packet = {"identity": {"Run ID": "delivery", "Lifecycle": "remediation"},
                      "reentry": {"Approval reference": "approved", "Approved plan": str(plan),
                                  "Approved plan SHA256": hashlib.sha256(plan.read_bytes()).hexdigest()},
                      "workers": [], "worker_results": [], "runtime_audits": []}
            snapshot = root / "snapshot.json"
            frozen = json.dumps(packet).encode()
            snapshot.write_bytes(frozen)
            digest = hashlib.sha256(frozen).hexdigest()
            failure = {"status": "failed", "stage": "workflow", "reported_by": "Coordinator", "runtime_closure": "terminal",
                       "run_id": "delivery", "packet_snapshot": str(snapshot), "snapshot_sha256": digest, "packet_sha256": digest,
                       "errors": ["parent_context_nonconformant:forbidden_context_reference:archived_artifact;"
                                  "parent_context_turn_mismatch:expected=abc-1;received=def-2;prepare the current continuation"]}
            (root / "finalization_failure.json").write_text(json.dumps(failure))
            ledger = {"thread_mappings": {}, "events": [], "failed_dispatches": [], "timing": {"open_worker_intervals": 0}}
            ledger_path = root / "runtime_dispatches.json"
            ledger_path.write_text(json.dumps(ledger))
            candidate = {"status": "unaccepted", "files": {"test.py": "hash"}}
            with patch.object(planning_contracts, "terminal_closure_dispatch_errors", return_value=[]), \
                 patch("scripts.worker_runtime_evidence.dispatch_audit_errors", return_value=[]), \
                 patch.object(prepare, "_verified_recovery_planning", return_value={}), \
                 patch.object(prepare, "_recover_preserved_candidate", return_value=candidate):
                self.assertEqual(prepare._recover_predispatch_context_candidate(root, packet, {"terminal_observations": []}, root), candidate)
                failure["errors"] = ["The activation guard blocked with parent_context_nonconformant:forbidden_context_reference:archived_artifact after the required AGENTS.md check. No worker was activated."]
                (root / "finalization_failure.json").write_text(json.dumps(failure))
                self.assertEqual(prepare._recover_predispatch_context_candidate(root, packet, {"terminal_observations": []}, root), candidate)
                self.assertFalse(prepare._predispatch_context_failure([failure["errors"][0] + " delivery_dependency_not_accepted:tester"]))
                self.assertFalse(prepare._predispatch_context_failure(["forbidden_context_reference:archived_artifact_extra"]))
                failure["errors"] = ["forbidden_context_reference:memory_path"]
                (root / "finalization_failure.json").write_text(json.dumps(failure))
                self.assertEqual(prepare._recover_predispatch_context_candidate(root, packet, {"terminal_observations": []}, root), candidate)
                failure["errors"] = ["parent_context_nonconformant:parent_unassigned_thread_discovery"]
                (root / "finalization_failure.json").write_text(json.dumps(failure))
                self.assertEqual(prepare._recover_predispatch_context_candidate(root, packet, {"terminal_observations": []}, root), candidate)
                failure["errors"] = ["remediation_not_activated"]
                (root / "finalization_failure.json").write_text(json.dumps(failure))
                self.assertEqual(prepare._recover_predispatch_context_candidate(root, packet, {"terminal_observations": []}, root), candidate)
                (root / "role_bindings.json").write_text("{}")
                failure["errors"] = ["blocked: parent_context_nonconformant:forbidden_context_reference:memory_path; delivery_dependency_not_accepted:tester"]
                (root / "finalization_failure.json").write_text(json.dumps(failure))
                with patch.object(prepare, "_verified_historical_tester_guard_rejection", return_value=True):
                    self.assertEqual(prepare._recover_predispatch_context_candidate(root, packet, {"terminal_observations": []}, root), candidate)
                with patch.object(prepare, "_verified_historical_tester_guard_rejection", return_value=False):
                    with self.assertRaisesRegex(ValueError, "remediation_recovery_evidence_unverified"):
                        prepare._recover_predispatch_context_candidate(root, packet, {"terminal_observations": []}, root)
                failure["errors"] = ["remediation_not_activated"]
                (root / "finalization_failure.json").write_text(json.dumps(failure))
                ledger_path.write_text(json.dumps({**ledger, "events": [{"Operation": "spawn_agent"}]}))
                with self.assertRaisesRegex(ValueError, "remediation_recovery_evidence_unverified"):
                    prepare._recover_predispatch_context_candidate(root, packet, {"terminal_observations": []}, root)
                ledger_path.write_text(json.dumps(ledger))
                failure["errors"] = ["forbidden_context_reference:unrelated"]
                (root / "finalization_failure.json").write_text(json.dumps(failure))
                with self.assertRaisesRegex(ValueError, "remediation_recovery_evidence_unverified"):
                    prepare._recover_predispatch_context_candidate(root, packet, {"terminal_observations": []}, root)
                failure["errors"] = ["forbidden_context_reference:memory_path"]
                (root / "finalization_failure.json").write_text(json.dumps(failure))
                ledger_path.write_text(json.dumps({**ledger, "events": [{"Operation": "spawn_agent"}]}))
                with self.assertRaisesRegex(ValueError, "remediation_recovery_evidence_unverified"):
                    prepare._recover_predispatch_context_candidate(root, packet, {"terminal_observations": []}, root)
                ledger_path.write_text(json.dumps(ledger))
                snapshot.write_text("tampered")
                with self.assertRaisesRegex(ValueError, "remediation_recovery_evidence_unverified"):
                    prepare._recover_predispatch_context_candidate(root, packet, {"terminal_observations": []}, root)

    def test_unmerged_unchanged_candidate_requires_verified_terminal_trace(self):
        from scripts import recovery_candidate
        from scripts import runtime_checks
        with tempfile.TemporaryDirectory() as directory:
            root = Path(directory).resolve()
            prior = {"identity": {"Run ID": "run", "Lifecycle": "remediation"},
                     "workers": [], "worker_results": [], "runtime_audits": []}
            frozen = json.dumps(prior).encode()
            snapshot = root / "snapshot.json"
            snapshot.write_bytes(frozen)
            digest = hashlib.sha256(frozen).hexdigest()
            failure = {"status": "failed", "stage": "workflow", "reported_by": "Coordinator",
                       "runtime_closure": "unverified", "run_id": "run", "packet_snapshot": str(snapshot),
                       "snapshot_sha256": digest, "packet_sha256": digest,
                       "errors": ["parent_context_nonconformant:parent_tool_arguments_unavailable"]}
            (root / "finalization_failure.json").write_text(json.dumps(failure))
            ledger = {"thread_mappings": {"/root/worker": "thread"}, "timing": {"open_worker_intervals": 0}}
            (root / "runtime_dispatches.json").write_text(json.dumps(ledger))
            candidate = {"baseline_revision": "base", "files": {"file": "hash"}}
            (root / "role_bindings.json").write_text(json.dumps({"recovered_candidate": candidate}))
            trace = {"run_id": "run", "worker": "implementer", "audit": {"status": "passed"},
                     "spawn": {"provider_handle": "/root/worker"}, "thread_id": "thread",
                     "last_dispatch_at": "time", "trace_retrieval": str(root / "session")}
            (root / "implementer_trace.reconciled.json").write_text(json.dumps(trace))
            observation = [{"Provider handle": "/root/worker", "Provider status": "completed", "Last dispatch at": "time"}]
            original = {"files": {"file": "hash"}, "_contents": {"file": b"content"}}
            dispatch = {"worker_contract": {"recovered_candidate": candidate},
                        "coordinator_execution": {"source_checkout": str(root)}}
            with patch.object(planning_contracts, "terminal_closure_dispatch_errors", return_value=[]), \
                 patch("scripts.worker_runtime_evidence.dispatch_audit_errors", return_value=[]), \
                 patch("scripts.worker_runtime_evidence._native_terminal_observations", return_value=observation) as native, \
                 patch.object(prepare, "_verified_recovery_planning"), \
                 patch.object(prepare, "_recover_preserved_candidate", return_value=original), \
                 patch.object(runtime_checks, "_verified_dispatch_content", return_value="header\n" + json.dumps(dispatch)), \
                 patch.object(recovery_candidate, "replay_followup_candidate", side_effect=ValueError("candidate_edit_records_missing")), \
                 patch.object(recovery_candidate, "verify_checkout_snapshot") as verify:
                self.assertEqual(prepare._recover_unmerged_candidate(root, prior, {"terminal_observations": observation}, root), original)
                verify.assert_called_once_with(root, "base", original["files"])
                ledger["thread_mappings"]["/root/other"] = "other"
                (root / "runtime_dispatches.json").write_text(json.dumps(ledger))
                observations = [{"Provider handle": "/root/other", "Provider status": "completed", "Last dispatch at": "earlier"}] + observation
                native.return_value = observations
                self.assertEqual(prepare._recover_unmerged_candidate(root, prior, {"terminal_observations": observations}, root), original)
                native.return_value = []
                with self.assertRaisesRegex(ValueError, "remediation_recovery_evidence_unverified"):
                    prepare._recover_unmerged_candidate(root, prior, {"terminal_observations": observations}, root)

    def test_stopped_bootstrap_recovery_requires_terminal_workers_and_unchanged_candidate(self):
        with tempfile.TemporaryDirectory() as directory:
            root = Path(directory).resolve()
            plan = root / "implementation_plan.md"
            plan.write_text("approved plan")
            packet = {"identity": {"Run ID": "delivery", "Lifecycle": "remediation"},
                      "reentry": {"Approval reference": "approved", "Approved plan": str(plan),
                                  "Approved plan SHA256": hashlib.sha256(plan.read_bytes()).hexdigest()},
                      "workers": [], "worker_results": [], "runtime_audits": []}
            snapshot = root / "snapshot.json"
            frozen = json.dumps(packet).encode()
            snapshot.write_bytes(frozen)
            digest = hashlib.sha256(frozen).hexdigest()
            failure = {"status": "failed", "stage": "workflow", "reported_by": "Coordinator", "runtime_closure": "terminal",
                       "run_id": "delivery", "packet_snapshot": str(snapshot), "snapshot_sha256": digest, "packet_sha256": digest,
                       "errors": ["The bootstrap attempts stopped before reading the assignment."]}
            (root / "finalization_failure.json").write_text(json.dumps(failure))
            ledger = {"thread_mappings": {"/root/worker": "thread"}, "events": [{"Operation": "spawn_agent"}],
                      "failed_dispatches": [], "timing": {"open_worker_intervals": 0}}
            ledger_path = root / "runtime_dispatches.json"
            ledger_path.write_text(json.dumps(ledger))
            observations = [{"Provider handle": "/root/worker", "Provider status": "interrupted"}]
            closure = {"terminal_observations": observations}
            candidate = {"status": "unaccepted", "files": {"test.py": "hash"}}
            with patch.object(planning_contracts, "terminal_closure_dispatch_errors", return_value=[]), \
                 patch("scripts.worker_runtime_evidence.dispatch_audit_errors", return_value=[]), \
                 patch("scripts.worker_runtime_evidence._native_terminal_observations", return_value=observations), \
                 patch.object(prepare, "_verified_recovery_planning", return_value={}), \
                 patch.object(prepare, "_recover_preserved_candidate", return_value=candidate) as verify:
                self.assertEqual(prepare._recover_stopped_bootstrap_candidate(root, packet, closure, root), candidate)
                ledger_path.write_text(json.dumps({**ledger, "timing": {"open_worker_intervals": 1}}))
                with self.assertRaisesRegex(ValueError, "remediation_recovery_evidence_unverified"):
                    prepare._recover_stopped_bootstrap_candidate(root, packet, closure, root)
                ledger_path.write_text(json.dumps(ledger))
                verify.side_effect = ValueError("candidate_content_changed")
                with self.assertRaisesRegex(ValueError, "candidate_content_changed"):
                    prepare._recover_stopped_bootstrap_candidate(root, packet, closure, root)
                verify.side_effect = None
                failure["errors"] = ["remediation_not_activated: stopped before source changes"]
                (root / "finalization_failure.json").write_text(json.dumps(failure))
                observations[0]["Provider status"] = "idle"
                self.assertEqual(prepare._recover_stopped_bootstrap_candidate(root, packet, closure, root), candidate)
                observations[0]["Provider status"] = "running"
                with self.assertRaisesRegex(ValueError, "remediation_recovery_evidence_unverified"):
                    prepare._recover_stopped_bootstrap_candidate(root, packet, closure, root)
                failure["errors"] = ["The bootstrap attempts stopped before reading the assignment."]
                (root / "finalization_failure.json").write_text(json.dumps(failure))
                observations[0]["Provider status"] = "interrupted"
                trace = {"run_id": "delivery", "worker": "implementer", "audit": {"status": "rejected"},
                         "thread_id": "thread", "last_dispatch_at": "time", "spawn": {"provider_handle": "/root/worker"}}
                trace_path = root / "trace_implementer.json"
                trace_path.write_text(json.dumps(trace))
                receipt = {"trace": str(trace_path), "run_id": "delivery", "Provider handle": "/root/worker",
                           "Last dispatch at": "time", "sha256": hashlib.sha256(trace_path.read_bytes()).hexdigest()}
                ledger_path.write_text(json.dumps({**ledger, "rejected_results": {"implementer": receipt}}))
                observations[0].update({"Provider status": "completed", "Last dispatch at": "time"})
                self.assertEqual(prepare._recover_stopped_bootstrap_candidate(root, packet, closure, root, rejected=True), candidate)
                observations[0]["Provider status"] = "idle"
                self.assertEqual(prepare._recover_stopped_bootstrap_candidate(root, packet, closure, root, rejected=True), candidate)
                with patch.object(planning_contracts, "terminal_closure_dispatch_errors", return_value=["not terminal"]):
                    with self.assertRaisesRegex(ValueError, "remediation_recovery_evidence_unverified"):
                        prepare._recover_stopped_bootstrap_candidate(root, packet, closure, root, rejected=True)
                observations[0]["Provider status"] = "interrupted"
                self.assertEqual(prepare._recover_stopped_bootstrap_candidate(root, packet, closure, root, rejected=True), candidate)
                corrected = root / "corrected.txt"
                corrected.write_text("guarded correction")
                corrected_hash = hashlib.sha256(corrected.read_bytes()).hexdigest()
                (root / "activation_receipts.json").write_text(json.dumps({corrected.name: {
                    "run_id": "delivery", "agent": "implementer", "sha256": corrected_hash}}))
                repaired = copy.deepcopy(packet)
                repaired["activation_repairs"] = {"implementer": {"Attempt": 1, "Provider handle": "/root/worker",
                    "Last dispatch at": "time", "Rejected trace SHA256": receipt["sha256"],
                    "Corrected dispatch SHA256": corrected_hash}}
                repaired_bytes = json.dumps(repaired).encode()
                snapshot.write_bytes(repaired_bytes)
                repaired_hash = hashlib.sha256(repaired_bytes).hexdigest()
                (root / "finalization_failure.json").write_text(json.dumps({**failure,
                    "snapshot_sha256": repaired_hash, "packet_sha256": repaired_hash}))
                observations[0]["Last dispatch at"] = "later"
                with patch("scripts.provider_runtime.latest_worker_dispatch", return_value={"Operation": "followup_task", "Last dispatch at": "later"}):
                    self.assertEqual(prepare._recover_stopped_bootstrap_candidate(root, repaired, closure, root, rejected=True), candidate)
                    corrected.write_text("tampered")
                    with self.assertRaisesRegex(ValueError, "candidate_rejected_trace_unverified"):
                        prepare._recover_stopped_bootstrap_candidate(root, repaired, closure, root, rejected=True)
                snapshot.write_bytes(frozen)
                (root / "finalization_failure.json").write_text(json.dumps(failure))
                observations[0]["Last dispatch at"] = "time"
                observations[0]["Provider status"] = "running"
                with self.assertRaisesRegex(ValueError, "candidate_rejected_trace_unverified"):
                    prepare._recover_stopped_bootstrap_candidate(root, packet, closure, root, rejected=True)
                observations[0]["Provider status"] = "interrupted"
                trace_path.write_text(json.dumps({**trace, "run_id": "other"}))
                with self.assertRaisesRegex(ValueError, "candidate_rejected_trace_unverified"):
                    prepare._recover_stopped_bootstrap_candidate(root, packet, closure, root, rejected=True)

    def test_rejected_candidate_uses_verified_edit_replay_only_when_snapshot_changed(self):
        root = Path("/candidate")
        with patch.object(prepare, "_recover_stopped_bootstrap_candidate", return_value={"snapshot": True}) as unchanged, \
             patch.object(prepare, "_recover_failed_remediation", return_value={"replayed": True}) as replay:
            self.assertEqual(prepare._recover_rejected_candidate(root, {}, {}, root), {"snapshot": True})
            replay.assert_not_called()
            unchanged.side_effect = ValueError("candidate_content_changed:source.py")
            self.assertEqual(prepare._recover_rejected_candidate(root, {}, {}, root), {"replayed": True})
            unchanged.side_effect = ValueError("candidate_rejected_trace_unverified")
            with self.assertRaisesRegex(ValueError, "candidate_rejected_trace_unverified"):
                prepare._recover_rejected_candidate(root, {}, {}, root)

    def test_preserve_old_failure_and_closure_before_replacement(self):
        with tempfile.TemporaryDirectory() as directory:
            root = Path(directory)
            failure = root / "finalization_failure.json"
            closure = root / "runtime_closure.json"
            failure.write_bytes(b"original failure\n")
            closure.write_bytes(b"original closure\n")
            finalizer._preserve_failure_receipts(root)
            for source in (failure, closure):
                saved = root / (source.stem + ".recovered." + hashlib.sha256(source.read_bytes()).hexdigest() + ".json")
                self.assertEqual(saved.read_bytes(), source.read_bytes())
            finalizer._preserve_failure_receipts(root)

    def test_pre_handoff_checks_upstream_audits_without_accepting_rejected_handoff(self):
        packet = {"identity": {"Playbook / version": "playbooks/techops_issue_remediation.md / 0.5.33",
                              "Lifecycle": "planning", "Engineering outcome": "plan_only"},
                  "worker_results": [{"Worker": name, "Outcome": "complete"}
                                     for name in ("issue-evidence", "failure-path", "fix-design", "handoff")],
                  "runtime_audits": [{"Worker": name} for name in ("issue-evidence", "failure-path", "fix-design", "handoff")],
                  "terminal_observations": [{"Provider handle": "/root/handoff"}]}
        saved = copy.deepcopy(packet)
        with patch.object(planning_contracts, "_worker_runtime_audit_errors", return_value=["upstream_defect"]) as audit:
            errors = planning_contracts._techops_planning_contract_errors(packet, Path("packet.json"), pre_handoff=True)
            self.assertIn("upstream_defect", errors)
            checked, _, completed = audit.call_args.args
            self.assertNotIn("handoff", completed)
            self.assertNotIn("handoff", {row["Worker"] for row in checked["runtime_audits"]})
            self.assertEqual(checked["terminal_observations"], [])
            planning_contracts._techops_planning_contract_errors(packet, Path("packet.json"))
            self.assertIn("handoff", audit.call_args.args[2])
        self.assertEqual(packet, saved)

    def test_continuation_provenance_refresh_requires_no_worker(self):
        packet = {"identity": {"Plugin package / version": "ai-engineering-workflows / refreshed",
                              "Framework commit / status": "new-revision / Clean",
                              "Playbook / version": "playbooks/techops_issue_remediation.md / 0.5.3"},
                  "handoff": {"provenance": "old package", "implementation_plan": "implementation_plan.md"},
                  "worker_results": [{"Worker": "fix-design", "Outcome": "complete"}]}
        results = copy.deepcopy(packet["worker_results"])
        finalizer._normalize_packet(packet, {"runtime_closure": []})
        self.assertEqual(packet["handoff"]["provenance"],
                         "plugin ai-engineering-workflows refreshed; framework revision new-revision (clean); "
                         "playbook techops_issue_remediation 0.5.3.")
        self.assertEqual(packet["handoff"]["implementation_plan"], "implementation_plan.md")
        self.assertEqual(packet["worker_results"], results)

    def test_handoff_lists_each_artifact_destination_once(self):
        packet = {"identity": {"State": "blocked", "Engineering state": "unknown",
                              "Workflow outcome": "blocked", "Engineering outcome": "blocked"},
                  "runtime_closure": [], "finalization": {"Durable artifact root": "/tmp/run"},
                  "handoff": {"workflow_result": "Blocked", "implementation_plan": "Not created",
                              "established": [], "best_current_explanations": [],
                              "next_action": {"owner": "Coordinator", "action": "Recover", "complete_when": "Validated"},
                              "artifacts": ["[Repository integration](repository_integration.md)",
                                            "/tmp/run/repository_integration.md", "work_record.md"],
                              "execution": "planning", "provenance": "current package"}}
        response = finalizer.render_handoff(packet)
        self.assertEqual(response.count(f"({Path('/tmp/run/repository_integration.md').resolve()})"), 1)
        self.assertIn("[Repository integration]", response)
        self.assertIn(f"[work_record.md]({Path('/tmp/run/work_record.md').resolve()})", response)
        packet["handoff"]["implementation_plan"] = "implementation_plan.md (Draft; unapproved)"
        response = finalizer.render_handoff(packet)
        self.assertIn(f"- Implementation plan: [implementation_plan.md]({Path('/tmp/run/implementation_plan.md').resolve()}) "
                      "(Draft; unapproved)", response)

    def test_handoff_uses_curated_risk_summary_and_preserves_legacy_fallback(self):
        packet = {
            "identity": {"State": "ready_for_implementation", "Engineering state": "designed",
                         "Workflow outcome": "completed", "Engineering outcome": "plan_only"},
            "runtime_closure": [], "finalization": {"Durable artifact root": "/tmp/run"},
            "handoff": {"workflow_result": "Current evidence supports a conditional plan.",
                        "implementation_plan": "Not created", "established": [],
                        "best_current_explanations": [],
                        "next_action": {"owner": "Implementer", "action": "Reproduce both save paths",
                                        "complete_when": "Fresh readback identifies the failure boundary"},
                        "artifacts": [], "execution": "Planning only", "provenance": "current package"},
            "worker_results": [
                {"Worker": "issue-evidence", "Outcome": "complete",
                 "Uncertainties / blockers": "No runtime reproduction or backend readback evidence; reported save sequence unknown."},
                {"Worker": "failure-path", "Outcome": "complete",
                 "Uncertainties / blockers": "Backend readback and save sequence remain unverified."},
                {"Worker": "handoff", "Outcome": "complete",
                 "Uncertainties / blockers": "The reported save sequence and backend readback remain unverified."},
            ],
        }
        response = finalizer.render_handoff(packet)
        self.assertIn("Risk: The reported save sequence and backend readback remain unverified.", response)
        self.assertNotIn("No runtime reproduction or backend readback evidence", response)
        legacy_packet = copy.deepcopy(packet)
        legacy_packet["worker_results"] = legacy_packet["worker_results"][:-1]
        legacy_response = finalizer.render_handoff(legacy_packet)
        self.assertIn("Risk: No runtime reproduction or backend readback evidence; reported save sequence unknown.",
                      legacy_response)

    def test_targeted_terminal_reads_cover_omitted_workers(self):
        observations = [{
            "Provider handle": f"/root/{worker}", "Provider status": "completed",
            "Last dispatch at": "2026-10-07T23:40:00Z", "Observed at": "2026-10-07T23:53:10Z",
            "Status source": "read_thread", "Thread ID": f"00000000-0000-0000-0000-{index:012d}",
            "Latest turn started at": "2026-10-07T23:40:01Z", "Latest turn status": "completed",
            "Thread status": "notLoaded",
        } for index, worker in enumerate(("evidence", "failure", "integration", "design", "handoff"))]
        handles = [row["Provider handle"] for row in observations]
        self.assertEqual(runtime.terminal_observation_errors(observations, handles), [])
        self.assertTrue(runtime.terminal_observation_errors(observations[2:], handles))
        stale = copy.deepcopy(observations)
        stale[0]["Last dispatch at"] = "2026-10-07T23:54:00Z"
        self.assertTrue(runtime.terminal_observation_errors(stale, handles))
        running = copy.deepcopy(observations)
        running[0]["Provider status"] = "running"
        self.assertTrue(runtime.terminal_observation_errors(running, handles))
        unavailable = copy.deepcopy(observations)
        unavailable[0]["Status source"] = "historical completion"
        self.assertTrue(runtime.terminal_observation_errors(unavailable, handles))
        historical = copy.deepcopy(observations)
        historical[0]["Latest turn started at"] = "2026-10-07T23:39:00Z"
        self.assertTrue(runtime.terminal_observation_errors(historical, handles))
        queued = copy.deepcopy(observations)
        queued[0]["Thread status"] = "inProgress"
        self.assertTrue(runtime.terminal_observation_errors(queued, handles))
        precise = copy.deepcopy(observations)
        precise[0]["Last dispatch at"] = "2026-10-07T23:40:01.900Z"
        self.assertEqual(runtime.terminal_observation_errors(precise, handles), [])

    def test_techops_stager_rejects_conflicting_disposition(self):
        from scripts import stage_documenter_packet as stager
        from scripts import runtime_checks
        with tempfile.TemporaryDirectory() as directory:
            root = Path(directory)
            packet = {"identity": {"Lifecycle": "planning", "Playbook / version": "techops_issue_remediation.md / 0.5.33",
                                   "Run ID": "run-1", "Requested profile": "standard",
                                   "Prompt template / revision / conformance": "template / 0.5.33 / pending"},
                      "planning_disposition": {"plan_readiness": "awaiting_input", "implementation_plan_action": "omit"}}
            path = root / "finalization_packet.json"
            path.write_text(json.dumps(packet))
            (root / "role_bindings.json").write_text(json.dumps({"playbook": "techops_issue_remediation", "run_id": "run-1"}))
            with patch.object(runtime_checks, "prepared_package_errors", return_value=[]):
                with self.assertRaisesRegex(ValueError, "techops_planning_disposition_state_mismatch"):
                    stager.stage(path, coordinator_model_effort="test", prompt_conformance="pass", state="ready_for_implementation")
            self.assertEqual(json.loads(path.read_text()), packet)

    def test_ready_plan_must_pass_remediation_entry_contract(self):
        from scripts.review_evidence import PLAN_FIXTURE
        packet = {"identity": {"Playbook / version": "playbooks/techops_issue_remediation.md / 0.5.33",
                               "Lifecycle": "planning", "State": "ready_for_implementation"},
                  "planning_disposition": {"plan_readiness": "ready_for_implementation", "implementation_plan_action": "create"},
                  "worker_results": [], "evidence": []}
        with tempfile.TemporaryDirectory() as directory, patch.object(
                planning_contracts, "_worker_runtime_audit_errors", return_value=[]):
            root = Path(directory)
            plan = root / "implementation_plan.md"
            plan.write_text(PLAN_FIXTURE)
            valid = planning_contracts._techops_planning_contract_errors(packet, root / "packet.json")
            plan.write_text(PLAN_FIXTURE.replace("# Behavior Applicability", "## Behavior Applicability"))
            invalid = planning_contracts._techops_planning_contract_errors(packet, root / "packet.json")
            self.assertNotIn("requires exactly one # Behavior Applicability", valid)
            self.assertIn("requires exactly one # Behavior Applicability", invalid)
            plan.unlink()
            self.assertIn("techops_implementation_plan_required",
                          planning_contracts._techops_planning_contract_errors(packet, root / "packet.json"))
            self.assertNotIn("techops_implementation_plan_required",
                             planning_contracts._techops_planning_contract_errors(packet, root / "packet.json", pre_handoff=True))

    def test_techops_remediation_handoff_requires_conformance_link(self):
        with tempfile.TemporaryDirectory() as directory:
            root = Path(directory).resolve()
            record = {"run_id": "run-1", "plan_sha256": "a" * 64, "files": [{"path": "a.py",
                "plan_step": "Step 1", "reuse": "Existing function", "change": "Repair", "validation": "Focused test"}]}
            conformance = root / "implementation_conformance.json"
            conformance.write_text(json.dumps(record))
            packet = {"identity": {"Playbook / version": "techops_issue_remediation.md / 0.5.33",
                      "Lifecycle": "remediation", "Run ID": "run-1", "Engineering outcome": "solved"},
                      "reentry": {"Prior run ID": "prior", "Approval reference": "Approved",
                                  "Approved plan": str(root / "implementation_plan.md"), "Approved plan SHA256": "a" * 64},
                      "durable_artifacts": [], "handoff": {"artifacts": []}, "evidence": []}
            with patch.object(planning_contracts, "_feature_delivery_remediation_errors", side_effect=lambda *a, **k: []), \
                 patch.object(planning_contracts, "techops_check_errors", return_value=[]):
                errors = planning_contracts._techops_remediation_contract_errors(packet, root / "packet.json")
                self.assertIn("techops_conformance_handoff_reference_required", errors)
                packet["durable_artifacts"].append({"Path": str(conformance)})
                packet["handoff"]["artifacts"].append(str(conformance))
                self.assertEqual(planning_contracts._techops_remediation_contract_errors(packet, root / "packet.json"), [])
                target = root / "other.json"
                conformance.rename(target)
                conformance.symlink_to(target)
                self.assertIn("techops_conformance_record_required",
                              planning_contracts._techops_remediation_contract_errors(packet, root / "packet.json"))

    def test_techops_conformance_requires_current_run_and_complete_file_mapping(self):
        from scripts.runtime_checks import techops_conformance_errors
        with tempfile.TemporaryDirectory() as directory:
            path = Path(directory) / "implementation_conformance.json"
            self.assertIn("techops_conformance_record_required", techops_conformance_errors(path, "run-1", "hash"))
            record = {"run_id": "run-1", "plan_sha256": "hash", "files": [{"path": "a.py",
                "plan_step": "Step 1", "reuse": "Existing function", "change": "Repair", "validation": "Focused test"}]}
            path.write_text(json.dumps(record))
            self.assertEqual(techops_conformance_errors(path, "run-1", "hash"), [])
            self.assertIn("techops_conformance_identity_mismatch", techops_conformance_errors(path, "run-2", "hash"))
            record["files"][0]["validation"] = ""
            path.write_text(json.dumps(record))
            self.assertIn("techops_conformance_file_mapping_incomplete", techops_conformance_errors(path, "run-1", "hash"))

    def test_techops_planning_test_permission_respects_user_restrictions(self):
        from scripts import runtime_checks
        with tempfile.TemporaryDirectory() as directory:
            root = Path(directory)
            final = root / "finalization_packet.json"
            final.write_text(json.dumps({"identity": {"Lifecycle": "planning"}}))
            packet = {"agent": "dependency_analyst", "lifecycle": "planning", "finalization_packet": str(final),
                      "worker_contract": {"contract": "/package/playbooks/techops_issue_remediation.md"},
                      "run_input_manifest": {"inputs": []}}
            trace = {"spawn": {"dispatch_file": str(root / "dispatch")}, "tool_trace": [
                {"tool": "exec_command", "arguments": {"cmd": "bazel test //service:focused"}}]}
            def check():
                with patch.object(runtime_checks, "_verified_dispatch_content", return_value="prefix\n" + json.dumps(packet) + "\n"):
                    return runtime_checks.planning_permission_errors(trace)
            self.assertIn("planning_operation_not_authorized:test_run", check())
            for command in ("bazel test //...", "go test ./...", "python3 -m unittest discover", "pytest",
                            "python3 -m pytest -q"):
                trace["tool_trace"][0]["arguments"]["cmd"] = command
                self.assertIn("planning_operation_not_authorized:test_run", check())
            packet["run_input_manifest"]["inputs"].append({"Authority": "User", "Classification": "execution authorization",
                                                           "Status": "Approved", "Authorized operations": ["test_run"]})
            self.assertEqual(check(), [])
            packet["run_input_manifest"]["inputs"] = []
            trace["tool_trace"][0]["arguments"]["cmd"] = "bazel build //service:binary"
            self.assertIn("planning_operation_not_authorized:build_run", check())
            trace["tool_trace"][0]["arguments"]["cmd"] = "bazel test //service:focused"
            packet["run_input_manifest"]["inputs"].append({"Authority": "User", "Classification": "execution restriction",
                                                           "Denied operations": ["test_run"]})
            self.assertIn("planning_operation_not_authorized:test_run", check())
            packet["run_input_manifest"]["inputs"].append({"Authority": "User", "Classification": "execution authorization",
                                                           "Status": "Approved", "Authorized operations": ["test_run"]})
            self.assertIn("planning_operation_not_authorized:test_run", check())
            packet["agent"] = "sentry_solution_architect"
            packet["worker_contract"]["contract"] = "/package/playbooks/sentry_issue_remediation.md"
            packet["run_input_manifest"]["inputs"] = []
            self.assertIn("planning_operation_not_authorized:test_run", check())
            packet["run_input_manifest"]["inputs"].append({"Authority": "User", "Classification": "execution authorization",
                                                           "Status": "Approved", "Authorized operations": ["test_run"]})
            self.assertEqual(check(), [])
            packet["agent"] = "current_state_investigator"
            packet["run_input_manifest"]["inputs"] = []
            self.assertIn("planning_operation_not_authorized:test_run", check())

    def test_integration_decision_requires_reason_and_current_evidence(self):
        from scripts.runtime_checks import techops_integration_decision_errors
        record = {"decision": "required", "reason": "Report crosses a service boundary", "evidence_refs": "E-ISS-1"}
        self.assertEqual(techops_integration_decision_errors(record, {"E-ISS-1"}), [])
        self.assertEqual(techops_integration_decision_errors({**record, "decision": "not_required"}, {"E-ISS-1"}), [])
        self.assertIn("techops_integration_decision_invalid",
                      techops_integration_decision_errors({**record, "decision": "maybe"}, {"E-ISS-1"}))
        self.assertIn("techops_integration_reason_required",
                      techops_integration_decision_errors({**record, "reason": ""}, {"E-ISS-1"}))
        self.assertIn("techops_integration_evidence_required", techops_integration_decision_errors(record, set()))

    def test_standard_required_integration_must_complete(self):
        packet = {"identity": {"Playbook / version": "techops_issue_remediation.md / 0.5.33", "Lifecycle": "planning"},
                  "worker_results": [{"Worker": "issue-evidence", "Outcome": "complete"},
                                     {"Worker": "fix-design", "Outcome": "complete"}],
                  "evidence": [{"Evidence ID": "E-ISS-1"}],
                  "integration_decision": {"decision": "required", "reason": "Service boundary",
                                           "evidence_refs": "E-ISS-1"}}
        with patch.object(planning_contracts, "_worker_runtime_audit_errors", return_value=[]):
            errors = planning_contracts._techops_planning_contract_errors(packet, Path("/tmp/packet.json"), pre_handoff=True)
            self.assertIn("techops_required_integration_incomplete", errors)
            packet["integration_decision"]["decision"] = "not_required"
            errors = planning_contracts._techops_planning_contract_errors(packet, Path("/tmp/packet.json"), pre_handoff=True)
            self.assertNotIn("techops_required_integration_incomplete", errors)

    def test_fix_design_waits_for_required_integration(self):
        packet = {"identity": {"Requested profile": "standard"},
                  "worker_results": [{"Worker": "issue-evidence", "Outcome": "complete"},
                                     {"Worker": "failure-path", "Outcome": "complete"}],
                  "evidence": [{"Evidence ID": "E-ISS-1"}],
                  "integration_decision": {"decision": "required", "reason": "Service boundary",
                                           "evidence_refs": "E-ISS-1"}}
        self.assertIn("techops_design_prerequisites_incomplete", planning_contracts.techops_design_gate_errors(packet))
        packet["worker_results"].append({"Worker": "repository-integration", "Outcome": "complete"})
        self.assertEqual(planning_contracts.techops_design_gate_errors(packet), [])
        packet["worker_results"].pop()
        packet["integration_decision"]["decision"] = "not_required"
        self.assertEqual(planning_contracts.techops_design_gate_errors(packet), [])
        packet["identity"]["Requested profile"] = "deep"
        self.assertIn("techops_design_prerequisites_incomplete", planning_contracts.techops_design_gate_errors(packet))

    def test_fix_design_activation_rejects_missing_required_integration(self):
        with tempfile.TemporaryDirectory() as directory:
            run = prepare.prepare_run(Path(directory), "DESIGN-GATE", "techops_issue_remediation", None, False)
            packet_path = Path(run["finalization_packet"])
            packet = json.loads(packet_path.read_text())
            packet["worker_results"] = [{"Worker": "issue-evidence", "Outcome": "complete"},
                                        {"Worker": "failure-path", "Outcome": "complete"}]
            packet["evidence"] = [{"Evidence ID": "E-ISS-1"}]
            packet["integration_decision"] = {"decision": "required", "reason": "Service boundary",
                                              "evidence_refs": "E-ISS-1"}
            packet_path.write_text(json.dumps(packet))
            bundle = run["activation_packet_bundle"]
            errors = runtime.activation_packet_errors(Path(bundle["path"]), "solution_architect", bundle["sha256"])
            self.assertIn("techops_design_prerequisites_incomplete", errors)

    def test_fix_design_followup_checks_upstream_proofs_without_removing_accepted_design(self):
        with tempfile.TemporaryDirectory() as directory:
            run = prepare.prepare_run(Path(directory), "DESIGN-FOLLOWUP", "techops_issue_remediation", None, False)
            packet_path = Path(run["finalization_packet"])
            packet = json.loads(packet_path.read_text())
            names = ["issue-evidence", "failure-path", "repository-integration", "fix-design", "handoff"]
            packet["worker_results"] = [{"Worker": name, "Outcome": "complete"} for name in names]
            packet["runtime_audits"] = [{"Worker": name} for name in names]
            packet["terminal_observations"] = [{"Provider handle": "/root/design"}]
            packet["evidence"] = [{"Evidence ID": "E-ISS-1"}]
            packet["integration_decision"] = {"decision": "required", "reason": "Service boundary",
                                              "evidence_refs": "E-ISS-1"}
            bundle = run["activation_packet_bundle"]
            required = set(names[:3])
            def merged(value, bindings, root):
                self.assertEqual({row["Worker"] for row in value["worker_results"]}, required)
                return []
            def audit(value, path, completed):
                self.assertEqual(completed, required)
                self.assertEqual({row["Worker"] for row in value["runtime_audits"]}, required)
                self.assertEqual(value["terminal_observations"], [])
                return []
            packet_path.write_text(json.dumps(packet))
            original = packet_path.read_bytes()
            with patch("scripts.merge_techops_result.merged_result_errors", side_effect=merged), \
                 patch.object(planning_contracts, "_worker_runtime_audit_errors", side_effect=audit) as checked:
                errors = runtime.activation_packet_errors(Path(bundle["path"]), "solution_architect", bundle["sha256"])
                checked.assert_called_once()
                self.assertNotIn("worker_runtime_audits_incomplete", errors)
            self.assertEqual(packet_path.read_bytes(), original)
            with patch("scripts.merge_techops_result.merged_result_errors", return_value=[]), \
                 patch.object(planning_contracts, "_worker_runtime_audit_errors",
                              return_value=["worker_trace_stale:failure-path"]):
                self.assertIn("worker_trace_stale:failure-path", runtime.activation_packet_errors(
                    Path(bundle["path"]), "solution_architect", bundle["sha256"]))
            packet["runtime_audits"] = [row for row in packet["runtime_audits"] if row["Worker"] != "failure-path"]
            packet_path.write_text(json.dumps(packet))
            with patch("scripts.merge_techops_result.merged_result_errors", return_value=[]):
                self.assertIn("worker_runtime_audits_incomplete", runtime.activation_packet_errors(
                    Path(bundle["path"]), "solution_architect", bundle["sha256"]))

    def test_reproduction_record_distinguishes_results_and_requires_evidence(self):
        from scripts.runtime_checks import techops_reproduction_errors
        record = {"status": "unable_to_attempt", "expected": "Saved values persist",
                  "observed": "No runtime check performed", "check": "Inspected current save path",
                  "environment": "Local checkout", "revision": "abc1234", "limitation": "Fixture unavailable",
                  "evidence_refs": "E-FP-1"}
        self.assertEqual(techops_reproduction_errors(record, {"E-FP-1"}), [])
        for status in ("reproduced", "verified_by_evidence", "not_reproduced"):
            self.assertEqual(techops_reproduction_errors({**record, "status": status}, {"E-FP-1"}), [])
        self.assertIn("techops_reproduction_status_invalid",
                      techops_reproduction_errors({**record, "status": "passed"}, {"E-FP-1"}))
        self.assertIn("techops_reproduction_evidence_required",
                      techops_reproduction_errors(record, {"E-FP-2"}))
        self.assertIn("techops_reproduction_field_required:check",
                      techops_reproduction_errors({**record, "check": ""}, {"E-FP-1"}))

    def test_failure_path_result_requires_reproduction_record(self):
        from scripts.merge_techops_result import validated_result
        template = json.loads((prepare.ROOT / "templates/finalization_packet.json").read_text())
        packet = copy.deepcopy(template)
        packet["identity"].update({"Run ID": "run-1", "Lifecycle": "planning"})
        for name in ("worker_results", "evidence", "claims", "decisions", "actions"):
            packet[name] = []
        result = {"run_id": "run-1", "worker_result": {
            **dict.fromkeys(template["worker_results"][0], "Evidence"),
            "Worker": "failure-path", "Outcome": "complete"},
            "evidence": [{**dict.fromkeys(template["evidence"][0], "Evidence"), "Evidence ID": "E-FP-1"}]}
        bindings = {"playbook": "techops_issue_remediation", "lifecycle": "planning",
                    "worker_contracts": {"dependency_analyst": {}}}
        with self.assertRaisesRegex(ValueError, "techops_reproduction_record_required"):
            validated_result(packet, result, bindings, "dependency_analyst")
        result["reproduction"] = {"status": "unable_to_attempt", "expected": "Saved values persist",
            "observed": "No runtime check performed", "check": "Inspected current save path",
            "environment": "Local checkout", "revision": "abc1234", "limitation": "Fixture unavailable",
            "evidence_refs": "E-FP-1"}
        accepted = validated_result(packet, result, bindings, "dependency_analyst")
        self.assertEqual(accepted["reproduction"], result["reproduction"])
        from scripts.merge_techops_result import merged_result_errors
        from scripts.work_record_format import _mapping_table
        from scripts.validation.markdown import markdown_table
        with tempfile.TemporaryDirectory() as directory:
            root = Path(directory)
            source = root / "failure_path_result.json"
            source.write_text(json.dumps(result))
            bindings["worker_contracts"]["dependency_analyst"]["result"] = str(source)
            table = "# TechOps Reproduction\n\n" + _mapping_table(accepted["reproduction"])
            rows = markdown_table(table, "# TechOps Reproduction")
            accepted["reproduction"] = {row["Field"]: row["Value"] for row in rows}
            self.assertNotIn("worker_owned_record_changed:failure-path:reproduction",
                             merged_result_errors(accepted, bindings, root, table_projection=True))
            accepted["reproduction"]["status"] = "reproduced"
            self.assertIn("worker_owned_record_changed:failure-path:reproduction",
                          merged_result_errors(accepted, bindings, root, table_projection=True))

    def test_planning_checks_require_supported_evidence(self):
        checks = [{"Check": name, "Status": "not_applicable" if name == "history_reconciliation" else "passed", "Evidence refs": "E-001",
                   "Detail": "Current-run owning worker evidence"} for name in runtime.TECHOPS_CHECKS]
        self.assertEqual(runtime.techops_check_errors(checks, {"E-001"}), [])
        self.assertTrue(runtime.techops_check_errors(checks[:-1], {"E-001"}))
        checks[0]["Evidence refs"] = "E-999"
        self.assertTrue(runtime.techops_check_errors(checks, {"E-001"}))

    def test_missing_trace_retrieval_is_not_an_audit(self):
        packet = {
            "identity": {"Playbook / version": "playbooks/techops_issue_remediation.md / 0.5.3",
                         "Lifecycle": "planning"},
            "worker_results": [{"Worker": "fix-design", "Outcome": "complete"}],
            "evidence": [{"Evidence ID": "E-001"}],
            "techops_checks": [{"Check": name, "Status": "not_applicable" if name == "history_reconciliation" else "passed", "Evidence refs": "E-001",
                                "Detail": "Owning worker evidence"} for name in runtime.TECHOPS_CHECKS],
            "runtime_audits": [{"Worker": "fix-design", "Provider handle": "/root/design",
                                "Provider status": "completed", "Last dispatch at": "2026-10-07T23:40:00Z",
                                "Observed at": "2026-10-07T23:53:10Z", "Status source": "list_agents"}],
        }
        errors = finalizer._techops_planning_contract_errors(packet, Path("/tmp/finalization_packet.json"))
        self.assertIn("worker_trace_retrieval_evidence_required:fix-design", errors)
        packet["runtime_audits"][0]["Trace retrieval"] = "unavailable: read_thread returned permission_denied"
        packet["worker_results"][0]["Uncertainties / blockers"] = "context-unverified"
        self.assertEqual(finalizer._techops_planning_contract_errors(packet, Path("/tmp/packet.json")), [])

        with tempfile.TemporaryDirectory(prefix="techops-audit-") as directory:
            packet_path = Path(directory) / "packet.json"
            trace_path = packet_path.with_name("trace.json")
            packet["runtime_audits"][0]["Trace path"] = str(trace_path)
            trace = {"spawn": {"activation_packet_delivered": True}, "tool_trace": [],
                     "last_dispatch_at": "2026-10-07T23:40:00Z"}
            trace_path.write_text(json.dumps(trace))
            self.assertIn("worker_fan_in_guard_receipt_required:fix-design",
                          finalizer._techops_planning_contract_errors(packet, packet_path))
            trace["events"] = [{"action": "fan_in", "provider_status": "completed"}]
            trace["tool_trace"] = [{"tool": "exec_command", "arguments": {"cmd": "cat /tmp/.codex/memories/raw_memories.md"}}]
            trace_path.write_text(json.dumps(trace))
            self.assertTrue(any("forbidden_context_reference" in error
                                for error in finalizer._techops_planning_contract_errors(packet, packet_path)))
            trace["tool_trace"] = []
            trace["last_dispatch_at"] = "2026-10-07T23:39:00Z"
            trace_path.write_text(json.dumps(trace))
            self.assertIn("worker_trace_stale:fix-design",
                          finalizer._techops_planning_contract_errors(packet, packet_path))

    def test_blocked_publication_has_one_schema_status(self):
        packet = {
            "identity": {"State": "blocked", "Finalization schema": "Pending"},
            "finalization": {"Finalization schema": "Pending"}, "durable_artifacts": [],
            "handoff": {"execution": "no source changes; awaiting Coordinator packet validation and packaged finalization; runtime not released"},
        }
        finalizer._reconcile_runtime_state(packet, [{"Runtime status": "Blocked"}])
        self.assertNotIn("Finalization schema", packet["identity"])
        self.assertEqual(packet["finalization"]["Finalization schema"], "Passed for blocked work record")
        self.assertNotIn("awaiting Coordinator", packet["handoff"]["execution"])
        self.assertIn("runtime not released", packet["handoff"]["execution"])

    def test_techops_summary_is_not_a_readiness_token(self):
        packet = {"identity": {"Playbook / version": "playbooks/techops_issue_remediation.md / 0.5.33",
                               "State": "awaiting_input", "Workflow outcome": "completed",
                               "Engineering outcome": "partially_solved"},
                  "handoff": {"workflow_result": "The source stages edits; a draft-only persistence plan is proposed; production is unverified.",
                              "implementation_plan": "/tmp/implementation_plan.md", "execution": "planning only",
                              "provenance": "techops_issue_remediation", "established": ["The callback stages edits."],
                              "artifacts": ["/tmp/plan.md"],
                              "next_action": {"owner": "Coordinator", "action": "Reconcile runtime proof",
                                              "complete_when": "Fresh worker observations are available"}}}
        finalizer._validate_handoff(packet, check_provenance=False)
        for token in ("ready_for_implementation", "Ready for implementation", "blocked", "designed", "plan_only",
                      "Partially answered", "Answered"):
            with self.subTest(token=token):
                packet["handoff"]["workflow_result"] = token
                with self.assertRaisesRegex(ValueError, "plain-language work summary"):
                    finalizer._validate_handoff(packet, check_provenance=False)
        packet["identity"]["Playbook / version"] = "playbooks/feature_delivery.md / 0.5.33"
        finalizer._validate_handoff(packet, check_provenance=False)

    def test_terminal_failure_preserves_work_summary_without_publishing(self):
        with tempfile.TemporaryDirectory() as directory:
            root = Path(directory)
            packet_path = root / "finalization_packet.json"
            packet = {"identity": {"Engineering state": "designed"}, "handoff": {
                "workflow_result": "Source stages metadata; a draft-save plan is proposed; production remains unverified.",
                "implementation_plan": str(root / "implementation_plan.md"),
                "established": ["The update path carries name, description and subject."],
                "best_current_explanations": [{"explanation": "Dialog update was staged", "confidence": "medium",
                                               "reason": "Source trace only"}],
                "next_action": {"owner": "Engineering", "action": "Confirm Save sequence", "complete_when": "Fresh read agrees"},
                "artifacts": [str(root / "fix_design.md")], "execution": "No source changes or tests",
                "provenance": "fixture; not independently audited"}}
            packet_path.write_text(json.dumps(packet))
            record = root / "work_record.md"
            record.write_text("prepared skeleton\n")
            before = packet_path.read_bytes()
            receipt = root / "finalization_failure.json"
            receipt.write_text(json.dumps({"status": "failed", "errors": ["terminal_observation_stale"]}))
            output = io.StringIO()
            arguments = ["finalizer", "--packet", str(packet_path), "--closure", str(root / "runtime_closure.json"),
                         "--record", str(record)]
            with patch.object(sys, "argv", arguments), patch.object(finalizer, "finalize", side_effect=ValueError("terminal_observation_stale")), redirect_stdout(output):
                self.assertEqual(finalizer.main(), 2)
            text = output.getvalue()
            for label in ("Workflow-framework validation: failed", "Workflow result:", "Engineering state:",
                          "What we established:", "Best current explanations:", "Next action:", "Complete when:",
                          "Artifacts:", "Execution:", "Provenance:"):
                self.assertIn(label, text)
            for detail in ("name, description and subject", "Dialog update was staged", "confidence: medium",
                           "Confirm Save sequence", "terminal_observation_stale"):
                self.assertIn(detail, text)
            self.assertNotIn("finalization_failure.json", text)
            self.assertTrue(receipt.is_file())
            self.assertNotIn("Workflow-framework validation: passed", text)
            self.assertNotIn("Tip: Developer Workflows", text)
            self.assertIn("unverified", text)
            self.assertEqual(record.read_text(), "prepared skeleton\n")
            self.assertEqual(packet_path.read_bytes(), before)
            self.assertEqual((packet_path.parent / "handoff_failure.md").read_text().strip(),
                             text[text.index("Workflow-framework validation: failed"):].strip())
            for flag in ("--check-packet", "--pre-release"):
                with patch.object(sys, "argv", arguments + [flag]), patch.object(finalizer, "finalize", side_effect=ValueError("failure")), redirect_stdout(io.StringIO()) as feedback:
                    self.assertEqual(finalizer.main(), 2)
                self.assertNotIn("What we established:", feedback.getvalue())
            packet["handoff"]["workflow_result"] = "Ready for implementation"
            packet_path.write_text(json.dumps(packet))
            failed_summary = finalizer.failure_handoff(packet_path, "invalid result token")
            self.assertIn("Provisional work summary: The update path", failed_summary)
            self.assertNotIn("Provisional work summary: Ready for implementation", failed_summary)
            packet_path.write_text("[]")
            self.assertIn("No accepted worker result", finalizer.failure_handoff(packet_path, "invalid packet"))
            packet["handoff"]["artifacts"].append("invalid\0path")
            packet_path.write_text(json.dumps(packet))
            self.assertIn("Unrenderable recorded artifact", finalizer.failure_handoff(packet_path, "invalid artifact"))
            packet["handoff"]["artifacts"].pop()
            packet_path.write_text("not JSON")
            self.assertIn("validation: failed", finalizer.failure_handoff(packet_path, "invalid JSON"))
            # Exercise the real CLI failure route, without mocked publication.
            packet_path.write_text(json.dumps(packet))
            result = subprocess.run([sys.executable, str(finalizer.ROOT / "scripts/finalize_work_record.py"),
                                     *arguments[1:]], capture_output=True, text=True)
            self.assertEqual(result.returncode, 2)
            self.assertIn("What we established:", result.stdout)
            self.assertEqual(record.read_text(), "prepared skeleton\n")

    def test_followup_requires_matching_fresh_audit_and_closure(self):
        audit = {"Worker": "handoff", "Provider handle": "/root/handoff", "Provider status": "completed",
                 "Last dispatch at": "2026-10-09T02:23:38Z", "Observed at": "2026-10-09T02:18:00Z",
                 "Status source": "list_agents", "Trace path": "",
                 "Trace retrieval": "unavailable: no provider thread UUID mapping"}
        packet = {"runtime_audits": [audit], "worker_results": [{"Worker": "handoff",
                  "Uncertainties / blockers": "context-unverified"}],
                  "terminal_observations": [{**audit, "Last dispatch at": "2026-10-09T02:19:39Z"}]}
        path = Path("/tmp/packet.json")
        errors = finalizer._worker_runtime_audit_errors(packet, path, {"handoff"})
        self.assertIn("terminal_closure_worker_audit_stale", errors)
        self.assertIn("terminal_observation_stale:/root/handoff", errors)
        audit["Observed at"] = "2026-10-09T02:25:00Z"
        packet["terminal_observations"] = [dict(audit)]
        self.assertEqual(finalizer._worker_runtime_audit_errors(packet, path, {"handoff"}), [])
        # Thread tools require an actual UUID even when the collaboration handle is valid.
        audit.update({"Status source": "read_thread", "Thread ID": "/root/handoff"})
        self.assertIn("terminal_observation_thread_id_required:/root/handoff",
                      runtime.terminal_observation_errors([audit], ["/root/handoff"]))

    def test_techops_label(self):
        packet = {"identity": {"Playbook / version": "playbooks/techops_issue_remediation.md / 0.5.3"},
                  "playbook_selection": {"Primary goal": "Issue remediation"}}
        self.assertEqual(finalizer._blocked_snapshot_label(packet), "TechOps planning")


if __name__ == "__main__":
    unittest.main()
