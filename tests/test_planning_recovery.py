"""Compose planning recovery, provider evidence and partial-handoff gates."""

import hashlib
import json
import shutil
import subprocess
import sys
import tempfile
import unittest
from datetime import datetime, timedelta
from pathlib import Path
from unittest.mock import patch

from scripts import finalize_work_record as finalizer
from scripts import prepare_run as preparation
from scripts.planning_contracts import worker_audit_record
from scripts.merge_techops_result import merge_result
from scripts.review_evidence import PLAN_FIXTURE, draft_plan_errors
from scripts.validation.work_records import _plan_handoff_linked
from scripts.worker_runtime_evidence import read_runtime_events, terminal_closure
from tests.worker_response_support import shared_test_scope, stage_worker_response


PARENT = "00000000-0000-0000-0000-000000000001"
CHILD = "00000000-0000-0000-0000-000000000002"
START = "2026-10-12T00:00:00Z"
DRAFT = "---\nstatus: Draft\n---\n" + PLAN_FIXTURE + (
    "\n# Open Questions and Decisions\n\n"
    "| Question or decision | Why it matters | Owner | Status | Evidence refs |\n"
    "| --- | --- | --- | --- | --- |\n"
    "| Retry policy | Defines recovery | Issue owner | pending | E-FD-001 |\n"
)


