"""Exercise shipped entrypoints from a clean local package, without live workers."""

import json
import os
import shutil
import subprocess
import sys
import tempfile
import unittest
from datetime import datetime, timedelta
from pathlib import Path
from unittest.mock import patch
from uuid import UUID

from scripts.provider_runtime import related_run_status_projection_source
from scripts.review_evidence import REVIEW_FIXTURE, candidate_fingerprint
from tests.worker_response_support import published_handoff


ROOT = Path(__file__).resolve().parents[1]


class PackagedLifecycle(unittest.TestCase):
    def package(self, directory):
        package = Path(directory) / "package"
        shutil.copytree(ROOT, package, symlinks=True,
                        ignore=shutil.ignore_patterns(".git", ".thoughts", "__pycache__"))
        for args in (("init", "-q"), ("config", "user.name", "Package fixture"),
                     ("config", "user.email", "fixture@example.invalid"), ("add", "."),
                     ("commit", "-qm", "Synthetic package snapshot")):
            subprocess.run(["git", "-C", str(package), *args], check=True, capture_output=True)
        return package

    def test_shipped_parent_context_gate_blocks_before_artifacts_and_rechecks_activation(self):
        with tempfile.TemporaryDirectory() as directory:
            package = self.package(directory)
            repository = Path(directory) / "repository"
            repository.mkdir()
            source = Path(directory) / "parent.jsonl"
            stamp = datetime.now().astimezone().isoformat()
            rows = [{"timestamp": stamp, "type": "session_meta", "payload": {"id": "00000000-0000-0000-0000-000000000001"}},
                    {"timestamp": stamp, "type": "turn_context", "payload": {"turn_id": "00000000-0000-0000-0000-000000000002"}}]
            forbidden = {"timestamp": stamp, "type": "response_item", "payload": {"type": "custom_tool_call", "name": "exec",
                "input": 'await tools.exec_command({"cmd":"cat /repo/.codex/memories/raw_memories.md"})'}}

            def save(events):
                source.write_text("".join(json.dumps(row) + "\n" for row in events))

            def command(script, *args, expected=0):
                result = subprocess.run([sys.executable, str(package / "scripts" / script), *map(str, args)],
                                        cwd=package, capture_output=True, text=True, timeout=60)
                self.assertEqual(result.returncode, expected, result.stdout + result.stderr)
                return json.loads(result.stdout)

            save(rows + [forbidden])
            blocked = command("run_preflight.py", "--provider-session", source, expected=2)
            self.assertEqual(blocked["reason"], "parent_context_nonconformant")
            self.assertFalse((repository / ".thoughts").exists())
            inputs = repository / "inputs.json"
            inputs.write_text(json.dumps({"inputs": [{"Input ID": "IN-001", "Input or artifact": "Current issue",
                "Source or path": "User", "Authority": "User", "Status": "Verified"}]}))
            prepare = ("--execution-repository", repository, "--work-item", "ITEM-1", "--playbook",
                       "feature_delivery", "--input-manifest", inputs, "--provider-session", source)
            self.assertIn("parent_context_nonconformant", command("prepare_run.py", *prepare, expected=2)["reason"])
            self.assertFalse((repository / ".thoughts").exists())
            save(rows)
            self.assertEqual(command("run_preflight.py", "--provider-session", source)["status"], "passed")
            rejected = command("prepare_run.py", *prepare, "--lifecycle", "remediation", expected=2)
            self.assertIn("lifecycle_conflict", rejected["reason"])
            self.assertFalse((repository / ".thoughts").exists())
            run = command("prepare_run.py", *prepare, "--lifecycle", "planning")
            self.assertEqual(run["lifecycle"], "planning")
            packet = Path(run["finalization_packet"])
            before = packet.read_bytes()
            self.assertEqual(json.loads(before)["identity"]["Lifecycle"], "planning")
            activation = ("--activation-packet-bundle", run["activation_packet_bundle"]["path"],
                          "--expected-agent", "current_state_investigator", "--expected-bundle-sha256",
                          run["activation_packet_bundle"]["sha256"])
            self.assertEqual(command("validate_worker_runtime.py", *activation)["status"], "allowed")
            save(rows + [forbidden])
            rejected = command("validate_worker_runtime.py", *activation, expected=2)
            self.assertTrue(any("parent_context_nonconformant" in error for error in rejected["errors"]))
            self.assertEqual(packet.read_bytes(), before)
            collector = ("--provider-session", source, "--parent-thread-id", rows[0]["payload"]["id"],
                         "--started-at", run["runtime_evidence"]["run_started_at"],
                         "--ledger", run["runtime_evidence"]["ledger"])
            rejected = command("worker_runtime_evidence.py", *collector, "--parent-thread-id",
                               "00000000-0000-0000-0000-000000000099", expected=2)
            self.assertEqual(rejected["reason"], "runtime_dispatch_parent_mismatch")
            alternate = Path(directory) / "alternate.jsonl"
            alternate.write_bytes(source.read_bytes())
            rejected = command("worker_runtime_evidence.py", *collector, "--provider-session", alternate, expected=2)
            self.assertEqual(rejected["reason"], "runtime_dispatch_provider_session_mismatch")
            self.assertFalse(Path(run["runtime_evidence"]["ledger"]).exists())
            with source.open("a") as stream:
                stream.write(json.dumps({"timestamp": datetime.now().astimezone().isoformat(), "type": "turn_context", "payload": {
                    "turn_id": "00000000-0000-0000-0000-000000000003"}}) + "\n")
            rejected = command("validate_worker_runtime.py", *activation, expected=2)
            self.assertTrue(any("parent_context_turn_mismatch" in error for error in rejected["errors"]))
            self.assertEqual(packet.read_bytes(), before)

    def test_shipped_prepare_requires_correlated_terminal_status_before_stale_archive(self):
        with tempfile.TemporaryDirectory() as directory:
            package = self.package(directory)
            repository = Path(directory) / "repository"
            repository.mkdir()
            subprocess.run(["git", "-C", str(repository), "init", "-q"], check=True, capture_output=True)
            subprocess.run(["git", "-C", str(repository), "config", "user.name", "Fixture"],
                           check=True, capture_output=True)
            subprocess.run(["git", "-C", str(repository), "config", "user.email", "fixture@example.invalid"],
                           check=True, capture_output=True)
            subprocess.run(["git", "-C", str(repository), "commit", "--allow-empty", "-qm", "Initial fixture"],
                           check=True, capture_output=True)

            parent_id, turn_id, child_id = ("00000000-0000-0000-0000-000000000001",
                                            "00000000-0000-0000-0000-000000000002",
                                            "00000000-0000-0000-0000-000000000003")
            stamp = datetime.now().astimezone().isoformat()
            parent = Path(directory) / "parent.jsonl"
            core_events = [
                {"timestamp": stamp, "type": "session_meta", "payload": {"id": parent_id}},
                {"timestamp": stamp, "type": "turn_context", "payload": {"turn_id": turn_id}},
            ]
            input_manifest = Path(directory) / "inputs.json"
            input_manifest.write_text(json.dumps({"inputs": [{"Input ID": "IN-001",
                "Input or artifact": "Current synthetic issue", "Source or path": "User",
                "Authority": "User", "Status": "Registered"}]}))

            def save_parent(status):
                events = list(core_events)
                if status is not None:
                    events.append({"timestamp": stamp, "type": "turn_context", "payload": {
                        "turn_id": "00000000-0000-0000-0000-000000000004"}})
                    call_id = "related-run-status"
                    projection = related_run_status_projection_source("ITEM-1", parent_id, (child_id,))
                    events.extend([
                        {"timestamp": stamp, "type": "response_item", "payload": {
                            "type": "custom_tool_call", "name": "exec", "call_id": call_id, "input": projection}},
                        {"timestamp": stamp, "type": "response_item", "payload": {
                            "type": "custom_tool_call_output", "call_id": call_id,
                            "output": [{"type": "text", "text": json.dumps([
                                {"id": child_id, "status": status}])}]}}])
                parent.write_text("".join(json.dumps(row) + "\n" for row in events))

            def command(*args, expected=0):
                result = subprocess.run([sys.executable, str(package / "scripts" / "prepare_run.py"), *map(str, args)],
                                        cwd=package, capture_output=True, text=True, timeout=60)
                self.assertEqual(result.returncode, expected, result.stdout + result.stderr)
                return json.loads(result.stdout)

            base = ("--execution-repository", repository, "--work-item", "ITEM-1", "--playbook",
                    "techops_issue_remediation", "--input-manifest", input_manifest, "--provider-session", parent)
            save_parent(None)
            prior = command(*base)
            root = Path(prior["artifact_root"])
            prior_run_id = prior["run_id"]
            work_record = root / "work_record.md"
            record = work_record.read_text()
            state_row = next(line for line in record.splitlines() if line.startswith("| State |"))
            work_record.write_text(record.replace(state_row, "| State | in_progress |"))
            ledger = root / "runtime_dispatches.json"
            ledger.write_text(json.dumps({"thread_mappings": {"/root/prior_worker": child_id},
                "events": [{"Operation": "spawn_agent", "Provider handle": "/root/prior_worker",
                            "Thread ID": child_id}], "failed_dispatches": []}))
            before = {path.relative_to(root): path.read_bytes() for path in root.rglob("*") if path.is_file()}

            save_parent("running")
            blocked = command(*base, "--archive-stale-run", "--authorize-prior-parent-thread", parent_id, expected=2)
            self.assertIn("stale_run_related_task_active:" + child_id, blocked["reason"])
            self.assertIn("| State | in_progress |", work_record.read_text())
            self.assertEqual(before, {path.relative_to(root): path.read_bytes()
                                      for path in root.rglob("*") if path.is_file()})

            save_parent("completed")
            prepared = command(*base, "--archive-stale-run", "--authorize-prior-parent-thread", parent_id)
            self.assertNotEqual(prepared["run_id"], prior_run_id)
            archived = Path(prepared["archived_prior_run"])
            archived_ledger = json.loads((archived / "runtime_dispatches.json").read_text())
            self.assertEqual(archived_ledger["thread_mappings"], {"/root/prior_worker": child_id})
            self.assertIn("| State | in_progress |", (archived / "work_record.md").read_text())

    def test_shipped_commands_register_analysis_and_publish_closed_failure(self):
        with tempfile.TemporaryDirectory() as directory:
            package = self.package(directory)

            def command(script, *args, expected=0):
                result = subprocess.run([sys.executable, str(package / "scripts" / script), *map(str, args)],
                                        cwd=package, capture_output=True, text=True, timeout=60)
                self.assertEqual(result.returncode, expected, result.stdout + result.stderr)
                return result.stdout

            command("run_preflight.py")
            for playbook, worker, recover in (
                    (playbook, worker, recover)
                    for playbook, worker in (("techops_issue_remediation", "issue-evidence"),
                                             ("feature_delivery", "feature-context"))
                    for recover in (False, "missing", "malformed")):
                with self.subTest(playbook=playbook, recover=recover):
                    repository = Path(directory) / (playbook + str(recover))
                    repository.mkdir()
                    inputs = repository / "inputs.json"
                    observation = {"issue": "ITEM-1", "route": "synthetic Jira connector",
                                   "updated": "2026-10-12T00:00:00Z", "criterion": "Preserve the retry reason"}
                    inputs.write_text(json.dumps({"inputs": [{"Input ID": "IN-001",
                        "Input or artifact": "Synthetic current issue", "Source or path": "User",
                        "Authority": "User", "Status": "Registered", "Source access observation": observation}]}))
                    run = json.loads(command("prepare_run.py", "--execution-repository", repository,
                        "--work-item", "ITEM-1", "--playbook", playbook, "--input-manifest", inputs))
                    root = Path(run["artifact_root"])
                    packet = Path(run["finalization_packet"])
                    assignment = root / "assignment.json"
                    assignment.write_text(json.dumps({"objective": "Inspect the supplied synthetic issue"}))
                    activation = root / "activation.txt"
                    guarded = json.loads(command("validate_worker_runtime.py", "--activation-packet-bundle",
                        run["activation_packet_bundle"]["path"], "--expected-agent", "current_state_investigator",
                        "--expected-bundle-sha256", run["activation_packet_bundle"]["sha256"],
                        "--assignment", assignment, "--dispatch-file", activation))
                    def check_observation(message):
                        envelope = json.loads(message.splitlines()[1])
                        source = next(row for row in envelope["run_input_manifest"]["inputs"]
                                      if row["Input ID"] == "IN-001")
                        self.assertEqual(source["Source access observation"], observation)
                    check_observation(activation.read_text())
                    self.assertIn("continue in this same turn", guarded["activation_message"])
                    contract = run["worker_contracts"]["current_state_investigator"]
                    template = json.loads((package / "templates/finalization_packet.json").read_text())
                    namespace = "FC" if playbook == "feature_delivery" else "ISS"
                    evidence = {"Evidence ID": f"E-{namespace}-001", "Source": "Synthetic issue",
                        "Summary": "Current synthetic issue evidence", "Confidence": "High",
                        "Uncertainty": "None", "Status": "Verified"}
                    worker_result = {"run_id": run["run_id"], "worker_result": {
                        **dict.fromkeys(template["worker_results"][0], "Synthetic current evidence"),
                        "Worker": worker, "Outcome": "complete", "Evidence / claim refs": evidence["Evidence ID"]},
                        "evidence": [evidence], "claims": [], "decisions": [], "actions": []}
                    if playbook == "techops_issue_remediation":
                        worker_result["integration_decision"] = {"decision": "not_required", "reason": "One component",
                                                                 "evidence_refs": evidence["Evidence ID"]}
                    asset_manifest = {"schema_version": 1, "status": "passed", "work_item": "ITEM-1",
                        "sources": [{"source_id": "SRC-JIRA", "input_id": "IN-001",
                            "kind": "jira_issue_attachments", "locator": "Jira ITEM-1 attachments",
                            "requiredness": "required", "discovery_status": "empty",
                            "discovery_method": "Read the complete Jira attachment inventory",
                            "remote_link_inventory": {"status": "empty", "method": "Read Jira remote links for ITEM-1",
                                "locators": []}, "limitation": "No synthetic Jira attachments were supplied.",
                            "asset_ids": [], "evidence_refs": [evidence["Evidence ID"]]}], "assets": [],
                        "gate": {"inventory_complete": True, "all_assets_accounted_for": True,
                            "all_available_assets_reviewed": True, "all_material_assets_linked": True,
                            "reviewed_before_plan": True, "unresolved_asset_ids": [], "blocking_source_ids": []}}
                    response = {"output": "Synthetic current evidence", "result": worker_result}
                    if contract.get("asset_inventory"):
                        response["asset_manifest"] = asset_manifest
                    response_text = json.dumps(response)
                    if recover == "malformed":
                        response_text = '{"run_id": "' + run["run_id"] + '"'
                    start = datetime.fromisoformat(run["runtime_evidence"]["run_started_at"].replace("Z", "+00:00"))
                    stamp = lambda seconds: (start + timedelta(seconds=seconds)).isoformat()
                    event = lambda seconds, kind, **payload: {
                        "timestamp": stamp(seconds), "type": kind, "payload": payload}
                    parent_id = "00000000-0000-0000-0000-000000000001"
                    child_id = "00000000-0000-0000-0000-000000000002"
                    handle = "/root/context"
                    parent = root / "parent.jsonl"
                    parent.write_text("\n".join(json.dumps(row) for row in [
                        event(0, "session_meta", id=parent_id),
                        event(1, "response_item", type="function_call", namespace="collaboration",
                            name="spawn_agent", call_id="spawn", arguments=json.dumps({
                                "task_name": "context", "message": guarded["activation_message"],
                                **guarded["launch_arguments"]})),
                        event(1, "event_msg", item={"type": "SubAgentActivity", "kind": "started",
                            "agent_path": handle, "agent_thread_id": child_id}),
                        event(5, "response_item", type="function_call", namespace="collaboration",
                            name="list_agents", call_id="inventory", arguments="{}"),
                        event(6, "response_item", type="function_call_output", call_id="inventory",
                            output=json.dumps({"agents": [{"agent_name": handle,
                                                           "agent_status": {"completed": "Done"}}]}))]) + "\n")
                    child = root / "child.jsonl"
                    child_rows = [
                        event(1, "session_meta", id=child_id),
                        event(2, "response_item", type="function_call", name="exec_command", call_id="read",
                            arguments=json.dumps({"cmd": "cat " + str(activation), "workdir": str(repository)})),
                        event(3, "response_item", type="function_call_output", call_id="read",
                            output=activation.read_text()),
                        event(4, "turn_context", turn_id="00000000-0000-0000-0000-000000000003",
                            model=guarded["launch_arguments"]["model"],
                            effort=guarded["launch_arguments"]["reasoning_effort"])]
                    if recover != "missing":
                        child_rows.append(event(5, "response_item", type="message", role="assistant",
                            phase="final_answer", content=[{"type": "output_text", "text": response_text}]))
                    child.write_text("\n".join(json.dumps(row) for row in child_rows) + "\n")
                    trace = root / "trace.json"
                    collector = ("--provider-session", parent, "--parent-thread-id", parent_id,
                                 "--started-at", run["runtime_evidence"]["run_started_at"],
                                 "--ledger", run["runtime_evidence"]["ledger"])
                    command("worker_runtime_evidence.py", *collector, "--worker-session", child,
                            "--agent", "current_state_investigator", "--trace", trace, expected=2 if recover else 0)
                    if recover:
                        rejected_bytes = trace.read_bytes()
                        corrected_activation = root / "activation_corrected.txt"
                        recovery = ("--activation-packet-bundle", run["activation_packet_bundle"]["path"],
                                    "--expected-agent", "current_state_investigator", "--expected-bundle-sha256",
                                    run["activation_packet_bundle"]["sha256"], "--assignment", assignment,
                                    "--rejected-trace", trace, "--provider-handle", handle,
                                    "--last-dispatch-at", stamp(1), "--provider-status", "completed")
                        corrected = json.loads(command("validate_worker_runtime.py", *recovery,
                                                       "--dispatch-file", corrected_activation))
                        check_observation(corrected_activation.read_text())
                        repeated = command("validate_worker_runtime.py", *recovery, "--dispatch-file",
                                           root / "activation_forbidden.txt", expected=2)
                        self.assertIn("activation_repair_limit_reached", repeated)
                        with parent.open("a") as stream:
                            for row in (
                                event(8, "response_item", type="function_call", namespace="collaboration",
                                    name="followup_task", call_id="correction", arguments=json.dumps({
                                        "target": handle, "message": corrected["activation_message"]})),
                                event(12, "response_item", type="function_call", namespace="collaboration",
                                    name="list_agents", call_id="corrected_inventory", arguments="{}"),
                                event(13, "response_item", type="function_call_output", call_id="corrected_inventory",
                                    output=json.dumps({"agents": [{"agent_name": handle,
                                                                   "agent_status": {"completed": "Done"}}]}))):
                                stream.write(json.dumps(row) + "\n")
                        with child.open("a") as stream:
                            for row in (
                                event(9, "response_item", type="function_call", name="exec_command",
                                    call_id="corrected_read", arguments=json.dumps({
                                        "cmd": "cat " + str(corrected_activation), "workdir": str(repository)})),
                                event(10, "response_item", type="function_call_output", call_id="corrected_read",
                                    output=corrected_activation.read_text()),
                                event(11, "turn_context", turn_id="00000000-0000-0000-0000-000000000004",
                                    model=guarded["launch_arguments"]["model"],
                                    effort=guarded["launch_arguments"]["reasoning_effort"]),
                                event(12, "response_item", type="message", role="assistant", phase="final_answer",
                                    content=[{"type": "output_text", "text": json.dumps(response)}])):
                                stream.write(json.dumps(row) + "\n")
                        trace = root / "corrected_trace.json"
                        command("worker_runtime_evidence.py", *collector, "--worker-session", child,
                                "--agent", "current_state_investigator", "--trace", trace)
                        self.assertEqual((root / "trace.json").read_bytes(), rejected_bytes)
                    exported = json.loads(packet.read_text())
                    self.assertEqual(exported["runtime_audits"][0]["Worker"], worker)
                    self.assertFalse(any(row.get("Worker") == worker and row.get("Outcome") == "complete"
                                         for row in exported.get("worker_results", [])))
                    if recover is False:
                        # Reproduce a missing Coordinator audit while preserving the passed worker trace.
                        exported["runtime_audits"] = []
                        packet.write_text(json.dumps(exported))
                    command("merge_techops_result.py", "--packet", packet, "--agent",
                            "current_state_investigator", "--trace", trace)
                    accepted = json.loads(packet.read_text())
                    self.assertEqual(accepted["runtime_audits"][0]["Worker"], worker)
                    self.assertEqual(accepted["worker_results"][0]["Outcome"], "complete")
                    closure = root / "runtime_closure.json"
                    if recover:
                        Path(run["runtime_evidence"]["ledger"]).unlink()
                        failure_source = ("--provider-session", parent, "--parent-thread-id", parent_id)
                    else:
                        command("worker_runtime_evidence.py", *collector, "--closure", closure)
                        failure_source = ()
                    command("finalize_work_record.py", "--packet", packet, "--workflow-failure",
                            "Synthetic later control failure", *failure_source, expected=2)
                    self.assertTrue(Path(run["runtime_evidence"]["ledger"]).is_file())
                    self.assertTrue(closure.is_file())
                    receipt = json.loads((root / "finalization_failure.json").read_text())
                    self.assertEqual(receipt["runtime_closure"], "terminal")
                    response = root / "handoff_response.md"
                    emitted = command("finalize_work_record.py", "--packet", packet,
                                      "--publish-response", response)
                    self.assertEqual(emitted.encode(), response.read_bytes())
                    self.assertEqual(json.loads((root / "handoff_delivery.json").read_text())["status"], "verified")

    def test_sentry_shipped_commands_publish_plan_blocker_and_complete_remediation(self):
        self.sentry_shipped_commands(shared_layout=False)

    def test_sentry_shared_layout_publish_plan_blocker_and_complete_remediation(self):
        self.sentry_shipped_commands(shared_layout=True)

    def sentry_shipped_commands(self, *, shared_layout):
        with tempfile.TemporaryDirectory() as directory, patch.dict(os.environ, {
                "GIT_AUTHOR_DATE": "2026-10-12T00:00:00Z", "GIT_COMMITTER_DATE": "2026-10-12T00:00:00Z"}):
            package = self.package(directory)

            def command(script, *args, expected=0):
                result = subprocess.run([sys.executable, str(package / "scripts" / script), *map(str, args)],
                                        cwd=package, capture_output=True, text=True, timeout=60)
                self.assertEqual(result.returncode, expected, result.stdout + result.stderr)
                if script == "finalize_sentry_planning.py":
                    self.assertNotIn("workflow-sentry-stage-", result.stderr)
                return result.stdout

            preflight = json.loads(command("run_preflight.py"))
            fresh_outcomes = {}
            for name, result_key, expected_state, recover, planning_recovery in (
                ("sentry_deterministic_finalization.json", "fix_design_result", "ready_for_implementation", False, False),
                ("sentry_runtime_regressions.json", "valid_awaiting_fix_design_result", "awaiting_input", False, False),
                ("sentry_deterministic_finalization.json", "fix_design_result", "ready_for_implementation", True, False),
                ("sentry_runtime_regressions.json", "valid_awaiting_fix_design_result", "awaiting_input", True, False),
                ("sentry_deterministic_finalization.json", "fix_design_result", "ready_for_implementation", False, True),
                ("sentry_runtime_regressions.json", "valid_awaiting_fix_design_result", "awaiting_input", False, True)):
                case = expected_state + ("-recovered" if recover else "") + ("-planning-recovery" if planning_recovery else "")
                with self.subTest(state=expected_state, recover=recover, planning_recovery=planning_recovery), patch.dict(os.environ, {
                        "CODEX_THREAD_ID": "00000000-0000-0000-0000-000000000001",
                        "CODEX_HOME": str(Path(directory) / "native" / case)}):
                    repository = Path(directory) / case
                    repository.mkdir()
                    for args in (("init", "-q"), ("config", "user.name", "Repository fixture"),
                                 ("config", "user.email", "fixture@example.invalid")):
                        subprocess.run(["git", "-C", str(repository), *args], check=True, capture_output=True)
                    (repository / "README.md").write_text("Synthetic source baseline\n")
                    (repository / "test_diagnostic.py").write_text(
                        "import os\nimport unittest\nfrom pathlib import Path\n\n"
                        "class Diagnostic(unittest.TestCase):\n"
                        "    def test_once(self):\n"
                        "        with Path(os.environ['DIAGNOSTIC_MARKER']).open('a') as marker:\n"
                        "            marker.write('ran\\n')\n")
                    for args in (("add", "."), ("commit", "-qm", "Synthetic source baseline")):
                        subprocess.run(["git", "-C", str(repository), *args], check=True, capture_output=True)
                    source_revision = subprocess.check_output(["git", "-C", str(repository), "rev-parse", "HEAD"], text=True).strip()
                    inputs = repository / "inputs.json"
                    observation = {"event": "event-01", "trace": "trace-01", "workflow": "workflow-01",
                                   "resource": "resource-01", "issue_status": "unresolved", "occurrences": 2,
                                   "assignee": "Analyst", "related_issue": "ISSUE-2", "relation": "same_trace"}
                    inputs.write_text(json.dumps({"inputs": [{"Input ID": "IN-001",
                        "Input or artifact": json.dumps(observation, sort_keys=True), "Source or path": "User",
                        "Authority": "User", "Status": "Registered"}]}))
                    parent_id = "00000000-0000-0000-0000-000000000001"
                    turn_id = "00000000-0000-0000-0000-000000000099"
                    parent = Path(os.environ["CODEX_HOME"]) / "sessions" / ("parent-" + parent_id + ".jsonl")
                    parent.parent.mkdir(parents=True)
                    parent_start = datetime.now().astimezone().isoformat()
                    parent.write_text("\n".join(json.dumps(row) for row in [
                        {"timestamp": parent_start, "type": "session_meta", "payload": {"id": parent_id}},
                        {"timestamp": parent_start, "type": "turn_context", "payload": {"turn_id": turn_id}}]) + "\n")
                    native_preflight = json.loads(command("run_preflight.py"))
                    self.assertEqual(native_preflight["parent_context"]["provider_session"], str(parent.resolve()))
                    if not shared_layout:
                        (repository / ".thoughts" / "ITEM-1" / "runs").mkdir(parents=True)
                    run = json.loads(command("prepare_run.py", "--execution-repository", repository,
                        "--work-item", "ITEM-1", "--playbook", "sentry_issue_remediation",
                        "--input-manifest", inputs))
                    root = Path(run["artifact_root"])
                    if shared_layout:
                        decision = json.loads(command("prepare_run.py", "--execution-repository", repository,
                            "--work-item", "ITEM-1", "--record-user-decision", "--input-json",
                            json.dumps({"question": "Which route should the plan preserve?",
                                        "answer": "Preserve the current service route."})))
                        input_bytes = (root / "run_inputs.json").read_bytes()
                        diagnostic = [sys.executable, "-m", "unittest", "test_diagnostic"]
                        test_decision = json.loads(command("prepare_run.py", "--execution-repository", repository,
                            "--work-item", "ITEM-1", "--record-user-decision", "--input-json",
                            json.dumps({"question": f"May I run {' '.join(diagnostic)} in {repository} to check the cause? "
                                                    "Success is exit 0; it writes a temporary marker.",
                                        "answer": "Yes, run that diagnostic test."})))
                        self.assertEqual((root / "run_inputs.json").read_bytes(), input_bytes)
                        marker = Path(directory) / (case + "-diagnostic-marker")
                        result = subprocess.run(diagnostic, cwd=repository, text=True, capture_output=True,
                                                env={**os.environ, "DIAGNOSTIC_MARKER": str(marker),
                                                     "PYTHONDONTWRITEBYTECODE": "1"}, timeout=60)
                        self.assertEqual(result.returncode, 0, result.stdout + result.stderr)
                        diagnostic_receipt = json.dumps({"decision_id": test_decision["decision_id"],
                            "command": diagnostic, "working_directory": str(repository), "source_revision": source_revision,
                            "exit_status": result.returncode, "result": result.stderr})
                        (root / "diagnostic_result.json").write_text(diagnostic_receipt)
                    if planning_recovery:
                        prior_id = run["run_id"]
                        (root / "normalized_evidence.md").write_text(
                            "Incomplete prior evidence: application trace 0123456789abcdef\n")
                        assignment = root / "prior_assignment.json"
                        assignment.write_text(json.dumps({"objective": "Inspect the synthetic issue"}))
                        guarded = json.loads(command("validate_worker_runtime.py", "--activation-packet-bundle",
                            run["activation_packet_bundle"]["path"], "--expected-agent", "sentry_current_state_investigator",
                            "--expected-bundle-sha256", run["activation_packet_bundle"]["sha256"],
                            "--assignment", assignment, "--dispatch-file", root / "prior_activation.txt"))
                        prior_start = datetime.fromisoformat(run["runtime_evidence"]["run_started_at"].replace("Z", "+00:00"))
                        def prior_event(seconds, kind, **payload):
                            return {"timestamp": (prior_start + timedelta(seconds=seconds)).isoformat(),
                                    "type": kind, "payload": payload}
                        prior_handle = "/root/prior_evidence"
                        prior_thread = "00000000-0000-0000-0000-000000000997"
                        with parent.open("a") as stream:
                            for row in (
                                prior_event(1, "response_item", type="function_call", namespace="collaboration",
                                    name="spawn_agent", arguments=json.dumps({"task_name": "prior_evidence",
                                        "message": guarded["activation_message"], **guarded["launch_arguments"]})),
                                prior_event(1, "event_msg", item={"type": "SubAgentActivity", "kind": "started",
                                    "agent_path": prior_handle, "agent_thread_id": prior_thread}),
                                prior_event(2, "event_msg", item={"type": "SubAgentActivity", "kind": "completed",
                                    "agent_path": prior_handle}),
                                prior_event(3, "response_item", type="function_call", namespace="collaboration",
                                    name="list_agents", call_id="prior-status", arguments="{}"),
                                prior_event(4, "response_item", type="function_call_output", call_id="prior-status",
                                    output=json.dumps({"agents": [{"agent_name": prior_handle,
                                        "agent_status": {"completed": "Done"}}]}))):
                                stream.write(json.dumps(row) + "\n")
                        command("finalize_work_record.py", "--packet", root / "finalization_packet.json",
                            "--workflow-failure", "Synthetic planning failure", "--provider-session", parent,
                            "--parent-thread-id", parent_id, expected=2)
                        self.assertEqual(json.loads((root / "finalization_failure.json").read_text())["runtime_closure"],
                                         "terminal")
                        run = json.loads(command("prepare_run.py", "--execution-repository", repository,
                            "--work-item", "ITEM-1", "--playbook", "sentry_issue_remediation", "--continuation",
                            "--planning-recovery", "--approval-reference", "Resume synthetic planning"))
                        self.assertNotEqual(run["run_id"], prior_id)
                        archive = Path(run["archived_prior_run"])
                        self.assertTrue((archive / "finalization_failure.json").is_file())
                        archived_files = json.loads((archive / "archive_manifest.json").read_text())["files"]
                        evidence = next(row for row in archived_files if row["path"] == "normalized_evidence.md")
                        self.assertIn("Incomplete prior evidence", (archive / evidence["snapshot"]).read_text())
                        if shared_layout:
                            receipt = next(row for row in archived_files if row["path"] == "diagnostic_result.json")
                            self.assertEqual((archive / receipt["snapshot"]).read_text(), diagnostic_receipt)
                            self.assertEqual(marker.read_text(), "ran\n")
                        self.assertFalse((root / "normalized_evidence.md").exists())
                    bundle = json.loads(Path(run["activation_packet_bundle"]["path"]).read_text())
                    for role in ("sentry_current_state_investigator", "sentry_solution_architect"):
                        delivered = bundle["packets"][role]["run_input_manifest"]["inputs"]
                        event_input = next(row for row in delivered if row["Input ID"] == "IN-001")
                        self.assertEqual(json.loads(event_input["Input or artifact"]), observation)
                    fixture = json.loads((package / "tests/fixtures" / name).read_text())
                    fix = fixture[result_key]
                    if expected_state == "ready_for_implementation":
                        fix["confidence"]["level"] = "medium"
                        fix["confidence"]["basis"] = (
                            "A current-run trace shows two calls and a cancellation; related-issue causation is unknown.")
                    fix["worker_handle"] = "/root/fix_design"
                    fix["inputs_consumed"].append("IN-001")
                    start = datetime.fromisoformat(run["runtime_evidence"]["run_started_at"].replace("Z", "+00:00"))
                    stamp = lambda seconds: (start + timedelta(seconds=seconds)).isoformat()
                    event = lambda seconds, kind, **payload: {
                        "timestamp": stamp(seconds), "type": kind, "payload": payload}
                    rows = [{"timestamp": parent_start, "type": "session_meta", "payload": {"id": parent_id}},
                            {"timestamp": parent_start, "type": "turn_context", "payload": {"turn_id": turn_id}}]
                    traces = []
                    rejected_bytes = None
                    worker_bindings = {}
                    for index, (worker, role) in enumerate((
                        ("evidence-topology", "sentry_current_state_investigator"),
                        ("fix-design", "sentry_solution_architect")), 1):
                        assignment = root / (worker + "_assignment.json")
                        assignment.write_text(json.dumps({"objective": "Complete the assigned synthetic Sentry analysis"}))
                        activation = root / (worker + "_activation.txt")
                        guarded = json.loads(command("validate_worker_runtime.py", "--activation-packet-bundle",
                            run["activation_packet_bundle"]["path"], "--expected-agent", role,
                            "--expected-bundle-sha256", run["activation_packet_bundle"]["sha256"],
                            "--assignment", assignment, "--dispatch-file", activation))
                        binding = run["bindings"][role]
                        self.assertEqual(guarded["launch_arguments"], {"fork_turns": "none", "model": binding["model"],
                            "reasoning_effort": binding["effort"]})
                        worker_bindings[worker] = (binding["model"], binding["effort"])
                        if recover and index == 1:
                            failed_handle = "/root/failed_original"
                            failed_id = "00000000-0000-0000-0000-000000000998"
                            rows.extend([
                                event(1, "response_item", type="function_call", namespace="collaboration", name="spawn_agent",
                                    arguments=json.dumps({"task_name": "failed_original", "message": guarded["activation_message"],
                                                          **guarded["launch_arguments"]})),
                                event(1, "event_msg", item={"type": "SubAgentActivity", "kind": "started",
                                    "agent_path": failed_handle, "agent_thread_id": failed_id}),
                                event(4, "event_msg", item={"type": "SubAgentActivity", "kind": "failed", "agent_path": failed_handle}),
                                event(5, "response_item", type="function_call", namespace="collaboration", name="list_agents",
                                    call_id="failed-inventory", arguments="{}"),
                                event(6, "response_item", type="function_call_output", call_id="failed-inventory",
                                    output=json.dumps({"agents": [{"agent_name": failed_handle, "agent_status": {"failed": "Synthetic failure"}}]}))])
                            parent.write_text("\n".join(map(json.dumps, rows)) + "\n")
                            child = root / "failed-original.jsonl"
                            child.write_text("\n".join(json.dumps(row) for row in [
                                event(1, "session_meta", id=failed_id),
                                event(2, "response_item", type="function_call", name="exec_command", call_id="bootstrap",
                                    arguments=json.dumps({"cmd": "cat " + str(activation)})),
                                event(3, "response_item", type="function_call_output", call_id="bootstrap", output=activation.read_text())]) + "\n")
                            rejected = root / "failed-original-trace.json"
                            command("worker_runtime_evidence.py", "--provider-session", parent, "--parent-thread-id", parent_id,
                                "--started-at", run["runtime_evidence"]["run_started_at"], "--ledger", run["runtime_evidence"]["ledger"],
                                "--worker-session", child, "--agent", role, "--trace", rejected, expected=2)
                            rejected_bytes = rejected.read_bytes()
                            activation = root / (worker + "_replacement_activation.txt")
                            guarded = json.loads(command("validate_worker_runtime.py", "--activation-packet-bundle",
                                run["activation_packet_bundle"]["path"], "--expected-agent", role, "--expected-bundle-sha256",
                                run["activation_packet_bundle"]["sha256"], "--assignment", assignment, "--dispatch-file", activation,
                                "--rejected-trace", rejected, "--provider-handle", failed_handle, "--last-dispatch-at", stamp(1),
                                "--provider-status", "failed"))
                        handle = "/root/" + worker.replace("-", "_")
                        child_id = f"00000000-0000-0000-0000-{index + 1:012d}"
                        offset = index * 10
                        in_turn = worker == "fix-design" and expected_state == "awaiting_input" and not recover
                        worker_turn = "00000000-0000-0000-0000-000000000004"
                        rows.extend([
                            event(offset, "response_item", type="function_call", namespace="collaboration",
                                name="spawn_agent", arguments=json.dumps({"task_name": handle.rsplit("/", 1)[-1],
                                    "message": guarded["activation_message"], **guarded["launch_arguments"]})),
                            event(offset, "event_msg", item={"type": "SubAgentActivity", "kind": "started",
                                "agent_path": handle, "agent_thread_id": child_id}),
                            event(offset + 4, "response_item", type="function_call", namespace="collaboration",
                                name="list_agents", call_id=worker, arguments="{}"),
                            event(offset + 5, "response_item", type="function_call_output", call_id=worker,
                                output=json.dumps({"agents": [{"agent_name": "/root/" + previous.replace("-", "_"),
                                    "agent_status": {"completed": "Done"}}
                                    for previous in ("evidence-topology", "fix-design")[:index]] +
                                    ([{"agent_name": "/root/failed_original", "agent_status": {"failed": "Synthetic failure"}}] if recover else [])}))])
                        if worker == "fix-design":
                            message = ("Your exact provider handle is " + handle
                                       + "; record it in the Fix Design result before completing the assignment.")
                            rows.insert(-2, event(offset + (2 if in_turn else 0.5), "response_item", type="function_call",
                                namespace="collaboration", name="send_message" if in_turn else "followup_task",
                                arguments=json.dumps({"target": handle, "message": message})))
                        if in_turn:
                            rows.extend([
                                event(offset + 5.1, "response_item", type="function_call",
                                      name="mcp__codex_app__read_thread", call_id="fix-status",
                                      arguments=json.dumps({"threadId": child_id, "includeOutputs": False})),
                                event(offset + 5.2, "response_item", type="function_call_output", call_id="fix-status",
                                      output=json.dumps({"thread": {"id": child_id, "status": {"type": "idle"}},
                                          "turns": [{"id": worker_turn, "status": "completed",
                                                     "startedAt": stamp(offset), "completedAt": stamp(offset + 3.5)}]})),
                            ])
                        parent.write_text("\n".join(map(json.dumps, rows)) + "\n")
                        child = root / (worker + ".jsonl")
                        child_rows = [
                            event(offset, "session_meta", id=child_id),
                            event(offset + 1, "response_item", type="function_call", name="exec_command",
                                call_id="read", arguments=json.dumps({"cmd": "cat " + str(activation)})),
                            event(offset + 2, "response_item", type="function_call_output", call_id="read",
                                output=activation.read_text())]
                        if in_turn:
                            child_rows.insert(1, event(offset, "turn_context", turn_id=worker_turn,
                                                      model=guarded["launch_arguments"]["model"],
                                                      effort=guarded["launch_arguments"]["reasoning_effort"]))
                            child_rows.extend([
                                event(offset + 2.5, "response_item", type="agent_message", author="/root",
                                      recipient=handle, content=[{"type": "text", "text": message}]),
                                event(offset + 3, "response_item", type="message", role="assistant", phase="final_answer",
                                      content=[{"type": "output_text", "text": "Fix Design result saved."}]),
                            ])
                        child.write_text("\n".join(map(json.dumps, child_rows)) + "\n")
                        if worker == "evidence-topology":
                            evidence_path = root / "normalized_evidence.md"
                            evidence_text = fixture["normalized_evidence"]
                            if expected_state == "awaiting_input":
                                evidence_text += "\nSelected event application trace 0123456789abcdef\n"
                                evidence_path.write_text(evidence_text)
                                missing = command("validate_library.py", "--normalized-evidence", evidence_path,
                                                  expected=1)
                                self.assertIn("application trace", missing)
                                evidence_text += ("- Application trace 0123456789abcdef | inspected | "
                                                  "Synthetic trace contained no matching spans.\n")
                            evidence_path.write_text(evidence_text)
                        else:
                            (root / "fix_design_result.json").write_text(json.dumps(fix))
                        trace = root / (worker + "_trace.json")
                        command("worker_runtime_evidence.py", "--provider-session", parent,
                            "--parent-thread-id", parent_id, "--started-at", run["runtime_evidence"]["run_started_at"],
                            "--ledger", run["runtime_evidence"]["ledger"], "--worker-session", child,
                            "--agent", role, "--trace", trace)
                        if in_turn:
                            self.assertTrue(json.loads(trace.read_text())["status_observation"]["Dispatch consumed"])
                        traces.extend(("--worker-trace", worker + "=" + str(trace)))
                    command("worker_runtime_evidence.py", "--provider-session", parent,
                        "--parent-thread-id", parent_id, "--started-at", run["runtime_evidence"]["run_started_at"],
                        "--ledger", run["runtime_evidence"]["ledger"], "--closure", root / "runtime_closure.json")
                    with parent.open("a") as stream:
                        stream.write(json.dumps(event(26, "response_item", type="function_call", name="exec_command",
                            arguments=json.dumps({"cmd": "cat " + str(root / "normalized_evidence.md")}))) + "\n")
                    finalization_args = ("--artifact-root", root,
                        "--evidence-handle", "/root/evidence_topology", "--coordinator-model-effort",
                        "Not exposed / Not exposed", "--framework-revision", preflight["framework_revision"],
                        "--framework-status", "clean", "--repository", "Execution=" + str(repository), *traces)
                    if in_turn:
                        closure_path = root / "runtime_closure.json"
                        original_closure = closure_path.read_bytes()
                        closure = json.loads(original_closure)
                        observation = next(row for row in closure["terminal_observations"]
                                           if row["Provider handle"] == "/root/fix_design")
                        self.assertNotIn("Dispatch consumed", observation)
                        observation["Latest turn ID"] = turn_id
                        closure_path.write_text(json.dumps(closure))
                        refused = command("finalize_sentry_planning.py", *finalization_args, expected=2)
                        self.assertIn("terminal_observation_latest_turn_stale:/root/fix_design", refused)
                        closure_path.write_bytes(original_closure)
                    if shared_layout and not recover and expected_state == "awaiting_input":
                        trace_path = root / "evidence-topology_trace.json"
                        original = trace_path.read_bytes()
                        incomplete = json.loads(original)
                        incomplete["status_observation"]["Provider status"] = "idle"
                        trace_path.write_text(json.dumps(incomplete))
                        failed = command("finalize_sentry_planning.py", *finalization_args, expected=2)
                        self.assertIn("fan_in_requires_completed_status", failed)
                        trace_path.write_bytes(original)
                    command("finalize_sentry_planning.py", *finalization_args)
                    packet = json.loads((root / "finalization_packet.json").read_text())
                    self.assertEqual(packet["identity"]["State"], expected_state)
                    if shared_layout:
                        self.assertEqual(marker.read_text(), "ran\n")
                        accepted = next(row for row in packet["decisions"] if row["Decision ID"] == decision["decision_id"])
                        self.assertEqual(accepted["Status"], "Confirmed")
                        self.assertIn("Preserve the current service route.", accepted["Decision"])
                        approved = next(row for row in packet["decisions"] if row["Decision ID"] == test_decision["decision_id"])
                        self.assertIn("Yes, run that diagnostic test.", approved["Decision"])
                    self.assertEqual((root / "implementation_plan.md").exists(), expected_state == "ready_for_implementation")
                    outcome = (tuple(packet["identity"][key] for key in
                                     ("State", "Workflow outcome", "Engineering outcome")),
                               preflight["framework_revision"], source_revision,
                               tuple(sorted(worker_bindings.items())),
                               packet["handoff"]["incident_summary"],
                               packet["handoff"]["best_current_explanations"][0]["confidence"])
                    if not recover and not planning_recovery:
                        fresh_outcomes[expected_state] = outcome
                    if planning_recovery:
                        self.assertEqual(outcome, fresh_outcomes[expected_state])
                    if shared_layout:
                        self.assertLessEqual({path.name for path in root.parent.iterdir()}, {"run", "archive"})
                    response = root / "handoff_response.md"
                    emitted = command("finalize_work_record.py", "--packet", root / "finalization_packet.json",
                                      "--publish-response", response)
                    name = ("implementation_plan.md" if expected_state == "ready_for_implementation"
                            else "clarification_brief.md")
                    target = root / name
                    if shared_layout:
                        self.assertEqual(emitted, f"Final deliverables\n\n- [{name}]({root.parent / name})\n"
                                         f"- [work_record.md]({root.parent / 'work_record.md'})\n\n"
                                         + published_handoff(root, root.parent / "work_record.md"))
                        self.assertEqual({path.name for path in root.parent.iterdir()} - {"archive", "run"},
                                         {name, "work_record.md"})
                        self.assertFalse((root.parent / name).is_symlink())
                        self.assertIn(run["run_id"], (root.parent / "work_record.md").read_text())
                        target = next(path for path in (root.parent / "archive" / "_published_files").glob("*/" + name)
                                      if f"]({path})" in emitted)
                        self.assertEqual(target.read_bytes(), (root.parent / name).read_bytes())
                    else:
                        self.assertEqual(emitted.encode(), response.read_bytes())
                    for path in (root / "work_record.md", root / "normalized_evidence.md",
                                 root / "fix_design_result.json", target):
                        if shared_layout:
                            self.assertIn(f"[{path.name}](", emitted)
                        else:
                            self.assertIn(f"]({path})", emitted)
                        self.assertTrue(path.is_file())
                    self.assertNotIn("_published_plans", emitted)
                    for heading in ("What happened:", "What the evidence shows:", "Possible mitigation:", "Broader concern:"):
                        self.assertIn(heading, emitted)
                    if expected_state == "ready_for_implementation":
                        self.assertIn(f"created at [implementation_plan.md]({target})", emitted)
                    self.assertEqual(json.loads((root / "handoff_delivery.json").read_text())["status"], "verified")
                    if recover:
                        self.assertEqual(rejected.read_bytes(), rejected_bytes)
                        closure = json.loads((root / "runtime_closure.json").read_text())
                        self.assertEqual({row["Provider handle"]: row["Provider status"] for row in closure["terminal_observations"]}[
                            "/root/failed_original"], "failed")
                    if expected_state == "ready_for_implementation" and not recover:
                        plan_before = (root / "implementation_plan.md").read_bytes()
                        planning_packet = json.loads(Path(run["finalization_packet"]).read_text())
                        planning_actions = planning_packet["actions"]
                        planning_selection = planning_packet["playbook_selection"]
                        remediation = json.loads(command("prepare_run.py", "--execution-repository", repository,
                            "--work-item", "ITEM-1", "--playbook", "sentry_issue_remediation",
                            "--input-manifest", inputs, "--continuation", "--remediation-reentry",
                            "--approval-reference", "Synthetic explicit approval"))
                        self.assertEqual(remediation["lifecycle"], "remediation")
                        archive = root.parent / "archive" if shared_layout else root / "runs"
                        self.assertEqual(remediation["archived_prior_run"],
                                         str(archive / packet["identity"]["Run ID"]))
                        self.assertEqual((root / "implementation_plan.md").read_bytes(), plan_before)
                        self.assertEqual(
                            json.loads(Path(remediation["finalization_packet"]).read_text())["actions"], planning_actions)
                        reentry_selection = json.loads(
                            Path(remediation["finalization_packet"]).read_text())["playbook_selection"]
                        for field in ("Primary evidence", "Primary goal", "Selected playbook", "Closest alternative", "Why this playbook"):
                            self.assertEqual(reentry_selection[field], planning_selection[field], field)
                        self.assertEqual(remediation["worker_contracts"]["standard_planning_finalization"]["owner"],
                                         "Coordinator")
                        self.assertTrue({"implementer", "reviewer", "tester"} <=
                                        remediation["worker_contracts"].keys())
                        activation_bundle = json.loads(
                            Path(remediation["activation_packet_bundle"]["path"]).read_text())
                        for role in ("implementer", "reviewer", "tester", "documenter"):
                            with self.subTest(remediation_activation_contract=role):
                                self.assertEqual(
                                    activation_bundle["packets"][role]["worker_contract"],
                                    remediation["worker_contracts"][role],
                                )
                        assignment = root / "remediation-implementer-assignment.json"
                        assignment.write_text(json.dumps({"objective": "Implement the approved Sentry plan",
                            "input_paths": [str(root / "implementation_plan.md"),
                                            str(root / "normalized_evidence.md")]}))
                        activation = json.loads(command("validate_worker_runtime.py", "--activation-packet-bundle",
                            remediation["activation_packet_bundle"]["path"], "--expected-agent", "implementer",
                            "--expected-bundle-sha256", remediation["activation_packet_bundle"]["sha256"],
                            "--assignment", assignment, "--dispatch-file", root / "implementer-activation.txt"))
                        self.assertEqual(activation["status"], "allowed")
                        source_guard = command("validate_worker_runtime.py", "--before-source-change",
                            remediation["finalization_packet"], "--implementer-handle", "/root/implement",
                            "--provider-status", "running", expected=2)
                        self.assertIn("remediation_not_activated", source_guard)

                        remediation_start = datetime.fromisoformat(
                            remediation["runtime_evidence"]["run_started_at"].replace("Z", "+00:00"))
                        def remediation_event(offset, kind, **payload):
                            return {"timestamp": (remediation_start + timedelta(seconds=offset)).isoformat(),
                                    "type": kind, "payload": payload}

                        live_handles = []
                        live_threads = {}
                        template = json.loads((package / "templates/finalization_packet.json").read_text())
                        delivery = (
                            ("implementer", "implement", "IM", "Implemented the approved Sentry plan."),
                            ("reviewer", "review", "RV", "Approved the exact implementation candidate."),
                            ("tester", "validate", "TE", "Focused regression passed for the exact candidate."),
                        )
                        for index, (agent, worker, namespace, narrative) in enumerate(delivery, 1):
                            offset = index * 20
                            handle = "/root/" + worker
                            assignment_path = root / ("remediation-" + agent + "-assignment.json")
                            assignment_path.write_text(json.dumps({"objective": "Complete the approved Sentry delivery role",
                                "input_paths": [str(root / "implementation_plan.md")]}))
                            dispatch_path = root / ("remediation-" + agent + "-activation.txt")
                            guarded = json.loads(command("validate_worker_runtime.py", "--activation-packet-bundle",
                                remediation["activation_packet_bundle"]["path"], "--expected-agent", agent,
                                "--expected-bundle-sha256", remediation["activation_packet_bundle"]["sha256"],
                                "--assignment", assignment_path, "--dispatch-file", dispatch_path))
                            thread = f"00000000-0000-0000-0000-{index + 10:012d}"
                            live_threads[agent] = thread
                            rows.extend([
                                remediation_event(offset, "response_item", type="function_call",
                                    namespace="collaboration", name="spawn_agent", call_id="remediation-" + agent,
                                    arguments=json.dumps({"task_name": worker, "message": guarded["activation_message"],
                                                          **guarded["launch_arguments"]})),
                                remediation_event(offset + 1, "event_msg", item={"type": "SubAgentActivity",
                                    "kind": "started", "agent_path": handle, "agent_thread_id": thread}),
                                remediation_event(offset + 2, "response_item", type="function_call",
                                    namespace="collaboration", name="list_agents", call_id="running-" + agent,
                                    arguments="{}"),
                                remediation_event(offset + 3, "response_item", type="function_call_output",
                                    call_id="running-" + agent, output=json.dumps({"agents": [
                                        *[{"agent_name": old, "agent_status": {"completed": "Done"}} for old in live_handles],
                                        {"agent_name": handle, "agent_status": {"running": "Active"}}]})),
                            ])
                            parent.write_text("\n".join(map(json.dumps, rows)) + "\n")
                            collected = json.loads(command("worker_runtime_evidence.py", "--provider-session", parent,
                                "--parent-thread-id", parent_id, "--started-at",
                                remediation["runtime_evidence"]["run_started_at"], "--ledger",
                                remediation["runtime_evidence"]["ledger"]))
                            if agent == "implementer":
                                self.assertEqual(collected["profile_activation"]["status"], "activated")
                                source_guard = json.loads(command("validate_worker_runtime.py", "--before-source-change",
                                    remediation["finalization_packet"], "--implementer-handle", handle,
                                    "--provider-status", "running"))
                                self.assertEqual(source_guard["status"], "allowed")
                            evidence_id = f"E-{namespace}-001"
                            summary = {key: "Synthetic accepted Sentry delivery result" for key in template["worker_results"][0]}
                            summary.update({"Worker": worker, "Outcome": "complete", "Evidence / claim refs": evidence_id})
                            evidence = {key: "Synthetic Sentry delivery evidence" for key in template["evidence"][0]}
                            evidence["Evidence ID"] = evidence_id
                            claim = {key: "Synthetic Sentry delivery claim" for key in template["claims"][0]}
                            claim.update({"Claim ID": f"CL-{namespace}-001", "Claim": narrative,
                                "Evidence refs": evidence_id, "Confidence": "High",
                                "Uncertainty": "Synthetic evidence exercises the accepted delivery contract.",
                                "Status": "Supported"})
                            result = {"run_id": remediation["run_id"], "worker_result": summary,
                                      "evidence": [evidence], "claims": [claim], "decisions": [], "actions": []}
                            if agent == "reviewer":
                                base = subprocess.check_output(["git", "-C", str(repository), "rev-parse", "HEAD"],
                                                               text=True).strip()
                                fields = (f"Repository: {repository}\nBase revision: {base}\n"
                                    f"Candidate SHA256: {candidate_fingerprint(repository, base, [])}\n"
                                    "Untracked candidate files: []\n")
                                narrative = REVIEW_FIXTURE.replace("## Scope\n", "## Scope\n" + fields)
                            binding = json.loads(Path(remediation["activation_packet_bundle"]["path"]).read_text())["packets"][agent]
                            child = root / (worker + "-response.jsonl")
                            read = 'await tools.exec_command(' + json.dumps({"cmd": "cat " + str(dispatch_path)}) + ')'
                            child.write_text("\n".join(json.dumps(item) for item in [
                                remediation_event(0, "session_meta", id=thread),
                                remediation_event(offset + 4, "response_item", type="custom_tool_call",
                                    call_id="binding-read", name="exec", input=read),
                                remediation_event(offset + 5, "response_item", type="custom_tool_call_output",
                                    call_id="binding-read", output=dispatch_path.read_text()),
                                remediation_event(offset + 6, "turn_context", turn_id=str(UUID(int=404)),
                                    model=binding["model"], effort=binding["effort"]),
                                remediation_event(offset + 7, "response_item", type="message", role="assistant",
                                    phase="final_answer", content=[{"type": "output_text", "text": json.dumps({
                                        "output": narrative, "result": result})}]),
                            ]) + "\n")
                            live_handles.append(handle)
                            rows.extend([
                                remediation_event(offset + 8, "event_msg", item={"type": "SubAgentActivity",
                                    "kind": "completed", "agent_path": handle}),
                                remediation_event(offset + 9, "response_item", type="function_call",
                                    namespace="collaboration", name="list_agents", call_id="done-" + agent, arguments="{}"),
                                remediation_event(offset + 10, "response_item", type="function_call_output",
                                    call_id="done-" + agent, output=json.dumps({"agents": [
                                        {"agent_name": old, "agent_status": {"completed": "Done"}} for old in live_handles]})),
                            ])
                            parent.write_text("\n".join(map(json.dumps, rows)) + "\n")
                            trace = root / (worker + "-trace.json")
                            command("worker_runtime_evidence.py", "--provider-session", parent,
                                "--parent-thread-id", parent_id, "--started-at",
                                remediation["runtime_evidence"]["run_started_at"], "--ledger",
                                remediation["runtime_evidence"]["ledger"], "--worker-session", child,
                                "--agent", agent, "--trace", trace)
                            merged = subprocess.run([sys.executable, str(package / "scripts/merge_techops_result.py"),
                                "--packet", remediation["finalization_packet"], "--agent", agent, "--trace", trace],
                                cwd=package, capture_output=True, text=True, timeout=60)
                            self.assertEqual(merged.returncode, 0, merged.stdout + merged.stderr)
                        staged = json.loads(command("stage_documenter_packet.py", "--packet",
                            remediation["finalization_packet"], "--coordinator-model-effort",
                            "Not exposed / Not exposed", "--prompt-conformance", "pass",
                            "--engineering-outcome", "solved"))
                        self.assertEqual(staged["status"], "staged")
                        self.assertEqual(staged["state"], "handoff")
                        remediation_bindings = json.loads((root / "role_bindings.json").read_text())
                        documenter_assignment = root / "remediation-documenter-assignment.json"
                        documenter_assignment.write_text(json.dumps({
                            "objective": "Complete the handoff from accepted delivery results",
                            "input_paths": [str(root / "finalization_packet.json"), str(root / "implementation_plan.md")],
                        }))
                        documenter_dispatch = root / "remediation-documenter-activation.txt"
                        documenter_activation = json.loads(command("validate_worker_runtime.py",
                            "--activation-packet-bundle", remediation["activation_packet_bundle"]["path"],
                            "--expected-agent", "documenter", "--expected-bundle-sha256",
                            remediation["activation_packet_bundle"]["sha256"], "--assignment", documenter_assignment,
                            "--dispatch-file", documenter_dispatch))
                        self.assertEqual(documenter_activation["status"], "allowed")
                        documenter_handle = "/root/documenter"
                        documenter_thread = "00000000-0000-0000-0000-000000000040"
                        rows.extend([
                            remediation_event(110, "response_item", type="function_call", namespace="collaboration",
                                name="spawn_agent", call_id="remediation-documenter",
                                arguments=json.dumps({"task_name": "documenter",
                                    "message": documenter_activation["activation_message"],
                                    **documenter_activation["launch_arguments"]})),
                            remediation_event(111, "event_msg", item={"type": "SubAgentActivity", "kind": "started",
                                "agent_path": documenter_handle, "agent_thread_id": documenter_thread}),
                        ])
                        template = json.loads((package / "templates/finalization_packet.json").read_text())
                        packet = json.loads(Path(remediation["finalization_packet"]).read_text())
                        documenter_binding = remediation_bindings["bindings"]["documenter"]
                        documenter_observed = ("Not exposed; explicitly launched with "
                            + documenter_binding["model"] + " / " + documenter_binding["effort"])
                        documenter_evidence = {key: "Synthetic Documenter handoff evidence"
                            for key in template["evidence"][0]}
                        documenter_evidence.update({"Evidence ID": "E-HD-001",
                            "Source": "Current-run handoff artifacts",
                            "Summary": "Documenter persisted the accepted Sentry remediation handoff.",
                            "Confidence": "High", "Uncertainty": "No additional handoff uncertainty.",
                            "Status": "Verified"})
                        documenter_worker = {key: "Synthetic Documenter execution record"
                            for key in template["workers"][0]}
                        documenter_worker.update({"Worker": "handoff", "Role": "Documenter",
                            "Assigned inputs": "Accepted implement, review, and validation results",
                            "Mode": "Delegated", "Depth": "Standard", "Skills": "work_record_maintenance",
                            "Tools": "work_record_read, work_record_write, artifact_write",
                            "Configured model/effort": documenter_binding["model"] + " / " + documenter_binding["effort"],
                            "Provider-observed model/effort": documenter_observed, "Outcome": "complete",
                            "Confidence": "High"})
                        documenter_result = {key: "Synthetic Documenter handoff result"
                            for key in template["worker_results"][0]}
                        documenter_result.update({"Worker": "handoff", "Outcome": "complete",
                            "Confidence": "High", "Unique contribution": "Persisted the accepted handoff and linked artifacts.",
                            "Evidence / claim refs": "E-HD-001", "Actual model/effort": documenter_observed})
                        documenter_claim = {key: "Synthetic Documenter claim" for key in template["claims"][0]}
                        documenter_claim.update({"Claim ID": "CL-HD-001",
                            "Claim": "The handoff links the accepted implementation and validation artifacts.",
                            "Evidence refs": "E-HD-001", "Confidence": "High",
                            "Uncertainty": "Synthetic handoff evidence is limited to this packaged lifecycle test.",
                            "Status": "Supported"})
                        documenter_decision = {key: "Synthetic Documenter decision" for key in template["decisions"][0]}
                        documenter_decision.update({"Decision ID": "DE-HD-001",
                            "Decision": "Accept the current-run implementation, review, validation, and handoff evidence.",
                            "Claim refs": "; ".join([*(f"CL-{namespace}-001" for _, _, namespace, _ in delivery),
                                                       "CL-HD-001"]),
                            "Owner": "Coordinator", "Status": "Accepted"})
                        documenter_action = {key: "Synthetic Documenter action" for key in template["actions"][0]}
                        documenter_action.update({"Action ID": "A-HD-001",
                            "Action": "Complete the documented release checks.", "Decision ref": "DE-HD-001",
                            "Owner": "Service owner", "Status": "Planned"})
                        packet["evidence"].append(documenter_evidence)
                        packet["claims"].append(documenter_claim)
                        packet["decisions"].append(documenter_decision)
                        packet["actions"].append(documenter_action)
                        packet["workers"].append(documenter_worker)
                        packet["worker_results"].append(documenter_result)
                        packet["handoff"].update({
                            "workflow_result": "The approved Sentry correction passed focused validation and is ready for handoff.",
                            "implementation_plan": str(root / "implementation_plan.md"),
                            "established": ["The accepted Sentry plan was implemented and validated."],
                            "best_current_explanations": [],
                            "next_action": {"owner": "Service owner", "action": "Complete the documented release checks.",
                                "complete_when": "The approved change is released and monitored."},
                            "artifacts": [str(root / "implementation_plan.md")],
                            "execution": "Standard remediation completed; provider closure follows pre-release.",
                            "provenance": "Framework revision " + preflight["framework_revision"]
                                + "; sentry_issue_remediation"})
                        Path(remediation["finalization_packet"]).write_text(json.dumps(packet, indent=2) + "\n")
                        documenter_child = root / "remediation-documenter-response.jsonl"
                        documenter_child.write_text("\n".join(json.dumps(item) for item in [
                            remediation_event(0, "session_meta", id=documenter_thread),
                            remediation_event(112, "response_item", type="function_call", name="exec_command",
                                call_id="documenter-binding-read", arguments=json.dumps({"cmd": "cat " + str(documenter_dispatch)})),
                            remediation_event(113, "response_item", type="function_call_output",
                                call_id="documenter-binding-read", output=documenter_dispatch.read_text()),
                            remediation_event(114, "turn_context", turn_id=str(UUID(int=405)),
                                model=documenter_binding["model"], effort=documenter_binding["effort"]),
                            remediation_event(116, "response_item", type="message", role="assistant",
                                phase="final_answer", content=[{"type": "output_text",
                                    "text": "The assigned handoff fields and artifacts are complete."}]),
                        ]) + "\n")
                        rows.extend([
                            remediation_event(121, "event_msg", item={"type": "SubAgentActivity", "kind": "completed",
                                "agent_path": documenter_handle}),
                            remediation_event(130, "response_item", type="function_call", namespace="collaboration",
                                name="list_agents", call_id="remediation-documenter-inventory", arguments="{}"),
                            remediation_event(131, "response_item", type="function_call_output",
                                call_id="remediation-documenter-inventory", output=json.dumps({"agents": [
                                    {"agent_name": handle, "agent_status": {"completed": "Done"}}
                                    for handle in [*live_handles, documenter_handle,
                                        "/root/evidence_topology", "/root/fix_design"]]})),
                        ])
                        parent.write_text("\n".join(map(json.dumps, rows)) + "\n")
                        documenter_trace = root / "documenter-trace.json"
                        command("worker_runtime_evidence.py", "--provider-session", parent,
                            "--parent-thread-id", parent_id, "--started-at",
                            remediation["runtime_evidence"]["run_started_at"], "--ledger",
                            remediation["runtime_evidence"]["ledger"], "--worker-session", documenter_child,
                            "--agent", "documenter", "--trace", documenter_trace)
                        packet = json.loads(Path(remediation["finalization_packet"]).read_text())
                        self.assertIn("handoff", {row["Worker"] for row in packet["worker_results"]})
                        self.assertIn("handoff", {row["Worker"] for row in packet["runtime_audits"]})

                        closure = root / "runtime_closure.json"
                        record = root / "work_record.md"
                        command("worker_runtime_evidence.py", "--provider-session", parent,
                            "--parent-thread-id", parent_id, "--started-at",
                            remediation["runtime_evidence"]["run_started_at"], "--ledger",
                            remediation["runtime_evidence"]["ledger"], "--pending-closure", closure)
                        finalizer_identity = ("--coordinator-model-effort", "Not exposed / Not exposed",
                            "--framework-revision", preflight["framework_revision"], "--framework-status", "clean")
                        command("finalize_work_record.py", "--packet", remediation["finalization_packet"],
                            "--closure", closure, "--record", record, "--check-packet", *finalizer_identity)
                        command("finalize_work_record.py", "--packet", remediation["finalization_packet"],
                            "--closure", closure, "--record", record, "--pre-release", *finalizer_identity)

                        rows.extend([
                            remediation_event(299, "response_item", type="function_call", namespace="collaboration",
                                name="list_agents", call_id="remediation-post-prerelease-inventory", arguments="{}"),
                            remediation_event(300, "response_item", type="function_call_output",
                                call_id="remediation-post-prerelease-inventory", output=json.dumps({"agents": [
                                    {"agent_name": handle, "agent_status": {"completed": "Done"}}
                                    for handle in [*live_handles, documenter_handle,
                                        "/root/evidence_topology", "/root/fix_design"]]})),
                        ])
                        parent.write_text("\n".join(map(json.dumps, rows)) + "\n")
                        command("worker_runtime_evidence.py", "--provider-session", parent,
                            "--parent-thread-id", parent_id, "--started-at",
                            remediation["runtime_evidence"]["run_started_at"], "--ledger",
                            remediation["runtime_evidence"]["ledger"], "--closure", closure)
                        command("finalize_work_record.py", "--packet", remediation["finalization_packet"],
                            "--closure", closure, "--record", record, *finalizer_identity)
                        response = root / "handoff_response.md"
                        emitted = command("finalize_work_record.py", "--packet",
                            remediation["finalization_packet"], "--publish-response", response)
                        if shared_layout:
                            published_record = next(path for path in root.parent.glob("work_record*.md")
                                                    if remediation["run_id"] in path.read_text())
                            self.assertEqual(emitted, f"Final deliverables\n\n- [{published_record.name}]({published_record})\n\n"
                                             + published_handoff(root, published_record))
                        else:
                            self.assertEqual(emitted.encode(), response.read_bytes())
                        delivery_receipt = json.loads((root / "handoff_delivery.json").read_text())
                        self.assertEqual(delivery_receipt["status"], "verified")
                        self.assertEqual(delivery_receipt["scope"],
                            "prepared response bytes; actual chat delivery is not observable by this CLI")

    def test_clean_package_preflight_preparation_audits_and_terminal_publication(self):
        with tempfile.TemporaryDirectory() as directory:
            package = Path(directory) / "package"
            shutil.copytree(ROOT, package, symlinks=True,
                            ignore=shutil.ignore_patterns(".git", ".thoughts", "__pycache__"))
            for args in (("init", "-q"), ("config", "user.name", "Package fixture"),
                         ("config", "user.email", "fixture@example.invalid"), ("add", "."),
                         ("commit", "-qm", "Synthetic package snapshot")):
                subprocess.run(["git", "-C", str(package), *args], check=True, capture_output=True)
            source = Path(directory) / "parent.jsonl"
            source.write_text(json.dumps({"type": "session_meta", "payload": {
                "id": "00000000-0000-0000-0000-000000000001"}}) + "\n" +
                json.dumps({"type": "turn_context", "payload": {
                "turn_id": "00000000-0000-0000-0000-000000000002"}}) + "\n" +
                "\n".join(json.dumps({"type": "response_item", "payload": {
                "role": role, "content": [{"text": text}]}}) for role, text in (
                ("developer", "begin the first final answer with Developer Workflows skills are available"),
                ("user", "Run the Sentry playbook"))))
            blocked = subprocess.run([sys.executable, "scripts/run_preflight.py", "--provider-session", str(source)],
                                     cwd=package, capture_output=True, text=True, timeout=60)
            self.assertEqual(blocked.returncode, 0, blocked.stdout + blocked.stderr)
            self.assertEqual(json.loads(blocked.stdout)["status"], "passed")
            self.assertIn("presentation_notice", json.loads(blocked.stdout))
            self.assertFalse((package / ".thoughts").exists())
            for args in (
                ("scripts/run_preflight.py",),
                ("scripts/prepare_run.py", "--self-test"),
                ("scripts/finalize_sentry_planning.py", "--self-test"),
                ("-m", "unittest", "tests.test_context_operation_audit", "tests.test_recovery",
                 "tests.test_planning_recovery", "tests.test_feature_delivery_continuation",
                 "tests.test_shared_runtime_acceptance", "tests.test_sentry_failure",
                 "tests.test_handoff_instruction_conflict", "tests.test_sentry_acceptance", "tests.test_sentry_handoff",
                 "tests.test_python_maintenance", "tests.test_validation_modules", "tests.test_review_regressions"),
                ("scripts/finalize_work_record.py", "--self-test"),
            ):
                result = subprocess.run([sys.executable, *args], cwd=package, capture_output=True,
                                        text=True, timeout=180)
                self.assertEqual(result.returncode, 0, " ".join(args) + "\n" +
                                 (result.stdout + result.stderr)[-4000:])
