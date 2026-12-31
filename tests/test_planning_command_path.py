"""Whole planning command paths; only worker output and native provider events are simulated."""

import hashlib
import json
import os
import re
import shlex
import subprocess
import sys
import tempfile
import unittest
from datetime import datetime, timedelta, timezone
from contextlib import ExitStack
from pathlib import Path
from time import sleep
from uuid import UUID
from unittest.mock import patch

from scripts.review_evidence import (
    AFFECTED_TEST_COLUMNS, COVERAGE_COLUMNS, PLAN_COLUMNS, REVIEW_COLUMNS,
    DESIGN_COLUMNS, SOLUTION_COLUMNS, VALIDATION_COLUMNS, candidate_fingerprint,
)
from scripts import finalize_work_record as finalizer
from scripts.provider_runtime import related_run_status_projection_source, targeted_wait_projection_source
from scripts.runtime_checks import context_trace_errors
from tests import test_packaged_lifecycle as packaging
from tests.worker_response_support import published_handoff


class PlanningCommandPath(unittest.TestCase):
    def test_feature_unreviewed_asset_continues_and_is_reported(self):
        with patch.dict(os.environ, {"GIT_AUTHOR_DATE": "2026-10-12T00:00:00Z",
                                     "GIT_COMMITTER_DATE": "2026-10-12T00:00:00Z"}):
            self.planning_path("feature_delivery", plan_action="create_draft", unreviewed_asset=True)
            fresh = self.planning_outcome, self.planning_revision, self.planning_source_revision
            self.assertEqual(fresh[0]["state"], "awaiting_input")
            self.planning_path("feature_delivery", plan_action="create_draft", unreviewed_asset=True,
                               planning_recovery=True)
            self.assertEqual((self.planning_outcome, self.planning_revision, self.planning_source_revision), fresh)

    def test_techops_ready_plan_through_actual_shipped_commands(self):
        with patch.dict(os.environ, {"GIT_AUTHOR_DATE": "2026-10-12T00:00:00Z",
                                     "GIT_COMMITTER_DATE": "2026-10-12T00:00:00Z"}):
            self.planning_path("techops_issue_remediation", invalid_parent_batch=True, in_turn_evidence=True)
            fresh, revision, source = self.planning_outcome, self.planning_revision, self.planning_source_revision
            self.planning_path("techops_issue_remediation", planning_recovery=True, invalid_parent_batch=True,
                               in_turn_evidence=True)
            self.assertEqual((self.planning_revision, self.planning_source_revision), (revision, source))
            self.assertEqual(self.planning_outcome, fresh)

    def test_feature_ready_plan_through_actual_shipped_commands(self):
        with patch.dict(os.environ, {"GIT_AUTHOR_DATE": "2026-10-12T00:00:00Z",
                                     "GIT_COMMITTER_DATE": "2026-10-12T00:00:00Z"}):
            commands = self.planning_path("feature_delivery", parallel_integration=True, invalid_parent_batch=True,
                                          optional_discovered_link=True)
            self.assertFalse(any(str(arg).startswith(("--recover", "--planning-recovery"))
                                 for _, arguments in commands for arg in arguments))
            fresh, revision, source = self.planning_outcome, self.planning_revision, self.planning_source_revision
            commands = self.planning_path("feature_delivery", parallel_integration=True, planning_recovery=True,
                                          invalid_parent_batch=True, optional_discovered_link=True)
            self.assertTrue(any("--planning-recovery" in arguments for _, arguments in commands))
            self.assertEqual((self.planning_revision, self.planning_source_revision), (revision, source))
            self.assertEqual(self.planning_outcome, fresh)

    def test_native_roles_in_fresh_and_recovered_feature_planning(self):
        with patch.dict(os.environ, {"GIT_AUTHOR_DATE": "2026-10-12T00:00:00Z",
                                     "GIT_COMMITTER_DATE": "2026-10-12T00:00:00Z"}):
            self.planning_path("feature_delivery", native_workers=True)
            fresh = self.planning_outcome, self.planning_revision, self.planning_source_revision
            self.planning_path("feature_delivery", native_workers=True, planning_recovery=True)
            self.assertEqual((self.planning_outcome, self.planning_revision, self.planning_source_revision), fresh)

    def test_feature_description_link_has_equivalent_fresh_and_recovered_plans(self):
        with patch.dict(os.environ, {"GIT_AUTHOR_DATE": "2026-10-12T00:00:00Z",
                                     "GIT_COMMITTER_DATE": "2026-10-12T00:00:00Z"}):
            self.planning_path("feature_delivery", embedded_description_link=True)
            fresh, revision = self.planning_outcome, self.planning_revision
            self.planning_path("feature_delivery", embedded_description_link=True, planning_recovery=True)
            self.assertEqual(self.planning_revision, revision)
            self.assertEqual(self.planning_outcome, fresh)

    def test_feature_observed_document_is_required_in_fresh_and_recovered_inventory(self):
        with patch.dict(os.environ, {"GIT_AUTHOR_DATE": "2026-10-12T00:00:00Z",
                                     "GIT_COMMITTER_DATE": "2026-10-12T00:00:00Z"}):
            self.planning_path("feature_delivery", embedded_description_link=True, observed_required_asset=True)
            fresh, revision = self.planning_outcome, self.planning_revision
            self.planning_path("feature_delivery", embedded_description_link=True, observed_required_asset=True,
                               planning_recovery=True)
            self.assertEqual(self.planning_revision, revision)
            self.assertEqual(self.planning_outcome, fresh)

    def test_opaque_design_dispatch_has_equivalent_fresh_and_recovered_plans(self):
        with patch.dict(os.environ, {"GIT_AUTHOR_DATE": "2026-10-12T00:00:00Z",
                                     "GIT_COMMITTER_DATE": "2026-10-12T00:00:00Z"}):
            for playbook in ("feature_delivery", "techops_issue_remediation"):
                with self.subTest(playbook=playbook):
                    self.planning_path(playbook, opaque_planning_dispatch=True)
                    fresh, revision, source_revision = (self.planning_outcome, self.planning_revision,
                                                        self.planning_source_revision)
                    self.planning_path(playbook, opaque_planning_dispatch=True, planning_recovery=True)
                    self.assertEqual(self.planning_revision, revision)
                    self.assertEqual(self.planning_source_revision, source_revision)
                    self.assertEqual(self.planning_outcome, fresh)

    def test_rejected_documenter_packet_recovers_for_fresh_and_recovered_planning(self):
        for playbook in ("feature_delivery", "techops_issue_remediation"):
            with self.subTest(playbook=playbook):
                self.planning_path(playbook, rejected_handoff=True)
                fresh = self.planning_outcome
                self.planning_path(playbook, rejected_handoff=True, planning_recovery=True)
                self.assertEqual(self.planning_outcome, fresh)

    def test_rejected_unverified_handoff_can_recover_from_guarded_snapshot(self):
        for playbook in ("feature_delivery", "techops_issue_remediation"):
            with self.subTest(playbook=playbook):
                self.planning_path(playbook, rejected_handoff=True, unverified_handoff_dispatch=True)
                fresh = self.planning_outcome
                self.planning_path(playbook, rejected_handoff=True, unverified_handoff_dispatch=True,
                                   planning_recovery=True)
                self.assertEqual(self.planning_outcome, fresh)

    def test_feature_remediation_through_actual_shipped_commands(self):
        self.planning_path("feature_delivery", continue_to_remediation=True)

    def test_candidate_approval_survives_source_description_in_actual_preparation(self):
        for recovered in (False, True):
            with self.subTest(recovered=recovered):
                self.planning_path("feature_delivery", continue_to_remediation=True,
                                   planning_recovery=recovered, candidate_input=True)

    def test_techops_candidate_approval_in_actual_preparation(self):
        self.planning_path("techops_issue_remediation", continue_to_remediation=True, candidate_input=True)

    def test_failed_delivery_candidate_in_actual_preparation(self):
        self.planning_path("feature_delivery", continue_to_remediation=True,
                           recover_unactivated_remediation=True, candidate_after_failure=True)

    def test_linked_worktree_reentry_through_actual_preparation(self):
        for recovered in (False, True):
            with self.subTest(recovered=recovered):
                self.planning_path("feature_delivery", continue_to_remediation=True, candidate_input=True,
                                   linked_source=True, shared_layout=True, planning_recovery=recovered)

    def test_feature_awaiting_designs_have_equivalent_fresh_and_recovered_handoffs(self):
        for action in ("create_draft", "omit"):
            with self.subTest(action=action):
                self.planning_path("feature_delivery", plan_action=action)
                fresh = self.planning_outcome
                self.assertEqual(fresh["state"], "awaiting_input")
                self.assertEqual(fresh["plan"] is None, action == "omit")
                self.planning_path("feature_delivery", plan_action=action, planning_recovery=True)
                self.assertEqual(self.planning_outcome, fresh)

    def test_techops_remediation_through_actual_shipped_commands(self):
        self.planning_path("techops_issue_remediation", continue_to_remediation=True, shared_layout=False)

    def test_techops_recovery_with_in_turn_message_reenters_remediation(self):
        self.planning_path("techops_issue_remediation", recover_failed_worker=True, continue_to_remediation=True)

    def test_techops_remediation_with_opaque_launch_messages(self):
        self.planning_path("techops_issue_remediation", continue_to_remediation=True, opaque_delivery=True)

    def test_interrupted_pre_edit_delivery_recovers_with_approved_plan(self):
        self.planning_path("techops_issue_remediation", continue_to_remediation=True,
                           recover_interrupted_delivery=True)

    def test_missing_conformance_pre_edit_failure_recovers_with_approved_plan(self):
        self.planning_path("techops_issue_remediation", continue_to_remediation=True,
                           recover_interrupted_delivery=True, missing_mapping=True)

    def test_context_block_before_dispatch_recovers_with_accepted_evidence(self):
        self.planning_path("techops_issue_remediation", continue_to_remediation=True,
                           recover_context_block=True)

    def test_unactivated_techops_remediation_resumes_through_shipped_commands(self):
        self.planning_path("techops_issue_remediation", continue_to_remediation=True,
                           recover_unactivated_remediation=True)

    def test_techops_remediation_publishes_blocked_runtime_snapshot(self):
        self.planning_path("techops_issue_remediation", continue_to_remediation=True,
                           blocked_runtime_snapshot=True)

    def test_techops_remediation_closes_from_targeted_provider_status(self):
        self.planning_path("techops_issue_remediation", continue_to_remediation=True,
                           targeted_runtime_observation=True)

    def test_late_parent_violation_blocks_success_but_preserves_failure_delivery(self):
        for playbook in ("techops_issue_remediation", "feature_delivery"):
            with self.subTest(playbook=playbook):
                self.planning_path(playbook, late_parent_violation=True)

    def test_failed_worker_replacement_reaches_publication_with_both_handles_closed(self):
        for playbook in ("techops_issue_remediation", "feature_delivery"):
            with self.subTest(playbook=playbook):
                self.planning_path(playbook, recover_failed_worker=True,
                                   parallel_integration=playbook == "feature_delivery")

    def test_native_fragment_continuation_preserves_accepted_results_through_publication(self):
        for playbook in ("techops_issue_remediation", "feature_delivery"):
            with self.subTest(playbook=playbook):
                self.planning_path(playbook, native_continuation=True)

    def test_shared_layout_planning_publishes_after_continue_and_recover(self):
        self.planning_path("feature_delivery", shared_layout=True, native_continuation=True)
        continued = self.planning_outcome
        self.planning_path("feature_delivery", shared_layout=True, planning_recovery=True, start_next_run=True)
        self.assertEqual(self.planning_outcome, continued)

    def test_shared_layout_techops_publishes_equivalent_fresh_and_recovered_plans(self):
        self.planning_path("techops_issue_remediation", publication_collision=True)
        fresh = self.planning_outcome
        self.planning_path("techops_issue_remediation", publication_collision=True, planning_recovery=True)
        self.assertEqual(self.planning_outcome, fresh)

    def test_shared_layout_remediation(self):
        for playbook in ("feature_delivery", "techops_issue_remediation"):
            with self.subTest(playbook=playbook):
                self.planning_path(playbook, shared_layout=True, continue_to_remediation=True)

    def test_observed_progress_allows_fresh_and_recovered_planning(self):
        for playbook in ("feature_delivery", "techops_issue_remediation"):
            with self.subTest(playbook=playbook):
                self.planning_path(playbook, observed_progress=True)
                fresh = self.planning_outcome
                self.planning_path(playbook, observed_progress=True, planning_recovery=True)
                self.assertEqual(self.planning_outcome, fresh)

    def planning_path(self, playbook, *, native_workers=False, late_parent_violation=False, recover_failed_worker=False,
                      native_continuation=False, continue_to_remediation=False,
                      blocked_runtime_snapshot=False, targeted_runtime_observation=False,
                      recover_unactivated_remediation=False, opaque_delivery=False, recover_interrupted_delivery=False,
                      recover_context_block=False, missing_mapping=False, start_next_run=False,
                      parallel_integration=False, planning_recovery=False, plan_action="create", invalid_parent_batch=False,
                      rejected_handoff=False, unverified_handoff_dispatch=False, shared_layout=True,
                      observed_progress=False, unreviewed_asset=False, optional_discovered_link=False,
                      embedded_description_link=False, observed_required_asset=False,
                      candidate_input=False, candidate_after_failure=False, linked_source=False,
                      in_turn_evidence=False, publication_collision=False, opaque_planning_dispatch=False):
        with tempfile.TemporaryDirectory() as directory, ExitStack() as environment:
            package = packaging.PackagedLifecycle().package(directory)
            repository = Path(directory) / "repository"
            repository.mkdir()
            source = repository / "src" / "counter" / "counter.py"
            source.parent.mkdir(parents=True)
            source.write_text("def increment(value):\n    return value - 1\n")
            if parallel_integration:
                (source.parent / "caller.py").write_text("from counter import increment\n\ndef next_value(value):\n    return increment(value)\n")
            instructions = source.parent / "AGENTS.md"
            history_name = "archive" if shared_layout else "runs"
            archived_analysis = f".thoughts/DEMO-1/{history_name}/prior/analysis.md"
            instructions.write_text(f"Do not read {archived_analysis}.\n")
            (source.parent / "test_counter.py").write_text("from counter import increment\n\ndef test_increment():\n    assert increment(2) == 3\n")
            (repository / ".gitignore").write_text(".thoughts/\n__pycache__/\n")
            for arguments in (("init", "-q"), ("config", "user.name", "Fixture"),
                              ("config", "user.email", "fixture@example.invalid"), ("add", "."),
                              ("commit", "-qm", "Initial counter fixture")):
                subprocess.run(["git", "-C", str(repository), *arguments], check=True, capture_output=True)
            main_repository = repository
            if linked_source:
                repository = Path(directory) / "worktree"
                subprocess.run(["git", "-C", str(main_repository), "worktree", "add", "--detach", str(repository)],
                               check=True, capture_output=True)
                source = repository / source.relative_to(main_repository)
                instructions = source.parent / "AGENTS.md"
            self.planning_source_revision = subprocess.check_output(
                ["git", "-C", str(repository), "rev-parse", "HEAD"], text=True).strip()
            source_hash = hashlib.sha256(source.read_bytes()).hexdigest()
            parent_id, turn_id = str(UUID(int=1)), str(UUID(int=2))
            provider = Path(directory) / ("native/sessions" if native_continuation else
                                          ".codex/sessions" if parallel_integration else "provider")
            provider.mkdir(parents=True)
            if opaque_delivery:
                session_home = Path(directory) / "worker-home"
                (session_home / "sessions").mkdir(parents=True)
                environment.enter_context(patch.dict(os.environ, {"CODEX_HOME": str(session_home)}))
            parent = provider / ("rollout-" + parent_id + ".jsonl"
                                 if native_continuation or parallel_integration else "parent.jsonl")
            if native_continuation:
                environment.enter_context(patch.dict(os.environ, {"CODEX_THREAD_ID": parent_id,
                                                                 "CODEX_SESSION_ID": "",
                                                                 "CODEX_HOME": str(provider.parent)}))

            def append(path, kind, **payload):
                with path.open("a") as stream:
                    stream.write(json.dumps({"timestamp": datetime.now(timezone.utc).isoformat(),
                                             "type": kind, "payload": payload}) + "\n")

            append(parent, "session_meta", id=parent_id, cwd=str(repository))
            append(parent, "turn_context", turn_id=turn_id)
            guide = Path(directory) / ("AGENTS.md" if unverified_handoff_dispatch else "development-guide.md")
            guide.write_text("# Testing\nUse the existing focused counter fixture.\n# Deployment\nUNNEEDED_GUIDE_SECTION\n")
            requirements = Path(directory) / "requirements.txt"
            requirements.write_text("The counter must increment its input.\n")
            append(parent, "response_item", role="user", content=[{"type": "input_text", "text":
                "Use only this controlled offline case and supplied source. Plan DEMO-1 in standard/planning: increment(2) returns 1 and must return 3. "
                "Read-only source inspection; do not run product tests or builds.\n"
                "Supporting artifacts to inventory:\n- Development Guide: " + str(guide)}])

            commands = []
            def command(script, *arguments, expected=0, stdin=None, merge_output=False):
                commands.append((script, arguments))
                if script == "prepare_run.py" and "--status-projection" in arguments:
                    append(parent, "response_item", type="function_call", name="exec_command",
                           arguments=json.dumps({"cmd": shlex.join([sys.executable,
                               str(package / "scripts" / script), *map(str, arguments)])}))
                result = subprocess.run([sys.executable, str(package / "scripts" / script), *map(str, arguments)],
                                        cwd=package, input=stdin, stdout=subprocess.PIPE,
                                        stderr=subprocess.STDOUT if merge_output else subprocess.PIPE,
                                        text=True, timeout=60)
                self.assertEqual(result.returncode, expected, script + "\n" + result.stdout + (result.stderr or ""))
                return result.stdout

            def render_table(columns, cells):
                return "| " + " | ".join(columns) + " |\n| " + " | ".join(["---"] * len(columns)) + " |\n| " + " | ".join(cells) + " |\n"

            parent_option = () if native_continuation else ("--provider-session", parent)
            preflight = json.loads(command("run_preflight.py", *parent_option))
            self.planning_revision = preflight["framework_revision"]
            command("prepare_run.py", "--status-projection", "--execution-repository", repository,
                    "--work-item", "DEMO-1", *parent_option)
            append(parent, "response_item", type="function_call", name="exec_command", call_id="guide-outline",
                   arguments=json.dumps({"cmd": "rg -n '^#' " + str(guide), "workdir": str(repository)}))
            append(parent, "response_item", type="function_call_output", call_id="guide-outline",
                   output="1:# Testing\n3:# Deployment\n")
            inputs = Path(directory) / "inputs.json"
            inputs.write_text(json.dumps({"inputs": [{"Input ID": "IN-001", "Input or artifact":
                "Counter defect: increment(2) returns 1; expected 3. Planning only, standard profile.",
                "Source or path": "User", "Authority": "User", "Status": "Verified"},
                {"Input ID": "IN-002", "Input or artifact": "Jira DEMO-1 supplied offline record and attachment inventory",
                 "Source or path": "https://example.atlassian.net/browse/DEMO-1",
                 "Authority": "User-supplied work item fixture", "Status": "Verified"},
                # Simulated Coordinator intake classifies the outline; the user supplied only the reference.
                {"Input ID": "IN-003", "Input or artifact": "Development Guide", "Source or path": str(guide),
                 "Authority": "User-supplied context", "Classification": "engineering guidance",
                 "Status": "Readable; engineering outline identified; full content deferred"}]}))
            if observed_required_asset:
                input_data = json.loads(inputs.read_text())
                input_data["inputs"].append({"Input ID": "IN-004", "Input or artifact": "Required document",
                    "Source or path": "https://example.test/description-document", "Authority": "Jira description",
                    "Classification": "supporting artifact", "Asset source": True, "Status": "Discovered"})
                inputs.write_text(json.dumps(input_data))
            if not shared_layout:
                (main_repository / ".thoughts" / "DEMO-1" / "runs").mkdir(parents=True)
            native_args = ()
            if native_workers:
                agents = Path(directory) / "codex-home" / "agents"
                agents.parent.mkdir()
                agents.symlink_to(package / "providers/codex/agents", target_is_directory=True)
                environment.enter_context(patch.dict(os.environ, {"CODEX_HOME": str(agents.parent)}))
                native_args = ("--native-workers",)
            run = json.loads(command("prepare_run.py", "--execution-repository", repository, "--work-item", "DEMO-1",
                "--playbook", playbook, "--input-manifest", inputs, *parent_option, *native_args, "--lifecycle", "planning"))
            bundle = json.loads(Path(run["activation_packet_bundle"]["path"]).read_text())
            correction_guidance = bundle["packets"]["current_state_investigator"]["developer_instructions"]
            self.assertIn("## Worker Response Corrections", correction_guidance)
            self.assertIn("### Scoped Document Review", correction_guidance)
            if native_workers:
                self.assertEqual(Path(run["provider_runtime_configuration"]), agents.resolve())
                self.assertFalse((repository / ".codex/agents").exists())
            root, packet_path = Path(run["artifact_root"]), Path(run["finalization_packet"])
            if shared_layout:
                item = main_repository.resolve() / ".thoughts" / "DEMO-1"
                self.assertEqual(root, item / "run")
                self.assertEqual(Path(run["archive_root"]), item / "archive")
                self.assertEqual({path.name for path in item.iterdir()}, {"run"})
                self.assertTrue((root / "work_record.md").is_file())
                input_bytes = (root / "run_inputs.json").read_bytes()
                user_answer = "Retain the existing operation name."
                decision = json.loads(command("prepare_run.py", "--execution-repository", repository,
                    "--work-item", "DEMO-1", "--record-user-decision", "--input-json",
                    json.dumps({"question": "What name should this operation use?", "answer": user_answer})))
                self.assertEqual(decision["status"], "recorded")
                self.assertEqual((root / "run_inputs.json").read_bytes(), input_bytes)
                def confirmed_decision():
                    current = json.loads(packet_path.read_text())
                    return next(row for row in current["decisions"] if row["Decision ID"] == decision["decision_id"])
                saved_decision = confirmed_decision()
                self.assertEqual(saved_decision["Owner"], "User")
                self.assertEqual(saved_decision["Status"], "Confirmed")
                self.assertIn(user_answer, saved_decision["Decision"])
            if planning_recovery:
                original_id = run["run_id"]
                if playbook == "feature_delivery":
                    prior = json.loads(packet_path.read_text())
                    schema = json.loads((package / "templates/finalization_packet.json").read_text())
                    prior["worker_results"] = [{**dict.fromkeys(schema["worker_results"][0], "Provisional"),
                                                "Worker": "feature-context", "Outcome": "blocked"}]
                    prior["evidence"].append({**dict.fromkeys(schema["evidence"][0], "Provisional"),
                                               "Evidence ID": "E-FC-001"})
                    prior["claims"].append({**dict.fromkeys(schema["claims"][0], "Provisional"),
                                             "Claim ID": "CL-FC-001", "Evidence refs": "E-FC-001"})
                    prior["evidence"].append({"Evidence ID": "E-IA-001", "Source": str(source),
                        "Summary": "Current counter subtracts one; supplied requirement explicitly expects an increment.",
                        "Confidence": "High", "Uncertainty": "Deployment was not inspected or needed for this local plan.",
                        "Status": "Verified"})
                    prior["claims"].append({"Claim ID": "CL-IA-001", "Claim": "Change the existing subtraction to addition.",
                        "Evidence refs": "E-IA-001", "Confidence": "High", "Uncertainty": "None", "Status": "Supported"})
                    packet_path.write_text(json.dumps(prior))
                failure_reason = ("Final publication blocked: parent_context_nonconformant:parent_tool_arguments_unavailable"
                                  if observed_progress else "controlled_pre_dispatch_failure")
                failure_args = ("--packet", packet_path, "--workflow-failure", failure_reason)
                if observed_progress:
                    failure_args += ("--provider-session", parent, "--parent-thread-id", parent_id)
                    append(parent, "response_item", type="function_call", name="exec_command",
                           arguments=json.dumps({"cmd": shlex.join([sys.executable,
                               str(package / "scripts/finalize_work_record.py"), *map(str, failure_args)]),
                               "workdir": str(repository)}))
                command("finalize_work_record.py", *failure_args, expected=2)
                response = root / "handoff_response.md"
                self.assertEqual(command("finalize_work_record.py", "--packet", packet_path,
                                         "--publish-response", response).encode(), response.read_bytes())
                original_packet = packet_path.read_bytes()
                turn_id = str(UUID(int=999))
                append(parent, "turn_context", turn_id=turn_id)
                append(parent, "response_item", role="user", content=[{"type": "input_text", "text":
                    "Recover the interrupted planning run using its valid current-run artifacts."}])
                preflight = json.loads(command("run_preflight.py", *parent_option))
                command("prepare_run.py", "--status-projection", "--continuation",
                        "--execution-repository", repository, "--work-item", "DEMO-1", *parent_option)
                run = json.loads(command("prepare_run.py", "--execution-repository", repository,
                    "--work-item", "DEMO-1", "--playbook", playbook, "--continuation", "--planning-recovery",
                    "--approval-reference", "Current user requests planning recovery", "--input-manifest", inputs,
                    *parent_option, *native_args))
                bundle = json.loads(Path(run["activation_packet_bundle"]["path"]).read_text())
                self.assertEqual(bundle["packets"]["current_state_investigator"]["developer_instructions"],
                                 correction_guidance)
                self.assertNotEqual(run["run_id"], original_id)
                if shared_layout:
                    self.assertEqual(Path(run["artifact_root"]), root)
                    self.assertEqual(Path(run["archived_prior_run"]), item / "archive" / original_id)
                    self.assertEqual(confirmed_decision(), saved_decision)
                self.assertEqual((Path(run["archived_prior_run"]) / "finalization_packet.json").read_bytes(),
                                 original_packet)
                if playbook == "feature_delivery":
                    recovered = json.loads(packet_path.read_text())
                    self.assertFalse(any(row.get("Claim ID") == "CL-FC-001" for row in recovered["claims"]))
                    self.assertFalse(any(row.get("Evidence ID") == "E-FC-001" for row in recovered["evidence"]))
                    self.assertTrue(any(row.get("Claim ID") == "CL-IA-001" for row in recovered["claims"]))
                    self.assertTrue(any(row.get("Evidence ID") == "E-IA-001" for row in recovered["evidence"]))
            # Record a batched assignment write in the parent trace for both fresh and recovered runs.
            assignment_body = json.dumps({"objective": "Keep artifacts under " + str(root) + ".",
                                          "input_paths": [str(source)]})
            draft = json.dumps({"objective": "Inspect supplied input",
                                "input_paths": [str(root.parent / "OTHER" / "runs" / "prior.md")]})
            first = "cat > " + shlex.quote(str(root / "first-assignment.json")) + " <<'ASSIGNMENT'\n"
            second = "cat > " + shlex.quote(str(root / "second-assignment.json")) + " <<'ASSIGNMENT'\n"
            batched = first + draft + "\nASSIGNMENT\n" + second + assignment_body + "\nASSIGNMENT"
            append(parent, "response_item", type="function_call", name="exec_command",
                   arguments=json.dumps({"cmd": batched, "workdir": str(repository)}))
            append(parent, "response_item", type="function_call", name="exec_command",
                   arguments=json.dumps({"cmd": first + assignment_body + "\nASSIGNMENT", "workdir": str(repository)}))
            (root / "first-assignment.json").write_text(assignment_body)
            guide_row = next(row for row in json.loads((root / "run_inputs.json").read_text())["inputs"]
                             if row["Input ID"] == "IN-003")
            guide_snapshot = Path(guide_row["path"])
            self.assertEqual(guide_snapshot.read_bytes(), guide.read_bytes())
            self.assertEqual(Path(run["documenter_packet_stager"]).name, "stage_documenter_packet.py")
            if playbook == "techops_issue_remediation":
                documenter_instructions = run["worker_contracts"]["documenter"]["instructions"]
                self.assertIn("Preserve the Coordinator-prepared State", documenter_instructions)
                for heading in ("# Behavior Applicability", "# Design Justification", "# Complete Solution"):
                    self.assertIn(heading, documenter_instructions)
                self.assertNotIn("set State ready_for_implementation", documenter_instructions)
            template = json.loads((package / "templates/finalization_packet.json").read_text())
            roles = (("issue-evidence", "current_state_investigator", "ISS"),
                     ("failure-path", "dependency_analyst", "FP"),
                     ("fix-design", "solution_architect", "FD"), ("handoff", "documenter", "DOC"))
            if playbook == "feature_delivery":
                roles = (("feature-context", "current_state_investigator", "FC"),
                         ("impact-analysis", "dependency_analyst", "IA"),
                         ("feature-design", "solution_architect", "FD"), ("handoff", "documenter", "DOC"))
                if parallel_integration:
                    roles = roles[:2] + (("repository-integration", "repository_integrator", "RI"),) + roles[2:]
            first_namespace, second_namespace = roles[0][2], roles[1][2]
            completed, summaries, result_hashes, statuses, rejected_traces = {}, {}, {}, {}, {}
            initial_assets = None
            active, prestarted = {}, {}
            coordinator_handoff_identity = None

            def inventory(omit_handles=()):
                call = "inventory-" + str(len(completed)) + "-" + datetime.now().strftime("%H%M%S%f")
                append(parent, "response_item", type="function_call", namespace="collaboration", name="list_agents",
                       call_id=call, arguments="{}")
                append(parent, "response_item", type="function_call_output", call_id=call,
                       output=json.dumps({"agents": [{"agent_name": handle, "agent_status": {
                           statuses.get(handle, "completed") if handle in completed else "running": "Observed"}}
                           for handle in {**active, **completed} if handle not in set(omit_handles)]}))

            def prepare_assignment(worker, role):
                assignment = root / (worker + "-assignment.json")
                decision = (" The current user selected addition for the counter." if rejected_handoff
                            and role == "solution_architect" else "")
                payload = {"objective": "Complete the current counter planning stage: " + worker + decision,
                    "input_paths": [str(packet_path), str(source)]
                    + ([str(guide_snapshot)] if role == "solution_architect" else [])}
                activation = root / (worker + "-activation.txt")
                args = ("--activation-packet-bundle",
                    run["activation_packet_bundle"]["path"], "--expected-agent", role, "--expected-bundle-sha256",
                    run["activation_packet_bundle"]["sha256"], "--assignment", assignment, "--dispatch-file", activation)
                if role == "documenter":
                    audit_path = json.loads(packet_path.read_text())["runtime_audits"][0]["Trace path"]
                    assignment.write_text(json.dumps({**payload, "input_paths": [*payload["input_paths"], audit_path]}))
                    self.assertIn("documenter_audit_trace_is_coordinator_input_only",
                                  command("validate_worker_runtime.py", *args, expected=2))
                    self.assertFalse(activation.exists())
                assignment.write_text(json.dumps(payload))
                guarded = json.loads(command("validate_worker_runtime.py", *args))
                binding = run["bindings"][role]
                expected = ({"fork_turns": "none", "agent_type": role} if native_workers else
                            {"fork_turns": "none", "model": binding["model"], "reasoning_effort": binding["effort"]})
                self.assertEqual(guarded["launch_arguments"], expected)
                message = activation.read_text()
                self.assertIn(str(guide_snapshot), message)
                self.assertNotIn("UNNEEDED_GUIDE_SECTION", message)
                if playbook == "feature_delivery" and role == "solution_architect":
                    self.assertIn("fixture path, test name, and target", message)
                    self.assertIn("separate starting state, input, and expected result", message)
                return assignment, activation, guarded

            def start_worker(worker, index, guarded):
                handle, child_id = "/root/" + worker.replace("-", "_"), str(UUID(int=index + 100))
                append(parent, "response_item", type="function_call", namespace="collaboration", name="spawn_agent",
                       call_id="spawn-" + worker, arguments=json.dumps({"task_name": worker.replace("-", "_"),
                       "message": "opaque" if opaque_planning_dispatch and worker in {"feature-design", "fix-design"}
                                  else guarded["activation_message"], **guarded["launch_arguments"]}))
                append(parent, "event_msg", item={"type": "SubAgentActivity", "kind": "started",
                       "agent_path": handle, "agent_thread_id": child_id})
                active[handle] = child_id
                return handle, child_id

            collector = ("--provider-session", parent, "--parent-thread-id", parent_id,
                         "--started-at", run["runtime_evidence"]["run_started_at"],
                         "--ledger", run["runtime_evidence"]["ledger"])
            for index, (worker, role, namespace) in enumerate(roles):
                if role == "solution_architect" and invalid_parent_batch:
                    append(parent, "response_item", type="custom_tool_call", name="functions.exec", call_id="bad-batch",
                           input=('const results = await Promise.allSettled(['
                                  'tools.exec_command({cmd:"git status --short"}),'
                                  'tools.exec_command({cmd:"git rev-parse HEAD")]);'
                                  'for (const r of results) text(JSON.stringify(r));'))
                    append(parent, "response_item", type="custom_tool_call_output", call_id="bad-batch", output=[
                        {"type": "text", "text": "Script failed\nWall time 0.0 seconds\nOutput:\n"},
                        {"type": "text", "text": "Script error:\nSyntaxError: Unexpected token ')'"}])
                if worker == "handoff":
                    stage_args = ["--packet", packet_path, "--coordinator-model-effort", "Not exposed / Not exposed",
                                  "--prompt-conformance", "pass"]
                    title = "Correct the counter increment"
                    before = packet_path.read_bytes()
                    if not json.loads(before)["work_item"].get("Title"):
                        if playbook == "feature_delivery" and parallel_integration:
                            self.assertIn("verified_work_item_title_required",
                                          command("stage_documenter_packet.py", *stage_args, expected=2))
                            self.assertEqual(packet_path.read_bytes(), before)
                        stage_args.extend(["--work-item-title", title])
                    if playbook == "techops_issue_remediation":
                        stage_args.extend(["--state", "ready_for_implementation"])
                    staged = json.loads(command("stage_documenter_packet.py", *stage_args))
                    self.assertEqual(staged["status"], "staged")
                    if staged["proposed_state"] == "ready_for_implementation":
                        self.assertEqual(staged["state"], "handoff")
                    packet = json.loads(packet_path.read_text())
                    self.assertEqual(packet["work_item"]["Title"], title)
                    self.assertEqual(packet["identity"]["State"], staged["state"])
                    coordinator_handoff_identity = {key: packet["identity"][key] for key in (
                        "Activated profile", "Executed profile", "Profile status", "State", "Engineering state",
                        "Workflow outcome", "Engineering outcome", "Coordinator model/effort",
                        "Prompt template / revision / conformance")}
                    self.assertEqual({row["Worker"] for row in packet["workers"]}, set(summaries))
                    self.assertEqual(packet["synchronization"][-1]["Barrier status"].split(";")[0], "Passed")
                if rejected_handoff and role == "solution_architect":
                    append(parent, "response_item", type="message", role="user",
                           content=[{"type": "input_text", "text": "Use addition for the counter."}])
                assignment, activation, guarded = (prestarted[role][:3] if role in prestarted
                                                   else prepare_assignment(worker, role))
                if rejected_handoff and worker == "handoff":
                    old_handle, old_id = "/root/rejected_handoff", str(UUID(int=901))
                    append(parent, "response_item", type="function_call", namespace="collaboration", name="spawn_agent",
                           call_id="spawn-rejected-handoff", arguments=json.dumps({"task_name": "rejected_handoff",
                           "message": "opaque" if unverified_handoff_dispatch else guarded["activation_message"],
                           **guarded["launch_arguments"]}))
                    append(parent, "event_msg", item={"type": "SubAgentActivity", "kind": "started",
                           "agent_path": old_handle, "agent_thread_id": old_id})
                    old_child = provider / ("rollout-" + old_id + ".jsonl")
                    append(old_child, "session_meta", id=old_id, cwd=str(repository))
                    append(old_child, "turn_context", turn_id=str(UUID(int=902)),
                           model=guarded["launch_arguments"]["model"], effort=guarded["launch_arguments"]["reasoning_effort"])
                    bootstrap = "cat " + str(activation)
                    delivered = activation.read_text()
                    if unverified_handoff_dispatch:
                        quoted = shlex.quote(str(activation))
                        bootstrap = f"sha256sum {quoted} && cat {quoted} && cat {shlex.quote(str(assignment))}"
                        checksum = hashlib.sha256(activation.read_bytes()).hexdigest()
                        delivered = json.dumps({"output": f"{checksum}  {activation}\n"
                                                           "Warning: truncated output\n"})
                    append(old_child, "response_item", type="function_call", name="exec_command", call_id="bootstrap",
                           arguments=json.dumps({"cmd": bootstrap, "workdir": str(repository)}))
                    append(old_child, "response_item", type="function_call_output", call_id="bootstrap",
                           output=delivered)
                    append(old_child, "response_item", type="function_call", name="exec_command", call_id="forbidden",
                           arguments=json.dumps({"cmd": "cat /Users/example/.codex/sessions/old.jsonl"}))
                    append(old_child, "response_item", type="message", role="assistant", phase="final_answer",
                           content=[{"type": "output_text", "text": "Rejected handoff"}])
                    tainted = json.loads(packet_path.read_text())
                    tainted["inputs"].append({"Input ID": "LATE-ANSWER", "Input or artifact": "Untrusted extra"})
                    tainted["claims"][0]["Claim"] = "Untrusted replacement of an accepted finding"
                    packet_path.write_text(json.dumps(tainted))
                    append(parent, "event_msg", item={"type": "SubAgentActivity", "kind": "completed",
                           "agent_path": old_handle, "agent_thread_id": old_id})
                    completed[old_handle], statuses[old_handle] = old_id, "completed"
                    inventory()
                    rejected = root / "rejected-handoff-trace.json"
                    command("worker_runtime_evidence.py", *collector, "--worker-session", old_child,
                            "--agent", role, "--trace", rejected, expected=2)
                    rejected_traces[rejected] = rejected.read_bytes()
                    recorded = json.loads(rejected.read_text())
                    self.assertEqual(recorded["audit"]["status"], "rejected")
                    if unverified_handoff_dispatch:
                        self.assertNotIn("dispatch_file", recorded["spawn"])
                        self.assertIn("provider_binding_not_delivered", recorded["audit"]["errors"])
                    receipt = json.loads((root / "activation_receipts.json").read_text())[activation.name]
                    snapshot = root / ("documenter_packet." + receipt["packet_snapshot_sha256"] + ".json")
                    original_snapshot = snapshot.read_bytes()
                    replacement = root / "handoff-replacement.txt"
                    recovery_args = ("--activation-packet-bundle",
                        run["activation_packet_bundle"]["path"], "--expected-agent", role, "--expected-bundle-sha256",
                        run["activation_packet_bundle"]["sha256"], "--assignment", assignment,
                        "--dispatch-file", replacement, "--rejected-trace", rejected)
                    snapshot.write_text("{}")
                    self.assertIn("documenter_packet_snapshot_unverified", command(
                        "validate_worker_runtime.py", *recovery_args, expected=2))
                    self.assertFalse(replacement.exists())
                    snapshot.write_bytes(original_snapshot)
                    clean_assignment = assignment.read_text()
                    with_trace = json.loads(clean_assignment)
                    with_trace["input_paths"].append(json.loads(original_snapshot)["runtime_audits"][0]["Trace path"])
                    assignment.write_text(json.dumps(with_trace))
                    self.assertIn("documenter_audit_trace_is_coordinator_input_only", command(
                        "validate_worker_runtime.py", *recovery_args, expected=2))
                    self.assertFalse(replacement.exists())
                    assignment.write_text(clean_assignment)
                    activation = replacement
                    guarded = json.loads(command("validate_worker_runtime.py", *recovery_args))
                    restored = json.loads(packet_path.read_text())
                    self.assertNotIn("LATE-ANSWER", [row.get("Input ID") for row in restored["inputs"]])
                    self.assertTrue(any(row.get("Decision ID") == "DE-FD-002" and row.get("Owner") == "Current user"
                                        for row in restored["decisions"]))
                    self.assertIn("LATE-ANSWER", (root / "finalization_packet.rejected.json").read_text())
                if recover_failed_worker and index == 0:
                    failed_handle, failed_id = "/root/failed_original", str(UUID(int=900))
                    append(parent, "response_item", type="function_call", namespace="collaboration", name="spawn_agent",
                           call_id="spawn-failed", arguments=json.dumps({"task_name": "failed_original",
                           "message": guarded["activation_message"], **guarded["launch_arguments"]}))
                    append(parent, "event_msg", item={"type": "SubAgentActivity", "kind": "started",
                           "agent_path": failed_handle, "agent_thread_id": failed_id})
                    failed_child = provider / ("rollout-" + failed_id + ".jsonl")
                    append(failed_child, "session_meta", id=failed_id, cwd=str(repository))
                    append(failed_child, "response_item", type="function_call", name="exec_command", call_id="bootstrap",
                           arguments=json.dumps({"cmd": "cat " + str(activation), "workdir": str(repository)}))
                    append(failed_child, "response_item", type="function_call_output", call_id="bootstrap", output=activation.read_text())
                    append(parent, "response_item", type="function_call", namespace="collaboration", name="send_message",
                           call_id="failed-message", arguments=json.dumps({"target": failed_handle, "message": "Inspect the result"}))
                    append(parent, "response_item", type="function_call_output", call_id="failed-message", output="")
                    append(parent, "event_msg", item={"type": "SubAgentActivity", "kind": "failed",
                           "agent_path": failed_handle, "agent_thread_id": failed_id})
                    completed[failed_handle], statuses[failed_handle] = failed_id, "failed"
                    inventory()
                    rejected = root / "failed-original-trace.json"
                    command("worker_runtime_evidence.py", *collector, "--worker-session", failed_child,
                            "--agent", role, "--trace", rejected, expected=2)
                    rejected_traces[rejected] = rejected.read_bytes()
                    rejected_result = json.loads(rejected.read_text())
                    self.assertEqual(rejected_result["audit"]["status"], "rejected")
                    dispatch_at = rejected_result["last_dispatch_at"]
                    recovery = ("--activation-packet-bundle", run["activation_packet_bundle"]["path"],
                        "--expected-agent", role, "--expected-bundle-sha256", run["activation_packet_bundle"]["sha256"],
                        "--assignment", assignment, "--rejected-trace", rejected)
                    activation = root / (worker + "-replacement-activation.txt")
                    guarded = json.loads(command("validate_worker_runtime.py", *recovery, "--dispatch-file", activation))
                    repeated = command("validate_worker_runtime.py", *recovery, "--dispatch-file", root / "forbidden-third-attempt.txt", expected=2)
                    self.assertIn("activation_repair_limit_reached", repeated)
                handle, child_id = (prestarted.pop(role)[3:] if role in prestarted
                                    else start_worker(worker, index, guarded))
                if parallel_integration and role == "dependency_analyst":
                    sibling, sibling_role, _ = roles[index + 1]
                    sibling_assignment = prepare_assignment(sibling, sibling_role)
                    sibling_identity = start_worker(sibling, index + 1, sibling_assignment[2])
                    prestarted[sibling_role] = (*sibling_assignment, *sibling_identity)
                    self.assertEqual(len(active), 2)
                child = provider / ("rollout-" + child_id + ".jsonl" if parallel_integration else worker + ".jsonl")
                append(child, "session_meta", id=child_id, cwd=str(repository))
                worker_turn_id = str(UUID(int=index + 200))
                worker_started_at = datetime.now(timezone.utc).isoformat()
                settings = run["bindings"][role]
                append(child, "turn_context", turn_id=worker_turn_id,
                       model=settings["model"], effort=settings["effort"])
                send_evidence = in_turn_evidence and role == "solution_architect"
                if send_evidence:
                    message = "The focused fixture covers incrementing a positive value."
                    # Provider turn times have second-level precision. Exercise a genuinely earlier turn start.
                    sleep(1)
                    append(parent, "response_item", type="function_call", namespace="collaboration",
                           name="send_message", call_id="update-design", arguments=json.dumps({
                               "target": handle, "message": message}))
                    append(parent, "response_item", type="function_call_output", call_id="update-design", output="{}")
                    append(child, "response_item", type="agent_message", author="/root", recipient=handle,
                           content=[{"type": "encrypted_content", "encrypted_content": message}])
                if parallel_integration and role == "dependency_analyst":
                    content = activation.read_text()
                    ranges = [[start, min(start + 6000, len(content))] for start in range(0, len(content), 6000)]
                    reader = (f"for (const [a,b] of {json.dumps(ranges)}) "
                              'text((await tools.exec_command({cmd:`python3 -c '
                              f"'print(open({json.dumps(str(activation))}).read()[${{a}}:${{b}}],end=\"\")'"
                              '`,max_output_tokens:6000})).output);')
                    append(child, "response_item", type="custom_tool_call", name="exec", call_id="bootstrap", input=reader)
                    append(child, "response_item", type="custom_tool_call_output", call_id="bootstrap",
                           output=[{"type": "input_text", "text": content[start:end]} for start, end in ranges])
                else:
                    append(child, "response_item", type="function_call", name="exec_command", call_id="bootstrap",
                           arguments=json.dumps({"cmd": "cat " + str(activation), "workdir": str(repository)}))
                    append(child, "response_item", type="function_call_output", call_id="bootstrap",
                           output=activation.read_text())
                append(child, "response_item", type="function_call", name="exec_command", call_id="source",
                       arguments=json.dumps({"cmd": "cat " + str(source), "workdir": str(repository)}))
                append(child, "response_item", type="function_call_output", call_id="source", output=source.read_text())
                if role == "solution_architect":
                    reader = ('for p in ' + str(instructions) + '; do if test -f "$p"; then cat "$p"; fi; done; cat ' + str(source))
                    calls = ('text(await tools.exec_command(' + json.dumps({"cmd": reader, "workdir": str(repository)})
                             + ')); text(await tools.exec_command(' + json.dumps({
                                 "cmd": "cat " + str(packet_path), "workdir": str(repository)}) + '));')
                    append(child, "response_item", type="custom_tool_call", name="exec", call_id="batched-source", input=calls)
                    append(child, "response_item", type="custom_tool_call_output", call_id="batched-source", output=[{
                        "type": "text", "text": 'Warning: truncated output (original token count: 10000)\n'
                        + json.dumps({"exit_code": 0, "output": packet_path.read_text()})}])
                if parallel_integration and index > 0:
                    reader = ("git -C " + str(repository) + " status --short --branch && cat " + str(packet_path)
                              if index % 2 else "python3 - <<'PY'\nfrom pathlib import Path\nbase=Path("
                              + repr(str(root)) + ")\nfor name in ('finalization_packet.json',):\n print((base/name).read_text())\nPY")
                    append(child, "response_item", type="function_call", name="exec_command", call_id="current-packet",
                           arguments=json.dumps({"cmd": reader, "workdir": str(repository)}))
                    append(child, "response_item", type="function_call_output", call_id="current-packet",
                           output="## main\nrevision\n" + packet_path.read_text())
                if role == "repository_integrator":
                    paths = [root / "run_inputs.json", root / "role_bindings.json", packet_path]
                    reader = ('const paths=' + json.dumps([str(path) for path in paths]) + ';'
                              'const rs=await Promise.all(paths.map(async p=>{'
                              'const r=await tools.exec_command({cmd:`python3 -c \'from pathlib import Path; '
                              'p=Path(${JSON.stringify(p)}); print(p.read_text(),end="")\'`, max_output_tokens:8000});'
                              'return `=== ${p} ===\\n${r.output}`;}));for(const r of rs) text(r);')
                    append(child, "response_item", type="custom_tool_call", name="exec", call_id="metadata-batch", input=reader)
                    append(child, "response_item", type="custom_tool_call_output", call_id="metadata-batch",
                           output=[{"type": "input_text", "text": path.read_text()} for path in paths])
                    caller = source.parent / "caller.py"
                    append(child, "response_item", type="function_call", name="exec_command", call_id="caller",
                           arguments=json.dumps({"cmd": "cat " + str(caller), "workdir": str(repository)}))
                    append(child, "response_item", type="function_call_output", call_id="caller", output=caller.read_text())
                append(child, "response_item", type="function_call", name="exec_command", call_id="instructions",
                       arguments=json.dumps({"cmd": "cat " + str(instructions), "workdir": str(repository)}))
                append(child, "response_item", type="function_call_output", call_id="instructions",
                       output=instructions.read_text())
                if role == "solution_architect":
                    locator = guide_snapshot.relative_to(repository.resolve()) if unverified_handoff_dispatch else guide_snapshot
                    append(child, "response_item", type="function_call", name="exec_command", call_id="guide-section",
                           arguments=json.dumps({"cmd": "sed -n '1,2p' " + shlex.quote(str(locator)),
                                                 "workdir": str(repository)}))
                    append(child, "response_item", type="function_call_output", call_id="guide-section",
                           output="# Testing\nUse the existing focused counter fixture.\n")
                    fixture_path = source.parent / "test_counter.py"
                    append(child, "response_item", type="function_call", name="exec_command", call_id="fixture",
                           arguments=json.dumps({"cmd": "cat " + str(fixture_path), "workdir": str(repository)}))
                    append(child, "response_item", type="function_call_output", call_id="fixture", output=fixture_path.read_text())
                summary = {**dict.fromkeys(template["worker_results"][0], "Current counter source inspected"),
                    "Worker": worker, "Outcome": "complete", "Confidence": "High", "Uncertainties / blockers": "None",
                    "Evidence / claim refs": "E-" + (first_namespace if worker == "handoff" else namespace) + "-001",
                    "Actual model/effort": settings["model"] + " / " + settings["effort"],
                    "Usage/credits": "Not exposed"}
                summary["Unique contribution"] = {
                    "current_state_investigator": "Bounded the supplied symptom and expected counter behavior.",
                    "dependency_analyst": "Traced subtraction to the decrement without deployment assumptions.",
                    "repository_integrator": "Checked the caller/library contract and unchanged integration boundary.",
                    "solution_architect": "Selected the minimal operator correction and regression extension.",
                    "documenter": "Assembled accepted analysis and an unapproved plan without source changes.",
                }[role]
                summaries[worker] = summary
                response_manifest = None
                if worker != "handoff":
                    evidence = {"Evidence ID": "E-" + namespace + "-001", "Source": str(source),
                        "Summary": "Current counter subtracts one; supplied requirement explicitly expects an increment.",
                        "Confidence": "High", "Uncertainty": "Deployment was not inspected or needed for this local plan.",
                        "Status": "Verified"}
                    if role == "repository_integrator":
                        evidence.update(Source=str(caller), Summary="The caller uses the unchanged numeric increment interface.")
                    result = {"run_id": run["run_id"], "worker_result": summary, "evidence": [evidence], "claims": [{
                        "Claim ID": "CL-" + namespace + "-001", "Claim": "Change the existing subtraction to addition.",
                        "Evidence refs": evidence["Evidence ID"], "Confidence": "High", "Uncertainty": "None",
                        "Status": "Supported"}], "decisions": [], "actions": []}
                    if playbook == "techops_issue_remediation" and role == "current_state_investigator":
                        result["integration_decision"] = {"decision": "not_required", "reason": "One local component",
                                                          "evidence_refs": "E-ISS-001"}
                    if playbook == "techops_issue_remediation" and role == "dependency_analyst":
                        result["reproduction"] = {"status": "verified_by_evidence", "expected": "Increment by one",
                            "observed": "Current source subtracts one", "check": "Inspect counter source",
                            "environment": "Synthetic checkout", "revision": "Fixture baseline",
                            "limitation": "Test not executed during planning", "evidence_refs": "E-FP-001"}
                    if role == "solution_architect":
                        evidence["Source"] = str(source.parent / "test_counter.py")
                        evidence["Summary"] = "The existing fixture expects increment(2) == 3; zero and negative cases remain planned."
                        result["decisions"] = [{"Decision ID": "DE-FD-001", "Decision": "Use addition in the existing counter function.",
                            "Claim refs": f"CL-{first_namespace}-001, CL-{second_namespace}-001, CL-FD-001"
                            + (", CL-RI-001" if parallel_integration else ""), "Owner": "Implementer", "Status": "Proposed"}]
                        result["actions"] = [{"Action ID": "A-FD-001", "Action": "After approval, correct the operator and extend the regression fixture.",
                            "Decision ref": "DE-FD-001", "Owner": "Implementer", "Status": "Proposed"}]
                        if rejected_handoff:
                            result["evidence"].append({"Evidence ID": "E-FD-002", "Source": "Current user response",
                                "Summary": "The user selected addition for the counter.", "Confidence": "High",
                                "Uncertainty": "None", "Status": "Observed"})
                            result["claims"].append({"Claim ID": "CL-FD-002", "Claim": "The user selected addition.",
                                "Evidence refs": "E-FD-002", "Confidence": "High", "Uncertainty": "None",
                                "Status": "Supported"})
                            result["decisions"].append({"Decision ID": "DE-FD-002", "Decision": "Use addition.",
                                "Claim refs": "CL-FD-002", "Owner": "Current user", "Status": "Confirmed"})
                            result["actions"].append({"Action ID": "A-FD-002", "Action": "Preserve the user selection.",
                                "Decision ref": "DE-FD-002", "Owner": "Implementer", "Status": "Planned"})
                        if playbook == "feature_delivery":
                            result.update(plan_readiness="ready_for_implementation" if plan_action == "create" else "awaiting_input",
                                          implementation_plan_action=plan_action)
                        else:
                            result.update(plan_readiness="ready_for_implementation", implementation_plan_action="create")
                            result["techops_checks"] = [{"Check": check, "Status": "not_applicable" if check == "history_reconciliation" else "passed",
                            "Evidence refs": "E-ISS-001, E-FP-001, E-FD-001", "Detail":
                            "No report/current-code mismatch; current source confirms the reported subtraction."
                            if check == "history_reconciliation" else
                            "Existing source and regression fixture inspected; local correction and test extensions planned, not executed."}
                            for check in ("issue_scope", "history_reconciliation", "plan_dependencies", "regression_fixture")]
                    if playbook == "feature_delivery" and index == 0:
                        # Simulated context-worker inventory of the explicitly supplied offline Jira record.
                        response_manifest = {
                            "schema_version": 1, "status": "passed", "work_item": "DEMO-1", "sources": [{
                                "source_id": "SRC-JIRA", "input_id": "IN-002", "kind": "jira_issue_attachments",
                                "locator": "https://example.atlassian.net/browse/DEMO-1",
                                "requiredness": "required", "discovery_status": "complete",
                                "discovery_method": "Read complete attachment inventory in supplied offline Jira record",
                                "remote_link_inventory": {"status": "empty", "method": "Read supplied remote link inventory", "locators": []},
                                "limitation": "None", "asset_ids": ["ASSET-001"], "evidence_refs": ["E-FC-001"]}],
                            "assets": [{"asset_id": "ASSET-001", "source_id": "SRC-JIRA", "name": "requirements.txt",
                                "kind": "file", "locator": str(requirements), "availability": "available", "requiredness": "required",
                                "review_method": "text_read", "review_status": "consumed", "relevance": "material",
                                "observation": "Counter must increment its input", "disposition": "Use the existing numeric boundary",
                                "used_by": ["feature-context"], "evidence_refs": ["E-FC-001"]}],
                            "gate": {"inventory_complete": True, "all_assets_accounted_for": True,
                                "all_available_assets_reviewed": True, "all_material_assets_linked": False,
                                "reviewed_before_plan": True, "unresolved_asset_ids": [], "blocking_source_ids": []}}
                        if optional_discovered_link:
                            url = "https://example.test/optional-background"
                            response_manifest["sources"][0]["remote_link_inventory"].update(status="complete", locators=[url])
                            response_manifest["sources"].append({"source_id": "SRC-OPTIONAL", "input_id": "IN-002",
                                "kind": "url", "locator": url, "requiredness": "supporting",
                                "discovery_status": "not_selected", "discovery_method": "Read remote link metadata",
                                "limitation": "Background outside this work item", "asset_ids": [],
                                "evidence_refs": ["E-FC-001"]})
                        if embedded_description_link:
                            url = "https://example.test/description-document"
                            response_manifest["sources"].append({"source_id": "SRC-DOC",
                                "input_id": "IN-004" if observed_required_asset else "IN-002",
                                "kind": "url", "locator": url, "requiredness": "required",
                                "discovery_status": "complete", "discovery_method": "Jira issue description; read page",
                                "limitation": "None", "asset_ids": ["ASSET-DOC"], "evidence_refs": ["E-FC-001"]})
                            response_manifest["assets"].append({"asset_id": "ASSET-DOC", "source_id": "SRC-DOC",
                                "name": "description-document", "kind": "document", "locator": url,
                                "availability": "available", "requiredness": "required", "review_method": "text_read",
                                "review_status": "consumed", "relevance": "material", "observation": "Counter must increment",
                                "disposition": "Preserve the documented behavior", "used_by": ["feature-context"],
                                "evidence_refs": ["E-FC-001"]})
                        if unreviewed_asset:
                            response_manifest["status"] = "awaiting_input"
                            response_manifest["assets"][0].update(review_status="not_reviewed", used_by=[],
                                observation="The attachment could not be reviewed.",
                                disposition="Verify its content before implementation.")
                            response_manifest["gate"].update(all_available_assets_reviewed=False,
                                reviewed_before_plan=False, unresolved_asset_ids=["ASSET-001"])
                    response = {"output": "# Current counter planning\n" + evidence["Summary"] + "\n",
                                "result": result}
                    if role == "solution_architect":
                        self.assertIn("### Planning validation cases", activation.read_text())
                        response["output"] += ("\n## Validation\n\n| Case ID | Starting state and input | Expected result |\n"
                                               "| --- | --- | --- |\n| V1 | Increment zero | Return one |\n")
                    if playbook == "feature_delivery" and role == "solution_architect":
                        response["output"] += ("\n## Asset Baseline\n\nasset_manifest.json\n\n"
                            "| Asset ID | Evidence refs | Observation | Planning consequence |\n"
                            "| --- | --- | --- | --- |\n"
                            "| ASSET-001 | E-FC-001 | " +
                            ("The attachment could not be reviewed" if unreviewed_asset else "Counter must increment") +
                            " | Correct the existing numeric operator |\n")
                        if embedded_description_link:
                            response["output"] += "| ASSET-DOC | E-FC-001 | Counter must increment | Preserve the documented behavior |\n"
                        invalid = {**response, "output": "Design lacks per-asset consumption evidence"}
                        rejected = command("prepare_worker_response.py", "--packet", packet_path,
                            "--agent", role, "--response-stdin", stdin=json.dumps(invalid), expected=2)
                        self.assertIn("design_asset_consumption_invalid", rejected)
                        preview = command("prepare_worker_response.py", "--packet", packet_path,
                            "--agent", role, "--response-stdin", stdin=json.dumps(response))
                        self.assertEqual(json.loads(preview), response)
                    if response_manifest is not None:
                        response["asset_manifest"] = response_manifest
                        if observed_required_asset:
                            missing = json.loads(json.dumps(response))
                            missing["asset_manifest"]["sources"] = [row for row in response_manifest["sources"]
                                                                     if row["source_id"] != "SRC-DOC"]
                            missing["asset_manifest"]["assets"] = [row for row in response_manifest["assets"]
                                                                    if row["asset_id"] != "ASSET-DOC"]
                            rejected = command("prepare_worker_response.py", "--packet", packet_path,
                                "--agent", role, "--response-stdin", stdin=json.dumps(missing), expected=2)
                            self.assertIn("declared asset source input IN-004 is missing", rejected)
                        blocked = json.loads(json.dumps(response))
                        blocked["result"]["worker_result"]["Outcome"] = "blocked"
                        blocked["result"]["claims"][0]["Claim"] = "Asset review is unavailable."
                        blocked_inventory = blocked["asset_manifest"]
                        blocked_inventory["status"] = "awaiting_input"
                        blocked_inventory["assets"] = []
                        blocked_inventory["sources"][0].update(discovery_status="unavailable", asset_ids=[],
                                                       limitation="Asset source is temporarily unavailable")
                        if observed_required_asset:
                            blocked_inventory["sources"][-1].update(discovery_status="unavailable", asset_ids=[],
                                limitation="The required document could not be read")
                        elif embedded_description_link:
                            blocked_inventory["sources"] = [source for source in blocked_inventory["sources"]
                                                            if source["source_id"] != "SRC-DOC"]
                        blocked_inventory["gate"].update(inventory_complete=False, all_material_assets_linked=True,
                                                 all_available_assets_reviewed=True, unresolved_asset_ids=[],
                                                 blocking_source_ids=["SRC-JIRA", "SRC-DOC"] if observed_required_asset
                                                 else ["SRC-JIRA"])
                        preview = command("prepare_worker_response.py", "--packet", packet_path,
                            "--agent", role, "--response-stdin", stdin=json.dumps(blocked))
                        self.assertEqual(json.loads(preview), blocked)
                        staged_inventory = root / "unaccepted-inventory.json"
                        staged_inventory.write_text(json.dumps(blocked_inventory))
                        command("asset_manifest.py", "--validate", staged_inventory, "--run-inputs",
                                root / "run_inputs.json", "--work-item", "DEMO-1", expected=2)
                        self.assertFalse(json.loads(packet_path.read_text())["worker_results"])
                        if not unreviewed_asset:
                            invalid = {**response, "asset_manifest": {**response_manifest, "status": "awaiting_input"}}
                            rejected = command("prepare_worker_response.py", "--packet", packet_path,
                                "--agent", role, "--response-stdin", stdin=json.dumps(invalid), expected=2)
                            self.assertIn("awaiting_input requires an unresolved source or asset", rejected)
                        preview = command("prepare_worker_response.py", "--packet", packet_path,
                            "--agent", role, "--response-stdin", stdin=json.dumps(response))
                        self.assertEqual(json.loads(preview), response)
                    if role == "solution_architect":
                        if parallel_integration:
                            self.assertNotIn("/.codex/sessions/", packet_path.read_text())
                            audits = json.loads(packet_path.read_text())["runtime_audits"]
                            self.assertTrue(any(row["Trace retrieval"] == "Native provider session; see current-run trace"
                                                and "/.codex/sessions/" in json.loads(
                                                    Path(row["Trace path"]).read_text())["trace_retrieval"]
                                                for row in audits))
                        invocation = ('text(await tools.exec_command(' + json.dumps({"cmd": "cat " + str(packet_path)})
                                      + ')); text(await tools.exec_command({"cmd":"git status --short"}));')
                        append(child, "response_item", type="custom_tool_call", name="functions.exec",
                               call_id="packet-read", input=invocation)
                        append(child, "response_item", type="custom_tool_call_output", call_id="packet-read",
                               output=[{"type": "text", "text": "Warning: truncated output\n" + json.dumps({
                                   "exit_code": 0, "output": packet_path.read_text()})}])
                        append(child, "response_item", type="function_call", name="exec_command",
                               call_id="plan-preview", arguments=json.dumps({"cmd":
                                   f"{sys.executable} {package}/scripts/review_evidence.py --plan /dev/stdin <<'PLAN'\n"
                                   "Future validation:\nbazel test //product:focused\nPLAN"}))
                        append(child, "response_item", type="function_call_output", call_id="plan-preview", output="{}")
                    if role == "current_state_investigator":
                        invocation = shlex.join([sys.executable, str(package / "scripts/prepare_worker_response.py"),
                                                 "--packet", str(packet_path), "--agent", role, "--response-stdin"])
                        shell = ("python3 - <<'PY' | " + invocation + "\nimport json\nprint(json.dumps("
                                 + repr(response) + "))\nPY")
                        preview = subprocess.run(["/bin/bash", "-lc", shell], capture_output=True, text=True)
                        self.assertEqual(preview.returncode, 0, preview.stdout + preview.stderr)
                        append(child, "event_msg", type="item_completed", item={"type": "CommandExecution",
                               "command": ["/bin/bash", "-lc", shell], "status": "completed", "exit_code": 0,
                               "aggregated_output": preview.stdout})
                        final = "WORKER_RESPONSE_SUBMITTED"
                    else:
                        final = json.dumps(response)
                    append(child, "response_item", type="message", role="assistant", phase="final_answer",
                           content=[{"type": "output_text", "text": final}])
                else:
                    # Simulated Documenter output preserves accepted tables and generated Coordinator audits.
                    packet = json.loads(packet_path.read_text())
                    packet["work_item"]["Title"] = "Correct the counter increment"
                    packet["playbook_selection"].update({"Primary evidence": "Current source and supplied defect",
                        "Primary goal": "Implementation planning", "Closest alternative": "Feature Delivery",
                        "Why this playbook": "A bounded defect in an existing numeric operation"})
                    if coordinator_handoff_identity is not None:
                        self.assertEqual({key: packet["identity"][key] for key in coordinator_handoff_identity},
                                         coordinator_handoff_identity)
                    packet["finalization"].update({"Concurrent-run decision": "Independent temporary fixture repository",
                        "Active related run or work item": "None", "Related-run check": "The fixture owns this isolated repository",
                        "Final reconciliation": "Accepted analysis preserved; runtime closure pending Coordinator receipt",
                        "Finalization schema": "Pending"})
                    packet["workers"].append({"Worker": "handoff", "Role": "documenter",
                        "Assigned inputs": "Accepted planning packet and current-run artifacts",
                        "Mode": "planning", "Depth": "standard", "Skills": "Prepared Documenter instructions",
                        "Tools": "artifact_write", "Capacity": "Not exposed",
                        "Configured model/effort": run["bindings"]["documenter"]["model"] + " / " +
                            run["bindings"]["documenter"]["effort"],
                        "Provider-observed model/effort": run["bindings"]["documenter"]["model"] + " / " +
                            run["bindings"]["documenter"]["effort"], "Usage": "Not exposed",
                        "Depends on": "Accepted analytical fan-in", "Outcome": "complete", "Confidence": "High"})
                    packet["worker_results"].append(summary)
                    plan = root / "implementation_plan.md"
                    plan.write_text("---\nstatus: Draft\n---\n# Counter implementation plan\n"
                        "Plan status: Unapproved. Change subtraction to addition and extend the existing regression fixture.\n"
                        "[Run inputs](run_inputs.json)\n" +
                        "# Behavior Applicability\n" + render_table(PLAN_COLUMNS, ["Counter increment", "User IN-001", f"E-{first_namespace}-001",
                            "Inspected subtraction and supplied increment expectation", "required", "Use existing addition operation"]) +
                        "# Design Justification\n" + render_table(DESIGN_COLUMNS, ["Existing numeric operation", "Increment by one",
                            f"E-{second_namespace}-001 confirms subtraction", "Compared direct addition without new state", "Replace the operator",
                            "One operator change; no schema or external system change"]) +
                        "# Complete Solution\n" + render_table(SOLUTION_COLUMNS, ["Counter function and regression fixture", "Increment all supported numeric values",
                            "planned", "E-FD-001; product tests not executed in planning", "Implementer adds positive, zero and negative cases",
                            "required_for_completion"]))
                    missing = command("review_evidence.py", "--plan", plan, expected=1)
                    self.assertIn("missing validation row for V1", missing)
                    with plan.open("a") as stream:
                        stream.write("\n# 4. Test and Validation Plan\n\n| Case | Input | Expected result |\n"
                                     "| --- | --- | --- |\n| V1 | Increment zero | Return one |\n")
                    packet["durable_artifacts"].extend([{"Artifact": "Implementation plan", "Path": str(plan), "Status": "Draft",
                        "Purpose": "Unapproved implementation proposal"}, {"Artifact": "Work record", "Path": str(root / "work_record.md"),
                        "Status": "Prepared", "Purpose": "Packaged finalizer-owned terminal report"}])
                    packet["handoff"] = {"workflow_result": "Plan created", "implementation_plan": str(plan),
                        "established": ["The current function subtracts one; the supplied requirement expects an increment."],
                        "best_current_explanations": [{"explanation": "The subtraction operator causes the reported decrement.",
                            "confidence": "High", "reason": "Current source and explicit expected behavior agree on the defect."}],
                        "next_action": {"owner": "User", "action": "Review the plan and explicitly approve implementation.",
                            "complete_when": "The exact plan is approved for remediation reentry."},
                        "artifacts": [str(plan), str(root / "work_record.md")],
                        "execution": "standard/planning; source changes none; runtime closure pending",
                        "provenance": "plugin ai-engineering-workflows " + preflight["plugin_version"] + "; framework revision "
                            + preflight["framework_revision"] + " (clean); playbook " + playbook + " 0.5.33."}
                    if shared_layout and playbook == "techops_issue_remediation":
                        # The ready plan is already identified in the dedicated handoff field.
                        packet["handoff"]["artifacts"].remove(str(plan))
                    if playbook == "feature_delivery":
                        assets = root / "asset_manifest.json"
                        plan.write_text(plan.read_text() + "\n## Asset Baseline\n\n"
                            + f"[Asset inventory]({assets.name}): the supplied Jira fixture has "
                            + ("reviewed assets.\n\n" if embedded_description_link else "one reviewed attachment.\n\n")
                            + "| Asset ID | Evidence refs | Observation | Planning consequence |\n"
                            "| --- | --- | --- | --- |\n"
                            "| ASSET-001 | E-FC-001 | Counter must increment | Correct the existing numeric operator |\n")
                        if embedded_description_link:
                            with plan.open("a") as stream:
                                stream.write("| ASSET-DOC | E-FC-001 | Counter must increment | Preserve the documented behavior |\n")
                        packet["durable_artifacts"].append({"Artifact": "Asset inventory", "Path": str(assets),
                            "Status": "passed", "Purpose": "Current feature-context inventory"})
                        packet["handoff"]["artifacts"].append(str(assets))
                        if plan_action != "create":
                            question = ("Counter boundary-input policy", "Defines remaining acceptance criteria",
                                        "Product owner", "pending", "E-FD-001")
                            brief = root / "clarification_brief.md"
                            brief.write_text("# Clarification Brief\n" + render_table(
                                ("Question or decision", "Why it matters", "Owner", "Status", "Evidence refs"), question))
                            packet["durable_artifacts"].append({"Artifact": "Clarification Brief", "Path": str(brief),
                                "Status": "Draft", "Purpose": "Owned unresolved boundary-input decision"})
                            packet["handoff"]["artifacts"].append(str(brief))
                            packet["handoff"]["workflow_result"] = "Awaiting the owned boundary-input decision"
                            packet["handoff"]["next_action"] = {"owner": "Product owner",
                                "action": "Resolve the counter boundary-input policy", "complete_when": "The owned decision is recorded"}
                            if plan_action == "create_draft":
                                plan.write_text(plan.read_text() + "\n# Open Questions and Decisions\n\n"
                                    f"See the [Clarification Brief]({brief.name}).\n\n" + render_table(
                                    ("Question or decision", "Why it matters", "Owner", "Status", "Evidence refs"), question))
                            else:
                                plan.unlink()
                                packet["durable_artifacts"] = [row for row in packet["durable_artifacts"] if row["Path"] != str(plan)]
                                packet["handoff"]["artifacts"].remove(str(plan))
                                packet["handoff"]["implementation_plan"] = "Not created; awaiting the owned decision"
                    packet_path.write_text(json.dumps(packet))
                append(parent, "event_msg", item={"type": "SubAgentActivity", "kind": "completed",
                       "agent_path": handle, "agent_thread_id": child_id})
                completed[handle] = child_id
                active.pop(handle, None)
                inventory()
                if send_evidence:
                    status = {"thread": {"id": child_id, "status": {"type": "idle"}},
                              "turns": [{"id": worker_turn_id, "status": "completed", "startedAt": worker_started_at,
                                         "completedAt": datetime.now(timezone.utc).isoformat()}]}
                    append(parent, "response_item", type="function_call", name="mcp__codex_app__read_thread",
                           call_id="design-status", arguments=json.dumps({"threadId": child_id}))
                    append(parent, "response_item", type="function_call_output", call_id="design-status",
                           output=json.dumps(status))
                trace = root / (worker + "-trace.json")
                command("worker_runtime_evidence.py", *collector, "--worker-session", child, "--agent", role, "--trace", trace)
                if opaque_planning_dispatch and role == "solution_architect":
                    observed = json.loads(trace.read_text())
                    self.assertEqual(observed["audit"]["status"], "passed")
                    self.assertEqual(observed["spawn"]["dispatch_proof_source"], "provider_instruction_read")
                if linked_source and worker == "feature-context":
                    observed = json.loads(trace.read_text())
                    self.assertEqual(context_trace_errors(observed), [])
                    observed["tool_trace"].append({"type": "function_call", "name": "exec_command", "arguments": {
                        "cmd": "cat " + archived_analysis, "workdir": str(repository)}})
                    self.assertIn("forbidden_context_reference:archived_artifact", context_trace_errors(observed))
                audit = next(row for row in json.loads(packet_path.read_text())["runtime_audits"]
                             if row.get("Worker") == worker)
                self.assertEqual(Path(audit["Trace path"]), trace.resolve())
                if send_evidence:
                    self.assertTrue(audit["Dispatch consumed"])
                    self.assertTrue(audit["Dispatch consumption evidence"].startswith("native-message:"))
                if worker != "handoff":
                    command("merge_techops_result.py", "--packet", packet_path, "--agent", role)
                    contract = run["worker_contracts"][role]
                    for field in ("output", "result"):
                        path = Path(contract[field])
                        result_hashes[path] = hashlib.sha256(path.read_bytes()).hexdigest()
                    if contract.get("asset_inventory"):
                        initial_assets = json.loads(Path(contract["asset_inventory"]["output"]).read_text())
                        path = Path(json.loads(trace.read_text())["result_artifact"]["asset_manifest_path"])
                        result_hashes[path] = hashlib.sha256(path.read_bytes()).hexdigest()
                    if playbook == "feature_delivery" and role == "solution_architect":
                        asset_bytes = (root / "asset_manifest.json").read_bytes()
                        command("merge_techops_result.py", "--packet", packet_path, "--agent", "current_state_investigator",
                                "--trace", root / "feature-context-trace.json")
                        self.assertEqual((root / "asset_manifest.json").read_bytes(), asset_bytes)
                if native_continuation and index == 0:
                    command("worker_runtime_evidence.py", *collector, "--pending-closure", root / "runtime_closure.json")
                    accepted = json.loads(packet_path.read_text())
                    earlier, parent = parent, provider / ("reopened-" + parent_id + ".jsonl")
                    with earlier.open("a") as stream:
                        stream.write("{")
                    append(parent, "session_meta", id=parent_id, cwd=str(repository))
                    append(parent, "turn_context", turn_id=str(UUID(int=999)))
                    append(parent, "response_item", role="user", content=[{"type": "input_text", "text":
                        "Continue this run, preserving accepted findings. Do not repeat completed investigation."}])
                    previous_run = run
                    projection = json.loads(command("prepare_run.py", "--status-projection", "--continuation",
                        "--execution-repository", repository, "--work-item", "DEMO-1"))
                    self.assertEqual(projection["prior_thread_ids"], [child_id])
                    append(parent, "response_item", type="custom_tool_call", name="exec", call_id="paused-status",
                           input=projection["projection"])
                    append(parent, "response_item", type="custom_tool_call_output", call_id="paused-status",
                           output=[{"type": "text", "text": json.dumps([{"id": child_id, "status": "completed"}])}])
                    run = json.loads(command("prepare_run.py", "--execution-repository", repository,
                        "--work-item", "DEMO-1", "--playbook", playbook, "--continuation",
                        "--input-manifest", run["run_input_manifest"]["path"]))
                    self.assertEqual(run["run_id"], previous_run["run_id"])
                    self.assertEqual(run["runtime_evidence"]["run_started_at"], previous_run["runtime_evidence"]["run_started_at"])
                    self.assertEqual(run["runtime_evidence"]["identity_sessions"], [str(earlier.resolve())])
                    continued = json.loads(packet_path.read_text())
                    self.assertEqual(continued["worker_results"], accepted["worker_results"])
                    self.assertEqual(continued["evidence"], accepted["evidence"])
                    collector = ("--provider-session", parent, "--parent-thread-id", parent_id,
                                 "--started-at", run["runtime_evidence"]["run_started_at"],
                                 "--ledger", run["runtime_evidence"]["ledger"])
                    append(parent, "response_item", type="function_call", name="mcp__codex_app__read_thread",
                           call_id="continued-worker-status", arguments=json.dumps({"threadId": child_id}))
                if index == 1:
                    selected = next(iter(completed.values()))
                    projection = related_run_status_projection_source("DEMO-1", parent_id, (selected,))
                    append(parent, "response_item", type="custom_tool_call", name="exec",
                           call_id="partial-current-status", input=projection)
                    append(parent, "response_item", type="custom_tool_call_output", call_id="partial-current-status",
                           output=[{"type": "text", "text": json.dumps([{"id": selected, "status": "completed"}])}])
            if playbook == "feature_delivery":
                followup_guard = ("--activation-packet-bundle", run["activation_packet_bundle"]["path"],
                                  "--expected-agent", "documenter", "--expected-bundle-sha256",
                                  run["activation_packet_bundle"]["sha256"])
                command("validate_worker_runtime.py", *followup_guard)
                accepted_packet = packet_path.read_bytes()
                stale_packet = json.loads(accepted_packet)
                stale_packet["runtime_audits"][0]["Last dispatch at"] = "2020-01-01T00:00:00Z"
                packet_path.write_text(json.dumps(stale_packet))
                self.assertIn("dispatch_mismatch", command("validate_worker_runtime.py", *followup_guard, expected=2))
                packet_path.write_bytes(accepted_packet)
            closure = root / "runtime_closure.json"
            pending_closure = closure
            if playbook == "techops_issue_remediation":
                closure.write_text(json.dumps({"runtime_closure": [{"Runtime status": "Blocked",
                    "Closure evidence or blocker": "Previous recovery could not verify closure"}]}))
                blocked = closure.read_bytes()
                pending_closure = root / "runtime_closure.pending.json"
            command("worker_runtime_evidence.py", *collector, "--pending-closure", pending_closure)
            finalize = ("--packet", packet_path, "--closure", pending_closure, "--record", root / "work_record.md",
                        "--coordinator-model-effort", "Not exposed / Not exposed", "--framework-revision",
                        preflight["framework_revision"], "--framework-status", "clean")
            if playbook == "feature_delivery" and plan_action in {"create", "create_draft"}:
                candidate = json.loads(packet_path.read_text())
                candidate["playbook_selection"]["Primary goal"] = "Create an implementation plan"
                packet_path.write_text(json.dumps(candidate))
                original_plan = plan.read_text()
                invalid_plan = original_plan.replace(" | required | ", " | verified existing behavior | ", 1)
                self.assertNotEqual(invalid_plan, original_plan)
                plan.write_text(invalid_plan + "\nCheck [E-FD-999] before release.\n")
                preview = command("review_evidence.py", "--packet", packet_path, expected=1)
                self.assertIn("references missing evidence E-FD-999", preview)
                command("validate_worker_runtime.py", *followup_guard)
                invalid = command("finalize_work_record.py", *finalize, "--check-packet", expected=2)
                self.assertIn("Primary goal does not match the prepared workflow objective", invalid)
                self.assertIn("invalid disposition", invalid)
                self.assertIn("references missing evidence E-FD-999", invalid)
                plan.write_text(original_plan.replace("# Behavior Applicability", "# Applicability", 1))
                invalid = command("finalize_work_record.py", *finalize, "--check-packet", expected=2)
                self.assertIn("requires exactly one # Behavior Applicability", invalid)
                if not rejected_handoff:
                    broken = json.loads(packet_path.read_text())
                    broken["claims"].append({"Claim ID": "CL-HO-001", "Evidence refs": "E-MISSING-001"})
                    packet_path.write_text(json.dumps(broken))
                    preview = command("review_evidence.py", "--packet", packet_path, expected=1)
                    self.assertIn("references missing evidence E-MISSING-001", preview)
                    broken["runtime_audits"][0]["Last dispatch at"] = "2020-01-01T00:00:00Z"
                    packet_path.write_text(json.dumps(broken))
                    self.assertIn("snapshot_mismatch", command("validate_worker_runtime.py", *followup_guard, expected=2))
                    broken["runtime_audits"] = candidate["runtime_audits"]
                    packet_path.write_text(json.dumps(broken))
                correction = "Restore the required plan section and primary goal and fix any invalid handoff references."
                correction_assignment = root / "handoff-correction.json"
                correction_assignment.write_text(json.dumps({"objective": correction,
                    "input_paths": [str(packet_path), str(source), str(plan)]}))
                correction_activation = root / "handoff-correction-activation.txt"
                guarded_correction = json.loads(command("validate_worker_runtime.py", *followup_guard,
                    "--assignment", correction_assignment, "--dispatch-file", correction_activation))
                append(parent, "response_item", type="function_call", namespace="collaboration", name="followup_task",
                       call_id="correct-handoff", arguments=json.dumps({"target": handle,
                           "message": guarded_correction["activation_message"]}))
                append(parent, "response_item", type="function_call_output", call_id="correct-handoff", output="{}")
                append(child, "turn_context", turn_id=str(UUID(int=700)),
                       model=run["bindings"]["documenter"]["model"], effort=run["bindings"]["documenter"]["effort"])
                append(child, "response_item", type="message", role="user",
                       content=[{"type": "input_text", "text": guarded_correction["activation_message"]}])
                append(child, "response_item", type="function_call", name="exec_command", call_id="correction-bootstrap",
                       arguments=json.dumps({"cmd": "cat " + str(correction_activation), "workdir": str(repository)}))
                append(child, "response_item", type="function_call_output", call_id="correction-bootstrap",
                       output=correction_activation.read_text())
                plan.write_text(original_plan)
                candidate["playbook_selection"]["Primary goal"] = "Implementation planning"
                packet_path.write_text(json.dumps(candidate))
                command("review_evidence.py", "--packet", packet_path)
                append(child, "response_item", type="message", role="assistant", phase="final_answer",
                       content=[{"type": "output_text", "text": "Corrected the plan and primary goal."}])
                append(parent, "event_msg", item={"type": "SubAgentActivity", "kind": "completed",
                       "agent_path": handle, "agent_thread_id": child_id})
                inventory()
                previous_trace = trace.read_bytes()
                collected = json.loads(command("worker_runtime_evidence.py", *collector, "--worker-session", child,
                                               "--agent", "documenter", "--trace", trace))
                self.assertEqual(trace.read_bytes(), previous_trace)
                trace = Path(collected["trace"])
                command("worker_runtime_evidence.py", *collector, "--pending-closure", pending_closure)
            item_entries_before_check = {path.name for path in item.iterdir()} if shared_layout else None
            command("finalize_work_record.py", *finalize, "--check-packet")
            if shared_layout:
                self.assertEqual({path.name for path in item.iterdir()}, item_entries_before_check)
            command("finalize_work_record.py", *finalize, "--pre-release")
            targeted_planning_closure = playbook == "feature_delivery" and plan_action == "create_draft"
            if playbook == "feature_delivery" and not targeted_planning_closure:
                saved_closure = closure.read_bytes()
                stale = json.loads(command("worker_runtime_evidence.py", *collector, "--closure", closure, expected=2))
                self.assertIn("terminal_observation_predates_pre_release:", stale["reason"])
                self.assertTrue(stale["status_projections"])
                self.assertEqual(closure.read_bytes(), saved_closure)
            if pending_closure != closure:
                self.assertEqual(closure.read_bytes(), blocked)
                snapshot = root / ("runtime_closure.blocked." + hashlib.sha256(blocked).hexdigest() + ".json")
                snapshot.write_bytes(blocked)
            omitted = {failed_handle} if recover_failed_worker else set()
            if targeted_planning_closure:
                omitted.add("/root/handoff")
            inventory(omit_handles=omitted)
            if targeted_planning_closure:
                child = completed["/root/handoff"]
                status = {"wake": {"reason": "inactiveStatus", "threadId": child}, "polls": [{
                    "thread": {"id": child, "status": {"type": "notLoaded"}},
                    "latestTurn": {"id": str(UUID(int=802)), "status": "completed",
                        "startedAt": json.loads(trace.read_text())["last_dispatch_at"],
                        "completedAt": datetime.now(timezone.utc).isoformat()}}]}
                append(parent, "response_item", type="custom_tool_call", name="exec", call_id="handoff-status",
                       input=targeted_wait_projection_source(child))
                append(parent, "response_item", type="custom_tool_call_output", call_id="handoff-status",
                       output=[{"type": "input_text", "text": "Script completed\nWall time 0.1 seconds\nOutput:\n"},
                               {"type": "input_text", "text": json.dumps(status)}])
            if recover_failed_worker:
                dispatch_time = datetime.fromisoformat(dispatch_at.replace("Z", "+00:00"))
                status = {"thread": {"id": failed_id, "status": {"type": "notLoaded"}},
                          "turns": [{"id": str(UUID(int=901)), "status": "failed",
                                     "startedAt": (dispatch_time - timedelta(seconds=3)).isoformat(),
                                     "completedAt": (dispatch_time + timedelta(seconds=1)).isoformat()}]}
                append(parent, "response_item", type="function_call", name="mcp__codex_app__read_thread",
                       call_id="old-worker-status", arguments=json.dumps({"threadId": failed_id}))
                append(parent, "response_item", type="function_call_output", call_id="old-worker-status",
                       output=json.dumps({"content": [{"type": "text", "text": json.dumps(status)}]}))
            command("worker_runtime_evidence.py", *collector, "--closure", closure)
            receipt = json.loads(closure.read_text())
            planning_receipt = receipt
            self.assertEqual({row["Provider handle"] for row in receipt["terminal_observations"]}, set(completed))
            if targeted_planning_closure:
                self.assertIn(("/root/handoff", "wait_threads"),
                              {(row["Provider handle"], row["Status source"]) for row in receipt["terminal_observations"]})
            if pending_closure != closure:
                self.assertEqual(snapshot.read_bytes(), blocked)
                finalize = ("--packet", packet_path, "--closure", closure, *finalize[4:])
            command("finalize_work_record.py", *finalize)
            if observed_progress:
                append(parent, "turn_context", turn_id=turn_id)
                read = "cat " + str(root / "work_record.md")
                code = ('const matches = ALL_TOOLS.filter(x => x.name.includes("update_running_summary"));'
                        'const choice = matches[0]; const progress = tools[choice.name.replaceAll(".", "__")];'
                        'text(await progress({labels:["Working", "Checked"]}));'
                        'const result = await tools.exec_command({cmd:' + json.dumps(read) +
                        ',workdir:' + json.dumps(str(repository)) + '}); text(result.output);')
                append(parent, "response_item", type="custom_tool_call", name="exec", call_id="progress", input=code)
                append(parent, "event_msg", type="item_completed", item={"type": "McpToolCall",
                       "server": "codex_app", "tool": "update_running_summary", "status": "completed",
                       "arguments": {"labels": ["Working", "Checked"]}})
                append(parent, "event_msg", type="item_completed", item={"type": "CommandExecution",
                       "command": ["/bin/bash", "-lc", read], "cwd": repository.as_uri(),
                       "status": "completed", "exit_code": 0})
                append(parent, "response_item", type="custom_tool_call_output", call_id="progress",
                       output=[{"type": "input_text", "text": "Script completed\n"}])
            response = root / "handoff_response.md"
            if shared_layout:
                self.assertFalse((item / "work_record.md").exists())
            if publication_collision:
                (item / "work_record.md").write_text("Prior work record\n")
            if shared_layout and planning_recovery and start_next_run:
                proposed = root / "independent-response.md"
                proposed.write_bytes(response.read_bytes())
                delivered_plan = item / "implementation_plan.md"
                self.assertFalse(delivered_plan.exists())
                verified = command("finalize_work_record.py", "--packet", packet_path, "--verify-response", proposed)
                self.assertEqual(json.loads(verified)["status"], "verified")
                self.assertTrue(delivered_plan.is_file())
                self.assertFalse(delivered_plan.is_symlink())
            emitted = command("finalize_work_record.py", "--packet", packet_path, "--publish-response", response,
                              merge_output=True)
            canonical = response.read_text()
            if shared_layout:
                finished_record = item / "work_record.md"
                if publication_collision:
                    self.assertEqual(finished_record.read_text(), "Prior work record\n")
                    self.assertNotIn(f"]({finished_record})", emitted)
                    finished_record = item / f"work_record.{run['run_id']}.md"
                finished_document = item / ("implementation_plan.md" if plan_action == "create" else "clarification_brief.md")
                self.assertNotIn(f"]({root}/", emitted)
                published_body = published_handoff(root, finished_record)
                self.assertEqual(emitted, f"Final deliverables\n\n- [{finished_document.name}]({finished_document})\n"
                                 f"- [{finished_record.name}]({finished_record})\n\n" + published_body)
                self.assertTrue(finished_document.is_file())
                delivery = json.loads((root / "handoff_delivery.json").read_text())
                self.assertEqual(delivery["emitted_sha256"], hashlib.sha256(emitted.encode()).hexdigest())
                self.assertFalse(finished_record.is_symlink())
                self.assertIn(run["run_id"], finished_record.read_text())
                self.assertTrue((root / "work_record.md").is_file())
                if plan_action != "create":
                    self.assertEqual({path.name for path in item.iterdir()},
                                     {"archive", "run", "clarification_brief.md", "work_record.md"})
                    self.assertFalse((item / "clarification_brief.md").is_symlink())
            else:
                self.assertEqual(emitted, canonical)
            if unreviewed_asset:
                self.assertIn("Not reviewed: requirements.txt (ASSET-001): The attachment could not be reviewed.", emitted)
            self.assertEqual(json.loads((root / "handoff_delivery.json").read_text())["status"], "verified")
            plan = root / "implementation_plan.md"
            if plan.is_file():
                original = plan.read_bytes()
                record_text = (root / "work_record.md").read_text()
                terminal_name = re.search(r"<!-- workflow-state: (finalization_snapshot\.[0-9a-f]{64}\.json) -->", record_text)[1]
                terminal = json.loads((root / terminal_name).read_text())
                saved = finalizer.published_plan_path(terminal)
                self.assertEqual(saved.read_bytes(), original)
                if shared_layout:
                    if plan_action == "create":
                        self.assertEqual({path.name for path in item.iterdir()},
                                         {"archive", "run", "implementation_plan.md", "work_record.md", finished_record.name})
                        self.assertFalse((item / "implementation_plan.md").is_symlink())
                        self.assertTrue((item / "implementation_plan.md").read_text().startswith("---\n"))
                    self.assertEqual(saved.parent.parent, item / "archive" / "_published_plans")
                    receipt_link = re.search(r"\[Workflow state snapshot\]\(([^)]+)\)", record_text)[1]
                    self.assertTrue(Path(receipt_link).is_file())
                self.assertEqual((saved.parent / "run_inputs.json").read_bytes(), (root / "run_inputs.json").read_bytes())
                finished = finalizer.published_shared_artifacts(terminal)
                plan_link = finished.get(plan, saved if shared_layout else plan)
                self.assertIn(str(plan_link), emitted)
                if shared_layout and plan_action == "create":
                    self.assertEqual(plan_link.read_bytes(), (item / plan.name).read_bytes())
                self.assertIn(str(finished_record if shared_layout else root / "work_record.md"), emitted)
                if plan_link != saved:
                    self.assertNotIn(str(saved), emitted)
                if playbook == "feature_delivery":
                    companions = ["asset_manifest.json"]
                    if plan_action == "create_draft":
                        companions.append("clarification_brief.md")
                    for name in companions:
                        self.assertEqual((saved.parent / name).read_bytes(), (root / name).read_bytes())
                        if shared_layout:
                            self.assertIn(f"[{name}](", emitted)
                        else:
                            self.assertIn(f"]({root / name})", emitted)
                raw_packet = json.loads(packet_path.read_text())
                finalizer.verify_recovery_record(packet_path, root / "work_record.md", raw_packet, receipt, package)
                plan.write_bytes(b"A later run's plan\n")
                self.assertEqual(saved.read_bytes(), original)
                with self.assertRaisesRegex(ValueError, 'publication_recovery_plan_changed'):
                    finalizer.verify_recovery_record(packet_path, root / "work_record.md", raw_packet, receipt, package)
                plan.write_bytes(original)
            published = json.loads(packet_path.read_text())
            if published["identity"]["State"] == "handoff":
                record_text = (root / "work_record.md").read_text()
                snapshot_name = re.search(r"<!-- workflow-state: (finalization_snapshot\.[0-9a-f]{64}\.json) -->", record_text)[1]
                published = json.loads((root / snapshot_name).read_text())
                self.assertEqual(published["identity"]["State"], "ready_for_implementation")
            if rejected_handoff:
                self.assertTrue(any(row.get("Decision ID") == "DE-FD-002" and row.get("Owner") == "Current user"
                                    for row in published["decisions"]))
            self.planning_outcome = {
                "state": published["identity"]["State"], "outcome": published["identity"]["Workflow outcome"],
                "worker_bindings": {worker: (run["bindings"][role]["model"], run["bindings"][role]["effort"])
                                    for worker, role, _ in roles},
                "plan": ((root / "implementation_plan.md").read_text().replace(str(repository), "<repository>")
                         if (root / "implementation_plan.md").is_file() else None),
                "clarification": ((root / "clarification_brief.md").read_text()
                                  if (root / "clarification_brief.md").is_file() else None),
                "reasoning": {key: json.dumps(sorted(published[key], key=lambda row: json.dumps(row, sort_keys=True)),
                                               sort_keys=True).replace(str(repository), "<repository>")
                              for key in ("evidence", "claims", "decisions", "actions")},
            }
            if continue_to_remediation:
                self.assertIn(playbook, {"feature_delivery", "techops_issue_remediation"})
                approved_plan = (root / "implementation_plan.md").read_bytes()
                (root / "implementation_plan.md").write_bytes(approved_plan + b"\n<!-- modified after validation -->\n")
                rejected = command("prepare_run.py", "--execution-repository", repository,
                    "--work-item", "DEMO-1", "--playbook", playbook, "--continuation",
                    "--remediation-reentry", "--approval-reference", "Approval of original plan",
                    "--input-manifest", run["run_input_manifest"]["path"], expected=2)
                self.assertIn("remediation_requires_validated_plan", rejected)
                self.assertIn("publication_recovery_plan_changed", rejected)
                (root / "implementation_plan.md").write_bytes(approved_plan)
                prior_checks = json.loads(packet_path.read_text()).get("techops_checks")
                prior_reproduction = json.loads(packet_path.read_text()).get("reproduction")
                append(parent, "response_item", role="user", content=[{"type": "input_text", "text":
                    "The exact prepared implementation plan is approved for remediation. Preserve its scope."}])
                prior_run_id = run["run_id"]
                if candidate_input:
                    if linked_source:
                        main_source = main_repository / source.relative_to(repository)
                        original = main_source.read_bytes()
                        main_source.write_text("unrelated checkout changes\n")
                        blocked = command("prepare_run.py", "--execution-repository", main_repository,
                            "--work-item", "DEMO-1", "--playbook", playbook, "--continuation",
                            "--remediation-reentry", "--approval-reference", "Approved plan",
                            "--input-manifest", run["run_input_manifest"]["path"], expected=2)
                        self.assertIn("reentry_source_checkout_mismatch", blocked)
                        main_source.write_bytes(original)
                    append(parent, "response_item", role="user", content=[{"type": "input_text", "text":
                        "I approve the existing checkout changes as an unaccepted candidate for review."}])
                    source.write_text("def increment(value):\n    return value + 1\n")
                    manifest = {"inputs": [{"Input ID": "candidate", "Input or artifact": "Existing changes",
                        "Source or path": "Current user request and " + str(repository), "Authority": "User",
                        "Status": "Approved", "Classification": "unaccepted source candidate"}]}
                    run = json.loads(command("prepare_run.py", "--execution-repository", repository,
                        "--work-item", "DEMO-1", "--playbook", playbook, "--continuation",
                        "--remediation-reentry", "--approval-reference", "User approved the plan and candidate",
                        "--input-json", "-", stdin=json.dumps(manifest)))
                    candidate = run["worker_contracts"]["implementer"]["recovered_candidate"]
                    self.assertEqual(candidate["status"], "unaccepted")
                    self.assertEqual(candidate["provenance"], "user-provided")
                    self.assertIn(str(source.relative_to(repository)), candidate["files"])
                    self.assertEqual(json.loads(Path(run["finalization_packet"]).read_text())["worker_results"], [])
                    return commands
                run = json.loads(command("prepare_run.py", "--execution-repository", repository,
                    "--work-item", "DEMO-1", "--playbook", playbook, "--continuation",
                    "--remediation-reentry", "--approval-reference", "Explicit approval of the exact plan",
                    "--input-manifest", run["run_input_manifest"]["path"],
                    *(("--provider-session", parent) if start_next_run or recover_unactivated_remediation or recover_interrupted_delivery
                      or recover_context_block else ())))
                self.assertNotEqual(run["run_id"], prior_run_id)
                self.assertEqual((root / "implementation_plan.md").read_bytes(), approved_plan)
                packet_path = Path(run["finalization_packet"])
                current_packet = json.loads(packet_path.read_text())
                self.assertEqual(current_packet["reentry"]["Prior run ID"], prior_run_id)
                self.assertEqual(current_packet["reentry"]["Approved plan SHA256"], hashlib.sha256(approved_plan).hexdigest())
                if playbook == "techops_issue_remediation":
                    self.assertEqual(current_packet.get("techops_checks"), prior_checks)
                    self.assertEqual(current_packet.get("reproduction"), prior_reproduction)
                    self.assertEqual(set(run["worker_contracts"]), {"implementer", "reviewer", "tester", "documenter"})
                if recover_unactivated_remediation:
                    delivery_run_id = run["run_id"]
                    Path(run["runtime_evidence"]["ledger"]).unlink(missing_ok=True)
                    command("worker_runtime_evidence.py", "--provider-session", parent,
                            "--parent-thread-id", parent_id, "--started-at", run["runtime_evidence"]["run_started_at"],
                            "--ledger", run["runtime_evidence"]["ledger"])
                    command("finalize_work_record.py", "--packet", packet_path, "--workflow-failure",
                            "remediation_not_activated", expected=2)
                    failure_path = root / "finalization_failure.json"
                    original_failure = failure_path.read_bytes()
                    original_closure = (root / "runtime_closure.json").read_bytes()
                    completed.clear()
                    statuses.clear()
                    inventory()
                    if candidate_after_failure:
                        append(parent, "turn_context", turn_id=str(UUID(int=920)))
                        append(parent, "response_item", role="user", content=[{"type": "input_text", "text":
                            "I approve the existing checkout changes as an unaccepted candidate for review."}])
                        collector = ("--provider-session", parent, "--parent-thread-id", parent_id,
                                     "--started-at", run["runtime_evidence"]["run_started_at"],
                                     "--ledger", run["runtime_evidence"]["ledger"])
                        append(parent, "response_item", type="function_call", name="exec_command",
                               arguments=json.dumps({"cmd": shlex.join([sys.executable,
                                   str(package / "scripts" / "worker_runtime_evidence.py"), *map(str, collector)])}))
                        command("worker_runtime_evidence.py", *collector)
                        source.write_text("def increment(value):\n    return value + 1\n")
                        manifest = {"inputs": [{"Input ID": "candidate", "Input or artifact": "Existing changes",
                            "Source or path": "Current user request and " + str(repository), "Authority": "User",
                            "Status": "Approved", "Classification": "unaccepted source candidate"}]}
                        resumed = json.loads(command("prepare_run.py", "--execution-repository", repository,
                            "--work-item", "DEMO-1", "--playbook", playbook, "--continuation",
                            "--remediation-reentry", "--approval-reference", "User approved the plan and candidate",
                            "--provider-session", parent, "--input-json", "-", stdin=json.dumps(manifest)))
                        candidate = resumed["worker_contracts"]["implementer"]["recovered_candidate"]
                        self.assertEqual(candidate["status"], "unaccepted")
                        self.assertIn(str(source.relative_to(repository)), candidate["files"])
                        self.assertEqual(json.loads(Path(resumed["finalization_packet"]).read_text())["worker_results"], [])
                        assignment = root / "candidate-assignment.json"
                        instructions = resumed["worker_contracts"]["implementer"]["instructions"]
                        self.assertIn("Inspect the candidate via the source checkout and Git diff", instructions)
                        self.assertIn("activation guard verifies the snapshot hashes", instructions)
                        candidate_assignment = {"objective": "Assess the approved candidate"}
                        if design := resumed["worker_contracts"]["implementer"].get("accepted_design"):
                            candidate_assignment["input_paths"] = [design["path"]]
                        assignment.write_text(json.dumps(candidate_assignment))
                        bundle = resumed["activation_packet_bundle"]
                        guard = ("--activation-packet-bundle", bundle["path"], "--expected-bundle-sha256",
                                 bundle["sha256"], "--expected-agent", "implementer", "--assignment", assignment)
                        dispatch = root / "candidate-dispatch.txt"
                        activation = json.loads(command("validate_worker_runtime.py", *guard, "--dispatch-file", dispatch))
                        approved = source.read_bytes()
                        source.write_bytes(approved + b"# checkout drift before worker launch\n")
                        blocked = command("validate_worker_runtime.py", *guard, "--dispatch-file",
                                          root / "candidate-dispatch-retry.txt", expected=2)
                        self.assertIn("recovered_candidate_source_checkout_changed", blocked)
                        source.write_bytes(approved)
                        command("validate_worker_runtime.py", *guard, "--dispatch-file", dispatch)
                        task = "candidate_implementer"
                        handle, thread = "/root/" + task, str(UUID(int=921))
                        append(parent, "response_item", type="function_call", namespace="collaboration",
                               name="spawn_agent", arguments=json.dumps({"task_name": task,
                               "message": activation["activation_message"], **activation["launch_arguments"]}))
                        append(parent, "event_msg", item={"type": "SubAgentActivity", "kind": "started",
                               "agent_path": handle, "agent_thread_id": thread})
                        completed[handle] = thread
                        statuses[handle] = "running"
                        inventory()
                        runtime = resumed["runtime_evidence"]
                        command("worker_runtime_evidence.py", "--provider-session", parent, "--parent-thread-id", parent_id,
                                "--started-at", runtime["run_started_at"], "--ledger", runtime["ledger"])
                        edit_guard = ("--before-source-change", resumed["finalization_packet"],
                                      "--implementer-handle", handle, "--provider-status", "running")
                        source.write_bytes(approved + b"# changes after the worker started\n")
                        command("validate_worker_runtime.py", *guard, "--dispatch-file",
                                root / "candidate-dispatch-followup.txt")
                        blocked = command("validate_worker_runtime.py", *edit_guard, expected=2)
                        self.assertIn("recovered_candidate_source_checkout_changed", blocked)
                        source.write_bytes(approved)
                        allowed = command("validate_worker_runtime.py", *edit_guard)
                        append(parent, "event_msg", type="item_completed", item={
                            "type": "CommandExecution", "status": "completed", "exit_code": 0,
                            "command": ["/bin/bash", "-lc", shlex.join(["python3",
                                str(package / "scripts" / "validate_worker_runtime.py"), *map(str, edit_guard)])],
                            "aggregated_output": allowed})
                        source.write_bytes(approved + b"# authorized worker edit\n")
                        command("validate_worker_runtime.py", *edit_guard)
                        return commands
                    stale = command("prepare_run.py", "--execution-repository", repository,
                        "--work-item", "DEMO-1", "--playbook", playbook, "--continuation",
                        "--input-manifest", run["run_input_manifest"]["path"], expected=2)
                    self.assertIn("remediation_recovery_evidence_unverified", stale)
                    self.assertEqual(failure_path.read_bytes(), original_failure)
                    command("finalize_work_record.py", "--packet", packet_path, "--workflow-failure",
                            "worker_activation_requires_planning_recovery", expected=2)
                    previous_copy = root / ("finalization_failure.recovered." + hashlib.sha256(original_failure).hexdigest() + ".json")
                    self.assertEqual(previous_copy.read_bytes(), original_failure)
                    current_failure = failure_path.read_bytes()
                    debug = {name: json.loads((root / name).read_text()) for name in
                             ("runtime_closure.json", "runtime_dispatches.json", "finalization_failure.json")}
                    run = json.loads(command("prepare_run.py", "--execution-repository", repository,
                        "--work-item", "DEMO-1", "--playbook", playbook, "--continuation",
                        "--input-manifest", run["run_input_manifest"]["path"]))
                    self.assertEqual(run["run_id"], delivery_run_id)
                    self.assertIsNotNone(run["recovered_failure"], str(debug))
                    self.assertEqual(Path(run["recovered_failure"]).read_bytes(), current_failure)
                    closure_copy = root / ("runtime_closure.recovered." + hashlib.sha256(original_closure).hexdigest() + ".json")
                    self.assertEqual(closure_copy.read_bytes(), original_closure)
                    self.assertFalse((root / "runtime_closure.json").exists())
                    self.assertFalse(failure_path.exists())
                    self.assertEqual((root / "implementation_plan.md").read_bytes(), approved_plan)
                if recover_context_block:
                    stopped_run_id = run["run_id"]
                    Path(run["runtime_evidence"]["ledger"]).unlink(missing_ok=True)
                    command("worker_runtime_evidence.py", "--provider-session", parent, "--parent-thread-id", parent_id,
                            "--started-at", run["runtime_evidence"]["run_started_at"],
                            "--ledger", run["runtime_evidence"]["ledger"])
                    command("finalize_work_record.py", "--packet", packet_path, "--workflow-failure",
                            "parent_context_nonconformant:forbidden_context_reference:archived_artifact", expected=2)
                    old_failure = (root / "finalization_failure.json").read_bytes()
                    original_packet = packet_path.read_bytes()
                    changed = json.loads(original_packet)
                    changed["claims"][0]["Claim"] += " unauthorized change"
                    packet_path.write_text(json.dumps(changed, indent=2) + "\n")
                    blocked = command("prepare_run.py", "--execution-repository", repository,
                        "--work-item", "DEMO-1", "--playbook", playbook, "--continuation", "--remediation-reentry",
                        "--approval-reference", "Explicitly recover the approved remediation", "--provider-session", parent,
                        "--input-manifest", run["run_input_manifest"]["path"], expected=2)
                    self.assertIn("remediation_recovery_accepted_evidence_changed", blocked)
                    packet_path.write_bytes(original_packet)
                    run = json.loads(command("prepare_run.py", "--execution-repository", repository,
                        "--work-item", "DEMO-1", "--playbook", playbook, "--continuation", "--remediation-reentry",
                        "--approval-reference", "Explicitly recover the approved remediation", "--provider-session", parent,
                        "--input-manifest", run["run_input_manifest"]["path"]))
                    self.assertNotEqual(run["run_id"], stopped_run_id)
                    self.assertEqual((Path(run["archived_prior_run"]) / "finalization_failure.json").read_bytes(), old_failure)
                    self.assertEqual((root / "implementation_plan.md").read_bytes(), approved_plan)
                if recover_interrupted_delivery:
                    stopped_run_id = run["run_id"]
                    completed.clear()
                    statuses.clear()
                    Path(run["runtime_evidence"]["ledger"]).unlink(missing_ok=True)
                    for index, agent in enumerate(("implementer",), 1):
                        assignment = root / ("stopped-" + agent + "-assignment.json")
                        assigned_inputs = [str(root / "implementation_plan.md")]
                        if design := run["worker_contracts"][agent].get("accepted_design"):
                            assigned_inputs.append(design["path"])
                        assignment.write_text(json.dumps({"objective": "Guarded pre-edit worker",
                                                          "input_paths": assigned_inputs}))
                        activation = root / ("stopped-" + agent + "-activation.txt")
                        guarded = json.loads(command("validate_worker_runtime.py", "--activation-packet-bundle",
                            run["activation_packet_bundle"]["path"], "--expected-agent", agent,
                            "--expected-bundle-sha256", run["activation_packet_bundle"]["sha256"],
                            "--assignment", assignment, "--dispatch-file", activation))
                        handle, thread = "/root/stopped_" + agent, str(UUID(int=500 + index))
                        append(parent, "response_item", type="function_call", namespace="collaboration",
                               name="spawn_agent", call_id="stopped-spawn-" + agent,
                               arguments=json.dumps({"task_name": "stopped_" + agent,
                                                     "message": guarded["activation_message"],
                                                     **guarded["launch_arguments"]}))
                        append(parent, "event_msg", item={"type": "SubAgentActivity", "kind": "started",
                                                          "agent_path": handle, "agent_thread_id": thread})
                        append(parent, "event_msg", item={"type": "SubAgentActivity", "kind": "interrupted",
                                                          "agent_path": handle, "agent_thread_id": thread})
                        completed[handle], statuses[handle] = thread, "interrupted"
                    inventory()
                    command("worker_runtime_evidence.py", "--provider-session", parent, "--parent-thread-id", parent_id,
                            "--started-at", run["runtime_evidence"]["run_started_at"],
                            "--ledger", run["runtime_evidence"]["ledger"])
                    command("finalize_work_record.py", "--packet", packet_path, "--workflow-failure",
                            ("techops_conformance_record_required" if missing_mapping else
                             "remediation_not_activated:expected_matching_active_profile_and_in_progress_state"), expected=2)
                    old_failure = (root / "finalization_failure.json").read_bytes()
                    run = json.loads(command("prepare_run.py", "--execution-repository", repository,
                        "--work-item", "DEMO-1", "--playbook", playbook, "--continuation", "--remediation-reentry",
                        "--approval-reference", "Explicitly recover the approved remediation", "--provider-session", parent,
                        "--input-manifest", run["run_input_manifest"]["path"]))
                    self.assertNotEqual(run["run_id"], stopped_run_id)
                    self.assertEqual((Path(run["archived_prior_run"]) / "finalization_failure.json").read_bytes(), old_failure)
                    self.assertEqual((root / "implementation_plan.md").read_bytes(), approved_plan)
                completed.clear()
                statuses.clear()
                remediation_collector = ("--provider-session", parent, "--parent-thread-id", parent_id,
                    "--started-at", run["runtime_evidence"]["run_started_at"],
                    "--ledger", run["runtime_evidence"]["ledger"])
                remediation_roles = (("implementer", "implement", "IM"),
                                     ("reviewer", "review", "RV"), ("tester", "validate", "TE"))
                delivery_threads = {}
                base_revision = subprocess.check_output(["git", "-C", str(repository), "rev-parse", "HEAD"],
                    text=True).strip()
                review_text = validation_text = ""
                test_command = "python -c 'assert increment(2)==3 and increment(0)==1 and increment(-2)==-1'"
                for delivery_index, (agent, worker, namespace) in enumerate(remediation_roles, 1):
                    assignment = root / (worker + "-assignment.json")
                    assigned_inputs = [str(root / "implementation_plan.md"), str(source),
                                       str(source.parent / "test_counter.py")]
                    if design := run["worker_contracts"][agent].get("accepted_design"):
                        assigned_inputs.append(design["path"])
                    if agent == "tester":
                        assigned_inputs.extend([str(root / "code_review.md"), str(root / "implementation_plan.md")])
                    assignment.write_text(json.dumps({"objective": "Complete the approved counter remediation role",
                        "input_paths": assigned_inputs}))
                    activation = root / (worker + "-activation.txt")
                    guarded = json.loads(command("validate_worker_runtime.py", "--activation-packet-bundle",
                        run["activation_packet_bundle"]["path"], "--expected-agent", agent,
                        "--expected-bundle-sha256", run["activation_packet_bundle"]["sha256"],
                        "--assignment", assignment, "--dispatch-file", activation))
                    handle = "/root/" + worker
                    thread = str(UUID(int=700 + delivery_index))
                    child = ((session_home / "sessions" / ("rollout-" + thread + ".jsonl")) if opaque_delivery
                             else provider / (worker + "-remediation.jsonl"))
                    delivery_threads[agent] = thread
                    append(parent, "response_item", type="function_call", namespace="collaboration",
                        name="spawn_agent", call_id="remediation-spawn-" + worker,
                        arguments=json.dumps({"task_name": worker, "message": "opaque" if opaque_delivery else guarded["activation_message"],
                            **guarded["launch_arguments"]}))
                    append(parent, "event_msg", item={"type": "SubAgentActivity", "kind": "started",
                        "agent_path": handle, "agent_thread_id": thread})
                    if opaque_delivery:
                        append(child, "session_meta", id=thread, cwd=str(repository))
                        append(child, "response_item", type="function_call", name="exec_command", call_id="bootstrap",
                            arguments=json.dumps({"cmd": "cat " + str(activation), "workdir": str(repository)}))
                        append(child, "response_item", type="function_call_output", call_id="bootstrap",
                            output=activation.read_text())
                    statuses[handle] = "running"
                    completed[handle] = thread
                    inventory()
                    activation_result = json.loads(command("worker_runtime_evidence.py", *remediation_collector))
                    if agent == "implementer":
                        self.assertEqual(activation_result.get("profile_activation", {}).get("status"), "activated",
                            json.dumps(activation_result, sort_keys=True))
                    if not opaque_delivery:
                        child.write_text("")
                        append(child, "session_meta", id=thread, cwd=str(repository))
                        append(child, "response_item", type="function_call", name="exec_command", call_id="bootstrap",
                            arguments=json.dumps({"cmd": "cat " + str(activation), "workdir": str(repository)}))
                        append(child, "response_item", type="function_call_output", call_id="bootstrap",
                            output=activation.read_text())
                    append(child, "turn_context", turn_id=str(UUID(int=800 + delivery_index)),
                        model=guarded["launch_arguments"]["model"],
                        effort=guarded["launch_arguments"]["reasoning_effort"])
                    if agent == "implementer":
                        if playbook == "techops_issue_remediation":
                            (root / "implementation_conformance.json").write_text(json.dumps({
                                "run_id": run["run_id"], "plan_sha256": hashlib.sha256(approved_plan).hexdigest(),
                                "files": [{"path": str(source), "plan_step": "Correct counter operator",
                                           "reuse": "Existing counter", "change": "Use addition",
                                           "validation": "Counter regression assertions"},
                                          {"path": str(source.parent / "test_counter.py"), "plan_step": "Extend regression",
                                           "reuse": "Existing test", "change": "Add cases",
                                           "validation": "Counter regression assertions"}]}))
                        # The guard must use the newest status, even if it arrived after collection.
                        statuses[handle] = "completed"
                        inventory()
                        blocked = json.loads(command("validate_worker_runtime.py", "--before-source-change",
                            packet_path, "--implementer-handle", handle, "--provider-status", "running", expected=2))
                        self.assertIn("delivery_worker_live_activation_required:implement", blocked["errors"])
                        statuses[handle] = "running"
                        inventory()
                        source_guard = json.loads(command("validate_worker_runtime.py", "--before-source-change",
                            packet_path, "--implementer-handle", handle, "--provider-status", "running"))
                        self.assertEqual(source_guard["status"], "allowed")
                        source.write_text("def increment(value):\n    return value + 1\n")
                        (source.parent / "test_counter.py").write_text(
                            "from counter import increment\n\n"
                            "def test_increment():\n"
                            "    assert increment(2) == 3\n"
                            "    assert increment(0) == 1\n"
                            "    assert increment(-2) == -1\n")
                        tested = subprocess.run([sys.executable, "-c",
                            "import sys; sys.path.insert(0, " + repr(str(source.parent)) + "); "
                            "from counter import increment; assert increment(2)==3 and increment(0)==1 and increment(-2)==-1"],
                            cwd=repository, capture_output=True, text=True)
                        self.assertEqual(tested.returncode, 0, tested.stdout + tested.stderr)
                        summary_text = "Implemented addition and exercised positive, zero, and negative inputs."
                    elif agent == "reviewer":
                        candidate = candidate_fingerprint(repository, base_revision, [])
                        candidate_fields = (f"Repository: {repository}\nBase revision: {base_revision}\n"
                            f"Candidate SHA256: {candidate}\nUntracked candidate files: []\n")
                        behavior = "Counter increment"
                        review_values = [behavior, "Counter requirement IN-001", "counter.increment",
                            "The implementation decremented values", "The candidate adds one and preserves input type",
                            "Inspected source and positive, zero, and negative cases", "src/counter/test_counter.py",
                            "verified"]
                        affected_values = [behavior, "counter.py; test_counter.py", test_command,
                            "Read the approved plan, implementation diff, and existing test fixture", "pass",
                            "Executed all three expected-value assertions against the candidate",
                            "Reviewer: independently verified implementation and test coverage"]
                        review_text = ("# Code Review\n## Scope\n" + candidate_fields +
                            "Disposition: accepted\n## Behavior Review\n" + render_table(REVIEW_COLUMNS, review_values) +
                            "## Affected Tests\n" + render_table(AFFECTED_TEST_COLUMNS, affected_values) +
                            "## Findings\nNo confirmed candidate defects.\n## Validation\n" +
                            render_table(VALIDATION_COLUMNS, ["Candidate assertions", "pass", candidate,
                                "Positive, zero, and negative values",
                                "Deployment was not tested; Tester to verify the exact candidate"]) +
                            "## Reconciliation and Next Action\nThe approved plan is implemented; Tester owns the final candidate check.\n")
                        summary_text = "Accepted the exact implementation candidate and required regression cases."
                    else:
                        candidate = candidate_fingerprint(repository, base_revision, [])
                        candidate_fields = (f"Repository: {repository}\nBase revision: {base_revision}\n"
                            f"Candidate SHA256: {candidate}\nUntracked candidate files: []\n")
                        behavior = "Counter increment"
                        review_values = [behavior, "counter.py and explicit requirement IN-001", "counter.increment",
                            "The implementation decremented values", "The candidate adds one", "Three numeric input cases",
                            "src/counter/test_counter.py positive, zero, and negative assertions", "verified"]
                        affected_values = [behavior, "counter.py; test_counter.py", test_command,
                            "Read the approved plan, implementation diff, and existing test fixture", "pass",
                            "Executed all three expected-value assertions against the candidate",
                            "Reviewer: independently verified implementation and test coverage"]
                        validation_text = ("# Validation Report\n## Candidate\n" + candidate_fields +
                            "## Behavior Coverage\n" + render_table(COVERAGE_COLUMNS, [behavior, test_command, "pass",
                                candidate, "No remaining local behavior gap", "Service owner: release through normal checks"]) +
                            "## Complete Solution Verification\n" + render_table(
                                (*SOLUTION_COLUMNS[:2], "Passed coverage criterion"),
                                ["Counter function and regression fixture", "Increment all supported numeric values", behavior]) +
                            "## Affected Tests\n" + render_table(AFFECTED_TEST_COLUMNS, affected_values) +
                            "## Release Follow-up\nNo release checks required.\n")
                        summary_text = "Passed all three candidate assertions for positive, zero, and negative inputs."
                    evidence_id = f"E-{namespace}-001"
                    summary = {**dict.fromkeys(template["worker_results"][0], "Current remediation result"),
                        "Worker": worker, "Outcome": "complete", "Confidence": "High",
                        "Unique contribution": summary_text, "Evidence / claim refs": evidence_id,
                        "Uncertainties / blockers": "Production release and monitoring are outside this local fixture.",
                        "Actual model/effort": guarded["launch_arguments"]["model"] + " / " +
                            guarded["launch_arguments"]["reasoning_effort"], "Usage/credits": "Not exposed"}
                    evidence = {**dict.fromkeys(template["evidence"][0], "Current candidate evidence"),
                        "Evidence ID": evidence_id, "Source": str(source if agent == "implementer" else
                            root / ("code_review.md" if agent == "reviewer" else "validation_report.md")),
                        "Summary": summary_text, "Confidence": "High",
                        "Uncertainty": "Production release is not part of this fixture.", "Status": "Verified"}
                    result = {"run_id": run["run_id"], "worker_result": summary, "evidence": [evidence],
                        "claims": [], "decisions": [], "actions": []}
                    if agent == "reviewer":
                        result["output"] = review_text
                    elif agent == "tester":
                        result["output"] = validation_text
                    else:
                        result["output"] = "Implemented the plan in the existing counter and test files."
                    append(child, "response_item", type="message", role="assistant", phase="final_answer",
                        content=[{"type": "output_text", "text": json.dumps({"output": result["output"],
                            "result": result})}])
                    statuses[handle] = "completed"
                    inventory()
                    requested = root / (worker + "-remediation-trace.json")
                    collision = recover_context_block and agent == "implementer"
                    if collision:
                        history = json.dumps({"run_id": stopped_run_id, "audit": {"status": "rejected"}})
                        requested.write_text(history)
                    exported = json.loads(command("worker_runtime_evidence.py", *remediation_collector,
                        "--worker-session", child, "--agent", agent, "--trace", requested))
                    trace = Path(exported["trace"])
                    self.assertEqual(json.loads(trace.read_text())["run_id"], run["run_id"])
                    if collision:
                        self.assertNotEqual(trace, requested)
                        self.assertEqual(requested.read_text(), history)
                    else:
                        self.assertEqual(trace, requested)
                    merged = subprocess.run([sys.executable, str(package / "scripts/merge_techops_result.py"),
                        "--packet", str(packet_path), "--agent", agent, "--trace", str(trace)], cwd=package,
                        capture_output=True, text=True, timeout=60)
                    self.assertEqual(merged.returncode, 0, merged.stdout + merged.stderr)
                packet = json.loads(packet_path.read_text())
                staged = json.loads(command("stage_documenter_packet.py", "--packet", packet_path,
                    "--coordinator-model-effort", "Not exposed / Not exposed", "--prompt-conformance", "pass",
                    "--engineering-outcome", "solved"))
                self.assertEqual(staged["state"], "handoff")
                self.assertEqual((root / "implementation_plan.md").read_bytes(), approved_plan)
                doc_assignment = root / "documenter-assignment.json"
                doc_assignment.write_text(json.dumps({"objective": "Complete the accepted implementation handoff",
                    "input_paths": [str(packet_path), str(root / "implementation_plan.md"),
                                    str(root / "code_review.md"), str(root / "validation_report.md")]}))
                doc_activation = root / "documenter-activation.txt"
                doc_guard = json.loads(command("validate_worker_runtime.py", "--activation-packet-bundle",
                    run["activation_packet_bundle"]["path"], "--expected-agent", "documenter",
                    "--expected-bundle-sha256", run["activation_packet_bundle"]["sha256"],
                    "--assignment", doc_assignment, "--dispatch-file", doc_activation))
                doc_handle, doc_thread = "/root/remediation_handoff", str(UUID(int=799))
                append(parent, "response_item", type="function_call", namespace="collaboration",
                    name="spawn_agent", call_id="remediation-spawn-documenter",
                    arguments=json.dumps({"task_name": doc_handle.rsplit("/", 1)[-1], "message": doc_guard["activation_message"],
                        **doc_guard["launch_arguments"]}))
                append(parent, "event_msg", item={"type": "SubAgentActivity", "kind": "started",
                    "agent_path": doc_handle, "agent_thread_id": doc_thread})
                statuses[doc_handle] = "running"
                completed[doc_handle] = doc_thread
                inventory()
                doc_child = provider / "handoff-remediation.jsonl"
                doc_child.write_text("")
                append(doc_child, "session_meta", id=doc_thread, cwd=str(repository))
                append(doc_child, "response_item", type="function_call", name="exec_command", call_id="bootstrap",
                    arguments=json.dumps({"cmd": "cat " + str(doc_activation), "workdir": str(repository)}))
                append(doc_child, "response_item", type="function_call_output", call_id="bootstrap",
                    output=doc_activation.read_text())
                doc_binding = run["bindings"]["documenter"]
                append(doc_child, "turn_context", turn_id=str(UUID(int=801)), model=doc_binding["model"],
                    effort=doc_binding["effort"])
                packet = json.loads(packet_path.read_text())
                doc_evidence = {**dict.fromkeys(template["evidence"][0], "Current-run handoff evidence"),
                    "Evidence ID": "E-DOC-001", "Source": str(root / "handoff_response.md"),
                    "Summary": "The Documenter recorded the accepted implementation and validation handoff.",
                    "Confidence": "High", "Uncertainty": "Live release is outside this fixture.", "Status": "Verified"}
                doc_worker = {**dict.fromkeys(template["workers"][0], "Recorded from guarded dispatch"),
                    "Worker": "handoff", "Role": "documenter", "Assigned inputs": "Accepted packet, plan, review, validation",
                    "Mode": "remediation", "Depth": "standard", "Skills": "work_record_maintenance",
                    "Tools": "work_record_read, work_record_write, artifact_write",
                    "Configured model/effort": doc_binding["model"] + " / " + doc_binding["effort"],
                    "Provider-observed model/effort": doc_binding["model"] + " / " + doc_binding["effort"],
                    "Outcome": "complete", "Confidence": "High"}
                doc_result = {**dict.fromkeys(template["worker_results"][0], "Documenter handoff"),
                    "Worker": "handoff", "Outcome": "complete", "Confidence": "High",
                    "Unique contribution": "Persisted accepted handoff with plan, review, and validation artifacts.",
                    "Evidence / claim refs": "E-DOC-001", "Uncertainties / blockers": "Production release is outside scope.",
                    "Actual model/effort": doc_binding["model"] + " / " + doc_binding["effort"],
                    "Usage/credits": "Not exposed"}
                packet["workers"].append(doc_worker)
                packet["worker_results"].append(doc_result)
                packet["evidence"].append(doc_evidence)
                for namespace, claim, evidence_id in (
                    ("IM", "The approved increment change is implemented in the execution source.", "E-IM-001"),
                    ("RV", "The current implementation satisfies the approved increment behavior.", "E-RV-001"),
                    ("TE", "The required positive, zero, and negative cases pass on the candidate.", "E-TE-001"),
                    ("DOC", "The implementation and local validation handoff is recorded.", "E-DOC-001"),
                ):
                    packet["claims"].append({"Claim ID": f"CL-{namespace}-001", "Claim": claim,
                        "Evidence refs": evidence_id, "Confidence": "High", "Uncertainty": "None",
                        "Status": "Supported"})
                packet["decisions"].append({"Decision ID": "DE-DEL-001",
                    "Decision": "Accept the approved increment correction for local delivery and release follow-up.",
                    "Claim refs": "CL-IM-001, CL-RV-001, CL-TE-001, CL-DOC-001",
                    "Owner": "Coordinator", "Status": "Accepted"})
                packet["actions"].append({"Action ID": "A-DEL-001",
                    "Action": "Run the normal release and monitoring checks.", "Decision ref": "DE-DEL-001",
                    "Owner": "Service owner", "Status": "Proposed"})
                handoff_artifacts = ["implementation_plan.md", "code_review.md", "validation_report.md"]
                durable_outputs = [("code_review.md", "Accepted", "Independent implementation review"),
                    ("validation_report.md", "Passed", "Current candidate validation"),
                    ("implementation_plan.md", "Implemented", "Approved plan and execution record")]
                if playbook == "techops_issue_remediation":
                    handoff_artifacts.append("implementation_conformance.json")
                    durable_outputs.append(("implementation_conformance.json", "Verified", "Approved file mapping"))
                if playbook == "feature_delivery":
                    handoff_artifacts.append("asset_manifest.json")
                    durable_outputs.append(("asset_manifest.json", "Passed", "Feature input inventory"))
                packet["handoff"].update({"workflow_result": "The approved counter correction passed local validation and is ready for release checks.",
                    "implementation_plan": str(root / "implementation_plan.md"),
                    "established": ["The source now increments; positive, zero, and negative assertions pass."],
                    "best_current_explanations": [], "next_action": {"owner": "Service owner",
                        "action": "Run the normal release and monitoring checks.",
                        "complete_when": "The correction is deployed and monitored."},
                    "artifacts": [str(root / name) for name in handoff_artifacts],
                    "execution": playbook + " remediation completed; external release was not performed.",
                    "provenance": "plugin ai-engineering-workflows " + preflight["plugin_version"] +
                        "; framework revision " + preflight["framework_revision"] + "; " + playbook + " 0.5.33"})
                for name, status, purpose in durable_outputs:
                    packet["durable_artifacts"].append({"Artifact": name, "Path": str(root / name),
                        "Status": status, "Purpose": purpose})
                if playbook == "feature_delivery":
                    packet["playbook_selection"]["Primary goal"] = "Implementation planning"
                packet_path.write_text(json.dumps(packet, indent=2) + "\n")
                append(doc_child, "response_item", type="message", role="assistant", phase="final_answer",
                    content=[{"type": "output_text", "text": "The accepted packet and handoff artifacts are complete."}])
                statuses[doc_handle] = "completed"
                inventory()
                command("worker_runtime_evidence.py", *remediation_collector, "--worker-session", doc_child,
                    "--agent", "documenter", "--trace", root / "documenter-remediation-trace.json")
                closure = root / "runtime_closure.json"
                finalization = ("--packet", packet_path, "--closure", closure, "--record", root / "work_record.md",
                    "--coordinator-model-effort", "Not exposed / Not exposed", "--framework-revision",
                    preflight["framework_revision"], "--framework-status", "clean")
                if blocked_runtime_snapshot:
                    inventory(omit_handles={doc_handle})
                    blocked_args = ("--blocked-closure", closure, "--blocker",
                        f"post-dispatch provider inventory omitted {doc_handle} and targeted status could not be verified")
                    missing_probe = command("worker_runtime_evidence.py", *remediation_collector,
                        *blocked_args, expected=2)
                    self.assertIn(f"targeted_worker_status_failure_evidence_required:{doc_handle}", missing_probe)
                    unsupported = "targeted-status-unverifiable"
                    append(parent, "response_item", type="function_call", name="mcp__codex_app__read_thread",
                           call_id=unsupported, arguments=json.dumps({"threadId": doc_thread}))
                    append(parent, "response_item", type="function_call_output", call_id=unsupported,
                           output=json.dumps({"status": "completed"}))
                    unsupported_closure = root / "runtime_closure-unverifiable.json"
                    unsupported_receipt = command("worker_runtime_evidence.py", *remediation_collector,
                        "--blocked-closure", unsupported_closure, "--blocker",
                        "targeted provider response omitted required status metadata")
                    self.assertEqual(json.loads(unsupported_receipt)["status"], "recorded")
                    unverifiable_row = json.loads(unsupported_closure.read_text())["runtime_closure"][0]
                    self.assertEqual(unverifiable_row["Runtime status"], "Blocked")
                    self.assertIn(f"targeted read_thread was unverifiable for {doc_handle}",
                                  unverifiable_row["Closure evidence or blocker"])
                    self.assertIn("targeted_status_metadata_unavailable",
                                  unverifiable_row["Closure evidence or blocker"])
                    returned = "targeted-status-returned"
                    append(parent, "response_item", type="function_call", name="mcp__codex_app__read_thread",
                           call_id=returned, arguments=json.dumps({"threadId": doc_thread}))
                    dispatch_at = max(row["Last dispatch at"] for row in json.loads(
                        Path(remediation_collector[-1]).read_text())["events"]
                        if row.get("Provider handle") == doc_handle)
                    dispatch_time = datetime.fromisoformat(dispatch_at.replace("Z", "+00:00"))
                    append(parent, "response_item", type="function_call_output", call_id=returned,
                        output=json.dumps({"schemaVersion": 1,
                            "thread": {"id": doc_thread, "status": {"type": "idle"}},
                            "turns": [{"id": str(UUID(int=803)), "status": "completed",
                                "startedAt": (dispatch_time + timedelta(milliseconds=1)).timestamp(),
                                "completedAt": (dispatch_time + timedelta(milliseconds=2)).timestamp()}]}))
                    returned_probe = command("worker_runtime_evidence.py", *remediation_collector,
                        *blocked_args, expected=2)
                    self.assertIn("worker_runtime_terminal_receipt_available: use --closure", returned_probe)
                    probe = "targeted-status-unavailable"
                    append(parent, "response_item", type="function_call", name="mcp__codex_app__read_thread",
                           call_id=probe, arguments=json.dumps({"threadId": doc_thread}))
                    append(parent, "response_item", type="function_call_output", call_id=probe,
                           output=json.dumps({"error": "permission_denied"}))
                    blocked_receipt = json.loads(command("worker_runtime_evidence.py", *remediation_collector,
                        *blocked_args))
                    self.assertEqual(blocked_receipt["status"], "recorded")
                    closure_rows = json.loads(closure.read_text())["runtime_closure"]
                    self.assertEqual(len(closure_rows), 1)
                    self.assertEqual(closure_rows[0]["Runtime status"], "Blocked")
                    self.assertEqual(closure_rows[0]["Remaining active handles"], "Unknown")
                    self.assertIn(doc_handle, closure_rows[0]["Closure evidence or blocker"])
                    blocked = command("finalize_work_record.py", *finalization, "--blocked-runtime-snapshot")
                    self.assertIn("TechOps remediation blocked work record: saved; runtime release unverified", blocked)
                    record_text = (root / "work_record.md").read_text()
                    self.assertIn("| Workflow outcome | blocked |", record_text)
                    self.assertIn("| Engineering outcome | solved |", record_text)
                    self.assertIn("worker_runtime_release_unavailable", record_text)
                elif targeted_runtime_observation:
                    inventory(omit_handles={doc_handle})
                    command("worker_runtime_evidence.py", *remediation_collector, "--pending-closure", closure)
                    command("finalize_work_record.py", *finalization, "--check-packet")
                    command("finalize_work_record.py", *finalization, "--pre-release")
                    inventory(omit_handles={doc_handle})
                    ledger = json.loads(Path(remediation_collector[-1]).read_text())
                    dispatch_at = max(row["Last dispatch at"] for row in ledger["events"]
                                      if row.get("Provider handle") == doc_handle)
                    dispatch_time = datetime.fromisoformat(dispatch_at.replace("Z", "+00:00"))
                    started_at = dispatch_time + timedelta(milliseconds=1)
                    completed_at = dispatch_time + timedelta(milliseconds=2)
                    targeted = "targeted-status-terminal"
                    append(parent, "response_item", type="function_call", name="mcp__codex_app__read_thread",
                           call_id=targeted, arguments=json.dumps({"threadId": doc_thread}))
                    append(parent, "response_item", type="function_call_output", call_id=targeted,
                        output=json.dumps({"schemaVersion": 1,
                            "thread": {"id": doc_thread, "status": {"type": "idle"}},
                            "turns": [{"id": str(UUID(int=802)), "status": "completed",
                                "startedAt": started_at.timestamp(), "completedAt": completed_at.timestamp()}]}))
                    command("worker_runtime_evidence.py", *remediation_collector, "--closure", closure)
                    receipt = json.loads(closure.read_text())
                    handoff_observation = next(row for row in receipt["terminal_observations"]
                        if row["Provider handle"] == doc_handle)
                    self.assertEqual(handoff_observation["Status source"], "read_thread")
                    self.assertEqual(handoff_observation["Latest turn status"], "completed")
                    self.assertEqual(handoff_observation["Thread status"], "idle")
                    command("finalize_work_record.py", *finalization)
                else:
                    rejected_block = command("worker_runtime_evidence.py", *remediation_collector,
                        "--blocked-closure", closure, "--blocker", "Provider inventory did not expose status",
                        expected=2)
                    self.assertIn("worker_runtime_terminal_receipt_available", rejected_block)
                    self.assertFalse(closure.exists())
                    command("worker_runtime_evidence.py", *remediation_collector, "--pending-closure", closure)
                    command("finalize_work_record.py", *finalization, "--check-packet")
                    command("finalize_work_record.py", *finalization, "--pre-release")
                    inventory()
                    command("worker_runtime_evidence.py", *remediation_collector, "--closure", closure)
                    receipt = json.loads(closure.read_text())
                    self.assertEqual({row["Provider handle"] for row in receipt["terminal_observations"]},
                                     {"/root/implement", "/root/review", "/root/validate", doc_handle})
                    command("finalize_work_record.py", *finalization)
                response = root / "handoff_response.md"
                emitted = command("finalize_work_record.py", "--packet", packet_path,
                    "--publish-response", response)
                canonical = response.read_text()
                if shared_layout:
                    published_record = item / f"work_record.{run['run_id']}.md"
                    published_record_content = published_record.read_bytes()
                    self.assertIn(run["run_id"].encode(), published_record_content)
                    self.assertEqual(emitted, f"Final deliverables\n\n- [{published_record.name}]({published_record})\n\n"
                                     + published_handoff(root, published_record))
                else:
                    self.assertEqual(emitted, canonical)
                self.assertEqual(json.loads((root / "handoff_delivery.json").read_text())["status"], "verified")
            if late_parent_violation:
                append(parent, "response_item", type="custom_tool_call", name="exec", input=
                       'await tools.exec_command({cmd:"cat /repo/.codex/memories/raw_memories.md"})')
                before = packet_path.read_bytes()
                staged = json.loads(command("stage_documenter_packet.py", "--packet", packet_path,
                    "--coordinator-model-effort", "Not exposed / Not exposed", "--prompt-conformance", "pass", expected=2))
                self.assertEqual(staged["reason"], "parent_context_nonconformant:forbidden_context_reference:memory_path")
                self.assertEqual(staged["context_violations"][0]["reference"], "/raw_memories.md")
                self.assertEqual(packet_path.read_bytes(), before)
                late_trace = root / "late-documenter-trace.json"
                blocked = command("worker_runtime_evidence.py", *collector, "--worker-session", child,
                                  "--agent", role, "--trace", late_trace, expected=2)
                self.assertIn("parent_context_nonconformant", blocked)
                self.assertEqual(json.loads(late_trace.read_text())["audit"]["status"], "passed")
                self.assertNotIn(role, json.loads(Path(run["runtime_evidence"]["ledger"]).read_text()).get("rejected_results", {}))
                self.assertEqual(packet_path.read_bytes(), before)
                blocked = command("merge_techops_result.py", "--packet", packet_path, "--agent", roles[0][1], expected=2)
                self.assertIn("parent_context_nonconformant", blocked)
                self.assertEqual(packet_path.read_bytes(), before)
                blocked = json.loads(command("finalize_work_record.py", *finalize, "--check-packet", expected=2))
                self.assertIn("parent_context_nonconformant", blocked["reason"])
                self.assertEqual(blocked["context_violations"], staged["context_violations"])
                blocked = command("finalize_work_record.py", "--packet", packet_path, "--publish-response", response, expected=2)
                self.assertIn("parent_context_nonconformant", blocked)
                self.assertFalse((root / "handoff_delivery.json").exists())
                Path(run["runtime_evidence"]["ledger"]).unlink()
                command("finalize_work_record.py", "--packet", packet_path, "--workflow-failure",
                        "parent_context_nonconformant: current parent read unassigned memory", expected=2)
                failure = root / "handoff_failure.md"
                published = command("finalize_work_record.py", "--packet", packet_path, "--publish-response", failure)
                self.assertEqual(published.encode(), failure.read_bytes())
                receipt = json.loads((root / "finalization_failure.json").read_text())
                self.assertEqual(receipt["runtime_closure"], "terminal")
                self.assertTrue(Path(run["runtime_evidence"]["ledger"]).is_file())
                self.assertEqual(json.loads((root / "handoff_delivery.json").read_text())["status"], "verified")
            for result_path, digest in result_hashes.items():
                self.assertEqual(hashlib.sha256(result_path.read_bytes()).hexdigest(), digest)
            if initial_assets is not None:
                expected_assets = json.loads(json.dumps(initial_assets))
                if not unreviewed_asset:
                    expected_assets["assets"][0]["used_by"].append("feature-design")
                    if embedded_description_link:
                        expected_assets["assets"][-1]["used_by"].append("feature-design")
                    expected_assets["gate"]["all_material_assets_linked"] = True
                self.assertEqual(json.loads((root / "asset_manifest.json").read_text()), expected_assets)
            for rejected, original in rejected_traces.items():
                self.assertEqual(rejected.read_bytes(), original)
            if recover_failed_worker:
                self.assertEqual({row["Provider handle"]: row["Provider status"] for row in planning_receipt["terminal_observations"]}["/root/failed_original"], "failed")
            if not continue_to_remediation:
                self.assertEqual(hashlib.sha256(source.read_bytes()).hexdigest(), source_hash)
            if start_next_run:
                from scripts.provider_runtime import closed_run_id
                prior_run_id = run["run_id"]
                self.assertEqual(closed_run_id(root), prior_run_id)
                packet_before = packet_path.read_bytes()
                altered = json.loads(packet_before)
                altered["handoff"]["workflow_result"] = "Changed after publication"
                packet_path.write_text(json.dumps(altered))
                self.assertIsNone(closed_run_id(root))
                packet_path.write_bytes(packet_before)
                prefix, suffix = root / "presentation-prefix.md", root / "presentation-suffix.md"
                prefix.write_text("Current user introduction.\n")
                suffix.write_text("\nCurrent user closing.\n")
                canonical = response.read_bytes()
                composed = command("finalize_work_record.py", "--packet", packet_path, "--publish-response", response,
                    "--presentation-prefix", prefix, "--presentation-suffix", suffix)
                self.assertEqual(composed.encode(), prefix.read_bytes() + emitted.encode() + suffix.read_bytes())
                self.assertEqual(response.read_bytes(), canonical)
                self.assertEqual(closed_run_id(root), prior_run_id)
                links = {Path(link): Path(link).read_bytes() for link in re.findall(r"\]\((/[^)]+)\)", emitted)}
                history_root = Path(run["archive_root"]) if shared_layout else root / "runs"
                saved = {path.relative_to(root): path.read_bytes() for path in root.rglob("*")
                         if path.is_file() and not path.is_relative_to(history_root)}
                history = {path: path.read_bytes() for path in history_root.rglob("*") if path.is_file()}
                parent.unlink()  # A fresh run must succeed even when the previous chat is unavailable.
                new_parent = provider / "next-parent.jsonl"
                append(new_parent, "session_meta", id=str(UUID(int=999)), cwd=str(repository))
                append(new_parent, "turn_context", turn_id=str(UUID(int=998)))
                append(new_parent, "response_item", role="user", content=[{"type": "input_text", "text":
                    "Start an independent planning run using only my supplied inputs."}])
                command("run_preflight.py", "--provider-session", new_parent)
                projection = json.loads(command("prepare_run.py", "--status-projection", "--execution-repository",
                    repository, "--work-item", "DEMO-1", "--provider-session", new_parent))
                self.assertEqual(projection["prior_thread_ids"], [])
                append(new_parent, "response_item", type="custom_tool_call", name="exec", call_id="new-status",
                       input=projection["projection"])
                append(new_parent, "response_item", type="custom_tool_call_output", call_id="new-status",
                       output=[{"type": "text", "text": "[]"}])
                fresh = json.loads(command("prepare_run.py", "--execution-repository", repository,
                    "--work-item", "DEMO-1", "--playbook", playbook, "--input-manifest", inputs,
                    "--provider-session", new_parent))
                self.assertNotEqual(fresh["run_id"], prior_run_id)
                archive = Path(fresh["archived_prior_run"])
                if shared_layout:
                    self.assertEqual(Path(fresh["artifact_root"]), root)
                    self.assertEqual(archive.parent, history_root)
                    expected_names = {"archive", "run", "implementation_plan.md", "work_record.md"}
                    if continue_to_remediation:
                        expected_names.add(published_record.name)
                        self.assertEqual(published_record.read_bytes(), published_record_content)
                    self.assertEqual({path.name for path in item.iterdir()}, expected_names)
                    self.assertFalse((item / "implementation_plan.md").is_symlink())
                    self.assertFalse(plan.exists())
                    plan.write_text("New run plan")
                    for link, prior_bytes in links.items():
                        self.assertFalse(link.is_relative_to(root))
                        self.assertEqual(link.read_bytes(), prior_bytes)
                    self.assertEqual(plan_link.read_bytes(), (item / plan.name).read_bytes())
                for name, content in saved.items():
                    self.assertEqual((archive / name).read_bytes(), content)
                for path, content in history.items():
                    self.assertEqual(path.read_bytes(), content)
                self.assertNotIn("reentry", json.loads(Path(fresh["finalization_packet"]).read_text()))
            changed = subprocess.run(["git", "-C", str(repository), "status", "--porcelain"], capture_output=True, text=True, check=True)
            if continue_to_remediation:
                self.assertEqual({line[3:] for line in changed.stdout.splitlines()},
                    {str(source.relative_to(repository)), "src/counter/test_counter.py"})
            else:
                self.assertEqual(changed.stdout, "")
            return commands


if __name__ == "__main__":
    unittest.main()