class PlanningRecovery(unittest.TestCase):
    def setUp(self):
        temporary = tempfile.TemporaryDirectory()
        self.addCleanup(temporary.cleanup)
        self.root = Path(temporary.name)
        self.inputs = self.root / "inputs.json"
        self.gate_observation = {"issue": "ITEM-1", "route": "synthetic Jira connector",
                                 "updated": "2026-10-12T00:00:00Z", "criterion": "Preserve the retry reason"}
        self.inputs.write_text(json.dumps({"inputs": [{
            "Input ID": "IN-001", "Input or artifact": "Jira ITEM-1",
            "Source or path": "Current request", "Authority": "User", "Status": "Verified",
            "Source access observation": self.gate_observation,
        }]}))
        self.prepared = preparation.prepare_run(self.root, "ITEM-1", "feature_delivery", None, False,
                                                input_manifest=self.inputs)
        self.artifacts = Path(self.prepared["artifact_root"])
        self.packet_path = Path(self.prepared["finalization_packet"])
        self.packet = json.loads(self.packet_path.read_text())

    def test_worker_audit_keeps_session_locator_in_trace_only(self):
        trace = self.artifacts / "worker.trace.json"
        for locator in ("/home/example/.codex/sessions/worker.jsonl", "C:\\codex\\sessions\\worker.jsonl",
                        "$CODEX_HOME/sessions/worker.jsonl", "read_thread provider export"):
            with self.subTest(locator=locator):
                trace.write_text(json.dumps({"status_observation": {}, "trace_retrieval": locator}))
                observed = []
                def validate(packet, *_args):
                    observed.append(packet["runtime_audits"][0]["Trace retrieval"])
                    return []
                with patch("scripts.planning_contracts._worker_runtime_audit_errors", side_effect=validate):
                    audit = worker_audit_record(self.packet_path, "feature-context", trace)
                self.assertEqual(observed, [locator])
                expected = "read_thread provider export" if locator == "read_thread provider export" else (
                    "Native provider session; see current-run trace")
                self.assertEqual(audit["Trace retrieval"], expected)
                self.assertEqual(json.loads(trace.read_text())["trace_retrieval"], locator)

    def test_feature_continuation_reuses_recorded_inputs_without_user_resubmission(self):
        inputs = self.artifacts / 'run_inputs.json'
        before = inputs.read_bytes()
        resumed = preparation.prepare_run(self.root, 'ITEM-1', 'feature_delivery', None, True)
        self.assertEqual(resumed['run_id'], self.prepared['run_id'])
        self.assertEqual(inputs.read_bytes(), before)
        with self.assertRaisesRegex(ValueError, 'run_input_manifest_required'):
            preparation.prepare_run(self.root, 'ITEM-NEW', 'feature_delivery', None, False)

    def test_feature_planning_recovery_reuses_recorded_inputs(self):
        test_scope = shared_test_scope()
        fresh_contract = self.prepared['worker_contracts']['current_state_investigator']['instructions']
        fresh_packets = json.loads(Path(self.prepared['activation_packet_bundle']['path']).read_text())['packets']
        decision = {'Input ID': 'DECISION-1', 'Input or artifact': 'Include both supported entry points',
                    'Source or path': 'Current chat', 'Authority': 'User', 'Status': 'Confirmed',
                    'Classification': 'decision continuity'}
        preparation.prepare_run(self.root, 'ITEM-1', 'feature_delivery', None, True,
                                input_data={'inputs': [decision]})
        before = json.loads((self.artifacts / 'run_inputs.json').read_text())
        retained = next(row for row in before['inputs'] if row['Input ID'] == 'DECISION-1')
        self.assertTrue(all(retained[key] == value for key, value in decision.items()))
        self.close_prior()
        result = preparation.prepare_run(self.root, 'ITEM-1', 'feature_delivery', None, True,
                                         planning_recovery=True, approval_reference='Continue this run')
        self.assertNotEqual(result['run_id'], self.prepared['run_id'])
        recovered_contract = result['worker_contracts']['current_state_investigator']['instructions']
        recovered_packets = json.loads(Path(result['activation_packet_bundle']['path']).read_text())['packets']
        for contract in (fresh_contract, recovered_contract):
            self.assertIn('exact declared work-item input path or Source or path', contract)
            self.assertIn('A discovered remote link may have its own URL', contract)
            self.assertIn('what the supplied evidence leaves unanswered', contract)
            self.assertIn('not_selected, no asset_ids, and the reason in limitation', contract)
            self.assertIn('Finish reachable checks owned by context before returning', contract)
        for packets in (fresh_packets, recovered_packets):
            for packet in packets.values():
                self.assertIn(test_scope, packet['developer_instructions'])
                self.assertIn('cua.getBrowser({id: "chrome"})', packet['developer_instructions'])
            context = packets['current_state_investigator']
            source = next(row for row in context['run_input_manifest']['inputs'] if row['Input ID'] == 'IN-001')
            self.assertEqual(source['Source access observation'], self.gate_observation)
            self.assertIn('Source checkout row', context['repository_instructions'])
            self.assertIn('source_read_only_baseline is a source-tree fingerprint', context['repository_instructions'])
            self.assertIn('Keep nested tool calls individually auditable', context['repository_instructions'])
            self.assertIn('plus asset_manifest (inventory object)', context['worker_contract']['result_instructions'])
            self.assertIn('A pending audit alone does not make', context['worker_contract']['result_instructions'])
            impact = packets['dependency_analyst']['worker_contract']
            self.assertIn('primary code scope', impact['instructions'])
            self.assertNotIn('plus asset_manifest', impact['result_instructions'])
            self.assertIn('trace the assigned repository', packets['repository_integrator']['worker_contract']['instructions'])
            self.assertIn('Preserve exact required headings', packets['documenter']['developer_instructions'])
            for role in ("solution_architect", "reviewer", "documenter"):
                guidance = packets[role]["developer_instructions"]
                self.assertIn("### Planning validation cases", guidance)
                self.assertIn("Reuse verified current-run", guidance)
            self.assertIn("Distinguish a planning Epic", packets["documenter"]["developer_instructions"])
            self.assertIn('selected related-work evidence', packets['solution_architect']['developer_instructions'])
            instructions = packets['current_state_investigator']['developer_instructions']
            self.assertIn('use bounded discovery and inspect plausible matches', instructions)
            self.assertIn('same relevance, completeness and freshness requirements', instructions)
            self.assertIn("attachment group was included or excluded", instructions)
            self.assertIn('filtered search with no matches does not prove the whole collection empty', instructions)
        after = json.loads((self.artifacts / 'run_inputs.json').read_text())
        self.assertEqual({row['Input ID']: row for row in after['inputs']},
                         {row['Input ID']: row for row in before['inputs']})
        self.assertEqual({key: value for key, value in after.items() if key != 'inputs'},
                         {key: value for key, value in before.items() if key != 'inputs'})

    def test_legacy_inherited_run_recovers_with_configured_workers(self):
        self.close_prior()
        path = self.artifacts / 'role_bindings.json'
        legacy = json.loads(path.read_text())
        legacy['worker_model_mode'] = 'inherited'
        path.write_text(json.dumps(legacy))
        original = path.read_bytes()
        recovered = preparation.prepare_run(self.root, 'ITEM-1', 'feature_delivery', None, True,
            planning_recovery=True, approval_reference='Resume planning')
        self.assertEqual(recovered['worker_model_mode'], 'configured')
        self.assertNotEqual(recovered['run_id'], self.prepared['run_id'])
        self.assertEqual(recovered['bindings']['solution_architect']['model'], 'gpt-6.2-sol')
        self.assertEqual(recovered['bindings']['solution_architect']['effort'], 'medium')
        archive = Path(recovered['archived_prior_run'])
        manifest = json.loads((archive / 'archive_manifest.json').read_text())
        entry = next(row for row in manifest['files'] if row['path'] == 'role_bindings.json')
        self.assertEqual((archive / entry['snapshot']).read_bytes(), original)
        self.assertEqual(json.loads(self.packet_path.read_text())['worker_results'], [])

    def test_interrupted_evidence_write_leaves_no_partial_snapshot(self):
        from unittest.mock import patch
        target = self.artifacts / "evidence-snapshot"
        before = set(self.artifacts.iterdir())
        with patch.object(finalizer.os, "link", side_effect=OSError("interrupted")):
            with self.assertRaisesRegex(OSError, "interrupted"):
                finalizer._retain_exact(target, b"verified evidence", "snapshot_invalid")
        self.assertFalse(target.exists())
        self.assertEqual(set(self.artifacts.iterdir()), before)

    def test_published_plan_snapshot_preserves_bytes_and_detects_tampering(self):
        plan = self.artifacts / 'implementation_plan.md'
        plan.write_text('First plan\n')
        finalizer._snapshot_published_plan(self.packet, self.artifacts)
        snapshot = finalizer.published_plan_path(self.packet)
        self.assertEqual(snapshot.read_text(), 'First plan\n')
        self.assertTrue(snapshot.is_relative_to(self.artifacts.parent / 'archive'))
        self.packet['handoff']['implementation_plan'] = '[Proposed plan](implementation_plan.md)'
        self.packet['handoff']['artifacts'] = [str(plan)]
        self.packet['runtime_closure'] = []
        self.assertIn('[Proposed plan](' + str(snapshot) + ')', finalizer.render_handoff(self.packet))
        plan.write_text('Later plan\n')
        self.assertEqual(finalizer.published_plan_path(self.packet).read_text(), 'First plan\n')
        preparation._archive_recovery(self.artifacts, self.prepared['run_id'])
        preparation._archive_existing_run(self.artifacts, False, fresh_start=True)
        self.assertEqual(finalizer.published_plan_path(self.packet).read_text(), 'First plan\n')
        self.assertIsNone(preparation._archive_existing_run(self.artifacts, False, fresh_start=True))
        snapshot.write_text('Tampered plan\n')
        with self.assertRaisesRegex(ValueError, 'published_plan_snapshot_invalid'):
            finalizer.published_plan_path(self.packet)

    def test_handoff_accepts_only_the_same_published_plan(self):
        plan = self.artifacts / "implementation_plan.md"
        plan.write_text("Draft plan\n")
        finalizer._snapshot_published_plan(self.packet, self.artifacts)
        snapshot = finalizer.published_plan_path(self.packet)
        self.assertTrue(_plan_handoff_linked(plan, {snapshot}, self.artifacts))
        snapshot.write_text("Changed plan\n")
        self.assertFalse(_plan_handoff_linked(plan, {snapshot}, self.artifacts))
        unrelated = self.artifacts / "other" / "implementation_plan.md"
        unrelated.parent.mkdir()
        unrelated.write_bytes(plan.read_bytes())
        self.assertFalse(_plan_handoff_linked(plan, {unrelated}, self.artifacts))

    def test_published_plan_preserves_relative_link_targets_and_detects_tampering(self):
        plan = self.artifacts / "implementation_plan.md"
        evidence = self.artifacts / "docs" / "evidence one.md"
        evidence.parent.mkdir()
        evidence.write_text("First evidence\n")
        manifest = self.artifacts / "manifest.json"
        manifest.write_text("First manifest\n")
        record = self.artifacts / "work_record.md"
        record.write_text("Provisional record\n")
        plan.write_text("[Evidence](docs/evidence%20one.md), [manifest][m], and [record](work_record.md)\n"
                        "\n[m]: <manifest.json>\n")
        self.packet["handoff"]["artifacts"] = ["[Evidence](<docs/evidence one.md>)", str(manifest), str(record)]
        self.packet["runtime_closure"] = []
        finalizer._snapshot_published_plan(self.packet, self.artifacts)
        first = finalizer.published_plan_path(self.packet)
        self.assertEqual((first.parent / "docs" / "evidence one.md").read_text(), "First evidence\n")
        self.assertEqual((first.parent / "manifest.json").read_text(), "First manifest\n")
        old_packet = json.loads(json.dumps(self.packet))
        report = finalizer.render_handoff(old_packet)
        self.assertIn(f"[Evidence](<{first.parent / 'docs' / 'evidence one.md'}>)", report)
        self.assertIn(f"[manifest.json]({first.parent / 'manifest.json'})", report)
        self.assertIn(f"[work_record.md]({record})", report)

        bundle_manifest = first.parent / ".published_plan_manifest.json"
        metadata = json.loads(bundle_manifest.read_bytes())
        del metadata["handoff_companions"]
        legacy_bytes = json.dumps(metadata, sort_keys=True, separators=(",", ":")).encode()
        legacy = {**old_packet, "published_plan_bundle_sha256": hashlib.sha256(legacy_bytes).hexdigest()}
        directory = first.parent.parent / legacy["published_plan_bundle_sha256"]
        shutil.copytree(first.parent, directory)
        (directory / bundle_manifest.name).write_bytes(legacy_bytes)
        self.assertIn(f"[manifest.json]({manifest})", finalizer.render_handoff(legacy))
        evidence.write_text("Later evidence\n")
        finalizer._snapshot_published_plan(self.packet, self.artifacts)
        second = finalizer.published_plan_path(self.packet)
        self.assertNotEqual(first, second)
        self.assertEqual((first.parent / "docs" / "evidence one.md").read_text(), "First evidence\n")
        self.assertEqual((second.parent / "docs" / "evidence one.md").read_text(), "Later evidence\n")
        preparation._archive_existing_run(self.artifacts, False, fresh_start=True)
        replacement = self.artifacts / "replacement.json"
        replacement.write_text("Active replacement\n")
        manifest.symlink_to(replacement)
        self.assertEqual(finalizer.published_plan_path(old_packet), first)
        self.assertEqual(finalizer.render_handoff(old_packet), report)
        (first.parent / "manifest.json").write_text("Tampered\n")
        with self.assertRaisesRegex(ValueError, "published_plan_snapshot_invalid"):
            finalizer.published_plan_path(old_packet)

    def test_published_plan_rejects_a_redirected_snapshot_directory(self):
        plan = self.artifacts / "implementation_plan.md"
        plan.write_text("Stable plan\n")
        finalizer._snapshot_published_plan(self.packet, self.artifacts)
        snapshot = finalizer.published_plan_path(self.packet)
        directory = snapshot.parent
        moved = self.root / "moved-snapshot"
        directory.rename(moved)
        directory.symlink_to(moved, target_is_directory=True)
        with self.assertRaisesRegex(ValueError, "published_plan_snapshot_invalid"):
            finalizer.published_plan_path(self.packet)

    def test_planning_recovery_preserves_explicit_source_restriction_baseline(self):
        from unittest.mock import patch
        from scripts import runtime_checks
        source = self.root / 'source.py'
        source.write_text('original')
        for args in (('init', '-q'), ('config', 'user.name', 'Fixture'),
                     ('config', 'user.email', 'fixture@example.invalid'), ('add', 'source.py'),
                     ('commit', '-qm', 'baseline')):
            subprocess.run(['git', '-C', str(self.root), *args], check=True, capture_output=True)
        inputs = json.loads(self.inputs.read_text())
        inputs['inputs'].append({'Input ID': 'READONLY', 'Input or artifact': 'Do not change source',
            'Source or path': 'User', 'Authority': 'User', 'Status': 'Approved',
            'Classification': 'execution restriction', 'Denied operations': ['source_write']})
        self.inputs.write_text(json.dumps(inputs))
        self.prepared = preparation.prepare_run(self.root, 'READONLY-1', 'feature_delivery', None, False,
                                                input_manifest=self.inputs)
        self.artifacts = Path(self.prepared['artifact_root'])
        self.packet_path = Path(self.prepared['finalization_packet'])
        self.packet = json.loads(self.packet_path.read_text())
        baseline = self.prepared['coordinator_execution']['source_read_only_baseline']
        self.close_prior()
        source.write_text('changed')
        recovered = preparation.prepare_run(self.root, 'READONLY-1', 'feature_delivery', None, True,
            input_manifest=self.inputs, planning_recovery=True, approval_reference='Continue existing work')
        self.assertEqual(recovered['coordinator_execution']['source_read_only_baseline'], baseline)
        packet = json.loads(Path(recovered['activation_packet_bundle']['path']).read_text())['packets']['current_state_investigator']
        content = 'Coordinator initialization: complete\n' + json.dumps(packet) + '\n'
        with patch.object(runtime_checks, '_verified_dispatch_content', return_value=content):
            self.assertIn('planning_source_write_not_authorized',
                          runtime_checks.planning_permission_errors({'tool_trace': []}))

    def test_implicit_continuation_rejects_modified_saved_inputs(self):
        inputs = self.artifacts / 'run_inputs.json'
        inputs.write_text(inputs.read_text().replace('Jira ITEM-1', 'Different input'))
        with self.assertRaisesRegex(ValueError, 'run_input_manifest_hash_mismatch'):
            preparation.prepare_run(self.root, 'ITEM-1', 'feature_delivery', None, True)

    def test_implicit_continuation_requires_inputs_bound_to_the_same_run(self):
        binding_path = self.artifacts / 'role_bindings.json'
        binding = json.loads(binding_path.read_text())
        binding['run_id'] = 'different-run'
        binding_path.write_text(json.dumps(binding))
        with self.assertRaisesRegex(ValueError, 'run_input_manifest_unverified'):
            preparation.prepare_run(self.root, 'ITEM-1', 'feature_delivery', None, True)

    def close_prior(self):
        self.packet["identity"].update({"Requested profile": "standard", "State": "awaiting_input",
                                       "Workflow outcome": "completed"})
        self.packet["worker_results"] = [{"Worker": "old-analysis", "Outcome": "complete"}]
        self.packet_path.write_text(json.dumps(self.packet))
        (self.artifacts / "runtime_closure.json").write_text(json.dumps({"runtime_closure": [{
            "Run or stage": "planning", "Receipt owner": "Coordinator", "Completed worker handles": "/root/old",
            "Runtime status": "Released", "Remaining active handles": "None",
            "Closure evidence or blocker": "Provider confirmed close of /root/old",
        }]}))

    def test_exhaustion_blocks_before_mutation_and_recovery_archives_counters(self):
        self.packet["work_item"]["Title"] = "Accepted planning finding"
        self.packet["evidence"] = [{"Evidence ID": "E-FC-001", "Source": "Current source inspection",
            "Summary": "Counter decrements instead of incrementing", "Confidence": "High",
            "Uncertainty": "None", "Status": "Verified"}]
        self.packet["claims"] = [{"Claim ID": "C-FC-001", "Claim": "Increment arithmetic is incorrect",
            "Evidence refs": "E-FC-001", "Confidence": "High", "Uncertainty": "None", "Status": "Supported"}]
        self.packet["decisions"] = [{"Decision ID": "D-FC-001", "Decision": "Correct the arithmetic",
            "Claim refs": "C-FC-001", "Owner": "Designer", "Status": "Proposed"}]
        self.packet["actions"] = [{"Action ID": "A-FC-001", "Action": "Prepare the focused counter change",
            "Decision ref": "D-FC-001", "Owner": "Implementer", "Status": "Pending"}]
        findings = {key: self.packet[key] for key in ("evidence", "claims", "decisions", "actions")}
        self.close_prior()
        failure = self.artifacts / "finalization_failure.json"
        receipt = {"status": "failed", "stage": "workflow", "run_id": self.prepared["run_id"],
                   "packet_sha256": hashlib.sha256(self.packet_path.read_bytes()).hexdigest(),
                   "attempt_count": 2, "errors": ["Earlier template error"]}
        failure.write_text(json.dumps(receipt))
        saved = self.packet_path.read_bytes()
        with self.assertRaisesRegex(ValueError, "recovery_required"):
            preparation.prepare_run(self.root, "ITEM-1", "feature_delivery", None, True,
                                    input_manifest=self.inputs)
        self.assertEqual(self.packet_path.read_bytes(), saved)
        with self.assertRaisesRegex(ValueError, "approval_reference_required"):
            preparation.prepare_run(self.root, "ITEM-1", "feature_delivery", None, True,
                                    input_manifest=self.inputs, planning_recovery=True)
        (self.artifacts / "implementation_plan.md").write_text(DRAFT)
        result = preparation.prepare_run(self.root, "ITEM-1", "feature_delivery", None, True,
            input_manifest=self.inputs, planning_recovery=True, approval_reference="User requests recovery")
        current = json.loads(self.packet_path.read_text())
        archived = Path(result["archived_prior_run"])
        self.assertEqual((archived / "finalization_packet.json").read_bytes(), saved)
        self.assertEqual(json.loads((archived / failure.name).read_text()), receipt)
        self.assertFalse(failure.exists())
        self.assertNotEqual(current["identity"]["Run ID"], self.packet["identity"]["Run ID"])
        self.assertEqual(current["identity"]["Lifecycle"], "planning")
        self.assertEqual(current["workers"], [])
        self.assertEqual(current["worker_results"], [])
        self.assertEqual(current["runtime_audits"], [])
        self.assertEqual(current["work_item"]["Title"], "Accepted planning finding")
        for key, rows in findings.items():
            self.assertEqual(current[key], rows)
        self.assertEqual((self.artifacts / "implementation_plan.md").read_text(), DRAFT)
        contracts = json.loads(Path(result["activation_packet_bundle"]["path"]).read_text())["packets"]
        self.assertIn("result_fields", contracts["current_state_investigator"]["worker_contract"])
        self.assertIn("asset_inventory", contracts["current_state_investigator"]["worker_contract"])
        bindings = json.loads(Path(result["role_binding_manifest"]).read_text())
        self.assertTrue(bindings["runtime_evidence"]["collector"])

    def test_exhaustion_also_blocks_an_in_progress_packet(self):
        (self.artifacts / "finalization_failure.json").write_text(json.dumps({
            "status": "failed", "attempt_count": 2,
        }))
        with self.assertRaisesRegex(ValueError, "exhausted_attempts"):
            preparation.prepare_run(self.root, "ITEM-1", "feature_delivery", None, True,
                                    input_manifest=self.inputs)

    def test_blocked_invocation_still_requires_every_completed_handle(self):
        self.close_prior()
        self.packet['identity']['State'] = 'blocked'
        self.packet['worker_results'].append({'Worker': 'another-analysis', 'Outcome': 'complete'})
        self.packet_path.write_text(json.dumps(self.packet))
        with self.assertRaisesRegex(ValueError, 'prior_worker_runtime_closure_required'):
            preparation.prepare_run(self.root, 'ITEM-1', 'feature_delivery', None, True,
                input_manifest=self.inputs, planning_recovery=True, approval_reference='User requests recovery')

    def test_recovery_without_plan_does_not_register_a_missing_deliverable(self):
        self.close_prior()
        preparation.prepare_run(self.root, 'ITEM-1', 'feature_delivery', None, True,
            input_manifest=self.inputs, planning_recovery=True, approval_reference='User requests recovery')
        current = json.loads(self.packet_path.read_text())
        self.assertNotIn('Approved plan', current['recovery'])
        self.assertFalse(any(Path(row['Path']).name == 'implementation_plan.md'
                             for row in current['durable_artifacts']))

    def test_zero_dispatch_techops_planning_recovery_accepts_terminal_receipt(self):
        self.packet['identity'].update({
            'Playbook / version': 'techops_issue_remediation / 1',
            'Requested profile': 'standard',
            'Lifecycle': 'planning',
            'State': 'awaiting_input',
        })
        self.packet_path.write_text(json.dumps(self.packet))
        frozen = self.packet_path.read_bytes()
        snapshot = self.artifacts / 'finalization_snapshot.json'
        snapshot.write_bytes(frozen)
        digest = hashlib.sha256(frozen).hexdigest()
        (self.artifacts / 'finalization_failure.json').write_text(json.dumps({
            'status': 'failed', 'stage': 'workflow', 'run_id': self.packet['identity']['Run ID'],
            'packet_snapshot': str(snapshot.resolve()), 'packet_sha256': digest,
            'snapshot_sha256': digest,
        }))
        (self.artifacts / 'runtime_closure.json').write_text(json.dumps(terminal_closure({
            'thread_mappings': {}, 'timing': {'open_worker_intervals': 0},
        })))

        prior = preparation._reentry_source(
            self.artifacts, 'User authorized same-chat recovery', planning_recovery=True,
            expected_playbook='techops_issue_remediation',
        )

        self.assertEqual(prior['identity']['Run ID'], self.packet['identity']['Run ID'])

    def test_hash_bound_failure_receipt_allows_recovery_of_provisional_packet(self):
        self.close_prior()
        self.packet['identity']['State'] = 'in_progress'
        self.packet_path.write_text(json.dumps(self.packet))
        subprocess.run([sys.executable, str(finalizer.ROOT / 'scripts/finalize_work_record.py'),
            '--packet', str(self.packet_path), '--workflow-failure', 'activation_message_mismatch'],
            capture_output=True, text=True, check=False)
        result = preparation.prepare_run(self.root, 'ITEM-1', 'feature_delivery', None, True,
            input_manifest=self.inputs, planning_recovery=True, approval_reference='User requests recovery')
        self.assertTrue(Path(result['archived_prior_run']).is_dir())

    def test_stale_failure_receipt_does_not_close_an_active_invocation(self):
        self.close_prior()
        self.packet['identity']['State'] = 'in_progress'
        self.packet_path.write_text(json.dumps(self.packet))
        (self.artifacts / 'finalization_failure.json').write_text(json.dumps({
            'status': 'failed', 'stage': 'workflow', 'packet_sha256': '0' * 64}))
        with self.assertRaisesRegex(ValueError, 'requires_terminal_invocation'):
            preparation.prepare_run(self.root, 'ITEM-1', 'feature_delivery', None, True,
                input_manifest=self.inputs, planning_recovery=True, approval_reference='User requests recovery')

    def test_recovery_requires_prior_closure_and_partial_plan_cannot_enter_remediation(self):
        self.close_prior()
        (self.artifacts / "implementation_plan.md").write_text(DRAFT)
        closure = self.artifacts / "runtime_closure.json"
        closure.write_text(closure.read_text().replace('"Released"', '"Blocked"'))
        with self.assertRaisesRegex(ValueError, "prior_worker_runtime_closure_required"):
            preparation.prepare_run(self.root, "ITEM-1", "feature_delivery", None, True,
                input_manifest=self.inputs, planning_recovery=True, approval_reference="User requests recovery")
        with self.assertRaisesRegex(ValueError, "remediation_requires_ready_plan"):
            preparation.prepare_run(self.root, "ITEM-1", "feature_delivery", None, True,
                input_manifest=self.inputs, remediation_reentry=True, approval_reference="User approves")

    def test_failed_planning_cannot_enter_implementation_even_if_packet_says_ready(self):
        self.close_prior()
        (self.artifacts / "implementation_plan.md").write_text(PLAN_FIXTURE)
        for playbook in ("feature_delivery", "techops_issue_remediation"):
            with self.subTest(playbook=playbook):
                self.packet["identity"].update({"State": "ready_for_implementation",
                    "Playbook / version": f"playbooks/{playbook}.md / 1.0.0"})
                self.packet_path.write_text(json.dumps(self.packet))
                failure = self.artifacts / "finalization_failure.json"
                failure.write_text(json.dumps({"status": "failed", "stage": "workflow"}))
                before = self.packet_path.read_bytes()
                with self.assertRaisesRegex(ValueError, "remediation_requires_validated_plan"):
                    preparation._reentry_source(self.artifacts, "User approves", expected_playbook=playbook)
                self.assertEqual(self.packet_path.read_bytes(), before)

    def test_ready_candidate_requires_a_current_passed_finalization(self):
        self.close_prior()
        self.packet["identity"]["State"] = "ready_for_implementation"
        self.packet_path.write_text(json.dumps(self.packet))
        (self.artifacts / "implementation_plan.md").write_text(PLAN_FIXTURE)
        receipt = self.artifacts / "pre_release_check.json"
        for content in (None, {"status": "passed", "packet_sha256": "0" * 64},
                        {"status": "passed", "packet_sha256": hashlib.sha256(self.packet_path.read_bytes()).hexdigest()}):
            with self.subTest(receipt=content):
                if content is not None:
                    receipt.write_text(json.dumps(content))
                with self.assertRaisesRegex(ValueError, "remediation_requires_validated_plan"):
                    preparation._reentry_source(self.artifacts, "User approves")

    def test_ready_proposal_cannot_be_published_as_candidate_state(self):
        self.packet["identity"].update({"Lifecycle": "planning", "State": "ready_for_implementation",
                                        "Workflow outcome": "completed"})
        self.packet["planning_disposition"] = {"plan_readiness": "ready_for_implementation",
                                               "implementation_plan_action": "create"}
        with self.assertRaisesRegex(ValueError, "planning_candidate_must_remain_in_handoff"):
            finalizer._validate_pre_release_state(self.packet)
        self.packet["identity"].update({"State": "handoff", "Workflow outcome": "in_progress"})
        finalizer._validate_pre_release_state(self.packet)

    def test_failed_planning_plan_is_draft_and_original_bytes_are_preserved(self):
        self.packet["identity"].update({"Lifecycle": "planning", "State": "handoff"})
        self.packet_path.write_text(json.dumps(self.packet))
        original = (b"---\nstatus: Ready for implementation\n---\n\n# Plan\n\n"
                    b"| Plan status | Ready for implementation; approval pending |\n")
        plan = self.artifacts / "implementation_plan.md"
        plan.write_bytes(original)
        failure = self.artifacts / "finalization_failure.json"
        failure.write_text(json.dumps({"status": "failed"}))
        before = self.packet_path.read_bytes()
        report = finalizer._save_failure_handoff(self.packet_path, "Plan: " + str(plan))
        status = json.loads(failure.read_text())
        published_plans = self.artifacts.parent / "archive" / "_published_plans"
        saved = published_plans / status["original_plan_sha256"] / "implementation_plan.md"
        self.assertEqual(saved.read_bytes(), original)
        self.assertIn("status: Draft", plan.read_text())
        self.assertIn("| Plan status | Draft; readiness not validated |", plan.read_text())
        self.assertIn("Unvalidated draft", plan.read_text())
        self.assertNotIn("Ready for implementation", plan.read_text())
        self.assertEqual(self.packet_path.read_bytes(), before)
        self.assertIn(str(plan), report)
        draft = published_plans / status["published_plan_sha256"] / "implementation_plan.md"
        self.assertEqual(draft.read_bytes(), plan.read_bytes())

    def test_failed_plan_draft_and_original_survive_planning_recovery(self):
        self.close_prior()
        self.packet["identity"]["State"] = "handoff"
        self.packet_path.write_text(json.dumps(self.packet))
        plan = self.artifacts / "implementation_plan.md"
        original = b"---\nstatus: ready_for_implementation\n---\n\n# Preserved work\n"
        plan.write_bytes(original)
        failure = self.artifacts / "finalization_failure.json"
        failure.write_text(json.dumps({"status": "failed", "stage": "workflow",
            "packet_sha256": hashlib.sha256(self.packet_path.read_bytes()).hexdigest()}))
        finalizer._save_failure_handoff(self.packet_path, "Plan: " + str(plan))
        status = json.loads(failure.read_text())
        published_plans = self.artifacts.parent / "archive" / "_published_plans"
        original_snapshot = published_plans / status["original_plan_sha256"] / "implementation_plan.md"
        resumed = preparation.prepare_run(self.root, "ITEM-1", "feature_delivery", None, True,
            input_manifest=self.inputs, planning_recovery=True, approval_reference="Continue planning")
        self.assertNotEqual(resumed["run_id"], self.prepared["run_id"])
        self.assertEqual(original_snapshot.read_bytes(), original)
        self.assertIn("status: Draft", plan.read_text())
        self.assertIn("Unvalidated draft", plan.read_text())

    def test_failed_ready_candidate_is_demoted_with_recoverable_original_packet(self):
        self.close_prior()
        self.packet["identity"].update({"State": "ready_for_implementation", "Workflow outcome": "completed"})
        self.packet["planning_disposition"] = {"plan_readiness": "ready_for_implementation",
                                               "implementation_plan_action": "create"}
        self.packet_path.write_text(json.dumps(self.packet))
        original = self.packet_path.read_bytes()
        failure = self.artifacts / "finalization_failure.json"
        failure.write_text(json.dumps({"status": "failed", "stage": "workflow", "run_id": self.prepared["run_id"],
                                      "packet_sha256": hashlib.sha256(original).hexdigest()}))
        finalizer._save_failure_handoff(self.packet_path, "Unvalidated planning failure")
        receipt = json.loads(failure.read_text())
        rejected = Path(receipt["original_packet_snapshot"])
        self.assertEqual(rejected.read_bytes(), original)
        current = json.loads(self.packet_path.read_text())
        self.assertEqual((current["identity"]["State"], current["identity"]["Workflow outcome"]),
                         ("handoff", "in_progress"))
        self.assertEqual(hashlib.sha256(self.packet_path.read_bytes()).hexdigest(), receipt["packet_sha256"])
        self.assertEqual(Path(receipt["packet_snapshot"]).read_bytes(), self.packet_path.read_bytes())
        rejected.write_text("tampered")
        with self.assertRaisesRegex(ValueError, "planning_recovery_requires_terminal_invocation"):
            preparation.prepare_run(self.root, "ITEM-1", "feature_delivery", None, True,
                input_manifest=self.inputs, planning_recovery=True, approval_reference="Continue planning")
        rejected.write_bytes(original)
        current_bytes = self.packet_path.read_bytes()
        changed = json.loads(current_bytes)
        changed["work_item"]["Title"] = "Unverified later change"
        self.packet_path.write_text(json.dumps(changed))
        resumed = preparation.prepare_run(self.root, "ITEM-1", "feature_delivery", None, True,
            input_manifest=self.inputs, planning_recovery=True, approval_reference="Continue planning")
        self.assertNotEqual(resumed["run_id"], self.prepared["run_id"])
        self.assertTrue(resumed["recovery_packet_reconciliation_unverified"])
        self.assertNotEqual(json.loads(self.packet_path.read_text())["work_item"]["Title"], "Unverified later change")
        self.assertEqual(rejected.read_bytes(), original)

    def test_terminal_failure_binds_candidate_for_planning_recovery(self):
        self.close_prior()
        self.packet["identity"].update({"State": "handoff", "Workflow outcome": "in_progress"})
        self.packet_path.write_text(json.dumps(self.packet))
        failure = self.artifacts / "finalization_failure.json"
        failure.write_text(json.dumps({"status": "failed", "phase": "terminal", "terminal_failure": True}))
        finalizer._save_failure_handoff(self.packet_path, "Terminal validation failed")
        receipt = json.loads(failure.read_text())
        self.assertEqual(receipt["packet_sha256"], hashlib.sha256(self.packet_path.read_bytes()).hexdigest())
        resumed = preparation.prepare_run(self.root, "ITEM-1", "feature_delivery", None, True,
            input_manifest=self.inputs, planning_recovery=True, approval_reference="Continue planning")
        self.assertNotEqual(resumed["run_id"], self.prepared["run_id"])

    def test_failure_report_rejects_changed_packet_before_modifying_evidence(self):
        self.packet["identity"].update({"Lifecycle": "planning", "State": "ready_for_implementation"})
        self.packet_path.write_text(json.dumps(self.packet))
        before = self.packet_path.read_bytes()
        plan = self.artifacts / "implementation_plan.md"
        plan.write_text("---\nstatus: Ready for implementation\n---\n")
        plan_before = plan.read_bytes()
        (self.artifacts / "finalization_failure.json").write_text(json.dumps({
            "status": "failed", "packet_sha256": "0" * 64}))
        with self.assertRaisesRegex(ValueError, "failure_packet_changed"):
            finalizer._save_failure_handoff(self.packet_path, "Failure")
        self.assertEqual(self.packet_path.read_bytes(), before)
        self.assertEqual(plan.read_bytes(), plan_before)
        self.assertFalse((self.artifacts / "handoff_failure.md").exists())

    def test_failure_handoff_preserves_unreadable_packet_and_plan(self):
        self.packet_path.write_text("{invalid")
        plan = self.artifacts / "implementation_plan.md"
        original = b"\xff invalid text\n"
        plan.write_bytes(original)
        (self.artifacts / "finalization_failure.json").write_text(json.dumps({"status": "failed"}))
        report = finalizer._save_failure_handoff(self.packet_path, "Plan: " + str(plan))
        self.assertEqual(plan.read_bytes(), original)
        self.assertEqual((self.artifacts / "handoff_failure.md").read_text().strip(), report)
        self.assertEqual(json.loads((self.artifacts / "handoff_delivery.json").read_text())["run_id"], "Unavailable")

    def test_failure_publication_preserves_diagnostics_and_attempt_limit(self):
        failure = self.artifacts / "finalization_failure.json"
        previous = {"attempt_count": 2, "correction_allowed": False,
                    "errors": ["Specific earlier error"], "first_attempt_at": START}
        failure.write_text(json.dumps(previous))
        result = subprocess.run([sys.executable, str(finalizer.ROOT / "scripts/finalize_work_record.py"),
            "--packet", str(self.packet_path), "--workflow-failure", "finalization_contract_failure"],
            capture_output=True, text=True)
        self.assertEqual(result.returncode, 2)
        current = json.loads(failure.read_text())
        self.assertEqual(current["attempt_count"], 2)
        self.assertEqual(current["first_attempt_at"], START)
        self.assertIn("Specific earlier error", current["historical_errors"])
        self.assertEqual(current["errors"], ["finalization_contract_failure"])
        with self.assertRaisesRegex(ValueError, "correction_limit_reached"):
            finalizer.finalize(self.packet_path, self.artifacts / "missing-closure.json",
                               self.artifacts / "work_record.md", pre_release=True)

    def test_partial_plan_requires_draft_and_owned_decisions(self):
        self.assertEqual(draft_plan_errors(DRAFT), [])
        self.assertTrue(draft_plan_errors(DRAFT.replace("status: Draft", "status: Approved")))
        self.assertTrue(draft_plan_errors(DRAFT.replace("| pending |", "| resolved |")))
        self.assertTrue(draft_plan_errors(DRAFT.replace("| Issue owner |", "| |")))
        self.assertTrue(draft_plan_errors(DRAFT + "\n# Metadata\n| Plan status | Approved |\n"))

    def test_draft_plan_cli_uses_partial_readiness_contract(self):
        plan = self.artifacts / "implementation_plan.md"
        draft = DRAFT.replace("| required |", "| unverified |", 1)
        self.assertNotEqual(draft, DRAFT)
        plan.write_text(draft)
        cli = Path(__file__).resolve().parents[1] / "scripts" / "review_evidence.py"
        def check(option):
            return subprocess.run([sys.executable, str(cli), option, str(plan)], capture_output=True, text=True)
        self.assertIn("references missing evidence E-FD-001", check("--draft-plan").stdout)
        self.packet["evidence"][0]["Evidence ID"] = "E-FD-001"
        self.packet_path.write_text(json.dumps(self.packet))
        self.assertEqual(check("--draft-plan").returncode, 0)
        self.assertNotEqual(check("--plan").returncode, 0)
        plan.write_text(draft.replace("# Behavior Applicability", "# Applicability", 1))
        self.assertIn("requires exactly one # Behavior Applicability", check("--draft-plan").stdout)
        self.assertNotEqual(check("--draft-plan").returncode, 0)

    def test_planning_documenter_gate_rejects_missing_upstream_and_audits(self):
        self.packet["identity"].update({"Requested profile": "standard", "Activated profile": "standard",
                                       "Executed profile": "standard", "Profile status": "executed"})
        self.packet_path.write_text(json.dumps(self.packet))
        errors = finalizer.feature_delivery_pre_handoff_errors(self.packet_path)
        self.assertTrue(any("feature-context" in error for error in errors))
        self.assertTrue(any("feature_design.md" in error for error in errors))

    def test_feature_result_merge_is_exact_idempotent_and_run_bound(self):
        bindings = json.loads(Path(self.prepared["role_binding_manifest"]).read_text())
        contract = bindings["worker_contracts"]["current_state_investigator"]
        self.assertIn("Worker value must be exactly feature-context", contract["instructions"])
        self.assertIn("without repeating their rows", contract["instructions"])
        result = {"run_id": self.packet["identity"]["Run ID"], "worker_result": {
            key: "Recorded" for key in contract["result_fields"]["worker_results"]}, "evidence": [{
                key: "Observed" for key in contract["result_fields"]["evidence"]}]}
        result["worker_result"].update({"Worker": "feature-context", "Outcome": "complete"})
        result["evidence"][0]["Evidence ID"] = "E-FC-001"
        trace, _ = stage_worker_response(self.prepared, "current_state_investigator", result)
        merge_result(self.packet_path, "current_state_investigator", trace=trace)
        saved = self.packet_path.read_bytes()
        merge_result(self.packet_path, "current_state_investigator", trace=trace)
        self.assertEqual(self.packet_path.read_bytes(), saved)
        self.assertEqual(json.loads(saved)["evidence"][0]["Evidence ID"], "E-FC-001")
        result["run_id"] = "other-run"
        trace, _ = stage_worker_response(self.prepared, "current_state_investigator", result)
        with self.assertRaisesRegex(ValueError, "worker_result_run_mismatch"):
            merge_result(self.packet_path, "current_state_investigator", trace=trace)
        self.assertEqual(self.packet_path.read_bytes(), saved)

    def test_failed_spawn_does_not_poison_later_dispatch(self):
        def event(time, kind, **payload):
            return {"timestamp": time, "type": kind, "payload": payload}
        events = [event(START, "session_meta", id=PARENT),
            event("2026-10-12T00:01:00Z", "response_item", type="function_call", namespace="collaboration",
                  name="spawn_agent", call_id="failed", arguments='{"task_name":"old"}'),
            event("2026-10-12T00:01:01Z", "response_item", type="function_call_output", call_id="failed",
                  output="agent path `/root/old` already exists"),
            event("2026-10-12T00:02:00Z", "response_item", type="function_call", namespace="collaboration",
                  name="spawn_agent", call_id="new", arguments='{"task_name":"new"}'),
            event("2026-10-12T00:02:01Z", "event_msg", item={"type": "SubAgentActivity", "kind": "started",
                  "agent_path": "/root/new", "agent_thread_id": CHILD})]
        source = self.root / "provider.jsonl"
        for output in ("agent path already exists", "agent path `/root/old` already exists"):
            with self.subTest(output=output):
                events[2]["payload"]["output"] = output
                source.write_text("".join(json.dumps(row) + "\n" for row in events))
                ledger = read_runtime_events(source, PARENT, START)
                self.assertEqual(ledger["failed_dispatches"][0]["Task"], "old")
                self.assertEqual(ledger["thread_mappings"], {"/root/new": CHILD})
                self.assertEqual(len(ledger["events"]), 1)

    def test_reused_worker_session_resolution_uses_original_start_day(self):
        from scripts.worker_runtime_evidence import resolve_worker_session
        start = datetime.fromisoformat(START.replace("Z", "+00:00"))
        day = start.astimezone().strftime("%Y/%m/%d")
        session_dir = self.root / ".codex" / "sessions" / day
        session_dir.mkdir(parents=True)
        parent = session_dir / f"rollout-parent-{PARENT}.jsonl"
        child = session_dir / f"rollout-child-{CHILD}.jsonl"
        parent.write_text(json.dumps({"timestamp": START, "type": "session_meta", "payload": {"id": PARENT}})
            + "\n" + json.dumps({"timestamp": START, "type": "event_msg", "payload": {"item": {
                "type": "SubAgentActivity", "kind": "started", "agent_path": "/root/old",
                "agent_thread_id": CHILD}}}) + "\n")
        child.write_text(json.dumps({"type": "session_meta", "payload": {"id": CHILD}}) + "\n")
        later = (start + timedelta(days=1)).isoformat()
        self.assertEqual(resolve_worker_session(parent, CHILD, later), child.resolve())

    def test_same_chat_redispatch_maps_prior_worker_without_importing_prior_events(self):
        source = self.root / "provider.jsonl"
        rows = [
            {"timestamp": START, "type": "session_meta", "payload": {"id": PARENT}},
            {"timestamp": START, "type": "event_msg", "payload": {"item": {
                "type": "SubAgentActivity", "kind": "started", "agent_path": "/root/old",
                "agent_thread_id": CHILD}}},
            {"timestamp": "2026-10-12T00:02:00Z", "type": "response_item", "payload": {
                "type": "function_call", "namespace": "collaboration", "name": "followup_task",
                "arguments": json.dumps({"target": "/root/old"})}},
        ]
        source.write_text("".join(json.dumps(row) + "\n" for row in rows))
        ledger = read_runtime_events(source, PARENT, "2026-10-12T00:01:00Z")
        self.assertEqual(ledger["thread_mappings"], {"/root/old": CHILD})
        self.assertEqual([row["Operation"] for row in ledger["events"]], ["followup_task"])
        rows[1]["payload"]["item"]["agent_thread_id"] = "invalid"
        source.write_text("".join(json.dumps(row) + "\n" for row in rows))
        with self.assertRaisesRegex(ValueError, "provider_dispatch_handle_unmapped"):
            read_runtime_events(source, PARENT, "2026-10-12T00:01:00Z")

    def test_identity_fragment_maps_redispatch_without_importing_prior_results(self):
        source = self.root / "prior.jsonl"
        source.write_text(json.dumps({"timestamp": START, "type": "session_meta", "payload": {"id": PARENT}})
            + "\n" + json.dumps({"timestamp": START, "type": "event_msg", "payload": {"item": {
                "type": "SubAgentActivity", "kind": "started", "agent_path": "/root/old",
                "agent_thread_id": CHILD}}}) + "\n")
        current = self.root / "current.jsonl"
        current.write_text(json.dumps({"timestamp": START, "type": "session_meta", "payload": {"id": PARENT}})
            + "\n" + json.dumps({"timestamp": START, "type": "response_item", "payload": {
                "type": "function_call", "namespace": "collaboration", "name": "followup_task",
                "arguments": '{"target":"old"}'}}) + "\n")
        result = read_runtime_events(current, PARENT, START, (source,))
        self.assertEqual(result["events"][0]["Thread ID"], CHILD)
        self.assertEqual(len(result["events"]), 1)
        source.write_text(source.read_text().replace(PARENT, CHILD))
        with self.assertRaisesRegex(ValueError, "provider_session_parent_mismatch"):
            read_runtime_events(current, PARENT, START, (source,))

    def test_composed_current_results_pass_guard_and_stale_evidence_is_rejected(self):
        bindings = json.loads(Path(self.prepared["role_binding_manifest"]).read_text())
        start = bindings["runtime_evidence"]["run_started_at"]
        started = datetime.fromisoformat(start.replace("Z", "+00:00"))
        events = [{"timestamp": start, "type": "session_meta", "payload": {"id": PARENT}}]
        self.packet["identity"].update({"Requested profile": "standard", "Activated profile": "standard",
                                       "Executed profile": "standard", "Profile status": "executed"})
        self.packet["work_item"]["Title"] = "Update asset lifecycle"
        self.packet["workers"] = []
        self.packet["worker_results"] = []
        self.packet["runtime_audits"] = []
        for index, (worker, role) in enumerate((('feature-context', 'current_state_investigator'),
                                               ('impact-analysis', 'dependency_analyst'),
                                               ('feature-design', 'solution_architect'))):
            name = worker.replace('-', '_')
            handle = '/root/' + name
            dispatch = (started + timedelta(seconds=index + 1)).isoformat()
            thread = f"00000000-0000-0000-0000-{index + 2:012d}"
            events.extend([
                {"timestamp": dispatch, "type": "response_item", "payload": {"type": "function_call",
                    "namespace": "collaboration", "name": "spawn_agent",
                    "arguments": json.dumps({"task_name": name, "fork_turns": "none",
                        "model": bindings["bindings"][role]["model"],
                        "reasoning_effort": bindings["bindings"][role]["effort"]})}},
                {"timestamp": dispatch, "type": "event_msg", "payload": {"item": {
                    "type": "SubAgentActivity", "kind": "started", "agent_path": handle,
                    "agent_thread_id": thread}}},
            ])
            self.packet['workers'].append({**dict.fromkeys(finalizer.FEATURE_DELIVERY_LEDGER_FIELDS, 'Recorded'),
                                           'Worker': worker, 'Role': role, 'Outcome': 'complete'})
            self.packet['worker_results'].append({**dict.fromkeys(finalizer.FEATURE_DELIVERY_RESULT_FIELDS, 'Recorded'),
                'Worker': worker, 'Outcome': 'complete', 'Uncertainties / blockers': 'context-unverified'})
            self.packet['runtime_audits'].append({'Worker': worker, 'Provider handle': handle,
                'Thread ID': thread, 'Last dispatch at': dispatch, 'Provider status': 'completed',
                'Observed at': (started + timedelta(seconds=10)).isoformat(), 'Status source': 'list_agents',
                'Trace retrieval': 'unavailable: exact provider export returned permission_denied'})
            (self.artifacts / (name + '.md')).write_text('# Current findings\n')
        provider = self.root / 'provider.jsonl'
        provider.write_text(''.join(json.dumps(row) + '\n' for row in events))
        ledger = Path(bindings['runtime_evidence']['ledger'])
        ledger.write_text(json.dumps(read_runtime_events(provider, PARENT, start)))
        template = json.loads(finalizer.PACKET_TEMPLATE.read_text())
        self.packet['evidence'] = [{**dict.fromkeys(template['evidence'][0], 'Observed'), 'Evidence ID': 'E-FC-001'}]
        self.packet['claims'] = [{**dict.fromkeys(template['claims'][0], 'Supported'),
                                  'Claim ID': 'CL-FC-001', 'Evidence refs': 'E-FC-001'}]
        self.packet['decisions'] = [{**dict.fromkeys(template['decisions'][0], 'Selected'),
                                    'Decision ID': 'DE-FC-001', 'Claim refs': 'CL-FC-001'}]
        self.packet['actions'] = [{**dict.fromkeys(template['actions'][0], 'Planned'),
                                  'Action ID': 'A-FC-001', 'Decision ref': 'DE-FC-001'}]
        asset = {'schema_version': 1, 'status': 'passed', 'work_item': 'ITEM-1', 'sources': [{
            'source_id': 'SRC-JIRA', 'input_id': 'IN-001', 'kind': 'jira_issue_attachments',
            'locator': 'Jira ITEM-1 attachments', 'requiredness': 'required', 'discovery_status': 'empty',
            'discovery_method': 'Read full attachment inventory',
            'remote_link_inventory': {'status': 'empty', 'method': 'Read remote links', 'locators': []},
            'limitation': 'None', 'asset_ids': [], 'evidence_refs': ['E-FC-001']}], 'assets': [], 'gate': {
            'inventory_complete': True, 'all_assets_accounted_for': True, 'all_available_assets_reviewed': True,
            'all_material_assets_linked': True, 'reviewed_before_plan': True,
            'unresolved_asset_ids': [], 'blocking_source_ids': []}}
        manifest = self.artifacts / 'asset_manifest.json'
        manifest.write_text(json.dumps(asset))
        self.packet_path.write_text(json.dumps(self.packet))
        self.assertIn('worker_result_source_missing:feature-context',
                      finalizer.feature_delivery_pre_handoff_errors(self.packet_path))
        # This gate fixture supplies source envelopes, not worker acceptance evidence.
        for row, role in zip(self.packet['worker_results'],
                             ('current_state_investigator', 'dependency_analyst', 'solution_architect')):
            result = {'run_id': self.prepared['run_id'], 'worker_result': row}
            if role == 'current_state_investigator':
                result.update({key: self.packet[key] for key in ('evidence', 'claims', 'decisions', 'actions')})
            if role == 'solution_architect':
                result.update(plan_readiness='awaiting_input', implementation_plan_action='omit')
            Path(bindings['worker_contracts'][role]['result']).write_text(json.dumps(result))
        self.assertEqual(finalizer.feature_delivery_pre_handoff_errors(self.packet_path), [])
        # A Documenter correction must use the prepared route even if its display label changed.
        self.packet['playbook_selection']['Primary goal'] = 'Create an implementation plan'
        self.packet_path.write_text(json.dumps(self.packet))
        self.assertEqual(finalizer.feature_delivery_pre_handoff_errors(self.packet_path), [])
        candidate = json.loads(json.dumps(self.packet))
        candidate['identity']['State'] = 'awaiting_input'
        self.assertTrue(any('Primary goal does not match' in error for error in
                            finalizer._feature_delivery_packet_contract_errors(candidate)))
        self.packet['playbook_selection']['Primary goal'] = 'Implementation planning'
        self.packet_path.write_text(json.dumps(self.packet))
        asset['sources'][0].update(discovery_status='complete', asset_ids=['ASSET-FC-001'])
        asset['assets'] = [{
            'asset_id': 'ASSET-FC-001', 'source_id': 'SRC-JIRA', 'name': 'requirements.md', 'kind': 'file',
            'locator': 'https://example.invalid/requirements.md', 'availability': 'available',
            'requiredness': 'required', 'review_method': 'text_read', 'review_status': 'consumed',
            'relevance': 'material', 'observation': 'Reviewed requirement used in design',
            'used_by': ['feature-context', 'feature-design'], 'evidence_refs': ['E-FC-001'],
            'disposition': 'Applied to the planned design',
        }]
        manifest.write_text(json.dumps(asset))
        self.assertEqual(finalizer.feature_delivery_pre_handoff_errors(self.packet_path), [])
        asset['assets'][0]['used_by'] = ['feature-context']
        asset['gate']['all_material_assets_linked'] = False
        manifest.write_text(json.dumps(asset))
        self.assertIn('material asset ASSET-FC-001 must reach feature-design or planning-review',
                      finalizer.feature_delivery_pre_handoff_errors(self.packet_path))
        asset['assets'][0]['used_by'].append('feature-design')
        asset['gate']['all_material_assets_linked'] = True
        asset['sources'][0]['evidence_refs'] = ['E-OLD-001']
        manifest.write_text(json.dumps(asset))
        self.assertTrue(any('E-OLD-001' in error for error in
                            finalizer.feature_delivery_pre_handoff_errors(self.packet_path)))
        self.packet['runtime_audits'][0]['Last dispatch at'] = START
        self.packet_path.write_text(json.dumps(self.packet))
        self.assertTrue(any('dispatch_mismatch' in error for error in
                            finalizer.feature_delivery_pre_handoff_errors(self.packet_path)))



