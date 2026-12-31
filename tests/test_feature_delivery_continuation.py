"""Regressions for the planning-to-delivery continuation and handoff seams."""

import copy
import hashlib
import json
import os
import subprocess
import sys
import tempfile
import unittest
from datetime import datetime, timedelta, timezone
from pathlib import Path
from uuid import UUID
from unittest.mock import patch

from scripts import prepare_run as preparation
from scripts import finalize_work_record as finalizer
from scripts import validate_worker_runtime as runtime
from scripts.asset_manifest import asset_gate_errors
from scripts.run_input_manifest import load_manifest
from scripts.review_evidence import delivery_evidence_fixture, PLAN_FIXTURE
from tests.worker_response_support import stage_worker_response


class FeatureDeliveryContinuation(unittest.TestCase):
    def test_delivery_assignment_requires_unchanged_accepted_design(self):
        with tempfile.TemporaryDirectory() as directory:
            root = Path(directory).resolve()
            design = root / "feature_design.md"
            design.write_text("Approved validation details\n")
            companion = {"path": str(design), "sha256": hashlib.sha256(design.read_bytes()).hexdigest()}
            packet = {"required_prefix": "Coordinator initialization: complete",
                      "finalization_packet": str(root / "finalization_packet.json"),
                      "worker_contract": {"accepted_design": companion}}
            assignment = {"objective": "Review the approved delivery", "input_paths": [str(design)]}
            with self.assertRaisesRegex(ValueError, "accepted_design_assignment_required"):
                runtime.activation_message(packet, {"objective": assignment["objective"]})
            self.assertIn(str(design), runtime.activation_message(packet, assignment))
            design.write_text("Changed design\n")
            with self.assertRaisesRegex(ValueError, "accepted_design_changed"):
                runtime.activation_message(packet, assignment)

    def test_dependent_workers_require_completed_context_and_asset_gate(self):
        with tempfile.TemporaryDirectory() as directory:
            root = Path(directory)
            (root / "plan.md").write_text("supplied guidance\n")
            run = preparation.prepare_run(root, "ITEM-CONTEXT", "feature_delivery", None, False,
                                          input_manifest=self.inputs(root))
            bundle = run["activation_packet_bundle"]
            packet_path = Path(run["finalization_packet"])
            for outcome in (None, "blocked", "complete"):
                packet = json.loads(packet_path.read_text())
                rows = [] if outcome is None else [{"Worker": "feature-context", "Outcome": outcome}]
                packet["worker_results"] = rows
                packet["workers"] = rows
                packet_path.write_text(json.dumps(packet))
                for role in ("dependency_analyst", "repository_integrator", "solution_architect"):
                    errors = runtime.activation_packet_errors(Path(bundle["path"]), role, bundle["sha256"])
                    with self.subTest(outcome=outcome, role=role):
                        if outcome != "complete":
                            self.assertIn("feature_context_not_complete", errors)
                        else:
                            self.assertTrue(any(error.startswith("feature_asset_gate_invalid:") for error in errors))

    def test_design_requires_current_analysis_on_start_recovery_and_revision(self):
        with tempfile.TemporaryDirectory() as directory:
            root = Path(directory)
            (root / "plan.md").write_text("supplied guidance\n")
            run = preparation.prepare_run(root, "ITEM-DESIGN", "feature_delivery", None, False,
                                          input_manifest=self.inputs(root))
            path = Path(run["finalization_packet"])
            bundle = run["activation_packet_bundle"]
            packet = json.loads(path.read_text())
            rows = [{"Worker": name, "Outcome": "complete"} for name in
                    ("feature-context", "impact-analysis", "repository-integration", "feature-design")]
            packet["workers"] = rows[:1]
            packet["worker_results"] = rows[:1]

            def check():
                path.write_text(json.dumps(packet))
                with patch("scripts.asset_manifest.asset_gate_errors", return_value=[]):
                    return runtime.activation_packet_errors(Path(bundle["path"]), "solution_architect", bundle["sha256"])

            self.assertTrue(any(error.startswith("feature_design_prerequisites_incomplete:impact-analysis")
                                for error in check()))
            packet["recovery"] = {"Prior run ID": "ITEM-DESIGN-old"}
            packet["workers"] = rows[:2]
            packet["worker_results"] = rows[:2]
            bindings = json.loads((path.parent / "role_bindings.json").read_text())
            packet["identity"]["Requested profile"] = "deep"
            self.assertIn("feature_design_prerequisites_incomplete:repository-integration", check())
            packet["identity"]["Requested profile"] = "standard"
            self.assertIn("worker_runtime_audits_incomplete", check())
            receipts = {"integration.txt": {"agent": "repository_integrator", "run_id": bindings["run_id"]}}
            (path.parent / "activation_receipts.json").write_text(json.dumps(receipts))
            self.assertIn("feature_design_prerequisites_incomplete:repository-integration", check())
            packet["workers"] = packet["worker_results"] = rows
            packet["runtime_audits"] = rows
            rows[2]["Outcome"] = "blocked"
            self.assertIn("feature_design_prerequisites_incomplete:repository-integration", check())
            rows[2]["Outcome"] = "complete"
            with patch("scripts.merge_techops_result.merged_result_errors", return_value=[]), \
                 patch("scripts.planning_contracts._worker_runtime_audit_errors",
                       return_value=["worker_trace_stale:impact-analysis"]) as audit:
                self.assertIn("worker_trace_stale:impact-analysis", check())
                self.assertEqual(audit.call_args.args[2], {row["Worker"] for row in rows[:3]})
                self.assertEqual(audit.call_args.args[0]["runtime_audits"], rows[:3])
                self.assertEqual(json.loads(path.read_text()), packet)

    def inputs(self, root):
        source = root / "inputs.json"
        source.write_text(json.dumps({"inputs": [{
            "Input ID": "PLAN-001", "Input or artifact": "Approved plan",
            "Source or path": str(root / "plan.md"), "Authority": "Approved user decision",
            "Status": "Registered", "Asset source": True,
        }]}))
        return source

    def test_remediation_merger_publishes_review_and_validation_to_required_paths(self):
        with tempfile.TemporaryDirectory() as directory:
            root = Path(directory)
            (root / "plan.md").write_text(PLAN_FIXTURE)
            first = preparation.prepare_run(root, "ITEM-REPORTS", "feature_delivery", None, False,
                                            input_manifest=self.inputs(root))
            artifact_root = Path(first["artifact_root"])
            packet_path = Path(first["finalization_packet"])
            packet = json.loads(packet_path.read_text())
            packet["identity"].update({"Lifecycle": "planning", "State": "ready_for_implementation",
                                      "Requested profile": "standard", "Workflow outcome": "completed"})
            packet_path.write_text(json.dumps(packet))
            plan_path = artifact_root / "implementation_plan.md"
            plan_path.write_text(PLAN_FIXTURE)
            (artifact_root / "runtime_closure.json").write_text(json.dumps({"runtime_closure": [{
                "Run or stage": "planning", "Receipt owner": "Coordinator", "Completed worker handles": "/root/handoff",
                "Runtime status": "Released", "Remaining active handles": "None",
                "Closure evidence or blocker": "Provider confirmed the planning worker closed"}]}))
            # This test starts from a synthetic planning packet; the shipped-command test verifies publication.
            with patch.object(preparation, "_verify_ready_planning"):
                run = preparation.prepare_run(root, "ITEM-REPORTS", "feature_delivery", None, True,
                    input_manifest=Path(first["run_input_manifest"]["path"]), remediation_reentry=True,
                    approval_reference="Explicit synthetic approval")
            artifact_root = Path(run["artifact_root"])
            packet_path = Path(run["finalization_packet"])
            result_fields = json.loads((preparation.ROOT / "templates/finalization_packet.json").read_text())
            for agent, worker, namespace, report_name in (
                ("reviewer", "review", "RV", "code_review.md"),
                ("tester", "validate", "TE", "validation_report.md"),
            ):
                evidence_id = f"E-{namespace}-001"
                summary = {**dict.fromkeys(result_fields["worker_results"][0], "Synthetic current candidate"),
                           "Worker": worker, "Outcome": "complete", "Evidence / claim refs": evidence_id}
                evidence = {**dict.fromkeys(result_fields["evidence"][0], "Synthetic report fixture"),
                            "Evidence ID": evidence_id}
                result = {"run_id": run["run_id"], "worker_result": summary, "evidence": [evidence],
                          "claims": [], "decisions": [], "actions": []}
                report = f"# {report_name}\nSynthetic complete report from the prepared result envelope.\n"
                trace_path, _ = stage_worker_response(run, agent, result, output=report,
                    provider_handle="/root/" + worker,
                    child_thread_id=str(UUID(int=202 + len(summary["Worker"]))))
                merged = subprocess.run([sys.executable, str(preparation.ROOT / "scripts/merge_techops_result.py"),
                    "--packet", str(packet_path), "--agent", agent, "--trace", str(trace_path)],
                    cwd=preparation.ROOT, capture_output=True, text=True)
                self.assertEqual(merged.returncode, 0, merged.stdout + merged.stderr)
                self.assertEqual((artifact_root / report_name).read_text(), report)
                self.assertEqual(run["worker_contracts"][agent]["output"], str(artifact_root / report_name))

    def test_input_snapshot_survives_output_edits_and_continuation_hash_is_current(self):
        with tempfile.TemporaryDirectory() as directory:
            root = Path(directory)
            (root / "plan.md").write_text("approved version\n")
            source = self.inputs(root)
            result = preparation.prepare_run(root, "ITEM-1", "feature_delivery", None, False,
                                             input_manifest=source)
            manifest_path = Path(result["run_input_manifest"]["path"])
            saved = load_manifest(manifest_path)
            snapshot = Path(saved["inputs"][0]["path"])
            self.assertNotEqual(snapshot, root / "plan.md")
            (root / "plan.md").write_text("updated output\n")
            self.assertEqual(snapshot.read_text(), "approved version\n")
            result = preparation.prepare_run(root, "ITEM-1", "feature_delivery", None, True,
                                             input_manifest=manifest_path)
            packet = json.loads(Path(result["finalization_packet"]).read_text())
            digest = hashlib.sha256(manifest_path.read_bytes()).hexdigest()
            self.assertEqual(packet["identity"]["Run input manifest hash"], digest)
            self.assertEqual(packet["run_input_manifest"]["sha256"], digest)
            self.assertEqual(packet["inputs"], load_manifest(manifest_path)["inputs"])
            _, errors = finalizer._feature_expected_inputs(packet, manifest_path.parent)
            self.assertEqual(errors, [])
            packet["identity"]["Run input manifest hash"] = "0" * 64
            self.assertTrue(finalizer._feature_expected_inputs(packet, manifest_path.parent)[1])
            packet["identity"]["Run input manifest hash"] = digest
            packet["inputs"][0]["Authority"] = "Changed without an input observation"
            self.assertTrue(finalizer._feature_expected_inputs(packet, manifest_path.parent)[1])

    def test_reentry_rebinds_carried_asset_inputs_without_rewriting_history(self):
        with tempfile.TemporaryDirectory() as directory:
            root = Path(directory)
            work_item = "ITEM-219"
            jira_url = f"https://example.atlassian.net/browse/{work_item}"
            jira_input = {"Input ID": "IN-001", "Input or artifact": f"Jira {work_item}",
                          "Source or path": jira_url, "Authority": "User", "Status": "Registered",
                          "Classification": "work item"}
            planning = preparation.prepare_run(root, work_item, "feature_delivery", None, False,
                                               input_data={"inputs": [jira_input]})
            packet_path = Path(planning["finalization_packet"])
            artifact_root = packet_path.parent
            packet = json.loads(packet_path.read_text())
            packet["identity"].update({"State": "ready_for_implementation", "Workflow outcome": "completed"})
            packet_path.write_text(json.dumps(packet))
            (artifact_root / "implementation_plan.md").write_text(PLAN_FIXTURE)
            (artifact_root / "runtime_closure.json").write_text(json.dumps({"runtime_closure": [{
                "Run or stage": "planning", "Receipt owner": "Coordinator",
                "Completed worker handles": "/root/handoff", "Runtime status": "Released",
                "Remaining active handles": "None", "Closure evidence or blocker": "Provider confirmed release",
            }]}))
            asset_path = artifact_root / "asset_manifest.json"
            asset = {"schema_version": 1, "status": "passed", "work_item": work_item, "assets": [],
                     "sources": [{"source_id": "SRC-JIRA", "input_id": "IN-001", "kind": "jira_issue_attachments",
                                  "locator": jira_url, "requiredness": "required", "discovery_status": "empty",
                                  "discovery_method": "Jira attachment list", "limitation": "No attachments or links",
                                  "remote_link_inventory": {"status": "empty", "method": "Jira remote link list",
                                                            "locators": []},
                                  "asset_ids": [], "evidence_refs": ["E-JIRA-001"]}],
                     "gate": {"inventory_complete": True, "all_assets_accounted_for": True,
                              "all_available_assets_reviewed": True, "all_material_assets_linked": True,
                              "reviewed_before_plan": True, "unresolved_asset_ids": [], "blocking_source_ids": []}}
            asset_path.write_text(json.dumps(asset))
            original = asset_path.read_bytes()
            inputs_path = artifact_root / "run_inputs.json"
            self.assertEqual(asset_gate_errors(asset_path, inputs_path, work_item), [])
            new_inputs = [{"Input ID": "IN-001", "Input or artifact": "Approve implementation",
                           "Source or path": "Current request", "Authority": "User", "Status": "Approved"},
                          {**jira_input, "Input ID": "IN-002"}]
            with patch.object(preparation, "_verify_ready_planning"):
                with self.assertRaisesRegex(ValueError, "asset_manifest_input_binding_ambiguous:SRC-JIRA"):
                    preparation.prepare_run(root, work_item, "feature_delivery", None, True, remediation_reentry=True,
                        input_data={"inputs": [*new_inputs, {**jira_input, "Input ID": "IN-003"}]},
                        approval_reference="User approved plan")
                self.assertEqual(asset_path.read_bytes(), original)
                reentry = preparation.prepare_run(root, work_item, "feature_delivery", None, True,
                    remediation_reentry=True, input_data={"inputs": new_inputs}, approval_reference="User approved plan")
            rebound = json.loads(asset_path.read_text())
            self.assertEqual(asset_gate_errors(asset_path, inputs_path, work_item), [])
            self.assertEqual(rebound["sources"][0].pop("input_id"), "IN-002")
            asset["sources"][0].pop("input_id")
            self.assertEqual(rebound, asset)
            archived = Path(reentry["archived_prior_run"])
            files = json.loads((archived / "archive_manifest.json").read_text())["files"]
            archived_asset, = [row for row in files if row["path"] == "asset_manifest.json"]
            self.assertEqual((archived / archived_asset["snapshot"]).read_bytes(), original)

    def test_reentry_requires_approval_preserves_history_and_resets_delivery_state(self):
        with tempfile.TemporaryDirectory() as directory:
            root = Path(directory)
            (root / "plan.md").write_text("approved plan\n")
            result = preparation.prepare_run(root, "ITEM-2", "feature_delivery", None, False,
                                             input_manifest=self.inputs(root), execution_profile="deep")
            artifact_root = Path(result["artifact_root"])
            packet_path = artifact_root / "finalization_packet.json"
            prior = json.loads(packet_path.read_text())
            prior["identity"].update({"Lifecycle": "planning", "State": "ready_for_implementation",
                                      "Requested profile": "deep", "Workflow outcome": "completed"})
            prior["decisions"] = [{"Decision": "Keep accepted compatibility rule"}]
            packet_path.write_text(json.dumps(prior))
            (artifact_root / "implementation_plan.md").write_text(PLAN_FIXTURE)
            (artifact_root / "runtime_closure.json").write_text(json.dumps({"runtime_closure": [{
                "Run or stage": "planning", "Receipt owner": "Coordinator",
                "Completed worker handles": "/root/handoff", "Runtime status": "Released",
                "Remaining active handles": "None", "Closure evidence or blocker": "Provider close confirmed release of /root/handoff",
            }]}))
            with self.assertRaisesRegex(ValueError, "approval_reference_required"):
                preparation.prepare_run(root, "ITEM-2", "feature_delivery", None, True,
                                        input_manifest=Path(result["run_input_manifest"]["path"]), remediation_reentry=True)
            old_bytes = packet_path.read_bytes()
            plan = artifact_root / "implementation_plan.md"
            plan.write_text("Unassessed schema proposal\n")
            with self.assertRaisesRegex(ValueError, "remediation_plan_evidence_required"):
                preparation.prepare_run(root, "ITEM-2", "feature_delivery", None, True,
                    input_manifest=self.inputs(root), remediation_reentry=True, approval_reference="User approved plan")
            self.assertEqual(packet_path.read_bytes(), old_bytes)
            self.assertFalse((artifact_root / "runs").exists())
            plan.write_text(PLAN_FIXTURE)
            closure_path = artifact_root / "runtime_closure.json"
            closed_bytes = closure_path.read_bytes()
            closure_path.write_text(closed_bytes.decode().replace('"Released"', '"Blocked"'))
            with self.assertRaisesRegex(ValueError, "prior_worker_runtime_closure_required"):
                preparation.prepare_run(root, "ITEM-2", "feature_delivery", None, True,
                                        input_manifest=Path(result["run_input_manifest"]["path"]),
                                        remediation_reentry=True, approval_reference="Explicit user approval")
            self.assertEqual(packet_path.read_bytes(), old_bytes)
            self.assertFalse((artifact_root / "runs").exists())
            closure_path.write_bytes(closed_bytes)
            # Publication is exercised by the shipped-command path; this fixture isolates archive behavior.
            with patch.object(preparation, "_verify_ready_planning"):
                result = preparation.prepare_run(root, "ITEM-2", "feature_delivery", None, True,
                                                 input_manifest=Path(result["run_input_manifest"]["path"]),
                                                 remediation_reentry=True, approval_reference="User approval in current turn")
            current = json.loads(packet_path.read_text())
            archived = Path(result["archived_prior_run"])
            self.assertEqual((archived / "finalization_packet.json").read_bytes(), old_bytes)
            self.assertNotEqual(current["identity"]["Run ID"], prior["identity"]["Run ID"])
            self.assertEqual(current["identity"]["Lifecycle"], "remediation")
            self.assertEqual(current["identity"]["Profile status"], "requested")
            self.assertEqual(current["identity"]["Engineering outcome"], "unknown")
            self.assertEqual(current["identity"]["Requested profile"], "deep")
            self.assertEqual(current["decisions"], prior["decisions"])
            self.assertEqual(current["worker_results"], [])
            self.assertEqual((artifact_root / "implementation_plan.md").read_text(), PLAN_FIXTURE)
            self.assertEqual(current["reentry"]["Approved plan SHA256"],
                             hashlib.sha256(PLAN_FIXTURE.encode()).hexdigest())
            packets = json.loads(Path(result["activation_packet_bundle"]["path"]).read_text())["packets"]
            self.assertIn("before_source_change_guard", packets["implementer"]["worker_contract"])
            self.assertIn("ask the Coordinator to run the parent-bound source-change guard",
                          packets["implementer"]["worker_contract"]["instructions"])
            bindings_path = artifact_root / "role_bindings.json"
            bindings = json.loads(bindings_path.read_text())
            parent_id = str(UUID(int=303))
            provider = root / "provider.jsonl"
            ledger_path = artifact_root / "runtime_dispatches.json"
            started = datetime.now(timezone.utc).replace(microsecond=0)
            bindings["runtime_evidence"].update({"run_started_at": started.isoformat(), "ledger": str(ledger_path)})
            bindings_path.write_text(json.dumps(bindings))

            def guard():
                return subprocess.run([sys.executable, str(Path(__file__).resolve().parents[1]
                    / "scripts/validate_worker_runtime.py"), "--before-source-change", str(packet_path),
                    "--implementer-handle", "/root/implement", "--provider-status", "running"],
                    cwd=Path(__file__).resolve().parents[1], capture_output=True, text=True,
                    env={key: value for key, value in os.environ.items()
                         if key not in {"CODEX_THREAD_ID", "CODEX_SESSION_ID"}})

            def event(offset, kind, **payload):
                return {"timestamp": (started + timedelta(seconds=offset)).isoformat(), "type": kind,
                        "payload": payload}

            rows = [event(0, "session_meta", id=parent_id, cwd=str(root))]
            handles, threads = [], []
            for index, (worker, role) in enumerate((("implement", "implementer"), ("review", "reviewer"),
                                                     ("validate", "tester")), 1):
                handle, thread = "/root/" + worker, str(UUID(int=303 + index))
                assignment = artifact_root / (worker + "-assignment.json")
                assignment.write_text(json.dumps({"objective": "Work on the approved implementation plan",
                                                  "input_paths": [str(plan)]}))
                dispatch = artifact_root / (worker + "-activation.txt")
                result_cli = subprocess.run([sys.executable, str(Path(__file__).resolve().parents[1]
                    / "scripts/validate_worker_runtime.py"), "--activation-packet-bundle",
                    result["activation_packet_bundle"]["path"], "--expected-agent", role,
                    "--expected-bundle-sha256", result["activation_packet_bundle"]["sha256"],
                    "--assignment", str(assignment), "--dispatch-file", str(dispatch)],
                    cwd=Path(__file__).resolve().parents[1], capture_output=True, text=True,
                    env={key: value for key, value in os.environ.items()
                         if key not in {"CODEX_THREAD_ID", "CODEX_SESSION_ID"}})
                if role != "implementer":
                    self.assertEqual(result_cli.returncode, 2, result_cli.stdout + result_cli.stderr)
                    self.assertIn("delivery_dependency_not_accepted:" + role, result_cli.stdout)
                    self.assertFalse(dispatch.exists())
                    continue
                self.assertEqual(result_cli.returncode, 0, result_cli.stdout + result_cli.stderr)
                guarded = json.loads(result_cli.stdout)
                rows.extend([event(index * 2 + 1, "response_item", type="function_call", namespace="collaboration",
                    name="spawn_agent", call_id="spawn-" + worker, arguments=json.dumps({
                        "task_name": worker, "message": guarded["activation_message"],
                        **guarded["launch_arguments"]})),
                    event(index * 2 + 2, "event_msg", item={"type": "SubAgentActivity", "kind": "started",
                        "agent_path": handle, "agent_thread_id": thread})])
                handles.append(handle)
                threads.append(thread)
            rows.extend([event(9, "response_item", type="function_call", namespace="collaboration",
                name="list_agents", call_id="inventory", arguments="{}"),
                event(10, "response_item", type="function_call_output", call_id="inventory",
                    output=json.dumps({"agents": [{"agent_name": handle, "agent_status": {"running": "Active"}}
                                       for handle in handles]}))])
            provider.write_text("\n".join(json.dumps(row) for row in rows) + "\n")
            missing_ledger = guard()
            self.assertEqual(missing_ledger.returncode, 2, missing_ledger.stdout + missing_ledger.stderr)
            self.assertIn("remediation_not_activated", missing_ledger.stdout)
            collector = subprocess.run([sys.executable, str(Path(__file__).resolve().parents[1]
                / "scripts/worker_runtime_evidence.py"), "--provider-session", str(provider),
                "--parent-thread-id", parent_id, "--started-at", started.isoformat(), "--ledger", str(ledger_path)],
                cwd=Path(__file__).resolve().parents[1], capture_output=True, text=True,
                env={key: value for key, value in os.environ.items()
                     if key not in {"CODEX_THREAD_ID", "CODEX_SESSION_ID"}})
            self.assertEqual(collector.returncode, 0, collector.stdout + collector.stderr)
            collected = json.loads(collector.stdout)
            self.assertEqual(collected["profile_activation"]["status"], "activated")
            activated = json.loads(packet_path.read_text())["identity"]
            self.assertEqual(activated["Activated profile"], "deep")
            self.assertEqual(activated["Profile status"], "in_progress")
            # Only Implementer starts before the upstream results exist.
            accepted = guard()
            self.assertEqual(accepted.returncode, 0, accepted.stdout + accepted.stderr)
            current_bindings = bindings_path.read_bytes()
            incomplete = json.loads(current_bindings)
            del incomplete["worker_contracts"]["tester"]
            bindings_path.write_text(json.dumps(incomplete))
            self.assertIn("delivery_worker_binding_required:tester", guard().stdout)
            bindings_path.write_bytes(current_bindings)
            self.assertFalse((artifact_root / "runtime_closure.json").exists())
            current_run_id = current["identity"]["Run ID"]
            result = preparation.prepare_run(root, "ITEM-2", "feature_delivery", None, True,
                                             input_manifest=Path(result["run_input_manifest"]["path"]))
            followed = json.loads(packet_path.read_text())
            self.assertEqual(followed["identity"]["Run ID"], current_run_id)
            self.assertEqual(followed["identity"]["Lifecycle"], "remediation")
            self.assertEqual(result["workflow_objective"], "feature_implementation")

    def test_documenter_guard_rejects_planning_packet_for_prepared_remediation(self):
        with tempfile.TemporaryDirectory() as directory:
            root = Path(directory)
            (root / "plan.md").write_text("approved plan\n")
            result = preparation.prepare_run(root, "ITEM-3", "feature_delivery", None, False,
                                             input_manifest=self.inputs(root))
            bindings_path = Path(result["role_binding_manifest"])
            bindings = json.loads(bindings_path.read_text())
            bindings["lifecycle"] = "remediation"
            bindings_path.write_text(json.dumps(bindings))
            packet_path = Path(result["finalization_packet"])
            packet = json.loads(packet_path.read_text())
            packet["identity"]["Lifecycle"] = "planning"
            packet_path.write_text(json.dumps(packet))
            bundle = result["activation_packet_bundle"]
            self.assertIn("feature_delivery_packet_lifecycle_mismatch",
                          runtime.activation_packet_errors(Path(bundle["path"]), "documenter", bundle["sha256"]))

    def delivery_packet(self, root):
        packet = {"identity": {"Playbook / version": "playbooks/feature_delivery.md / 0.5.2",
                               "Lifecycle": "remediation", "State": "handoff",
                               "Requested profile": "deep", "Activated profile": "deep", "Executed profile": "deep",
                               "Profile status": "executed", "Workflow outcome": "in_progress",
                               "Engineering outcome": "partially_solved"},
                  "finalization": {"Durable artifact root": str(root)},
                  "workers": [], "worker_results": [], "runtime_audits": [],
                  "synchronization": [{"Stage": "Delivery fan-in", "Workers launched": "implement, review, validate",
                                       "Barrier status": "Passed", "Results summarized": "Review accepted; database unverified"}],
                  "evidence": [{"Evidence ID": "E-001"}], "terminal_observations": []}
        for index, (worker, role) in enumerate((('implement', 'implementer'), ('review', 'reviewer'), ('validate', 'tester'))):
            packet["workers"].append({**{field: "Recorded" for field in finalizer.FEATURE_DELIVERY_LEDGER_FIELDS},
                                      "Worker": worker, "Role": role, "Outcome": "complete"})
            packet["worker_results"].append({**{field: "Recorded" for field in finalizer.FEATURE_DELIVERY_RESULT_FIELDS},
                                             "Worker": worker, "Outcome": "complete", "Evidence / claim refs": "E-001",
                                             "Uncertainties / blockers": "context-unverified; database unverified"})
            packet["runtime_audits"].append({"Worker": worker, "Provider handle": f"/root/{worker}",
                                           "Provider status": "completed", "Last dispatch at": "2026-10-07T23:40:00Z",
                                           "Observed at": "2026-10-07T23:50:00Z", "Status source": "list_agents",
                                           "Trace retrieval": "unavailable: provider export returned permission_denied"})
        repository, review, validation = delivery_evidence_fixture(root)
        packet["repositories"] = [{"Repository role": "Execution", "Resolved path": str(repository)}]
        (root / "code_review.md").write_text(review)
        (root / "validation_report.md").write_text(validation)
        (root / "implementation_plan.md").write_text(PLAN_FIXTURE)
        return packet

    def test_remediation_gate_requires_workers_review_validation_fan_in_and_audits(self):
        with tempfile.TemporaryDirectory() as directory:
            root = Path(directory)
            packet = self.delivery_packet(root)
            path = root / "finalization_packet.json"
            self.assertEqual(finalizer._feature_delivery_remediation_errors(packet, path, pre_handoff=True), [])
            original_plan = (root / "implementation_plan.md").read_text()
            (root / "implementation_plan.md").write_text(original_plan.replace("| verified |", "| assumed |"))
            solved = copy.deepcopy(packet)
            solved["identity"]["Engineering outcome"] = "solved"
            self.assertTrue(any("complete solution required outcome remains assumed" in error for error in
                                finalizer._feature_delivery_remediation_errors(solved, path, pre_handoff=True)))
            self.assertFalse(any("complete solution required outcome" in error for error in
                                 finalizer._feature_delivery_remediation_errors(packet, path, pre_handoff=True)))
            (root / "implementation_plan.md").write_text(original_plan)
            omitted = (root / "code_review.md").read_text().replace("Asset-only edit preserves publication", "Other path")
            (root / "code_review.md").write_text(omitted)
            self.assertTrue(any("review omits required plan" in error for error in
                                finalizer._feature_delivery_remediation_errors(packet, path, pre_handoff=True)))
            (root / "code_review.md").write_text(omitted.replace("Other path", "Asset-only edit preserves publication"))
            for field in ("worker_results", "workers", "synchronization", "runtime_audits"):
                broken = copy.deepcopy(packet)
                broken[field] = []
                with self.subTest(field=field):
                    self.assertTrue(finalizer._feature_delivery_remediation_errors(broken, path, pre_handoff=True))
            current_review = (root / "code_review.md").read_text()
            (root / "code_review.md").write_text(current_review.replace("Disposition: accepted", "Disposition: changes_required"))
            self.assertTrue(finalizer._feature_delivery_remediation_errors(packet, path, pre_handoff=True))
            (root / "code_review.md").write_text(current_review)
            unverified = copy.deepcopy(packet)
            unverified["identity"].update({"State": "completed", "Workflow outcome": "completed"})
            self.assertIn("feature_delivery_context_unverified_prevents_completion",
                          finalizer._feature_delivery_remediation_errors(unverified, path, pre_handoff=True))
            validation = (root / "validation_report.md").read_text()
            (root / "validation_report.md").write_text("Unit tests passed.\n")
            self.assertTrue(finalizer._feature_delivery_remediation_errors(packet, path, pre_handoff=True))
            (root / "validation_report.md").write_text(validation)
            start = validation.index("## Affected Tests")
            end = validation.index("## Release Follow-up", start)
            (root / "validation_report.md").write_text(validation[:start] + validation[end:])
            self.assertTrue(any("Affected Tests" in error for error in
                                finalizer._feature_delivery_remediation_errors(packet, path, pre_handoff=True)))
            (root / "validation_report.md").write_text(validation)
            repository = Path(packet["repositories"][0]["Resolved path"])
            (repository / "asset.py").write_text("version = 3\n")
            self.assertTrue(any("candidate changed" in error for error in
                                finalizer._feature_delivery_remediation_errors(packet, path, pre_handoff=True)))
            (root / "validation_report.md").unlink()
            self.assertTrue(finalizer._feature_delivery_remediation_errors(packet, path, pre_handoff=True))


if __name__ == "__main__":
    unittest.main()
