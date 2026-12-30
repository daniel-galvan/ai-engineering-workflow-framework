"""Replay shortened delivery, listing-only trace rejection and bounded activation repair."""

import hashlib
import io
import json
import os
import shlex
import subprocess
import sys
import tempfile
import tomllib
import unittest
from pathlib import Path
from datetime import datetime, timezone
from unittest.mock import patch
from contextlib import redirect_stdout

from scripts import prepare_run as prepare
from scripts import runtime_checks
from scripts import validate_worker_runtime as runtime
from scripts.worker_runtime_evidence import export_worker_trace


ARCHIVE = ".thoughts/ITEM-1/runs/prior/notes.md"
HANDLE = "/root/context"
CHILD = "00000000-0000-0000-0000-000000000002"
DISPATCH = "2026-10-12T20:00:00Z"


class ActivationDelivery(unittest.TestCase):
    def setUp(self):
        temporary = tempfile.TemporaryDirectory()
        self.addCleanup(temporary.cleanup)
        self.root = Path(temporary.name)
        inputs = self.root / "inputs.json"
        inputs.write_text(json.dumps({"inputs": [{"Input ID": "IN-001", "Input or artifact": "Jira ITEM-1",
            "Source or path": "Current request", "Authority": "User", "Status": "Verified"}]}))
        self.run = prepare.prepare_run(self.root, "ITEM-1", "feature_delivery", None, False, input_manifest=inputs)
        self.artifacts = Path(self.run["artifact_root"])
        self.bundle = self.run["activation_packet_bundle"]
        self.dispatch_number = 0

    def command(self, *args):
        return subprocess.run([sys.executable, str(runtime.ROOT / "scripts/validate_worker_runtime.py"),
                               *map(str, args)], capture_output=True, text=True)

    def test_every_playbook_delivers_bounded_repository_instruction_lookup(self):
        for index, playbook in enumerate(("feature_delivery", "techops_issue_remediation", "sentry_issue_remediation", "technical_spike")):
            run = prepare.prepare_run(self.root, f"SCOPE-{index}", playbook, None, False,
                                      input_manifest=self.root / "inputs.json",
                                      primary_question="How does the fixture work?" if playbook == "technical_spike" else None,
                                      started_at=datetime.now(timezone.utc).isoformat() if playbook == "technical_spike" else None)
            packets = json.loads(Path(run["activation_packet_bundle"]["path"]).read_text())["packets"]
            for agent, packet in packets.items():
                with self.subTest(playbook=playbook, agent=agent):
                    definition = tomllib.loads(Path(packet["definition"]).read_text())
                    self.assertTrue(packet["developer_instructions"].startswith(definition["developer_instructions"].strip()))
                    self.assertEqual(packet["model"], definition["model"])
                    self.assertEqual(packet["effort"], definition["model_reasoning_effort"])
                    if agent in {"current_state_investigator", "sentry_current_state_investigator"}:
                        self.assertIn("related-work", packet["developer_instructions"])
                        self.assertIn("relevance, completeness and freshness", packet["developer_instructions"])
                    if agent == "documenter":
                        self.assertIn("Record later user answers as current-run decisions", packet["developer_instructions"])
                        self.assertIn("do not add them\nas new manifest input IDs", packet["developer_instructions"])
                    policy = packet["repository_instructions"]
                    self.assertIn(f"Keep every run-created file, including scratch drafts and temporary output, inside {run['artifact_root']}", policy)
                    self.assertIn("do not write them to a separate temporary directory", policy)
                    self.assertIn("ancestors up to the source checkout root", policy)
                    self.assertIn("Before inspecting, planning or changing code, obtain missing local AGENTS.md guidance", policy)
                    self.assertIn("guarded reads that combine existence checks and content reads", policy)
                    self.assertIn("these exact-path reads need no separate filename listing", policy)
                    self.assertIn("Never run a repository-wide AGENTS.md search with rg, find or globbing", policy)
                    self.assertIn("When code scope expands, check only new ancestor directories", policy)
                    self.assertIn("Reuse complete guidance already present", policy)
                    self.assertIn("changed instructions or paths, missing or truncated content, or context lost after compaction", policy)
                    self.assertIn("a path or summary alone is not complete instruction delivery", policy)
                    self.assertIn("Issue-only analysis and workflow-artifact work do not initiate additional source-instruction discovery", policy)
                    self.assertIn("Do not check the artifact root or its .thoughts parent for AGENTS.md", policy)
                    self.assertIn("Do not recursively search parent directory trees", policy)
                    self.assertIn("Run filename discovery in a separate tool result from content reads or searches", policy)
                    self.assertIn("Keep nested tool calls individually auditable", policy)
                    self.assertIn("Read current-run metadata separately from other files", policy)
                    self.assertIn("Do not search unassigned runs/ archives", policy)
                    self.assertIn(policy, runtime.activation_message(packet, {"objective": "Inspect assigned source"}))

    def test_worker_instructions_separate_source_checkout_from_artifact_repository(self):
        worktree = self.root / "linked-worktree"
        worktree.mkdir()
        with patch.object(prepare, "resolve_repository_paths", return_value=(self.root, worktree)):
            run = prepare.prepare_run(worktree, "SEPARATE-1", "techops_issue_remediation", None, False,
                                      input_manifest=self.root / "inputs.json")
        packets = json.loads(Path(run["activation_packet_bundle"]["path"]).read_text())["packets"]
        for packet in packets.values():
            instructions = packet["repository_instructions"]
            self.assertIn(f"Use {worktree} as the source checkout", instructions)
            self.assertIn(f"Use {self.root / '.thoughts' / 'SEPARATE-1' / 'run'} for current-run workflow artifacts", instructions)
            self.assertIn("do not use it as the source checkout when paths differ", instructions)

        for index, playbook in enumerate(("feature_delivery", "techops_issue_remediation", "sentry_issue_remediation")):
            run = prepare.prepare_run(self.root, f"IDENTITY-{index}", playbook, None, False,
                                      input_manifest=self.root / "inputs.json")
            packets = json.loads(Path(run["activation_packet_bundle"]["path"]).read_text())["packets"]
            for agent, packet in packets.items():
                with self.subTest(playbook=playbook, agent=agent):
                    message = runtime.activation_message(packet, {"objective": "Inspect assigned inputs"})
                    self.assertIn("Do not send a post-spawn message solely to supply that handle", message)
                    self.assertIn("A missing worker-authored handle is not a correction condition", message)
                    self.assertIn("explicit Sentry Fix Design handle-delivery protocol", message)
                    self.assertIn("Every later message remains a dispatch requiring fresh consumption evidence", message)

    def test_dependency_analyst_receives_planning_readiness_guidance(self):
        for index, playbook in enumerate(("feature_delivery", "techops_issue_remediation")):
            run = prepare.prepare_run(self.root, f"READINESS-{index}", playbook, None, False,
                                      input_manifest=self.root / "inputs.json")
            packets = json.loads(Path(run["activation_packet_bundle"]["path"]).read_text())["packets"]
            instructions = packets["dependency_analyst"]["developer_instructions"]
            self.assertIn("do not mark the analysis blocked solely because that work remains", instructions)
            self.assertIn("If a missing path could change scope or safety", instructions)

    def test_planning_documenter_receives_auditable_artifact_write_policy(self):
        packet = json.loads(Path(self.bundle["path"]).read_text())["packets"]["documenter"]
        message = runtime.activation_message(packet, {"objective": "Write the assigned planning artifacts"})
        self.assertIn("For planning artifact writes, use apply_patch only", message)
        self.assertIn("Do not use embedded Python or shell file writes", message)
        self.assertIn("review_evidence.py --draft-plan", message)
        self.assertIn("review_evidence.py --plan", message)
        self.assertIn("review_evidence.py --packet", message)
        self.assertIn("append your own populated `handoff` row to both", message)
        self.assertIn("selected playbook, closest alternative, and rationale", message)
        self.assertIn("check the packet's recovered work-item title", message)
        self.assertIn("register it in", message)
        self.assertIn("link it in the final handoff", message)
        techops = prepare.prepare_run(self.root, "TECHOPS-1", "techops_issue_remediation", None, False,
                                     input_manifest=self.root / "inputs.json")
        packet = json.loads(Path(techops["activation_packet_bundle"]["path"]).read_text())["packets"]["documenter"]
        message = runtime.activation_message(packet, {"objective": "Write the assigned planning artifacts"})
        self.assertIn("review_evidence.py --plan", message)
        self.assertIn("review_evidence.py --draft-plan", message)

    def test_launcher_command_creates_a_complete_guarded_dispatch(self):
        launcher = (prepare.ROOT / "skills/run/SKILL.md").read_text()
        example = launcher.split("python3 <worker_runtime_guard> ", 1)[1].split("```", 1)[0]
        assignment = self.artifacts / "assignment.json"
        assignment.write_text(json.dumps({"objective": "Inspect the assigned scope"}))
        values = {"<bundle-path>": self.bundle["path"], "<manifest-bundle-hash>": self.bundle["sha256"],
                  "<bound-role>": "current_state_investigator", "<assignment.json>": assignment,
                  "<artifact-root>/activation_<role>_<attempt>.txt": self.artifacts / "activation_context_1.txt"}
        args = shlex.split(example.replace("\\\n", " "))
        result = self.command(*(values.get(arg, arg) for arg in args))
        self.assertEqual(result.returncode, 0, result.stderr + result.stdout)
        self.assertTrue(Path(json.loads(result.stdout)["dispatch_file"]).is_file())

    def test_missing_instruction_input_is_rejected_before_dispatch(self):
        instructions = self.root / "AGENTS.md"
        source = self.root / "assignment.json"
        source.write_text(json.dumps({"objective": "Inspect current inputs", "input_paths": [str(instructions)]}))
        dispatch = self.artifacts / "activation_context.txt"
        args = ("--activation-packet-bundle", self.bundle["path"], "--expected-agent", "current_state_investigator",
                "--expected-bundle-sha256", self.bundle["sha256"], "--assignment", source, "--dispatch-file", dispatch)
        rejected = self.command(*args)
        self.assertEqual(rejected.returncode, 2, rejected.stdout + rejected.stderr)
        self.assertIn("assigned_instruction_file_missing", rejected.stdout)
        self.assertFalse(dispatch.exists())
        instructions.write_text("# Local instructions\n")
        self.assertEqual(self.command(*args).returncode, 0)

    def test_activation_keeps_coordinator_runtime_files_out_of_assignments(self):
        assignment = self.root / "assignment.json"
        dispatch = self.artifacts / "activation_context.txt"
        args = ("--activation-packet-bundle", self.bundle["path"], "--expected-agent", "current_state_investigator",
                "--expected-bundle-sha256", self.bundle["sha256"], "--assignment", assignment, "--dispatch-file", dispatch)
        for path in (self.artifacts / "role_bindings.json",
                     (self.artifacts / "runtime_dispatches.json").relative_to(self.root.resolve())):
            with self.subTest(path=path):
                assignment.write_text(json.dumps({"objective": "Inspect current evidence", "input_paths": [str(path)]}))
                result = self.command(*args)
                self.assertIn("coordinator_runtime_metadata_is_not_worker_input", result.stdout)
                self.assertEqual(result.returncode, 2)
                self.assertFalse(dispatch.exists())

    def test_compact_message_preserves_the_complete_hashed_contract(self):
        assignment = {"objective": "Reverify supplied findings only", "input_paths": []}
        source = self.root / "assignment.json"
        source.write_text(json.dumps(assignment))
        dispatch = self.artifacts / "activation_context_1.txt"
        args = ["--activation-packet-bundle", self.bundle["path"], "--expected-agent", "current_state_investigator",
                "--expected-bundle-sha256", self.bundle["sha256"], "--assignment", source, "--dispatch-file", dispatch]
        result = self.command(*args)
        self.assertEqual(result.returncode, 0, result.stdout + result.stderr)
        receipt = json.loads(result.stdout)
        self.assertLess(len(receipt["activation_message"]), len(dispatch.read_text()))
        packet = json.loads(Path(self.bundle["path"]).read_text())["packets"]["current_state_investigator"]
        self.assertEqual(receipt["launch_arguments"], {
            "fork_turns": "none", "model": packet["model"], "reasoning_effort": packet["effort"],
        })
        self.assertEqual(dispatch.read_text(), runtime.activation_message(packet, assignment))
        self.assertIn("A parent or another worker reading a file does not deliver its contents to this worker", dispatch.read_text())
        delivered = json.loads(dispatch.read_text().splitlines()[1])
        guidance = " ".join(delivered["developer_instructions"].split())
        self.assertIn("Defer local AGENTS.md discovery", guidance)
        self.assertIn("does not require reading guidance for every listed project", guidance)
        self.assertIn("During a correction in this same worker, reuse complete instructions still in context", guidance)
        self.assertEqual(receipt["dispatch_file_sha256"], hashlib.sha256(dispatch.read_bytes()).hexdigest())
        self.assertIn(receipt["dispatch_file_sha256"], receipt["activation_message"])
        self.assertIn(packet["run_id"], receipt["activation_message"])
        self.assertIn("this bootstrap is self-contained", receipt["activation_message"])
        self.assertLess(receipt["activation_message"].index("Use only this chat and current-run artifacts"),
                        receipt["activation_message"].index(packet["run_id"]))
        outbound = self.root / "outbound.txt"
        outbound.write_text(receipt["activation_message"])
        self.assertEqual(self.command(*args, "--activation-message", outbound).returncode, 0)
        outbound.write_text("Shortened dispatch")
        rejected = self.command(*args, "--activation-message", outbound)
        self.assertEqual(rejected.returncode, 2)
        self.assertIn("activation_message_mismatch", rejected.stdout)
        before = dispatch.read_bytes()
        source.write_text(json.dumps({"objective": "Different assignment"}))
        self.assertEqual(self.command(*args).returncode, 2)
        self.assertEqual(dispatch.read_bytes(), before)

    def test_dispatch_file_cannot_escape_the_active_root(self):
        packet = json.loads(Path(self.bundle["path"]).read_text())["packets"]["current_state_investigator"]
        with self.assertRaisesRegex(ValueError, "outside_current_run"):
            runtime.dispatch_message(packet, "Full instructions", self.root / "outside.txt")
        self.assertFalse((self.root / "outside.txt").exists())

    def test_documenter_recovery_snapshot_is_bound_to_guarded_dispatch(self):
        packet = json.loads(Path(self.bundle["path"]).read_text())["packets"]["documenter"]
        dispatch = self.artifacts / "handoff.txt"
        original = Path(packet["finalization_packet"]).read_bytes()
        digest = hashlib.sha256(original).hexdigest()
        message = runtime.activation_message(packet, {"objective": "Prepare handoff"}, packet_snapshot_hash=digest)
        runtime.dispatch_message(packet, message, dispatch, packet_snapshot_hash=digest)
        trace = self.artifacts / "handoff_trace.json"
        trace.write_text(json.dumps({"run_id": packet["run_id"], "spawn": {
            "dispatch_file": str(dispatch), "dispatch_file_sha256": hashlib.sha256(dispatch.read_bytes()).hexdigest()}}))
        snapshot = runtime._documenter_recovery_snapshot(self.artifacts, trace)
        self.assertEqual(snapshot.read_bytes(), original)
        Path(packet["finalization_packet"]).write_text('{"untrusted": true}')
        self.assertEqual(snapshot.read_bytes(), original)
        snapshot.write_text('{"changed": true}')
        with self.assertRaisesRegex(ValueError, "snapshot_invalid"):
            runtime._documenter_recovery_snapshot(self.artifacts, trace)
        snapshot.write_bytes(original)
        receipts_path = self.artifacts / "activation_receipts.json"
        receipts = json.loads(receipts_path.read_text())
        receipts[dispatch.name]["packet_snapshot_sha256"] = "0" * 64
        receipts_path.write_text(json.dumps(receipts))
        with self.assertRaisesRegex(ValueError, "snapshot_invalid"):
            runtime._documenter_recovery_snapshot(self.artifacts, trace)
        receipts[dispatch.name]["packet_snapshot_sha256"] = digest
        receipts_path.write_text(json.dumps(receipts))
        dispatch.write_text("different instructions")
        with self.assertRaisesRegex(ValueError, "dispatch_mismatch"):
            runtime._documenter_recovery_snapshot(self.artifacts, trace)

    def test_documenter_snapshot_recovery_requires_unique_attempted_guarded_dispatch(self):
        packet = json.loads(Path(self.bundle["path"]).read_text())["packets"]["documenter"]
        dispatch = self.artifacts / "handoff_attempt.txt"
        original = Path(packet["finalization_packet"]).read_bytes()
        digest = hashlib.sha256(original).hexdigest()
        message = runtime.activation_message(packet, {"objective": "Prepare handoff"}, packet_snapshot_hash=digest)
        runtime.dispatch_message(packet, message, dispatch, packet_snapshot_hash=digest)
        trace = self.artifacts / "handoff_attempt_trace.json"
        row = {"type": "function_call", "name": "exec_command", "call_id": "first",
               "arguments": {"cmd": "cat " + str(dispatch)}}
        output = {"type": "function_call_output", "call_id": "first", "output": message[:300]}
        data = {"run_id": packet["run_id"], "spawn": {"agent": "documenter"}, "tool_trace": [row, output]}
        trace.write_text(json.dumps(data))
        self.assertEqual(runtime._documenter_recovery_snapshot(self.artifacts, trace).read_bytes(), original)
        for invalid in ([row], [row, {**output, "output": "unrelated"}],
                        [row, {**output, "call_id": "other"}]):
            data["tool_trace"] = invalid
            trace.write_text(json.dumps(data))
            with self.assertRaisesRegex(ValueError, "dispatch_unresolved"):
                runtime._documenter_recovery_snapshot(self.artifacts, trace)
        data["tool_trace"] = []
        trace.write_text(json.dumps(data))
        with self.assertRaisesRegex(ValueError, "dispatch_unresolved"):
            runtime._documenter_recovery_snapshot(self.artifacts, trace)
        relative = dispatch.relative_to(self.root.resolve())
        checksum = hashlib.sha256(dispatch.read_bytes()).hexdigest()
        hashed_read = f"shasum -a 256 {relative} && cat {relative}"
        for command, printed_digest, expected in (
                (hashed_read, checksum, True),
                (hashed_read, "0" * 64, False),
                (hashed_read + " && touch unexpected", checksum, False)):
            read = {**row, "arguments": {"cmd": command, "workdir": str(self.root)}}
            captured = {**output, "output": json.dumps({"output": f"{printed_digest}  {relative}\n"})}
            data["tool_trace"] = [read, captured]
            trace.write_text(json.dumps(data))
            with self.subTest(command=command, valid_digest=printed_digest == checksum):
                if expected:
                    self.assertEqual(runtime._documenter_recovery_snapshot(self.artifacts, trace).read_bytes(), original)
                    self.assertEqual(runtime.observed_dispatch_binding(data, self.artifacts), {})
                else:
                    with self.assertRaisesRegex(ValueError, "dispatch_unresolved"):
                        runtime._documenter_recovery_snapshot(self.artifacts, trace)
        second = self.artifacts / "handoff && other.txt"
        runtime.dispatch_message(packet, message, second, packet_snapshot_hash=digest)
        data["tool_trace"] = [row, output, {"type": "function_call", "name": "exec_command", "call_id": "second",
                                    "arguments": {"cmd": "cat " + shlex.quote(str(second))}},
                              {"type": "function_call_output", "call_id": "second", "output": message[:300]}]
        trace.write_text(json.dumps(data))
        with self.assertRaisesRegex(ValueError, "dispatch_unresolved"):
            runtime._documenter_recovery_snapshot(self.artifacts, trace)
        data["tool_trace"] = [row, output]
        trace.write_text(json.dumps(data))
        receipts_path = self.artifacts / "activation_receipts.json"
        receipts = json.loads(receipts_path.read_text())
        receipts[second.name]["packet_snapshot_sha256"] = "0" * 64
        receipts_path.write_text(json.dumps(receipts))
        with self.assertRaisesRegex(ValueError, "dispatch_unresolved"):
            runtime._documenter_recovery_snapshot(self.artifacts, trace)
        receipts[second.name]["packet_snapshot_sha256"] = digest
        receipts_path.write_text(json.dumps(receipts))
        dispatch.write_text("tampered")
        with self.assertRaisesRegex(ValueError, "dispatch_unresolved"):
            runtime._documenter_recovery_snapshot(self.artifacts, trace)

    def instruction_trace(self, locator=ARCHIVE, authorization=None, objective="Verify current source findings",
                          binding_evidence=None):
        bundle_path = Path(self.bundle["path"])
        bundle = json.loads(bundle_path.read_text())
        packet = bundle["packets"]["current_state_investigator"]
        if authorization:
            packet["run_input_manifest"]["inputs"].append(authorization)
        packet["run_input_manifest"]["inputs"].append({
            "Input ID": "REC-001", "Source or path": locator,
            "Expected use": "Preserve previous records without reading them"})
        bundle_path.write_text(json.dumps(bundle))
        digest = hashlib.sha256(bundle_path.read_bytes()).hexdigest()
        bindings_path = self.artifacts / "role_bindings.json"
        bindings = json.loads(bindings_path.read_text())
        bindings["activation_packet_bundle"]["sha256"] = digest
        bindings_path.write_text(json.dumps(bindings))
        assignment = self.root / "assignment.json"
        assignment.write_text(json.dumps({"objective": objective}))
        self.dispatch_number += 1
        dispatch = self.artifacts / f"activation_context_{self.dispatch_number}.txt"
        result = self.command("--activation-packet-bundle", bundle_path,
                              "--expected-agent", "current_state_investigator",
                              "--expected-bundle-sha256", digest, "--assignment", assignment,
                              "--dispatch-file", dispatch)
        self.assertEqual(result.returncode, 0, result.stdout + result.stderr)
        receipt = json.loads(result.stdout)
        ledger = {"thread_mappings": {HANDLE: CHILD}, "events": [
            {"Provider handle": HANDLE, "Last dispatch at": DISPATCH, "Operation": "spawn_agent",
             "Launch": {"fork_turns": "none", "model": packet["model"], "reasoning_effort": packet["effort"]}}]}
        observation = {"Provider handle": HANDLE, "Thread ID": CHILD, "Provider status": "completed",
            "Last dispatch at": DISPATCH, "Observed at": "2026-10-12T20:02:00Z", "Status source": "read_thread",
            "Latest turn started at": "2026-10-12T20:01:02Z", "Latest turn completed at": "2026-10-12T20:01:03Z",
            "Latest turn status": "completed", "Thread status": "idle"}
        if binding_evidence is not None:
            observation["Binding evidence"] = binding_evidence
        source = self.root / "child.jsonl"
        rows = [{"timestamp": DISPATCH, "type": "session_meta", "payload": {"id": CHILD}},
            {"timestamp": "2026-10-12T20:01:00Z", "type": "response_item", "payload": {
                "type": "custom_tool_call", "name": "exec", "call_id": "read-contract",
                "input": f'const r = await tools.exec_command({{cmd:"cat {dispatch}"}}); text(r.output);'}},
            {"timestamp": "2026-10-12T20:01:01Z", "type": "response_item", "payload": {
                "type": "custom_tool_call_output", "call_id": "read-contract",
                "output": [{"type": "input_text", "text": dispatch.read_text()}]}}]
        contract = packet.get("worker_contract", {})
        if contract.get("result_hash_required"):
            fields = json.loads((prepare.ROOT / "templates/finalization_packet.json").read_text())["worker_results"][0]
            result = {"run_id": packet["run_id"], "worker_result": {
                **dict.fromkeys(fields, "Synthetic evidence blocker"),
                "Worker": "feature-context", "Outcome": "blocked"},
                "evidence": [], "claims": [], "decisions": [], "actions": []}
            if contract.get("planning_disposition_required"):
                result.update(plan_readiness="awaiting_input", implementation_plan_action="omit")
            response = {"output": "Synthetic worker response.", "result": result}
            if contract.get("asset_inventory"):
                response["asset_manifest"] = {}
            rows.extend([
                {"timestamp": "2026-10-12T20:01:02Z", "type": "turn_context", "payload": {
                    "turn_id": "00000000-0000-0000-0000-000000000004", "model": packet["model"],
                    "effort": packet["effort"]}},
                {"timestamp": "2026-10-12T20:01:03Z", "type": "response_item", "payload": {
                    "type": "message", "role": "assistant", "phase": "final_answer",
                    "content": [{"type": "output_text", "text": json.dumps(response)}]}}])
        source.write_text("\n".join(json.dumps(row) for row in rows) + "\n")
        return export_worker_trace(ledger, source, "current_state_investigator", observation,
                                   run_id=packet["run_id"], artifact_root=self.artifacts)

    def test_acknowledgment_continuation_reuses_only_the_same_verified_binding(self):
        trace = self.instruction_trace()
        dispatch = Path(trace["spawn"]["dispatch_file"])
        bindings = json.loads((self.artifacts / "role_bindings.json").read_text())
        args = ("--activation-packet-bundle", self.bundle["path"], "--expected-agent", "current_state_investigator",
                "--expected-bundle-sha256", bindings["activation_packet_bundle"]["sha256"],
                "--assignment", self.root / "assignment.json", "--dispatch-file", dispatch)
        retry = self.command(*args)
        self.assertEqual(retry.returncode, 0, retry.stdout + retry.stderr)
        self.assertIn("same file and SHA256", json.loads(retry.stdout)["activation_message"])
        self.assertEqual(runtime.observed_dispatch_binding(trace, self.artifacts)["dispatch_file"], str(dispatch))
        trace["tool_trace"] = []
        self.assertEqual(runtime.observed_dispatch_binding(trace, self.artifacts), {})
        changed = json.loads((self.root / "assignment.json").read_text())
        changed["objective"] = "A different assignment"
        (self.root / "assignment.json").write_text(json.dumps(changed))
        self.assertIn("activation_dispatch_receipt_conflict", self.command(*args).stdout)

    def test_opaque_launch_requires_complete_read_and_does_not_override_proven_mismatch(self):
        trace = self.instruction_trace()
        self.assertEqual(trace["audit"]["status"], "passed")
        self.assertEqual(trace["spawn"]["dispatch_proof_source"], "provider_instruction_read")
        self.assertEqual(runtime.trace_errors(trace, require_freshness=True), [])
        incomplete = json.loads(json.dumps(trace))
        incomplete["tool_trace"] = [row for row in incomplete["tool_trace"]
                                    if not (row.get("type") == "custom_tool_call_output"
                                            and row.get("call_id") == "read-contract")]
        self.assertIn("provider_binding_not_delivered", runtime.trace_errors(incomplete, require_freshness=True))
        mismatch = self.instruction_trace(binding_evidence={"activation_message_conformance": "failed",
            "expected_message_sha256": hashlib.sha256(b"Expected message").hexdigest(),
            "observed_message_sha256": hashlib.sha256(b"Different observed message").hexdigest()})
        self.assertEqual(mismatch["audit"]["status"], "rejected")
        self.assertIn("activation_message_mismatch", mismatch["audit"]["errors"])

    def test_corrected_trace_requires_the_authorized_dispatch_read(self):
        original = self.instruction_trace()
        corrected = self.instruction_trace(objective="Correct the earlier finding")
        role = "current_state_investigator"
        packet_path = self.artifacts / "finalization_packet.json"
        packet = json.loads(packet_path.read_text())
        packet["activation_repairs"] = {role: {
            "Last dispatch at": "2026-10-12T19:59:00Z",
            "Corrected dispatch SHA256": corrected["spawn"]["dispatch_file_sha256"],
        }}
        packet_path.write_text(json.dumps(packet))
        self.assertEqual(runtime.observed_dispatch_binding(original, self.artifacts), {})
        self.assertIn("provider_binding_not_delivered", runtime.trace_errors(original, require_freshness=True))
        self.assertEqual(runtime.observed_dispatch_binding(corrected, self.artifacts)["dispatch_file"],
                         corrected["spawn"]["dispatch_file"])
        self.assertEqual(runtime.trace_errors(corrected, require_freshness=True), [])
        original["last_dispatch_at"] = packet["activation_repairs"][role]["Last dispatch at"]
        self.assertEqual(runtime.observed_dispatch_binding(original, self.artifacts)["dispatch_file"],
                         original["spawn"]["dispatch_file"])

    def test_bootstrap_prescribes_a_separate_literal_instruction_read(self):
        path = self.artifacts / "activation instructions.txt"
        notice = runtime.dispatch_notice({"required_prefix": "Coordinator initialization: complete",
            "agent": "current_state_investigator", "model": "model", "effort": "high", "run_id": "ITEM-1"},
            "instructions", path)
        command = notice.split("Read it with this separate literal command: ", 1)[1].split("\n", 1)[0]
        self.assertEqual(runtime_checks._read_targets(command), [str(path.resolve())])
        self.assertIn("Use only this chat and current-run artifacts", notice)
        self.assertNotIn("Follow higher-priority host memory instructions", notice)
        self.assertIn("Do not search the artifact directory", notice)
        self.assertIn("Use separate tool calls for verification and the complete instruction read", notice)
        self.assertIn("max_output_tokens to at least 12; truncated output is not delivery", notice)
        large = runtime.dispatch_notice({"required_prefix": "Coordinator initialization: complete",
            "agent": "current_state_investigator", "model": "model", "effort": "high", "run_id": "ITEM-1"},
            "x" * 13001, path)
        self.assertIn("Read all 13001 characters", large)
        self.assertIn("end the last slice at the stated length", large)
        initial_command = large.split("Start with this command:\n", 1)[1].splitlines()[0]
        self.assertEqual(shlex.split(initial_command)[:2], ["python3", "-c"])
        self.assertIn("one literal command per tool call", large)
        self.assertEqual(large.count(".read()["), 1)
        commands = [initial_command, initial_command.replace("[0:6000]", "[6000:12000]"),
                    initial_command.replace("[0:6000]", "[12000:13001]")]
        self.assertEqual([runtime_checks._dispatch_segment(command)[1:] for command in commands],
                         [(0, 6000), (6000, 12000), (12000, 13001)])
        self.assertTrue(all(runtime_checks._read_targets(command) == [str(path.resolve())] for command in commands))
        self.assertTrue(all("'\"'\"'" not in command for command in commands))
        path.write_text("x" * 13001)
        actual = "".join(subprocess.run(shlex.split(command), check=True, capture_output=True, text=True).stdout
                         for command in commands)
        self.assertEqual(actual, path.read_text())
        forged = shlex.split(commands[0])
        forged[0] = "/tmp/python3"
        self.assertIsNone(runtime_checks._dispatch_segment(shlex.join(forged)))

    def test_live_opaque_dispatch_requires_paired_instruction_read_before_inventory(self):
        trace = self.instruction_trace()
        role = "current_state_investigator"
        event = {"Thread ID": CHILD, "Last dispatch at": DISPATCH}
        sessions = self.root / "codex" / "sessions"
        sessions.mkdir(parents=True)
        source = sessions / ("rollout-" + CHILD + ".jsonl")
        rows = [{"timestamp": DISPATCH, "type": "session_meta", "payload": {"id": CHILD}},
                {"timestamp": "2026-10-12T20:01:00Z", "type": "response_item", "payload": trace["tool_trace"][0]},
                {"timestamp": "2026-10-12T20:01:01Z", "type": "response_item", "payload": trace["tool_trace"][1]}]
        def write_rows():
            source.write_text("\n".join(json.dumps(row) for row in rows) + "\n")
        write_rows()
        with patch.dict(os.environ, {"CODEX_HOME": str(sessions.parent)}):
            proof = runtime_checks.live_dispatch_binding(event, role, self.artifacts, trace["run_id"],
                                                         "2026-10-12T20:02:00Z")
            self.assertEqual(proof.get("dispatch_file"), trace["spawn"]["dispatch_file"])
            self.assertEqual(runtime_checks.live_dispatch_binding(event, role, self.artifacts, trace["run_id"],
                                                                 "2026-10-12T20:01:00Z"), {})
            self.assertEqual(runtime_checks.live_dispatch_binding(event, "reviewer", self.artifacts, trace["run_id"],
                                                                 "2026-10-12T20:02:00Z"), {})
            rows[2]["payload"] = {**rows[2]["payload"], "output": "truncated"}
            write_rows()
            self.assertEqual(runtime_checks.live_dispatch_binding(event, role, self.artifacts, trace["run_id"],
                                                                 "2026-10-12T20:02:00Z"), {})

    def test_full_dispatch_read_followed_by_checksum_authenticates_delivery(self):
        trace = self.instruction_trace()
        path = trace["spawn"]["dispatch_file"]
        trace["tool_trace"][0]["input"] = 'text(await tools.exec_command(' + json.dumps({
            "cmd": f"cat {path}; shasum -a 256 {path}"}) + '));'
        self.assertEqual(runtime.observed_dispatch_binding(trace, self.artifacts)["dispatch_file"], path)
        trace["tool_trace"][0]["input"] = trace["tool_trace"][0]["input"].replace("; shasum", " && shasum")
        self.assertEqual(runtime.observed_dispatch_binding(trace, self.artifacts)["dispatch_file"], path)
        trace["tool_trace"][1]["output"][0]["text"] = "Truncated output"
        self.assertEqual(runtime.observed_dispatch_binding(trace, self.artifacts), {})
        self.assertEqual(runtime._read_targets(f"cat {path}; shasum -a 256 other.txt"), [])
        self.assertEqual(runtime._read_targets(f"cat {path}; shasum -a 256 {path}; cat {ARCHIVE}"), [])

    def test_complete_chunked_dispatch_is_authenticated_without_exempting_extra_output(self):
        trace = self.instruction_trace()
        path = trace["spawn"]["dispatch_file"]
        content = Path(path).read_text()
        command = (f"python3 - <<'PY'\np={path!r}\ns=open(p).read()\n"
                   "for i in range(0,len(s),9000): print(f'---CHUNK {i}---\\n{s[i:i+9000]}')\nPY")
        trace["tool_trace"][0]["input"] = 'text(await tools.exec_command(' + json.dumps({"cmd": command}) + '));'
        output = "".join(f"---CHUNK {i}---\n{content[i:i+9000]}\n" for i in range(0, len(content), 9000))
        trace["tool_trace"][1]["output"][0]["text"] = output
        self.assertEqual(runtime.observed_dispatch_binding(trace, self.artifacts)["dispatch_file"], path)
        self.assertEqual(runtime.context_trace_errors(trace), [])
        trace["tool_trace"][1]["output"][0]["text"] = output + "\n" + ARCHIVE
        self.assertIn("forbidden_context_reference:archived_artifact", runtime.context_trace_errors(trace))
        for invalid in (output[:-20], output.replace("---CHUNK 9000---", "---CHUNK 9001---")):
            trace["tool_trace"][1]["output"][0]["text"] = invalid
            self.assertEqual(runtime.observed_dispatch_binding(trace, self.artifacts), {})
        trace["tool_trace"][1]["output"][0]["text"] = output
        trace["tool_trace"][1]["call_id"] = "wrong-call"
        self.assertEqual(runtime.observed_dispatch_binding(trace, self.artifacts), {})
        self.assertEqual(runtime._read_targets(command.replace("range(0,", "range(1,")), [])
        self.assertEqual(runtime._read_targets(command.replace("9000]}')", "9000]}'); print(open('extra').read())")), [])

    def test_separate_dispatch_segments_require_complete_ordered_paired_outputs(self):
        trace = self.instruction_trace(objective="Verify current source findings. " + " Additional context." * 500)
        path = trace["spawn"]["dispatch_file"]
        content = Path(path).read_text()
        rows = []
        segment_size = 6875
        self.assertGreater(len(content), segment_size)
        for index, start in enumerate(range(0, len(content), segment_size)):
            end = min(start + segment_size, len(content))
            code = f"print(open({path!r}).read()[{start}:{end}],end='')"
            command = shlex.join(["python3", "-c", code])
            call = f"part-{index}"
            rows.extend([{"type": "custom_tool_call", "name": "exec", "call_id": call,
                          "input": 'text(await tools.exec_command(' + json.dumps({"cmd": command}) + '));'},
                         {"type": "custom_tool_call_output", "call_id": call,
                          "output": [{"type": "input_text", "text": content[start:end]}]}])
        last = len(rows) // 2 - 1
        start = last * segment_size
        code = f"from pathlib import Path; s=Path({path!r}).read_text(); print(s[{start}:])"
        rows[-2]["input"] = 'text(await tools.exec_command(' + json.dumps({"cmd": shlex.join(["python3", "-c", code])}) + '));'
        rows[-1]["output"][0]["text"] += "\n"
        trace["tool_trace"] = rows
        self.assertEqual(runtime.observed_dispatch_binding(trace, self.artifacts)["dispatch_file"], path)
        self.assertEqual(runtime.context_trace_errors(trace), [])
        sessions = self.root / "codex-segmented" / "sessions"
        sessions.mkdir(parents=True)
        source = sessions / ("rollout-" + CHILD + ".jsonl")
        native_rows = [{"timestamp": DISPATCH, "type": "session_meta", "payload": {"id": CHILD}}]
        native_rows.extend({"timestamp": "2026-10-12T20:01:00Z", "type": "response_item", "payload": row} for row in rows)
        source.write_text("\n".join(json.dumps(row) for row in native_rows) + "\n")
        with patch.dict(os.environ, {"CODEX_HOME": str(sessions.parent)}):
            proof = runtime_checks.live_dispatch_binding({"Thread ID": CHILD, "Last dispatch at": DISPATCH},
                "current_state_investigator", self.artifacts, trace["run_id"], "2026-10-12T20:02:00Z")
            self.assertEqual(proof.get("dispatch_file"), path)
        repeated = json.loads(json.dumps(trace))
        repeated['tool_trace'].extend([{**rows[-2], 'call_id': 'reread'}, {**rows[-1], 'call_id': 'reread'}])
        self.assertEqual(runtime.observed_dispatch_binding(repeated, self.artifacts)['dispatch_file'], path)
        for mutate in ("missing", "reordered", "truncated", "wrong_pair", "duplicate_id"):
            invalid = json.loads(json.dumps(trace))
            if mutate == "missing": invalid["tool_trace"] = invalid["tool_trace"][:-2]
            if mutate == "reordered": invalid["tool_trace"] = invalid["tool_trace"][2:4] + invalid["tool_trace"][:2] + invalid["tool_trace"][4:]
            if mutate == "truncated": invalid["tool_trace"][1]["output"][0]["text"] = "Warning: truncated output"
            if mutate == "wrong_pair": invalid["tool_trace"][1]["call_id"] = "other"
            if mutate == "duplicate_id": invalid["tool_trace"][2]["call_id"] = invalid["tool_trace"][0]["call_id"]
            self.assertEqual(runtime.observed_dispatch_binding(invalid, self.artifacts), {}, mutate)
        trace["tool_trace"][1]["output"][0]["text"] += "\n" + ARCHIVE
        self.assertIn("forbidden_context_reference:archived_artifact", runtime.context_trace_errors(trace))

    def test_repeated_verified_dispatch_slice_does_not_create_a_partial_archive_reference(self):
        trace = self.instruction_trace()
        path = trace["spawn"]["dispatch_file"]
        content = Path(path).read_text()
        marker = ".thoughts/" + self.artifacts.parent.name
        end = content.index(marker) + len(".thoughts/") + 3
        def part(start, stop, call):
            code = f"print(open({path!r}).read()[{start}:{stop}],end='')"
            return [{"type": "custom_tool_call", "name": "exec", "call_id": call,
                     "input": 'text(await tools.exec_command(' + json.dumps({"cmd": shlex.join(["python3", "-c", code])}) + '));'},
                    {"type": "custom_tool_call_output", "call_id": call,
                     "output": [{"type": "input_text", "text": content[start:stop]}]}]
        rows = []
        for index, start in enumerate(range(0, len(content), 6000)):
            rows.extend(part(start, min(start + 6000, len(content)), f"first-{index}"))
        rows.extend(part(max(0, end - 5000), end, "repeat"))
        trace["tool_trace"] = rows
        self.assertEqual(runtime.context_trace_errors(trace, artifact_root=self.artifacts), [])
        trace["tool_trace"][-1]["output"][0]["text"] += "\n" + ARCHIVE
        self.assertIn("forbidden_context_reference:archived_artifact",
                      runtime.context_trace_errors(trace, artifact_root=self.artifacts))

    def test_parallel_slice_reads_require_successful_complete_ordered_results(self):
        trace = self.instruction_trace()
        path = trace['spawn']['dispatch_file']
        content = Path(path).read_text()
        ranges = [[start, min(start + 900, len(content))] for start in range(0, len(content), 900)]
        source = (f'const f={json.dumps(path)}; const results=await Promise.allSettled('
                  f'{json.dumps(ranges)}.map(([a,b])=>tools.exec_command('
                  '{cmd:`python3 -c \'print(open("${f}").read()[${a}:${b}],end="")\'`,'
                  'max_output_tokens:6000})));for(const r of results)text(r)')
        output = [{'type': 'input_text', 'text': json.dumps({'status': 'fulfilled',
                   'value': {'exit_code': 0, 'output': content[start:end]}})} for start, end in ranges]
        trace['tool_trace'] = [
            {'type': 'custom_tool_call', 'name': 'exec', 'call_id': 'batch', 'input': source},
            {'type': 'custom_tool_call_output', 'call_id': 'batch', 'output': output}]
        self.assertEqual(runtime.observed_dispatch_binding(trace, self.artifacts)['dispatch_file'], path)
        self.assertEqual(runtime.context_trace_errors(trace), [])
        sessions = self.root / 'parallel-recovery' / 'sessions'
        sessions.mkdir(parents=True)
        native_rows = [{'timestamp': DISPATCH, 'type': 'session_meta', 'payload': {'id': CHILD}}]
        native_rows.extend({'timestamp': '2026-10-12T20:01:00Z', 'type': 'response_item', 'payload': row}
                           for row in trace['tool_trace'])
        (sessions / ('rollout-' + CHILD + '.jsonl')).write_text(
            '\n'.join(json.dumps(row) for row in native_rows) + '\n')
        with patch.dict(os.environ, {'CODEX_HOME': str(sessions.parent)}):
            recovered = runtime_checks.live_dispatch_binding({'Thread ID': CHILD, 'Last dispatch at': DISPATCH},
                'current_state_investigator', self.artifacts, trace['run_id'], '2026-10-12T20:02:00Z')
            self.assertEqual(recovered['dispatch_file'], path)
        for change in ('missing', 'reordered', 'rejected', 'failed', 'truncated', 'wrong_pair', 'mutable', 'extra'):
            changed = json.loads(json.dumps(trace))
            rows = changed['tool_trace']
            if change == 'missing': rows[1]['output'].pop()
            elif change == 'reordered': rows[1]['output'][:2] = output[1::-1]
            elif change == 'wrong_pair': rows[1]['call_id'] = 'other'
            elif change == 'mutable': rows[0]['input'] = source.replace('const f=', 'let f=')
            elif change == 'extra': rows[0]['input'] += '; await tools.exec_command({cmd:"pwd"})'
            else:
                result = json.loads(rows[1]['output'][0]['text'])
                if change == 'rejected': result['status'] = 'rejected'
                elif change == 'failed': result['value']['exit_code'] = 1
                else: result['value']['output'] = 'Warning: truncated output'
                rows[1]['output'][0]['text'] = json.dumps(result)
            with self.subTest(change=change):
                self.assertEqual(runtime.observed_dispatch_binding(changed, self.artifacts), {})

    def test_literal_command_loop_requires_complete_ordered_instruction_delivery(self):
        trace = self.instruction_trace()
        path = trace["spawn"]["dispatch_file"]
        content = Path(path).read_text()
        commands, output = [], []
        for start in range(0, len(content), 900):
            end = min(start + 900, len(content))
            commands.append(shlex.join(["python3", "-c", f"print(open({path!r}).read()[{start}:{end}],end='')"]))
            output.append({"type": "input_text", "text": content[start:end]})
        source = ("const cmds = " + json.dumps(commands) + ";\nfor (const cmd of cmds) {\n"
                  "const r = await tools.exec_command({cmd,workdir:" + json.dumps(str(self.root)) + "});\n"
                  "text(r.output);\n}\n")
        trace["tool_trace"] = [
            {"type": "custom_tool_call", "name": "exec", "call_id": "loop", "input": source},
            {"type": "custom_tool_call_output", "call_id": "loop", "output": output}]
        self.assertEqual([args["cmd"] for _, args in runtime_checks._tool_operations(trace["tool_trace"][0])], commands)
        self.assertEqual(runtime.observed_dispatch_binding(trace, self.artifacts)["dispatch_file"], path)
        self.assertEqual(runtime.context_trace_errors(trace), [])
        for change in ("missing_output", "reordered_output", "truncated_output", "wrong_pair", "mutable_list",
                       "mutated_command", "shadowed_tool", "extra_operation", "missing_command"):
            changed = json.loads(json.dumps(trace))
            if change == "missing_output": changed["tool_trace"][1]["output"].pop()
            elif change == "reordered_output": changed["tool_trace"][1]["output"][:2] = output[1::-1]
            elif change == "truncated_output": changed["tool_trace"][1]["output"][0]["text"] = "Warning: truncated output"
            elif change == "wrong_pair": changed["tool_trace"][1]["call_id"] = "another"
            elif change == "mutable_list": changed["tool_trace"][0]["input"] = source.replace("const cmds", "let cmds")
            elif change == "mutated_command": changed["tool_trace"][0]["input"] = source.replace("const r =", "cmd = 'other'; const r =")
            elif change == "shadowed_tool": changed["tool_trace"][0]["input"] = source.replace("const cmd of", "const tools of")
            elif change == "extra_operation": changed["tool_trace"][0]["input"] += 'await tools.exec_command({cmd:"cat ' + ARCHIVE + '"});'
            elif change == "missing_command": changed["tool_trace"][0]["input"] = source.replace(json.dumps(commands), json.dumps(commands[1:]))
            with self.subTest(change=change):
                self.assertEqual(runtime.observed_dispatch_binding(changed, self.artifacts), {})
        trace["tool_trace"][1]["output"].append({"type": "input_text", "text": ARCHIVE})
        self.assertIn("forbidden_context_reference:archived_artifact", runtime.context_trace_errors(trace))

    def test_literal_slice_loop_requires_complete_ordered_instruction_delivery(self):
        trace = self.instruction_trace()
        path = trace['spawn']['dispatch_file']
        content = Path(path).read_text()
        ranges = [f'{start}:{min(start + 900, len(content))}' for start in range(0, len(content), 900)]
        source = (f'const chunks={json.dumps(ranges)}; for(const s of chunks){{'
                  f'const r=await tools.exec_command({{cmd:`python3 -c \'print(open("{path}").read()[${{s}}],end="")\'`,'
                  'max_output_tokens:6000});text(r.output)}')
        output = [{'type': 'input_text', 'text': content[int(a):int(b)]}
                  for a, b in (part.split(':') for part in ranges)]
        trace['tool_trace'] = [
            {'type': 'custom_tool_call', 'name': 'exec', 'call_id': 'loop', 'input': source},
            {'type': 'custom_tool_call_output', 'call_id': 'loop', 'output': output}]
        self.assertEqual(runtime.observed_dispatch_binding(trace, self.artifacts)['dispatch_file'], path)
        self.assertEqual(runtime.context_trace_errors(trace), [])
        for change in ('missing', 'reordered', 'truncated', 'wrong_pair', 'mutable', 'extra', 'nonliteral'):
            changed = json.loads(json.dumps(trace))
            if change == 'missing': changed['tool_trace'][1]['output'].pop()
            elif change == 'reordered': changed['tool_trace'][1]['output'][:2] = output[1::-1]
            elif change == 'truncated': changed['tool_trace'][1]['output'][0]['text'] = 'Warning: truncated output'
            elif change == 'wrong_pair': changed['tool_trace'][1]['call_id'] = 'other'
            elif change == 'mutable': changed['tool_trace'][0]['input'] = source.replace('const chunks', 'let chunks')
            elif change == 'extra': changed['tool_trace'][0]['input'] = source + '; await tools.exec_command({cmd:"pwd"})'
            elif change == 'nonliteral': changed['tool_trace'][0]['input'] = source.replace('${s}', '${s + ""}')
            with self.subTest(change=change):
                self.assertEqual(runtime.observed_dispatch_binding(changed, self.artifacts), {})

    def test_sequential_slice_pairs_verify_in_fresh_trace_and_recovered_history(self):
        trace = self.instruction_trace()
        path = trace["spawn"]["dispatch_file"]
        content = Path(path).read_text()
        ranges = [[start, min(start + 900, len(content))] for start in range(0, len(content), 900)]
        source = (f"for (const [a,b] of {json.dumps(ranges)}) "
                  'text((await tools.exec_command({cmd:`python3 -c '
                  f"'print(open({json.dumps(path)}).read()[${{a}}:${{b}}],end=\"\")'"
                  '`,max_output_tokens:6000})).output);')
        trace["tool_trace"] = [
            {"type": "custom_tool_call", "name": "exec", "call_id": "read", "input": source},
            {"type": "custom_tool_call_output", "call_id": "read", "output": [
                {"type": "input_text", "text": content[start:end]} for start, end in ranges]}]
        sessions = self.root / "provider" / "sessions"
        sessions.mkdir(parents=True)
        history = sessions / f"rollout-{CHILD}.jsonl"
        event = {"Thread ID": CHILD, "Last dispatch at": DISPATCH}
        for case in ("complete", "missing", "reordered", "truncated", "wrong_call", "computed_range", "extra_command"):
            with self.subTest(case=case), patch.dict(os.environ, {"CODEX_HOME": str(sessions.parent)}):
                candidate = json.loads(json.dumps(trace))
                call, result = candidate["tool_trace"]
                if case == "missing":
                    result["output"].pop()
                elif case == "reordered":
                    result["output"].reverse()
                elif case == "truncated":
                    result["output"][0]["text"] = "Warning: truncated output"
                elif case == "wrong_call":
                    result["call_id"] = "other"
                elif case == "computed_range":
                    call["input"] = source.replace("${a}", "${a + 1}")
                elif case == "extra_command":
                    call["input"] += 'await tools.exec_command({cmd:"pwd"});'
                history.write_text("\n".join(json.dumps(row) for row in [
                    {"timestamp": DISPATCH, "type": "session_meta", "payload": {"id": CHILD}},
                    *({"timestamp": "2026-10-12T20:01:00Z", "type": "response_item", "payload": row}
                      for row in candidate["tool_trace"]),
                ]) + "\n")
                fresh = runtime.observed_dispatch_binding(candidate, self.artifacts)
                recovered = runtime_checks.live_dispatch_binding(event, "current_state_investigator",
                    self.artifacts, trace["run_id"], "2026-10-12T20:02:00Z")
                self.assertEqual(fresh, recovered)
                self.assertEqual(fresh.get("dispatch_file"), path if case == "complete" else None)

    def test_parallel_literal_command_batch_requires_complete_ordered_output(self):
        trace = self.instruction_trace()
        path = trace["spawn"]["dispatch_file"]
        content = Path(path).read_text()
        commands, output = [], []
        for index, start in enumerate(range(0, len(content), 900)):
            end = min(start + 900, len(content))
            commands.append(shlex.join(["python3", "-c", f"print(open({path!r}).read()[{start}:{end}],end='')"]))
            output.append({"type": "input_text", "text": f"COMMAND {index + 1}\n{content[start:end]}"})
        source = ("const cmds = " + json.dumps(commands) + ";\n"
                  "const rs = await Promise.all(cmds.map(cmd => tools.exec_command({cmd,workdir:"
                  + json.dumps(str(self.root)) + ",max_output_tokens:2500,yield_time_ms:10000})));\n"
                  "for (let i=0;i<rs.length;i++) { text(`COMMAND ${i+1}\\n${rs[i].output}`); }\n")
        trace["tool_trace"] = [
            {"type": "custom_tool_call", "name": "exec", "call_id": "batch", "input": source},
            {"type": "custom_tool_call_output", "call_id": "batch", "output": output}]
        self.assertEqual([args["cmd"] for _, args in runtime_checks._tool_operations(trace["tool_trace"][0])], commands)
        self.assertEqual(runtime.observed_dispatch_binding(trace, self.artifacts)["dispatch_file"], path)
        self.assertEqual(runtime.context_trace_errors(trace), [])
        for change in ("missing", "reordered", "truncated", "wrong_pair", "mutation", "extra", "shadow", "wrong_output"):
            changed = json.loads(json.dumps(trace))
            if change == "missing": changed["tool_trace"][1]["output"].pop()
            elif change == "reordered": changed["tool_trace"][1]["output"][:2] = output[1::-1]
            elif change == "truncated": changed["tool_trace"][1]["output"][0]["text"] = "Warning: truncated output"
            elif change == "wrong_pair": changed["tool_trace"][1]["call_id"] = "other"
            elif change == "mutation": changed["tool_trace"][0]["input"] = source.replace("const rs", "cmds.reverse(); const rs")
            elif change == "extra": changed["tool_trace"][0]["input"] += 'await tools.exec_command({cmd:"cat ' + ARCHIVE + '"});'
            elif change == "shadow": changed["tool_trace"][0]["input"] = source.replace("const cmds", "const Promise").replace("cmds.map", "Promise.map")
            elif change == "wrong_output": changed["tool_trace"][0]["input"] = source.replace("rs[i].output", "rs[0].output")
            with self.subTest(change=change):
                self.assertEqual(runtime.observed_dispatch_binding(changed, self.artifacts), {})
        trace["tool_trace"][1]["output"].append({"type": "input_text", "text": ARCHIVE})
        self.assertIn("forbidden_context_reference:archived_artifact", runtime.context_trace_errors(trace))

    def test_filename_filter_end_anchor_is_not_shell_expansion_or_archive_content(self):
        command = "rg --files -g 'AGENTS.md' -g '*.md' .thoughts/ITEM-1 . | rg '(^|/)(AGENTS\\.md|plan\\.md)$'"
        trace = self.trace(command, ARCHIVE)
        self.assertTrue(runtime._listing_command(command))
        self.assertEqual(runtime.context_trace_errors(trace), [])
        for suffix in ("HOME", "{ROOT}", "(cat secret)", "?"):
            self.assertFalse(runtime._listing_command(command.replace("$", "$" + suffix)))
        for unsafe in ("find . $'-exec' cat secret ';'", "find . $'\\x2dexec' cat secret ';'"):
            self.assertFalse(runtime._listing_command(unsafe))
            self.assertFalse(runtime._listing_command("bash -c " + shlex.quote(unsafe)))
        trace = self.trace(command + "; cat " + ARCHIVE, ARCHIVE)
        self.assertIn("forbidden_context_reference:archived_artifact", runtime.context_trace_errors(trace))

    def test_file_count_and_listing_do_not_count_as_archive_reads(self):
        command = "wc -l -c .thoughts/ITEM-1/activation.txt && rg --files .thoughts/ITEM-1"
        trace = self.trace(command, "3 120 .thoughts/ITEM-1/activation.txt\n" + ARCHIVE)
        self.assertEqual(runtime.context_trace_errors(trace), [])
        trace = self.trace(command + "; cat " + ARCHIVE, ARCHIVE)
        self.assertIn("forbidden_context_reference:archived_artifact", runtime.context_trace_errors(trace))
        self.assertFalse(runtime._listing_command("wc --files0-from=paths && rg --files .thoughts/ITEM-1"))
        self.assertFalse(runtime._listing_command("wc -l -c " + ARCHIVE))

    def test_truncated_current_reads_with_final_listing_are_not_archived_content(self):
        trace = self.instruction_trace()
        source = self.artifacts / "current.json"
        source.write_text('{"current": true}\n')
        command = f"cat {source}; cat {source}; rg --files {self.artifacts}"
        trace["tool_trace"].extend([
            {"type": "custom_tool_call", "call_id": "mixed", "name": "exec",
             "input": 'text(await tools.exec_command(' + json.dumps({"cmd": command}) + '));'},
            {"type": "custom_tool_call_output", "call_id": "mixed", "output":
             "Warning: truncated output\n...\n" + ARCHIVE}])
        self.assertEqual(runtime.context_trace_errors(trace), [])
        trace["tool_trace"][-2]["input"] = trace["tool_trace"][-2]["input"].replace(
            f"cat {source}; rg", f"cat {ARCHIVE}; rg")
        self.assertIn("forbidden_context_reference:archived_artifact", runtime.context_trace_errors(trace))
        self.assertEqual(runtime._read_targets(f"cat {source}; echo hidden; rg --files ."), [])

    def test_planning_does_not_grant_permission_to_execute_product_checks(self):
        trace = self.instruction_trace(objective="Run focused product tests before returning")
        packet_path = Path(self.run["finalization_packet"])
        packet = json.loads(packet_path.read_text())
        packet["identity"]["Lifecycle"] = "planning"
        packet_path.write_text(json.dumps(packet))
        for command, operation in (("bazel test //product:test", "test_run"),
                                   ("bazel build //product:bin", "build_run"),
                                   ("go test ./...", "test_run"), ("npm run build", "build_run"),
                                   ("python3 -m unittest product_tests", "test_run")):
            with self.subTest(command=command):
                current = json.loads(json.dumps(trace))
                current["tool_trace"].append({"tool": "exec_command", "arguments": {"cmd": command}})
                self.assertIn("planning_operation_not_authorized:" + operation, runtime.trace_errors(current))
        malformed = json.loads(json.dumps(trace))
        malformed["tool_trace"].append({"tool": "exec_command", "arguments": {"cmd": None}})
        self.assertIn("planning_command_invalid", runtime.trace_errors(malformed))
        trace["tool_trace"].append({"tool": "exec_command", "arguments": {"cmd": "rg 'bazel test' source.md"}})
        self.assertFalse(any("planning_operation" in error for error in runtime.trace_errors(trace)))

    def test_strict_response_workers_receive_the_enforced_write_boundary(self):
        for playbook in ('feature_delivery', 'techops_issue_remediation'):
            run = prepare.prepare_run(self.root, playbook.upper(), playbook, None, False,
                                      input_manifest=self.root / 'inputs.json')
            packets = json.loads(Path(run['activation_packet_bundle']['path']).read_text())['packets']
            for role, packet in packets.items():
                contract = packet.get('worker_contract') or {}
                if contract.get('result_response') == 'strict_json_final_answer':
                    with self.subTest(playbook=playbook, role=role):
                        self.assertIn('Coordinator publication destinations, not worker write permissions',
                                      contract['result_instructions'])
                        self.assertIn('Do not create unassigned draft files', contract['result_instructions'])
                        self.assertIn('--response-stdin', contract['result_instructions'])
            self.assertNotIn('not worker write permissions',
                             (packets['documenter'].get('worker_contract') or {}).get('result_instructions', ''))

    def test_parallel_rejections_allow_each_verified_correction_but_block_normal_activation(self):
        packet_path = Path(self.run['finalization_packet'])
        packet = json.loads(packet_path.read_text())
        packet['workers'] = [{'Worker': 'feature-context', 'Outcome': 'complete'}]
        packet['worker_results'] = [{'Worker': 'feature-context', 'Outcome': 'complete'}]
        packet_path.write_text(json.dumps(packet))
        manifest = {'schema_version': 1, 'status': 'passed', 'work_item': 'ITEM-1', 'sources': [{
            'source_id': 'SRC-JIRA', 'input_id': 'IN-001', 'kind': 'jira_issue_attachments',
            'locator': 'Jira ITEM-1 attachments', 'requiredness': 'required', 'discovery_status': 'empty',
            'discovery_method': 'Read inventory', 'limitation': 'No attachments', 'asset_ids': [],
            'evidence_refs': ['E-FC-001'], 'remote_link_inventory': {'status': 'empty',
                'method': 'Read remote links', 'locators': []}}], 'assets': [], 'gate': {
            'inventory_complete': True, 'all_assets_accounted_for': True, 'all_available_assets_reviewed': True,
            'all_material_assets_linked': True, 'reviewed_before_plan': True,
            'unresolved_asset_ids': [], 'blocking_source_ids': []}}
        (self.artifacts / 'asset_manifest.json').write_text(json.dumps(manifest))
        receipts = {}
        for role in ('dependency_analyst', 'repository_integrator'):
            _, trace = self.rejected_trace()
            trace['spawn']['agent'] = role
            path = self.artifacts / (role + '_rejected.json')
            path.write_text(json.dumps(trace))
            receipts[role] = {'run_id': trace['run_id'], 'trace': str(path),
                'sha256': hashlib.sha256(path.read_bytes()).hexdigest(),
                'Provider handle': HANDLE, 'Last dispatch at': DISPATCH}
        ledger = self.artifacts / 'runtime_dispatches.json'
        ledger.write_text(json.dumps({'rejected_results': receipts}))
        before = ledger.read_bytes()
        for role, receipt in receipts.items():
            args = ('--activation-packet-bundle', self.bundle['path'], '--expected-agent', role,
                    '--expected-bundle-sha256', self.bundle['sha256'])
            self.assertIn('worker_activation_rejected_result_pending', self.command(*args).stdout)
            assignment = self.artifacts / (role + '_correction.json')
            assignment.write_text(json.dumps({'objective': 'Correct this rejected result only', 'input_paths': []}))
            correction = (*args, '--rejected-trace', receipt['trace'], '--provider-handle', HANDLE,
                          '--last-dispatch-at', DISPATCH, '--provider-status', 'completed', '--assignment', assignment,
                          '--dispatch-file', self.artifacts / (role + '_correction.txt'))
            result = self.command(*correction)
            self.assertEqual(result.returncode, 0, result.stdout + result.stderr)
            self.assertEqual(ledger.read_bytes(), before)
            repeated = self.command(*correction)
            self.assertIn('activation_repair_limit_reached', repeated.stdout)
        blocked = self.command('--activation-packet-bundle', self.bundle['path'], '--expected-agent', 'documenter',
                               '--expected-bundle-sha256', self.bundle['sha256'])
        self.assertIn('worker_activation_rejected_result_pending', blocked.stdout)

    def test_planning_accepts_artifact_tools_and_needed_source_changes(self):
        trace = self.instruction_trace()
        commands = ["mkdir -p " + str(self.artifacts / 'attachments'),
                    "curl --location https://example.invalid/image --output " + str(self.artifacts / 'image.png'),
                    "python3 -c \"from pathlib import Path; Path('" + str(self.artifacts / 'note.txt') + "').write_text('note')\"",
                    "printf change > source.py", "sed -i 's/old/new/' source.py"]
        for command in commands:
            with self.subTest(command=command):
                current = json.loads(json.dumps(trace))
                current['tool_trace'].append({'tool': 'exec_command', 'arguments': {'cmd': command}})
                self.assertEqual(runtime_checks.planning_permission_errors(current), [])
        current['tool_trace'].append({'tool': 'apply_patch', 'arguments': {'patch':
            '*** Begin Patch\n*** Update File: source.py\n@@\n-old\n+new\n*** End Patch'}})
        self.assertEqual(runtime_checks.planning_permission_errors(current), [])

    def test_planning_distinguishes_quoted_script_input_from_executed_commands(self):
        trace = self.instruction_trace()
        row = {'tool': 'exec_command', 'arguments': {}}
        trace['tool_trace'].append(row)
        data = (f"python3 {runtime_checks.ROOT}/scripts/review_evidence.py --plan /dev/stdin <<'PLAN'"
                "\nIt's a plan.\nbazel build //app:bin\nbazel test //app:test\nPLAN")
        row['arguments']['cmd'] = data
        self.assertEqual(runtime_checks.planning_permission_errors(trace), [])
        for command, expected in ((data + '\nbazel build //app:bin', 'build_run'),
                                  (data + '\nbazel test //app:test', 'test_run'),
                                  (data.replace(str(runtime_checks.ROOT), '/untrusted').replace("It's", 'This is'), 'build_run'),
                                  ("bash <<'PLAN'\nbazel test //app:test\nPLAN", 'test_run'),
                                  ("python3 - <<'PLAN'\nbazel test //app:test\nPLAN", 'test_run')):
            with self.subTest(command=command):
                row['arguments']['cmd'] = command
                self.assertIn('planning_operation_not_authorized:' + expected,
                              runtime_checks.planning_permission_errors(trace))

    def test_planning_checks_shell_substitutions_without_treating_literals_as_commands(self):
        trace = self.instruction_trace()
        row = {'tool': 'exec_command', 'arguments': {}}
        trace['tool_trace'].append(row)
        for command, operation in (("echo $(go test ./pkg)", 'test_run'),
                                   ('echo "$(npm run build)"', 'build_run'),
                                   ('echo `bazel test //pkg:test`', 'test_run'),
                                   ('cat <(go test ./pkg)', 'test_run'),
                                   ('echo $(env -u FOO go test ./pkg)', 'test_run'),
                                   ('echo $(command go test ./pkg)', 'test_run'),
                                   ('echo $(FOO=1 go test ./pkg)', 'test_run'),
                                   ("env -S 'go test ./pkg'", 'test_run'),
                                   ("cat <<EOF\nIt's text $(go test ./pkg)\nEOF", 'test_run'),
                                   ("cat <<A <<B\nFirst\nA\nIt's $(go test ./pkg)\nB", 'test_run'),
                                   ("cat <<A <<'B'\nIt's $(go test ./pkg)\nA\nLiteral\nB", 'test_run'),
                                   ("echo $(echo $(go test ./pkg))", 'test_run')):
            with self.subTest(command=command):
                row['arguments']['cmd'] = command
                self.assertIn('planning_operation_not_authorized:' + operation,
                              runtime_checks.planning_permission_errors(trace))
        for command in ("printf '%s' '$(go test ./pkg)'",
                        'echo "$(printf \'%s\' \'$(go test ./pkg)\')"',
                        "cat <<'EOF'\nText $(go test ./pkg)\nEOF",
                        "cat <<A <<'B'\nFirst\nA\nIt's $(go test ./pkg)\nB",
                        "bash -c 'echo ok' <<'EOF'\n$(go test ./pkg)\nEOF",
                        'echo "<(go test ./pkg)"',
                        'command -v go test',
                        'env -0 go test ./pkg',
                        'echo ok # $(go test ./pkg)'):
            with self.subTest(command=command):
                row['arguments']['cmd'] = command
                self.assertEqual(runtime_checks.planning_permission_errors(trace), [])
        row['arguments']['cmd'] = 'echo ' + '$(' * 1100 + 'true' + ')' * 1100
        self.assertIn('planning_command_invalid', runtime_checks.planning_permission_errors(trace))

    def test_read_only_source_baseline_excludes_artifacts_and_survives_continuation(self):
        with tempfile.TemporaryDirectory() as directory:
            repository = Path(directory)
            source = repository / 'source.py'
            source.write_text('original')
            from scripts.review_evidence import source_tree_fingerprint
            with self.assertRaisesRegex(ValueError, 'source_read_only_baseline_unavailable'):
                source_tree_fingerprint(repository)
            for args in (('init', '-q'), ('config', 'user.name', 'Fixture'),
                         ('config', 'user.email', 'fixture@example.invalid'), ('add', 'source.py'),
                         ('commit', '-qm', 'baseline')):
                subprocess.run(['git', '-C', str(repository), *args], check=True, capture_output=True)
            inputs = repository / 'inputs.json'
            inputs.write_text(json.dumps({'inputs': [{'Input ID': 'IN-1', 'Input or artifact': 'Do not change source',
                'Source or path': 'User', 'Authority': 'User', 'Status': 'Approved',
                'Classification': 'execution restriction', 'Denied operations': ['source_write']}]}))
            def prepare_and_audit(continuation):
                run = prepare.prepare_run(repository, 'READONLY-1', 'techops_issue_remediation', None,
                                          continuation, input_manifest=inputs)
                packet = json.loads(Path(run['activation_packet_bundle']['path']).read_text())['packets']['current_state_investigator']
                content = 'Coordinator initialization: complete\n' + json.dumps(packet) + '\n'
                with patch.object(runtime_checks, '_verified_dispatch_content', return_value=content):
                    errors = runtime_checks.planning_permission_errors({'tool_trace': []})
                return run, errors
            run, errors = prepare_and_audit(False)
            self.assertEqual(errors, [])
            artifact = Path(run['artifact_root']) / 'note.txt'
            subprocess.run([sys.executable, '-c', 'from pathlib import Path; Path(' + repr(str(artifact)) +
                            ').write_text("artifact")'], check=True)
            self.assertEqual(prepare_and_audit(True)[1], [])
            source.write_text('changed')
            self.assertIn('planning_source_write_not_authorized', prepare_and_audit(True)[1])

    def test_planning_keeps_assigned_sentry_file_outputs_writable(self):
        run = prepare.prepare_run(self.root, "SENTRY-1", "sentry_issue_remediation", None, False,
                                  input_manifest=self.root / "inputs.json")
        artifact_root = Path(run["artifact_root"])
        bundle = json.loads(Path(run["activation_packet_bundle"]["path"]).read_text())
        role = "sentry_current_state_investigator"
        packet = bundle["packets"][role]
        dispatch = artifact_root / "activation_context_sentry.txt"
        message = runtime.activation_message(packet, {"objective": "Review the assigned current evidence"})
        runtime.dispatch_message(packet, message, dispatch)
        spawn = {"dispatch_file": str(dispatch),
                 "dispatch_file_sha256": hashlib.sha256(dispatch.read_bytes()).hexdigest(),
                 "agent": role, "binding_agent": role}
        output = packet["worker_contract"]["output"]
        trace = {"run_id": packet["run_id"], "spawn": spawn, "tool_trace": [
            {"tool": "apply_patch", "arguments": {"patch":
                "*** Begin Patch\n*** Add File: " + output + "\n+assigned Sentry output\n*** End Patch"}}]}
        self.assertEqual(runtime_checks.planning_permission_errors(trace), [])
        trace["tool_trace"] = [{"tool": "exec_command", "arguments": {
            "cmd": "printf evidence > " + output}}]
        self.assertEqual(runtime_checks.planning_permission_errors(trace), [])

    def test_input_manifest_rejects_malformed_operation_authorizations(self):
        path = self.root / "inputs.json"
        original = json.loads(path.read_text())
        for value in ("test_run", ["unknown_operation"], [False]):
            current = json.loads(json.dumps(original))
            current["inputs"][0]["Authorized operations"] = value
            path.write_text(json.dumps(current))
            with self.assertRaisesRegex(ValueError, "authorized_operations_invalid"):
                prepare.load_manifest(path, explicit=True)
        row = original["inputs"][0]
        row.update({"Classification": "execution authorization", "Authority": "User",
                    "Status": 'Approved; Authorized operations: ["test_run"]'})
        path.write_text(json.dumps(original))
        with self.assertRaisesRegex(ValueError, "authorization_incomplete"):
            prepare.load_manifest(path, explicit=True)
        row.update({"Status": "Approved", "Authorized operations": ["test_run", "build_run"]})
        path.write_text(json.dumps(original))
        self.assertEqual(prepare.load_manifest(path, explicit=True)["inputs"][0]["Authorized operations"],
                         ["test_run", "build_run"])

    def test_explicit_test_permission_does_not_authorize_builds(self):
        authorization = {"Input ID": "AUTH-001", "Classification": "execution authorization",
                         "Authority": "User", "Status": "Approved", "Authorized operations": ["test_run"]}
        trace = self.instruction_trace(authorization=authorization)
        path = Path(self.run["finalization_packet"])
        packet = json.loads(path.read_text()); packet["identity"]["Lifecycle"] = "planning"
        path.write_text(json.dumps(packet))
        trace["tool_trace"].append({"tool": "exec_command", "arguments": {"cmd": "bazel test //product:test"}})
        self.assertFalse(any("planning_operation" in error for error in runtime.trace_errors(trace)))
        trace["tool_trace"][-1]["arguments"]["cmd"] = "bazel build //product:bin"
        self.assertIn("planning_operation_not_authorized:build_run", runtime.trace_errors(trace))

    def test_prepared_dispatch_export_and_audit_allow_preservation_metadata(self):
        trace = self.instruction_trace()
        self.assertEqual(trace["audit"], {"status": "passed", "errors": []})
        self.assertEqual(runtime.trace_errors(trace, require_freshness=True), [])
        trace["tool_trace"][1]["output"][0]["text"] = "provider warning\n" + trace["tool_trace"][1]["output"][0]["text"]
        self.assertEqual(runtime.context_trace_errors(trace), [])
        trace["tool_trace"][1]["output"][0]["text"] += "\ncat " + ARCHIVE
        self.assertIn("forbidden_context_reference:archived_artifact", runtime.context_trace_errors(trace))
        trace = self.instruction_trace()
        for operation in (f"cat {ARCHIVE}", f"*** Add File: {ARCHIVE}", f"*** Delete File: {ARCHIVE}"):
            with self.subTest(operation=operation):
                changed = json.loads(json.dumps(trace))
                changed["tool_trace"].append({"type": "custom_tool_call", "input": operation})
                self.assertIn("forbidden_context_reference:archived_artifact", runtime.context_trace_errors(changed))

    def test_verified_instruction_output_never_exempts_memory_references(self):
        trace = self.instruction_trace(ARCHIVE + " /Users/example/.codex/memories/notes.md")
        self.assertIn("forbidden_context_reference:memory_directory", trace["audit"]["errors"])

    def test_dispatch_metadata_exception_requires_exact_current_proof(self):
        trace = self.instruction_trace()
        for change in ("hash", "run", "content", "input", "extra-output", "bundle"):
            with self.subTest(change=change):
                changed = json.loads(json.dumps(trace))
                if change == "hash":
                    changed["spawn"]["dispatch_file_sha256"] = "0" * 64
                elif change == "run":
                    changed["run_id"] = "prior-run"
                elif change == "content":
                    changed["tool_trace"][1]["output"][0]["text"] = changed["tool_trace"][1]["output"][0]["text"].replace(
                        "Coordinator initialization: complete", "Coordinator initialization: altered", 1)
                elif change == "input":
                    changed["tool_trace"][0]["input"] = changed["tool_trace"][1]["output"][0]["text"]
                elif change == "extra-output":
                    changed["tool_trace"].append({"output": ARCHIVE})
                else:
                    Path(self.bundle["path"]).write_text("{}")
                self.assertIn("forbidden_context_reference:archived_artifact", runtime.context_trace_errors(changed))

    def trace(self, command, output):
        return {"spawn": {"observed_agent_role": "dependency_analyst"}, "tool_trace": [
            {"tool": "exec_command", "arguments": {"cmd": command}, "result": {"output": output}}]}

    def test_archive_names_from_listing_are_not_archive_content_reads(self):
        command = '/usr/local/bin/bash -lc "rg --files .thoughts/ITEM-1 | head -40; find . -name AGENTS.md -print"'
        trace = self.trace(command, ARCHIVE + "\nAGENTS.md\n")
        self.assertEqual(runtime.context_trace_errors(trace), [])
        legacy = {"tool_trace": [{"tool": "exec_command", "arguments": {
            "cmd": '/usr/local/bin/bash -lc "pwd && rg --files .thoughts/ITEM-1 | rg \'role|impact|plan\'"',
            "output": ARCHIVE}}]}
        self.assertEqual(runtime.context_trace_errors(legacy), [])
        for command in (f"cat {ARCHIVE}", f"rg approval {ARCHIVE}",
                        f"rg --files .thoughts/ITEM-1 | xargs cat", f"find . -exec cat {ARCHIVE} ';'"):
            with self.subTest(command=command):
                self.assertIn("forbidden_context_reference:archived_artifact",
                              runtime.context_trace_errors(self.trace(command, ARCHIVE)))
        self.assertIn("forbidden_context_reference:archived_artifact",
                      runtime.context_trace_errors({"tool_trace": [{"output": ARCHIVE}]}))
        unknown = self.trace("rg --files .", ARCHIVE)
        unknown["tool_trace"][0]["tool"] = "unknown_tool"
        self.assertIn("forbidden_context_reference:archived_artifact", runtime.context_trace_errors(unknown))

    def test_listing_exception_never_masks_memory_access(self):
        trace = self.trace("rg --files .", "/Users/example/.codex/memories/raw_memories.md")
        self.assertIn("forbidden_context_reference:memory_path", runtime.context_trace_errors(trace))
        trace = self.trace("rg --files .", "/Users/example/.codex/memories/notes.md")
        self.assertIn("forbidden_context_reference:memory_directory", runtime.context_trace_errors(trace))

    def test_call_id_listing_classification_does_not_hide_a_later_read(self):
        trace = {"tool_trace": [
            {"type": "function_call", "name": "exec_command", "call_id": "list", "arguments": '{"cmd":"rg --files ."}'},
            {"type": "function_call_output", "call_id": "list", "output": ARCHIVE},
        ]}
        self.assertEqual(runtime.context_trace_errors(trace), [])
        trace["tool_trace"].append({"type": "function_call_output", "call_id": "read", "output": ARCHIVE})
        self.assertIn("forbidden_context_reference:archived_artifact", runtime.context_trace_errors(trace))

    def rejected_trace(self):
        run_id = json.loads(Path(self.run["finalization_packet"]).read_text())["identity"]["Run ID"]
        trace = {"run_id": run_id, "thread_id": CHILD, "last_dispatch_at": DISPATCH,
            "spawn": {"agent": "current_state_investigator", "provider_handle": HANDLE, "thread_id": CHILD,
                      "activation_packet_delivered": False, "activation_message_conformance": "failed",
                      "expected_message_sha256": hashlib.sha256(b"Complete guarded message").hexdigest(),
                      "observed_message_sha256": hashlib.sha256(b"Shortened message").hexdigest()},
            "tool_trace": [], "status_observation": {
                "Provider handle": HANDLE, "Thread ID": CHILD, "Provider status": "completed",
                "Last dispatch at": DISPATCH, "Observed at": "2026-10-12T20:01:00Z", "Status source": "read_thread",
                "Latest turn started at": DISPATCH, "Latest turn completed at": "2026-10-12T20:00:30Z",
                "Latest turn status": "completed", "Thread status": "idle"},
            "events": [{"action": "fan_in", "provider_status": "completed", "guard_result": "blocked"}]}
        trace["audit"] = {"status": "rejected", "errors": runtime.trace_errors(trace, require_freshness=True)}
        path = self.artifacts / "context_rejected_trace.json"
        path.write_text(json.dumps(trace))
        return path, trace

    def test_documenter_recovery_with_null_contract_preserves_packet(self):
        path, trace = self.rejected_trace()
        trace['spawn']['agent'] = 'documenter'
        path.write_text(json.dumps(trace))
        packet_path = Path(self.run['finalization_packet'])
        saved = packet_path.read_bytes()
        bundle_path = Path(self.bundle['path'])
        bundle = json.loads(bundle_path.read_text())
        bundle['packets']['documenter']['worker_contract'] = None
        bundle_path.write_text(json.dumps(bundle))
        assignment = self.artifacts / 'documenter_retry.json'
        assignment.write_text(json.dumps({'objective': 'Correct the rejected handoff only'}))
        args = ['validate_worker_runtime.py', '--activation-packet-bundle', str(bundle_path),
            '--expected-agent', 'documenter', '--expected-bundle-sha256', hashlib.sha256(bundle_path.read_bytes()).hexdigest(),
            '--assignment', str(assignment), '--dispatch-file', str(self.artifacts / 'documenter_retry.txt'),
            '--provider-status', 'completed', '--rejected-trace', str(path),
            '--provider-handle', HANDLE, '--last-dispatch-at', DISPATCH]
        output = io.StringIO()
        # Upstream fan-in is covered separately; exercise the real rejected-result and dispatch branches here.
        with patch.object(sys, 'argv', args), patch.object(runtime, 'activation_packet_errors', return_value=[]), \
             patch.object(runtime, '_documenter_recovery_snapshot', return_value=None), \
             redirect_stdout(output):
            self.assertEqual(runtime.main(), 0, output.getvalue())
        self.assertEqual(packet_path.with_name('finalization_packet.rejected.json').read_bytes(), saved)
        current = json.loads(packet_path.read_text())
        self.assertEqual(current['activation_repairs']['documenter']['Attempt'], 1)
        self.assertEqual(json.loads(path.read_text()), trace)
        blocked = self.command(*args[1:])
        self.assertIn('activation_repair_limit_reached', blocked.stdout)

    def test_prepared_documenter_declares_its_planning_outputs(self):
        from scripts.runtime_checks import planning_permission_errors
        packet = json.loads(Path(self.bundle['path']).read_text())['packets']['documenter']
        contract = packet['worker_contract']
        self.assertEqual(contract['output'], self.run['finalization_packet'])
        self.assertEqual(contract['implementation_plan'], str(self.artifacts / 'implementation_plan.md'))
        trace = {'spawn': {'dispatch_file': str(self.artifacts / 'dispatch.txt')}, 'tool_trace': []}
        content = 'Coordinator initialization: complete\n' + json.dumps(packet) + '\n'
        with patch('scripts.runtime_checks._verified_dispatch_content', return_value=content):
            for target in (contract['output'], contract['implementation_plan']):
                trace['tool_trace'] = [{'type': 'function_call', 'name': 'apply_patch', 'arguments': {
                    'patch': '*** Begin Patch\n*** Update File: ' + target + '\n@@\n-old\n+new\n*** End Patch'}}]
                self.assertEqual(planning_permission_errors(trace), [])
            trace['tool_trace'][0]['arguments']['patch'] = trace['tool_trace'][0]['arguments']['patch'].replace(
                contract['implementation_plan'], str(self.artifacts / 'unassigned.md'))
            self.assertEqual(planning_permission_errors(trace), [])

    def test_recovery_preserves_packet_when_it_is_the_worker_output(self):
        path, trace = self.rejected_trace()
        packet_path = Path(self.run["finalization_packet"])
        saved = packet_path.read_bytes()
        bundle_path = Path(self.bundle["path"])
        bundle = json.loads(bundle_path.read_text())
        bundle["packets"]["current_state_investigator"]["worker_contract"]["output"] = str(packet_path)
        bundle_path.write_text(json.dumps(bundle))
        assignment = self.artifacts / "retry.json"
        assignment.write_text(json.dumps({"objective": "Read complete binding and preserve accepted findings"}))
        corrected = self.command("--activation-packet-bundle", os.path.relpath(bundle_path),
            "--expected-agent", "current_state_investigator",
            "--expected-bundle-sha256", hashlib.sha256(bundle_path.read_bytes()).hexdigest(),
            "--assignment", assignment, "--dispatch-file", self.artifacts / "retry.txt",
            "--provider-status", "completed", "--rejected-trace", path,
            "--provider-handle", HANDLE, "--last-dispatch-at", DISPATCH)
        self.assertEqual(corrected.returncode, 0, corrected.stdout + corrected.stderr)
        self.assertEqual(packet_path.with_name("finalization_packet.rejected.json").read_bytes(), saved)
        current = json.loads(packet_path.read_text())
        self.assertIn("current_state_investigator", current.pop("activation_repairs"))
        self.assertEqual(current, json.loads(saved))
        self.assertEqual(json.loads(path.read_text()), trace)

    def test_one_completed_activation_repair_is_allowed_and_persisted(self):
        path, trace = self.rejected_trace()
        recovery = ["--provider-status", "completed", "--rejected-trace", path,
                    "--provider-handle", HANDLE, "--last-dispatch-at", DISPATCH]
        allowed = self.command("--transition", "replace", *recovery)
        self.assertEqual(allowed.returncode, 0, allowed.stdout + allowed.stderr)
        self.assertNotIn("activation_repairs", json.loads(Path(self.run["finalization_packet"]).read_text()))
        assignment = self.artifacts / "retry.json"
        assignment.write_text(json.dumps({"objective": "Read complete guarded instructions"}))
        bundle = self.run["activation_packet_bundle"]
        activation = ["--activation-packet-bundle", bundle["path"], "--expected-agent", "current_state_investigator",
            "--expected-bundle-sha256", bundle["sha256"], "--assignment", assignment,
            "--dispatch-file", self.artifacts / "retry.txt", *recovery]
        before = Path(self.run["finalization_packet"]).read_bytes()
        assignment.write_text(json.dumps({"objective": "Read complete guarded instructions",
                                         "input_paths": [str(self.root / "AGENTS.md")]}))
        rejected = self.command(*activation)
        self.assertEqual(rejected.returncode, 2, rejected.stdout + rejected.stderr)
        self.assertIn("assigned_instruction_file_missing", rejected.stdout)
        self.assertEqual(Path(self.run["finalization_packet"]).read_bytes(), before)
        self.assertFalse((self.artifacts / "retry.txt").exists())
        assignment.write_text(json.dumps({"objective": "Correct the finding", "input_paths": [str(path)]}))
        rejected = self.command(*activation)
        self.assertEqual(rejected.returncode, 2, rejected.stdout + rejected.stderr)
        self.assertIn("rejected_trace_is_guard_input_only", rejected.stdout)
        self.assertEqual(Path(self.run["finalization_packet"]).read_bytes(), before)
        self.assertFalse((self.artifacts / "retry.txt").exists())
        assignment.write_text(json.dumps({"objective": "Read complete guarded instructions"}))
        corrected = self.command(*activation)
        self.assertEqual(corrected.returncode, 0, corrected.stdout + corrected.stderr)
        packet = json.loads(Path(self.run["finalization_packet"]).read_text())
        self.assertEqual(packet["activation_repairs"]["current_state_investigator"]["Attempt"], 1)
        self.assertEqual(json.loads(path.read_text()), trace)
        blocked = self.command(*activation)
        self.assertEqual(blocked.returncode, 2)
        self.assertIn("activation_repair_limit_reached", blocked.stdout)

    def test_rejected_activation_can_use_its_recorded_expected_role(self):
        path, trace = self.rejected_trace()
        trace["spawn"]["expected_agent"] = trace["spawn"].pop("agent")
        trace["audit"]["errors"] = runtime.trace_errors(trace, require_freshness=True)
        path.write_text(json.dumps(trace))
        allowed = self.command("--transition", "replace", "--provider-status", "completed",
            "--rejected-trace", path, "--provider-handle", HANDLE, "--last-dispatch-at", DISPATCH)
        self.assertEqual(allowed.returncode, 0, allowed.stdout + allowed.stderr)
        self.assertNotIn("activation_repairs", json.loads(Path(self.run["finalization_packet"]).read_text()))

    def test_activation_repair_requires_real_mismatch_evidence_and_terminal_status(self):
        path, trace = self.rejected_trace()
        args = ["--transition", "replace", "--provider-status", "running", "--rejected-trace", path,
                "--provider-handle", HANDLE, "--last-dispatch-at", DISPATCH]
        self.assertEqual(self.command(*args).returncode, 2)
        trace["spawn"]["observed_message_sha256"] = trace["spawn"]["expected_message_sha256"]
        path.write_text(json.dumps(trace))
        args[3] = "completed"
        self.assertIn("activation_rejection_evidence_required", self.command(*args).stdout)
        self.assertNotIn("activation_repairs", json.loads(Path(self.run["finalization_packet"]).read_text()))


if __name__ == "__main__":
    unittest.main()