class TechOpsPlanningRecovery(unittest.TestCase):
    def setUp(self):
        temporary = tempfile.TemporaryDirectory()
        self.addCleanup(temporary.cleanup)
        self.root = Path(temporary.name)
        self.inputs = self.root / "inputs.json"
        self.gate_observation = {"issue": "ECHO-2781", "route": "synthetic Jira connector",
                                 "updated": "2026-10-12T00:00:00Z", "criterion": "Preserve the retry reason"}
        self.inputs.write_text(json.dumps({"inputs": [{
            "Input ID": "IN-001", "Input or artifact": "Jira ECHO-2781",
            "Source or path": "Current request", "Authority": "User", "Status": "Verified",
            "Source access observation": self.gate_observation,
        }]}))
        self.prepared = preparation.prepare_run(
            self.root, "ECHO-2781", "techops_issue_remediation", None, False,
            input_manifest=self.inputs,
        )
        self.artifacts = Path(self.prepared["artifact_root"])
        self.packet_path = Path(self.prepared["finalization_packet"])
        self.packet = json.loads(self.packet_path.read_text())

    def close_blocked_prior(self, *, write_failure=True):
        self.packet["identity"].update({
            "Requested profile": "standard", "State": "blocked", "Workflow outcome": "blocked",
            "Lifecycle": "planning",
        })
        self.packet["evidence"] = [{"Evidence ID": "E-OLD-001", "Statement": "Accepted finding"}]
        workers = ("issue-evidence", "failure-path", "repository-integration", "fix-design")
        handles = ["/root/" + worker.replace("-", "_") for worker in workers]
        self.packet["worker_results"] = [{"Worker": worker, "Outcome": "complete"} for worker in workers]
        self.packet_path.write_text(json.dumps(self.packet, indent=2) + "\n")
        observations = []
        for index, handle in enumerate(handles):
            thread_id = f"00000000-0000-0000-0000-{index + 1:012d}"
            dispatch = f"2026-10-12T00:00:0{index + 1}Z"
            completed = f"2026-10-12T00:01:0{index + 1}Z"
            observations.append({
                "Provider handle": handle, "Provider status": "completed", "Status source": "read_thread",
                "Thread ID": thread_id, "Last dispatch at": dispatch, "Observed at": "2026-10-12T00:02:00Z",
                "Latest turn started at": dispatch, "Latest turn completed at": completed,
                "Latest turn status": "completed", "Thread status": "idle",
            })
        closure = {"runtime_closure": [{
            "Run or stage": "planning", "Receipt owner": "Coordinator",
            "Completed worker handles": ", ".join(handles), "Runtime status": "Terminal",
            "Remaining active handles": "None", "Closure evidence or blocker": "Fresh status for every worker",
        }], "terminal_observations": observations}
        (self.artifacts / "runtime_closure.json").write_text(json.dumps(closure))
        snapshot = self.artifacts / "failure_packet_snapshot.json"
        packet_bytes = self.packet_path.read_bytes()
        snapshot.write_bytes(packet_bytes)
        receipt = {
            "status": "failed", "stage": "workflow", "run_id": self.packet["identity"]["Run ID"],
            "packet_snapshot": str(snapshot), "snapshot_sha256": hashlib.sha256(packet_bytes).hexdigest(),
            "packet_sha256": hashlib.sha256(packet_bytes).hexdigest(),
        }
        failure_path = self.artifacts / "finalization_failure.json"
        if write_failure:
            failure_path.write_text(json.dumps(receipt))
        return packet_bytes, failure_path, snapshot, receipt

    def test_blocked_techops_recovery_requires_a_hash_bound_failure_receipt(self):
        self.close_blocked_prior(write_failure=False)
        original = self.packet_path.read_bytes()
        with self.assertRaisesRegex(ValueError, "planning_recovery_requires_terminal_invocation"):
            preparation.prepare_run(
                self.root, "ECHO-2781", "techops_issue_remediation", None, True,
                planning_recovery=True, approval_reference="Authorized same-chat recovery",
            )
        self.assertEqual(self.packet_path.read_bytes(), original)

    def test_techops_recovery_rejects_a_stale_failure_snapshot(self):
        _, _, snapshot, _ = self.close_blocked_prior()
        snapshot.write_text(json.dumps({"identity": {
            "Run ID": self.packet["identity"]["Run ID"], "Lifecycle": "planning",
        }}))
        with self.assertRaisesRegex(ValueError, "planning_recovery_requires_terminal_invocation"):
            preparation.prepare_run(
                self.root, "ECHO-2781", "techops_issue_remediation", None, True,
                planning_recovery=True, approval_reference="Authorized same-chat recovery",
            )

    def test_techops_recovery_rejects_a_modified_saved_observation(self):
        self.close_blocked_prior()
        inputs = self.artifacts / "run_inputs.json"
        data = json.loads(inputs.read_text())
        data["inputs"][0]["Source access observation"]["criterion"] = "Changed after preparation"
        inputs.write_text(json.dumps(data))
        with self.assertRaisesRegex(ValueError, "run_input_manifest_hash_mismatch"):
            preparation.prepare_run(
                self.root, "ECHO-2781", "techops_issue_remediation", None, True,
                planning_recovery=True, approval_reference="Authorized same-chat recovery",
            )

    def test_techops_recovery_archives_failure_and_preserves_accepted_findings(self):
        fresh_packets = json.loads(Path(self.prepared["activation_packet_bundle"]["path"]).read_text())["packets"]
        packet_bytes, failure_path, _, receipt = self.close_blocked_prior()
        failure_bytes = failure_path.read_bytes()
        rejected_trace = self.artifacts / "trace_repository_integrator.json"
        rejected_trace_bytes = b'{"worker":"repository_integrator"}\n'
        rejected_trace.write_bytes(rejected_trace_bytes)
        dispatch_ledger = self.artifacts / "runtime_dispatches.json"
        dispatch_ledger.write_text(json.dumps({"rejected_results": {"repository_integrator": {
            "run_id": self.packet["identity"]["Run ID"], "trace": str(rejected_trace),
            "sha256": hashlib.sha256(rejected_trace_bytes).hexdigest(),
        }}}))
        dispatch_bytes = dispatch_ledger.read_bytes()
        activation_receipts = self.artifacts / "activation_receipts.json"
        activation_receipts.write_text('{"prior_run": true}')
        activation_bytes = activation_receipts.read_bytes()
        result = preparation.prepare_run(
            self.root, "ECHO-2781", "techops_issue_remediation", None, True,
            planning_recovery=True, approval_reference="Authorized same-chat recovery",
        )
        recovered_packets = json.loads(Path(result["activation_packet_bundle"]["path"]).read_text())["packets"]
        for packets in (fresh_packets, recovered_packets):
            for role in ("current_state_investigator", "dependency_analyst", "solution_architect"):
                source = next(row for row in packets[role]["run_input_manifest"]["inputs"]
                              if row["Input ID"] == "IN-001")
                self.assertEqual(source["Source access observation"], self.gate_observation)
        current = json.loads(self.packet_path.read_text())
        archived = Path(result["archived_prior_run"])
        archived_files = {row["path"]: row for row in
                          json.loads((archived / "archive_manifest.json").read_text())["files"]}
        self.assertEqual((archived / "finalization_packet.json").read_bytes(), packet_bytes)
        self.assertEqual((archived / "finalization_failure.json").read_bytes(), failure_bytes)
        self.assertEqual((archived / archived_files["runtime_dispatches.json"]["snapshot"]).read_bytes(), dispatch_bytes)
        self.assertEqual((archived / archived_files["activation_receipts.json"]["snapshot"]).read_bytes(), activation_bytes)
        self.assertEqual((archived / archived_files["trace_repository_integrator.json"]["snapshot"]).read_bytes(),
                         rejected_trace_bytes)
        self.assertFalse(dispatch_ledger.exists())
        self.assertFalse(activation_receipts.exists())
        self.assertFalse(failure_path.exists())
        self.assertEqual(json.loads((archived / "finalization_failure.json").read_text()), receipt)
        self.assertNotEqual(current["identity"]["Run ID"], self.packet["identity"]["Run ID"])
        self.assertEqual(current["identity"]["Lifecycle"], "planning")
        self.assertEqual(current["evidence"], self.packet["evidence"])
        self.assertEqual(current["worker_results"], [])
        self.assertEqual(current["workers"], [])
        bindings = json.loads(Path(result["role_binding_manifest"]).read_text())
        goals = {row["Input ID"]: row for row in bindings["run_input_manifest"]["inputs"]}
        self.assertEqual(goals["RUN-GOAL-001"]["Source or path"], "Selected playbook defaults")
        self.assertEqual(goals["RUN-GOAL-002"]["Input or artifact"], "Workflow objective: implementation_planning")
        self.assertTrue((self.artifacts / "run_inputs.json").is_file())


class SentryPlanningRecovery(unittest.TestCase):
    def test_failed_planning_recovery_preserves_history_and_starts_fresh_workers(self):
        for shared in (False, True):
            with self.subTest(shared=shared), tempfile.TemporaryDirectory() as directory:
                repository = Path(directory)
                inputs = repository / "inputs.json"
                inputs.write_text(json.dumps({"inputs": [{"Input ID": "IN-001", "Input or artifact": "Issue",
                    "Source or path": "User request", "Authority": "User", "Status": "Registered"}]}))
                if not shared:
                    (repository / ".thoughts" / "ISSUE-1" / "runs").mkdir(parents=True)
                run = preparation.prepare_run(repository, "ISSUE-1", "sentry_issue_remediation", None, False,
                                              input_manifest=inputs)
                root = Path(run["artifact_root"])
                packet_path = root / "finalization_packet.json"
                packet = json.loads(packet_path.read_text())
                packet["identity"].update({"State": "in_progress", "Requested profile": "standard",
                                           "Lifecycle": "planning"})
                packet_path.write_text(json.dumps(packet))
                frozen = packet_path.read_bytes()
                digest = hashlib.sha256(frozen).hexdigest()
                snapshot = root / "failure_snapshot.json"
                snapshot.write_bytes(frozen)
                receipt = {"status": "failed", "stage": "workflow", "run_id": run["run_id"],
                           "packet_snapshot": str(snapshot), "packet_sha256": digest, "snapshot_sha256": digest}
                (root / "finalization_failure.json").write_text(json.dumps(receipt))
                (root / "runtime_closure.json").write_text(json.dumps(terminal_closure({
                    "thread_mappings": {}, "timing": {"open_worker_intervals": 0}})))
                (root / "normalized_evidence.md").write_text("Unverified old result")
                snapshot.write_bytes(frozen + b" ")
                with self.assertRaisesRegex(ValueError, "planning_recovery_requires_terminal_invocation"):
                    preparation.prepare_run(repository, "ISSUE-1", "sentry_issue_remediation", None, True,
                        planning_recovery=True, approval_reference="Resume planning")
                self.assertTrue((root / "finalization_failure.json").is_file())
                snapshot.write_bytes(frozen)
                closure_path = root / "runtime_closure.json"
                terminal = closure_path.read_bytes()
                closure = json.loads(terminal)
                closure["runtime_closure"][0]["Runtime status"] = "Running"
                closure_path.write_text(json.dumps(closure))
                with self.assertRaisesRegex(ValueError, "prior_worker_runtime_closure_required"):
                    preparation.prepare_run(repository, "ISSUE-1", "sentry_issue_remediation", None, True,
                        planning_recovery=True, approval_reference="Resume planning")
                closure_path.write_bytes(terminal)
                recovered = preparation.prepare_run(repository, "ISSUE-1", "sentry_issue_remediation", None, True,
                    planning_recovery=True, approval_reference="Resume planning")
                self.assertNotEqual(recovered["run_id"], run["run_id"])
                self.assertEqual(recovered["artifact_root"], run["artifact_root"])
                self.assertFalse((root / "finalization_failure.json").exists())
                self.assertFalse((root / "normalized_evidence.md").exists())
                archive = Path(recovered["archived_prior_run"])
                self.assertEqual(json.loads((archive / "finalization_failure.json").read_text()), receipt)
                current = json.loads(packet_path.read_text())
                self.assertEqual(current["worker_results"], [])


if __name__ == "__main__":
    unittest.main()
