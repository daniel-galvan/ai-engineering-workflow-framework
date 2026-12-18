"""Candidate recovery verifies exact native edits before reuse."""

import errno
import importlib
import hashlib
import json
import subprocess
import sys
import tempfile
import unittest
from pathlib import Path
from unittest.mock import patch

from scripts.recovery_candidate import (
    candidate_snapshot_files, candidate_snapshot_root, replay_candidate, replay_followup_candidate, snapshot_candidate,
    snapshot_replayed_candidate, verify_candidate, verify_edit_authorization,
)
from scripts import prepare_run as prepare, recovery_candidate as recovery
from scripts.prepare_run import _verify_rejected_delivery_candidate
from scripts.runtime_checks import activation_message


class CandidateRecoveryTest(unittest.TestCase):
    def test_runtime_write_preserves_ledger_when_volume_fills(self):
        from scripts.worker_runtime_evidence import _write_runtime_json, blocked_collector_result

        with tempfile.TemporaryDirectory() as directory:
            ledger = Path(directory) / "runtime_dispatches.json"
            original = {"events": [{"Operation": "spawn_agent"}]}
            _write_runtime_json(ledger, original)

            def fail_write(_, stream, **kwargs):
                stream.write("{")
                raise OSError(errno.ENOSPC, "No space left on device")

            with patch("scripts.worker_runtime_evidence.json.dump", side_effect=fail_write):
                with self.assertRaises(OSError) as error:
                    _write_runtime_json(ledger, {"events": []})
            self.assertEqual(json.loads(ledger.read_text()), original)
            self.assertEqual(list(Path(directory).iterdir()), [ledger])
            self.assertIn("retry the same collector", blocked_collector_result(error.exception)["next_action"])

    def setUp(self):
        self.temp = tempfile.TemporaryDirectory()
        self.addCleanup(self.temp.cleanup)
        self.root = Path(self.temp.name).resolve()
        self.repo = self.root / "repo"
        self.repo.mkdir()
        for command in (("init", "-q"), ("config", "user.name", "Fixture"),
                        ("config", "user.email", "fixture@example.invalid")):
            self.git(*command)
        (self.repo / "tracked.txt").write_text("one\ntwo\n")
        self.git("add", "tracked.txt")
        self.git("commit", "-qm", "baseline")
        self.revision = self.git("rev-parse", "HEAD").decode().strip()
        (self.repo / "tracked.txt").write_text("one\nthree\n")
        (self.repo / "new.txt").write_text("new\n")
        self.session = self.root / "session.jsonl"
        self.rows = [
            {"type": "session_meta", "payload": {"id": "worker"}},
            {"type": "event_msg", "payload": {"type": "item_completed", "item": {
                "type": "FileChange", "changes": {
                    str(self.repo / "tracked.txt"): {"type": "update", "unified_diff":
                        "@@ -1,2 +1,2 @@\n one\n-two\n+three\n"},
                    str(self.repo / "new.txt"): {"type": "add", "content": "new\n"},
                }}}},
        ]
        self.write_session()

    def git(self, *args):
        return subprocess.run(["git", "-C", str(self.repo), *args], check=True, capture_output=True).stdout

    def write_session(self):
        self.session.write_text("".join(json.dumps(row) + "\n" for row in self.rows))

    def verify(self, thread="worker", paths=None):
        return verify_candidate(self.repo, self.revision, self.session, thread,
                                paths if paths is not None else ["tracked.txt", "new.txt"])

    def test_replays_recorded_updates_and_additions(self):
        self.assertEqual(set(self.verify()), {"tracked.txt", "new.txt"})

    def test_user_candidate_pins_exact_checkout_without_claiming_provenance(self):
        candidate = recovery.user_candidate(self.repo, self.revision, "prior")
        self.assertEqual(candidate["status"], "unaccepted")
        self.assertEqual(candidate["provenance"], "user-provided")
        self.assertEqual(set(candidate["files"]), {"tracked.txt", "new.txt"})
        recovery.verify_checkout_snapshot(self.repo, self.revision, candidate["files"])
        (self.repo / "tracked.txt").write_text("tampered\n")
        with self.assertRaisesRegex(ValueError, "candidate_content_changed"):
            recovery.verify_checkout_snapshot(self.repo, self.revision, candidate["files"])
        self.git("add", "tracked.txt")
        with self.assertRaisesRegex(ValueError, "candidate_staged_changes"):
            recovery.user_candidate(self.repo, self.revision, "prior")

    def test_user_candidate_from_failed_delivery_revalidates_instead_of_reusing_worker_results(self):
        root = self.root / "run"
        root.mkdir()
        plan = root / "implementation_plan.md"
        plan.write_text("approved plan")
        prior = {"identity": {"Run ID": "delivery", "Lifecycle": "remediation", "Requested profile": "standard",
                              "Playbook / version": "playbooks/feature_delivery.md / 1"},
                 "reentry": {"Approval reference": "approved", "Approved plan": str(plan),
                             "Approved plan SHA256": hashlib.sha256(plan.read_bytes()).hexdigest()},
                 "repositories": [{"Repository role": "Execution repository", "Resolved path": str(self.repo),
                                   "Full revision": self.revision}],
                 "worker_results": [{"Worker": "implement", "Outcome": "complete"}]}
        packet = json.dumps(prior).encode()
        (root / "finalization_packet.json").write_bytes(packet)
        (root / "snapshot.json").write_bytes(packet)
        digest = hashlib.sha256(packet).hexdigest()
        failure = {"status": "failed", "stage": "workflow", "reported_by": "Coordinator",
                   "errors": ["worker_fan_in_rejected"],
                   "runtime_closure": "terminal", "run_id": "delivery", "packet_snapshot": str(root / "snapshot.json"),
                   "snapshot_sha256": digest, "packet_sha256": digest}
        (root / "finalization_failure.json").write_text(json.dumps(failure))
        handle, thread, dispatch = "/root/worker", "thread", "2026-11-01T00:00:01Z"
        trace = {"run_id": "delivery", "worker": "implementer", "thread_id": thread,
                 "last_dispatch_at": dispatch, "spawn": {"provider_handle": handle},
                 "audit": {"status": "rejected", "errors": ["worker_fan_in_rejected"]}}
        trace_path = root / "rejected.json"
        trace_path.write_text(json.dumps(trace))
        receipt = {"run_id": "delivery", "trace": str(trace_path), "sha256": hashlib.sha256(trace_path.read_bytes()).hexdigest(),
                   "Provider handle": handle, "Last dispatch at": dispatch}
        ledger = {"thread_mappings": {handle: thread}, "timing": {"open_worker_intervals": 0},
                  "events": [{"Provider handle": handle, "Last dispatch at": dispatch}],
                  "rejected_results": {"implementer": receipt}}
        (root / "runtime_dispatches.json").write_text(json.dumps(ledger))
        (root / "role_bindings.json").write_text(json.dumps({"run_id": "delivery", "bindings": {"implementer": {}}}))
        observations = [{"Provider handle": handle, "Thread ID": thread}]
        planning = {"identity": {"Lifecycle": "planning"}, "claims": []}
        closure = {"terminal_observations": observations, "runtime_closure": [{"Receipt owner": "Coordinator",
                   "Runtime status": "terminal", "Completed worker handles": handle,
                   "Closure evidence or blocker": "verified"}]}
        (root / "runtime_closure.json").write_text(json.dumps(closure))
        with patch("scripts.planning_contracts.terminal_closure_dispatch_errors", return_value=[]), \
             patch("scripts.worker_runtime_evidence.dispatch_audit_errors", return_value=[]), \
             patch("scripts.worker_runtime_evidence._native_terminal_observations", return_value=observations), \
             patch.object(prepare, "_verified_recovery_planning", return_value=planning):
            candidate, restored = prepare._recover_checkout_candidate(root, prior, closure, self.repo, user_source_candidate=True)
            self.assertEqual(candidate["provenance"], "user-provided")
            self.assertEqual(candidate["status"], "unaccepted")
            self.assertEqual(restored, planning)
            self.assertEqual(set(candidate["files"]), {"tracked.txt", "new.txt"})
            with patch("scripts.review_evidence.applicability_errors", return_value=[]), \
                 patch("scripts.planning_contracts._runtime_closed", return_value=True), \
                 patch("scripts.planning_contracts._planning_runtime_closure_errors", return_value=[]), \
                 patch("scripts.runtime_checks.terminal_observation_errors", return_value=[]):
                resumed = prepare._reentry_source(root, "approved again", expected_playbook="feature_delivery",
                                                source_checkout=self.repo, user_source_candidate=True)
                self.assertEqual(resumed["_recovered_candidate"]["files"], candidate["files"])
                self.assertEqual(resumed["claims"], planning["claims"])
            trace_path.write_text("tampered")
            with self.assertRaisesRegex(ValueError, "worker_rejection_receipt_invalid"):
                prepare._recover_checkout_candidate(root, prior, closure, self.repo, user_source_candidate=True)
            trace_path.write_text(json.dumps(trace))
            ledger["timing"]["open_worker_intervals"] = 1
            (root / "runtime_dispatches.json").write_text(json.dumps(ledger))
            with self.assertRaisesRegex(ValueError, "remediation_recovery_evidence_unverified"):
                prepare._recover_checkout_candidate(root, prior, closure, self.repo, user_source_candidate=True)
            ledger["timing"]["open_worker_intervals"] = 0
            (root / "runtime_dispatches.json").write_text(json.dumps(ledger))
            plan.write_text("changed")
            with self.assertRaisesRegex(ValueError, "remediation_recovery_evidence_unverified"):
                prepare._recover_checkout_candidate(root, prior, closure, self.repo, user_source_candidate=True)

            plan.write_text("approved plan")
            audit = {"Worker": "implement", "Provider status": "completed", "Provider handle": handle,
                     "Thread ID": "worker", "Last dispatch at": dispatch, "Trace path": str(trace_path)}
            prior.update(worker_results=[{"Worker": "implement", "Outcome": "blocked"}], runtime_audits=[audit])
            packet = json.dumps(prior).encode()
            (root / "finalization_packet.json").write_bytes(packet)
            (root / "snapshot.json").write_bytes(packet)
            digest = hashlib.sha256(packet).hexdigest()
            failure.update(snapshot_sha256=digest, packet_sha256=digest)
            (root / "finalization_failure.json").write_text(json.dumps(failure))
            ledger["thread_mappings"][handle] = "worker"
            ledger.pop("rejected_results")
            (root / "runtime_dispatches.json").write_text(json.dumps(ledger))
            (root / "role_bindings.json").write_text(json.dumps({"run_id": "delivery", "worker_runtime_guard": "guard"}))
            trace.update(thread_id="worker", status_observation={**audit, "Provider status": "idle"},
                         audit={"status": "passed"}, trace_retrieval=str(self.session))
            trace_path.write_text(json.dumps(trace))
            with patch("scripts.runtime_checks.trace_errors", return_value=[]), \
                 patch("scripts.merge_techops_result.merged_result_errors", return_value=[]), \
                 patch("scripts.recovery_candidate.verify_edit_authorization") as authorization:
                candidate, restored = prepare._recover_checkout_candidate(root, prior, closure, self.repo,
                                                                           user_source_candidate=False)
                self.assertEqual(candidate["status"], "unaccepted")
                self.assertEqual(candidate["files"], self.verify())
                self.assertEqual(restored, planning)
                authorization.assert_called_once()
                (self.repo / "tracked.txt").write_text("changed outside the worker\n")
                with self.assertRaisesRegex(ValueError, "candidate_content_changed"):
                    prepare._recover_checkout_candidate(root, prior, closure, self.repo, user_source_candidate=False)

    def test_user_candidate_can_start_from_a_validated_planning_run(self):
        (self.repo / ".git/info/exclude").write_text(".thoughts/\n")
        root = self.repo / ".thoughts/ITEM/run"
        root.mkdir(parents=True)
        (root / "implementation_plan.md").write_text("approved plan")
        packet = {"identity": {"Run ID": "planning", "Lifecycle": "planning", "State": "ready_for_implementation",
                               "Requested profile": "standard", "Playbook / version": "playbooks/feature_delivery.md / 1"},
                  "repositories": [{"Repository role": "Source checkout", "Resolved path": str(self.repo),
                                    "Full revision": self.revision}]}
        (root / "finalization_packet.json").write_text(json.dumps(packet))
        (root / "runtime_closure.json").write_text(json.dumps({"runtime_closure": [{
            "Receipt owner": "Coordinator", "Runtime status": "released", "Closure evidence or blocker": "closed"}]}))
        with patch("scripts.review_evidence.applicability_errors", return_value=[]), \
             patch("scripts.planning_contracts._runtime_closed", return_value=True), \
             patch("scripts.planning_contracts._planning_runtime_closure_errors", return_value=[]), \
             patch.object(prepare, "_verify_ready_planning", return_value=packet) as validated:
            result = prepare._reentry_source(root, "approved", expected_playbook="feature_delivery",
                                            source_checkout=self.repo, user_source_candidate=True)
            validated.assert_called_once()
            self.assertEqual(result["_recovered_candidate"]["provenance"], "user-provided")
            self.assertEqual(set(result["_recovered_candidate"]["files"]), {"tracked.txt", "new.txt"})

    def test_prepared_continuation_status_projection_keeps_bound_prior_workers(self):
        parent = "00000000-0000-0000-0000-000000000001"
        worker = "00000000-0000-0000-0000-000000000002"
        self.session.write_text(json.dumps({"type": "session_meta", "payload": {"id": parent}}) + "\n")
        root = self.repo / ".thoughts" / "ITEM-1"
        root.mkdir(parents=True)
        bindings = {"run_id": "run", "parent_context": {"parent_thread_id": parent,
                    "related_run_thread_ids": [worker]}}
        (root / "role_bindings.json").write_text(json.dumps(bindings))
        (root / "finalization_packet.json").write_text(json.dumps({"identity": {"Run ID": "run", "State": "in_progress"}}))
        prefix = "provider_runtime" if importlib.util.find_spec("provider_runtime") else "scripts.provider_runtime"
        with patch(prefix + ".current_parent_session", return_value=self.session), \
             patch(prefix + ".prior_run_status_thread_ids", return_value=()), \
             patch.object(prepare, "resolve_repository_paths", return_value=(self.repo, None)):
            self.assertEqual(prepare.status_projection(self.repo, "ITEM-1", self.session, continuation=True)["prior_thread_ids"], [worker])
            (root / "finalization_failure.json").write_text("{}")
            self.assertEqual(prepare.status_projection(self.repo, "ITEM-1", self.session, continuation=True)["prior_thread_ids"], [])
            (root / "finalization_failure.json").unlink()
            bindings["parent_context"]["parent_thread_id"] = worker
            (root / "role_bindings.json").write_text(json.dumps(bindings))
            with self.assertRaisesRegex(ValueError, "prior_run_status_requires_user_authorization"):
                prepare.status_projection(self.repo, "ITEM-1", self.session, continuation=True)

    def test_followup_replays_only_authorized_snapshot_updates(self):
        initial = {"tracked.txt": b"one\nthree\n", "new.txt": b"new\n"}
        self.rows[1]["payload"]["item"]["changes"] = {
            str(self.repo / "tracked.txt"): {"type": "update", "unified_diff": "@@ -1,2 +1,2 @@\n one\n-three\n+four\n"}}
        self.write_session()
        result, touched = replay_followup_candidate(self.repo, self.session, "worker", initial)
        self.assertEqual(result, {"tracked.txt": b"one\nfour\n", "new.txt": b"new\n"})
        self.assertEqual(touched, ["tracked.txt"])
        self.assertEqual((self.repo / "tracked.txt").read_bytes(), initial["tracked.txt"])
        with self.assertRaisesRegex(ValueError, "candidate_worker_session_mismatch"):
            replay_followup_candidate(self.repo, self.session, "other", initial)
        self.rows[1]["payload"]["item"]["changes"][str(self.repo / "other.txt")] = {"type": "add", "content": "new"}
        self.write_session()
        with self.assertRaisesRegex(ValueError, "candidate_followup_edit_outside_snapshot"):
            replay_followup_candidate(self.repo, self.session, "worker", initial)

    def test_recovered_candidate_requires_bound_followup_and_exact_checkout(self):
        root = self.root / "run"
        root.mkdir()
        initial = {"tracked.txt": b"one\nthree\n", "new.txt": b"new\n"}
        self.rows[1]["payload"]["item"]["changes"] = {
            str(self.repo / "tracked.txt"): {"type": "update", "unified_diff": "@@ -1,2 +1,2 @@\n one\n-three\n+four\n"}}
        self.write_session()
        (self.repo / "tracked.txt").write_bytes(b"one\nfour\n")
        candidate = {"status": "unaccepted", "baseline_revision": self.revision}
        trace = {"run_id": "delivery", "worker": "implementer", "audit": {"status": "rejected"},
                 "thread_id": "worker", "trace_retrieval": str(self.session), "last_dispatch_at": "dispatch",
                 "spawn": {"provider_handle": "/root/worker"}}
        trace_path = root / "trace_followup.json"
        trace_path.write_text(json.dumps(trace))
        digest = hashlib.sha256(trace_path.read_bytes()).hexdigest()
        accepted_path = root / "accepted.json"
        accepted_path.write_text(json.dumps({"spawn": {"dispatch_file_sha256": "accepted-dispatch"}}))
        prior = {"identity": {"Run ID": "delivery"}, "runtime_audits": [{"Worker": "implement", "Trace path": str(accepted_path)}],
                 "activation_repairs": {"implementer": {"Attempt": 1, "Provider handle": "/root/worker",
                    "Last dispatch at": "dispatch", "Rejected trace SHA256": digest,
                    "Corrected dispatch SHA256": "accepted-dispatch"}}}
        bindings = {"parent_context": {"provider_session": str(self.session), "parent_thread_id": "parent"},
                    "runtime_evidence": {"run_started_at": "start"}}
        (root / "role_bindings.json").write_text(json.dumps(bindings))
        dispatch = {"worker_contract": {"recovered_candidate": candidate, "before_source_change_guard": "/guard"},
                    "coordinator_execution": {"source_checkout": str(self.repo)}}
        content = "Coordinator initialization: complete\n" + json.dumps(dispatch) + "\nTyped assignment:\n{}"
        with patch.object(prepare, "_accepted_implementer_candidate", return_value=candidate), \
             patch.object(prepare, "_recover_preserved_candidate", return_value={"_contents": initial}), \
             patch(("runtime_checks" if importlib.util.find_spec("runtime_checks") else "scripts.runtime_checks") + "._verified_dispatch_content", return_value=content), \
             patch(("recovery_candidate" if importlib.util.find_spec("recovery_candidate") else "scripts.recovery_candidate") + ".verify_edit_authorization"):
            result = prepare._recover_accepted_candidate(root, prior, self.repo)
            self.assertEqual(result["_contents"], {"tracked.txt": b"one\nfour\n", "new.txt": b"new\n"})
            self.assertEqual(result["status"], "unaccepted")
            (self.repo / "tracked.txt").write_text("tampered\n")
            with self.assertRaisesRegex(ValueError, "candidate_content_changed"):
                prepare._recover_accepted_candidate(root, prior, self.repo)
            (self.repo / "tracked.txt").write_bytes(b"one\nfour\n")
            trace_path.write_text(json.dumps({**trace, "run_id": "other"}))
            with self.assertRaisesRegex(ValueError, "candidate_followup_trace_unverified"):
                prepare._recover_accepted_candidate(root, prior, self.repo)

    def test_rejected_correction_is_replayed_only_with_bound_dispatch_and_checkout(self):
        root = self.root / "run"
        root.mkdir()
        initial = {"tracked.txt": b"one\nthree\n", "new.txt": b"new\n"}
        self.rows[1]["payload"]["item"]["changes"] = {str(self.repo / "tracked.txt"): {
            "type": "update", "unified_diff": "@@ -1,2 +1,2 @@\n one\n-three\n+four\n"}}
        self.write_session()
        (self.repo / "tracked.txt").write_bytes(b"one\nfour\n")
        candidate = {"status": "unaccepted", "baseline_revision": self.revision}
        prior = {"identity": {"Run ID": "delivery"}, "activation_repairs": {"implementer": {
            "Attempt": 1, "Provider handle": "/root/first", "Last dispatch at": "first-time",
            "Rejected trace SHA256": "first-sha", "Corrected dispatch SHA256": "dispatch-sha"}}}
        trace = {"run_id": "delivery", "worker": "implementer", "audit": {"status": "rejected"},
                 "thread_id": "worker", "trace_retrieval": str(self.session), "last_dispatch_at": "second-time",
                 "spawn": {"provider_handle": "/root/second", "dispatch_file_sha256": "dispatch-sha"}}
        (root / "trace_second.json").write_text(json.dumps(trace))
        ledger = {"rejected_results": {"implementer": {"run_id": "delivery", "sha256": "first-sha",
                  "Provider handle": "/root/first", "Last dispatch at": "first-time"}},
                  "thread_mappings": {"/root/second": "worker"}, "timing": {"open_worker_intervals": 0}}
        failure = {"status": "failed", "stage": "workflow", "reported_by": "Coordinator", "runtime_closure": "terminal",
                   "run_id": "delivery", "errors": ["implementer_corrected_result_rejected:context"]}
        closure = {"terminal_observations": [{"Provider handle": "/root/second", "Thread ID": "worker",
                   "Last dispatch at": "second-time", "Provider status": "completed"}]}
        (root / "runtime_dispatches.json").write_text(json.dumps(ledger))
        (root / "finalization_failure.json").write_text(json.dumps(failure))
        bindings = {"recovered_candidate": candidate, "parent_context": {"provider_session": str(self.session),
                    "parent_thread_id": "parent"}, "runtime_evidence": {"run_started_at": "start"}}
        (root / "role_bindings.json").write_text(json.dumps(bindings))
        dispatch = {"worker_contract": {"recovered_candidate": candidate, "before_source_change_guard": "/guard"},
                    "coordinator_execution": {"source_checkout": str(self.repo)}}
        content = "Coordinator initialization: complete\n" + json.dumps(dispatch) + "\nTyped assignment:\n{}"
        with patch.object(prepare, "_recover_stopped_bootstrap_candidate", return_value={"_contents": initial}), \
             patch(("runtime_checks" if importlib.util.find_spec("runtime_checks") else "scripts.runtime_checks") + "._verified_dispatch_content", return_value=content), \
             patch(("recovery_candidate" if importlib.util.find_spec("recovery_candidate") else "scripts.recovery_candidate") + ".verify_edit_authorization"):
            result = prepare._recover_rejected_correction(root, prior, closure, self.repo)
            self.assertEqual(result["_contents"], {"tracked.txt": b"one\nfour\n", "new.txt": b"new\n"})
            self.assertTrue(result["rejected_correction"])
            (self.repo / "tracked.txt").write_text("tampered\n")
            with self.assertRaisesRegex(ValueError, "candidate_content_changed"):
                prepare._recover_rejected_correction(root, prior, closure, self.repo)
            (self.repo / "tracked.txt").write_bytes(b"one\nfour\n")
            trace["spawn"]["dispatch_file_sha256"] = "wrong"
            (root / "trace_second.json").write_text(json.dumps(trace))
            with self.assertRaisesRegex(ValueError, "candidate_followup_trace_unverified"):
                prepare._recover_rejected_correction(root, prior, closure, self.repo)

    def test_accepted_followup_is_replayed_and_must_match_checkout(self):
        root = self.root / "run"
        root.mkdir()
        initial = {"tracked.txt": b"one\nthree\n", "new.txt": b"new\n"}
        self.rows[1]["payload"]["item"]["changes"] = {
            str(self.repo / "tracked.txt"): {"type": "update", "unified_diff": "@@ -1,2 +1,2 @@\n one\n-three\n+four\n"}}
        self.write_session()
        (self.repo / "tracked.txt").write_bytes(b"one\nfour\n")
        candidate = {"status": "unaccepted", "baseline_revision": self.revision}
        trace = {"audit": {"status": "passed"}, "thread_id": "worker", "trace_retrieval": str(self.session),
                 "spawn": {"provider_handle": "/root/worker"}}
        trace_path = root / "implementer_trace.json"
        trace_path.write_text(json.dumps(trace))
        prior = {"identity": {"Run ID": "delivery"}, "runtime_audits": [{"Worker": "implement", "Trace path": str(trace_path)}]}
        (root / "role_bindings.json").write_text(json.dumps({"parent_context": {"provider_session": str(self.session),
            "parent_thread_id": "parent"}, "runtime_evidence": {"run_started_at": "start"}}))
        dispatch = {"worker_contract": {"before_source_change_guard": "/guard"}}
        content = "Coordinator initialization: complete\n" + json.dumps(dispatch) + "\nTyped assignment:\n{}"
        with patch.object(prepare, "_accepted_implementer_candidate", return_value=candidate), \
             patch.object(prepare, "_recover_preserved_candidate", return_value={"_contents": initial}), \
             patch(("runtime_checks" if importlib.util.find_spec("runtime_checks") else "scripts.runtime_checks") + "._verified_dispatch_content", return_value=content), \
             patch(("recovery_candidate" if importlib.util.find_spec("recovery_candidate") else "scripts.recovery_candidate") + ".verify_edit_authorization"):
            result = prepare._recover_current_accepted_candidate(root, prior, self.repo)
            self.assertEqual(result["_contents"], {"tracked.txt": b"one\nfour\n", "new.txt": b"new\n"})
            self.assertEqual(result["base_candidate"], candidate)
            (self.repo / "tracked.txt").write_text("tampered\n")
            with self.assertRaisesRegex(ValueError, "candidate_content_changed"):
                prepare._recover_current_accepted_candidate(root, prior, self.repo)
            (self.repo / "tracked.txt").write_bytes(initial["tracked.txt"])
            self.rows = self.rows[:1]
            self.write_session()
            unchanged = {"_contents": initial, "files": {name: hashlib.sha256(data).hexdigest()
                                                           for name, data in initial.items()}}
            with patch.object(prepare, "_recover_preserved_candidate", return_value=unchanged):
                self.assertEqual(prepare._recover_current_accepted_candidate(root, prior, self.repo), unchanged)
                (self.repo / "tracked.txt").write_text("tampered\n")
                with self.assertRaisesRegex(ValueError, "candidate_content_changed"):
                    prepare._recover_current_accepted_candidate(root, prior, self.repo)

    def test_unmerged_worker_edit_requires_terminal_evidence_and_exact_checkout(self):
        root = self.root / "run"
        root.mkdir()
        initial = {"tracked.txt": b"one\nthree\n", "new.txt": b"new\n"}
        thread = "00000000-0000-0000-0000-000000000003"
        dispatch_at = "2026-10-01T00:00:00Z"
        self.rows[0]["payload"]["id"] = thread
        self.rows[1]["payload"]["item"]["changes"] = {
            str(self.repo / "tracked.txt"): {"type": "update", "unified_diff": "@@ -1,2 +1,2 @@\n one\n-three\n+four\n"}}
        self.write_session()
        (self.repo / "tracked.txt").write_bytes(b"one\nfour\n")
        prior = {"identity": {"Run ID": "delivery", "Lifecycle": "remediation"},
                 "workers": [], "worker_results": [], "runtime_audits": []}
        frozen = json.dumps(prior).encode()
        snapshot = root / "snapshot.json"
        snapshot.write_bytes(frozen)
        digest = hashlib.sha256(frozen).hexdigest()
        failure = {"status": "failed", "stage": "workflow", "reported_by": "Coordinator", "runtime_closure": "terminal",
                   "run_id": "delivery", "packet_snapshot": str(snapshot), "snapshot_sha256": digest, "packet_sha256": digest,
                   "errors": ["parent_context_nonconformant:example"]}
        (root / "finalization_failure.json").write_text(json.dumps(failure))
        ledger = {"thread_mappings": {"/root/worker": thread}, "timing": {"open_worker_intervals": 0}}
        (root / "runtime_dispatches.json").write_text(json.dumps(ledger))
        candidate = {"status": "unaccepted", "baseline_revision": self.revision}
        bindings = {"recovered_candidate": candidate, "parent_context": {"provider_session": str(self.session),
                    "parent_thread_id": "parent"}, "runtime_evidence": {"run_started_at": "start"}}
        (root / "role_bindings.json").write_text(json.dumps(bindings))
        trace = {"run_id": "delivery", "worker": "implementer", "audit": {"status": "passed"}, "thread_id": thread,
                 "last_dispatch_at": dispatch_at,
                 "trace_retrieval": str(self.session), "spawn": {"provider_handle": "/root/worker"}}
        observations = [{"Provider handle": "/root/worker", "Provider status": "completed", "Thread ID": thread,
                         "Last dispatch at": dispatch_at, "Status source": "list_agents",
                         "Observed at": "2026-10-01T00:00:01Z"}]
        from scripts.worker_runtime_evidence import _save_worker_trace
        requested = root / "trace_implementer.json"
        first = {**trace, "status_observation": observations[0]}
        refreshed = {**trace, "status_observation": {**observations[0], "Observed at": "2026-10-01T00:00:02Z",
                     "Status source": "wait_threads", "Provider status": "idle", "Thread status": "idle",
                     "Latest turn started at": dispatch_at, "Latest turn status": "completed", "Latest turn ID": "turn"}}
        _save_worker_trace(requested, first)
        self.assertNotEqual(_save_worker_trace(requested, refreshed), requested)
        dispatch = {"worker_contract": {"recovered_candidate": candidate, "before_source_change_guard": "/guard"},
                    "coordinator_execution": {"source_checkout": str(self.repo)}}
        content = "Coordinator initialization: complete\n" + json.dumps(dispatch) + "\nTyped assignment:\n{}"
        prefix = "" if importlib.util.find_spec("runtime_checks") else "scripts."
        with patch(prefix + "planning_contracts.terminal_closure_dispatch_errors", return_value=[]), \
             patch(prefix + "worker_runtime_evidence.dispatch_audit_errors", return_value=[]), \
             patch(prefix + "worker_runtime_evidence._native_terminal_observations", return_value=observations), \
             patch(prefix + "runtime_checks._verified_dispatch_content", return_value=content), \
             patch(prefix + "recovery_candidate.verify_edit_authorization"), \
             patch.object(prepare, "_verified_recovery_planning"), \
             patch.object(prepare, "_recover_preserved_candidate", return_value={"_contents": initial}):
            result = prepare._recover_unmerged_candidate(root, prior, {"terminal_observations": observations}, self.repo)
            self.assertEqual(result["_contents"], {"tracked.txt": b"one\nfour\n", "new.txt": b"new\n"})
            self.assertTrue(result["unmerged_parent_failure"])
            conflicting = _save_worker_trace(requested, {**refreshed, "tool_trace": [{"type": "function_call"}]})
            with self.assertRaisesRegex(ValueError, "candidate_followup_trace_unverified"):
                prepare._recover_unmerged_candidate(root, prior, {"terminal_observations": observations}, self.repo)
            conflicting.unlink()
            for field, value in (("Latest turn ID", "other-turn"), ("Thread ID", "wrong-thread")):
                conflicting = _save_worker_trace(requested, {**refreshed, "status_observation": {
                    **refreshed["status_observation"], field: value}})
                with self.assertRaisesRegex(ValueError, "candidate_followup_trace_unverified"):
                    prepare._recover_unmerged_candidate(root, prior, {"terminal_observations": observations}, self.repo)
                conflicting.unlink()
            (self.repo / "tracked.txt").write_text("tampered\n")
            with self.assertRaisesRegex(ValueError, "candidate_content_changed"):
                prepare._recover_unmerged_candidate(root, prior, {"terminal_observations": observations}, self.repo)
            (self.repo / "tracked.txt").write_bytes(b"one\nfour\n")
            (root / "finalization_failure.json").write_text(json.dumps({**failure, "runtime_closure": "unverified"}))
            with self.assertRaisesRegex(ValueError, "remediation_recovery_evidence_unverified"):
                prepare._recover_unmerged_candidate(root, prior, {"terminal_observations": observations}, self.repo)

    def test_replay_from_clean_worktree_ignores_other_checkout_changes(self):
        worktree = self.root / "worktree"
        self.git("worktree", "add", "--detach", str(worktree), self.revision)
        (self.repo / "tracked.txt").write_text("unrelated current work")
        (self.repo / "new.txt").unlink()
        paths = ["tracked.txt", "new.txt"]
        contents = replay_candidate(worktree, self.revision, self.session, "worker", self.repo, paths)
        self.assertEqual(contents, {"tracked.txt": b"one\nthree\n", "new.txt": b"new\n"})
        hashes = {name: hashlib.sha256(data).hexdigest() for name, data in contents.items()}
        destination = self.root / "snapshot"
        bad = dict(contents, **{"new.txt": b"tampered"})
        with self.assertRaisesRegex(ValueError, "candidate_content_changed"):
            snapshot_replayed_candidate(destination, hashes, bad)
        self.assertFalse(destination.exists())
        snapshot_replayed_candidate(destination, hashes, contents)
        self.assertEqual((destination / hashes["new.txt"]).read_bytes(), b"new\n")
        with self.assertRaisesRegex(ValueError, "candidate_worker_session_mismatch"):
            replay_candidate(worktree, self.revision, self.session, "other", self.repo, paths)
        with self.assertRaisesRegex(ValueError, "candidate_path_invalid"):
            replay_candidate(worktree, self.revision, self.session, "worker", self.repo, ["../escape"])
        with self.assertRaisesRegex(ValueError, "candidate_recovery_source_checkout_invalid"):
            replay_candidate(worktree, "wrong-revision", self.session, "worker", self.repo, paths)
        change = self.rows[1]["payload"]["item"]["changes"][str(self.repo / "tracked.txt")]
        change["unified_diff"] += "--- /tmp/other\n+++ /tmp/other\n"
        self.write_session()
        with self.assertRaisesRegex(ValueError, "candidate_patch_invalid"):
            replay_candidate(worktree, self.revision, self.session, "worker", self.repo, paths)
        (worktree / "dirty").write_text("other")
        with self.assertRaisesRegex(ValueError, "candidate_recovery_source_checkout_invalid"):
            replay_candidate(worktree, self.revision, self.session, "worker", self.repo, paths)

    def test_snapshot_is_exact_and_atomic_when_candidate_changes(self):
        hashes = self.verify()
        destination = self.root / "snapshot"
        (self.repo / "new.txt").write_text("changed\n")
        with self.assertRaisesRegex(ValueError, "candidate_content_changed"):
            snapshot_candidate(self.repo, destination, hashes)
        self.assertFalse(destination.exists())
        (self.repo / "new.txt").write_text("new\n")
        snapshot_candidate(self.repo, destination, hashes)
        self.assertEqual((destination / hashes["tracked.txt"]).read_bytes(), (self.repo / "tracked.txt").read_bytes())
        stored = destination / hashes["new.txt"]
        self.assertEqual(stored.read_bytes(), (self.repo / "new.txt").read_bytes())
        with self.assertRaisesRegex(ValueError, "candidate_snapshot_destination_invalid"):
            snapshot_candidate(self.repo, destination, hashes)
        recovery.verify_existing_snapshot(destination, hashes)
        (destination / "extra").write_text("unexpected")
        with self.assertRaisesRegex(ValueError, "candidate_snapshot_destination_invalid"):
            recovery.verify_existing_snapshot(destination, hashes)
        (destination / "extra").unlink()
        stored.write_text("tampered")
        with self.assertRaisesRegex(ValueError, "candidate_snapshot_destination_invalid"):
            recovery.verify_existing_snapshot(destination, hashes)
        stored.unlink()
        stored.symlink_to(self.repo / "new.txt")
        with self.assertRaisesRegex(ValueError, "candidate_snapshot_destination_invalid"):
            recovery.verify_existing_snapshot(destination, hashes)

    def test_snapshot_does_not_publish_buildable_source_paths(self):
        contents = {"pkg/new.go": b"package pkg\n", "pkg/BUILD.bazel": b"# build file\n"}
        hashes = {name: hashlib.sha256(data).hexdigest() for name, data in contents.items()}
        destination = candidate_snapshot_root(self.root, "delivery")
        snapshot_replayed_candidate(destination, hashes, contents)
        self.assertEqual({path.name for path in destination.rglob("*")}, set(hashes.values()))
        for name, data in contents.items():
            self.assertEqual((destination / hashes[name]).read_bytes(), data)

    def test_preserved_candidate_revalidates_binding_archive_and_snapshot(self):
        root = self.root / "artifacts"
        root.mkdir()
        worktree = self.root / "worktree"
        self.git("worktree", "add", "--detach", str(worktree), self.revision)
        contents = {"tracked.txt": b"one\nthree\n", "new.txt": b"new\n"}
        hashes = {name: hashlib.sha256(data).hexdigest() for name, data in contents.items()}
        previous = "prior-run"
        snapshot_root = candidate_snapshot_root(root, previous)
        snapshot_replayed_candidate(snapshot_root, hashes, contents)
        archive = root / "runs" / previous
        archive.mkdir(parents=True)
        trace = {"run_id": previous, "worker": "implementer", "audit": {"status": "rejected"},
                 "trace_retrieval": str(self.session), "thread_id": "worker", "spawn": {"provider_handle": "/root/worker"}}
        old_bindings = {"execution_repository": str(self.repo), "parent_context": {"provider_session": str(self.session),
                        "parent_thread_id": "parent"}, "runtime_evidence": {"run_started_at": "start"},
                        "worker_runtime_guard": str(self.root / "guard")}
        old_packet = {"identity": {"Run ID": previous}, "reentry": {"Approved plan SHA256": "plan"}}
        entries = []
        for name, value in (("trace_worker.json", trace), ("role_bindings.json", old_bindings),
                            ("finalization_packet.json", old_packet)):
            data = json.dumps(value).encode()
            (archive / name).write_bytes(data)
            entries.append({"path": name, "snapshot": name, "sha256": hashlib.sha256(data).hexdigest()})
        (archive / "archive_manifest.json").write_text(json.dumps({"run_id": previous, "files": entries}))
        candidate = {"prior_run_id": previous, "status": "unaccepted", "trace_sha256": entries[0]["sha256"],
                     "baseline_revision": self.revision, "files": hashes,
                     "snapshot_files": candidate_snapshot_files(snapshot_root, hashes)}
        packet = {"identity": {"Run ID": "current"}, "reentry": {"Approved plan SHA256": "plan"}}
        bundle_path = root / "worker_activation_packets.json"
        bundle_path.write_text(json.dumps({"packets": {"implementer": {"worker_contract": {"recovered_candidate": candidate}}}}))
        bindings = {"run_id": "current", "source_checkout": str(worktree), "recovered_candidate": candidate,
                    "worker_contracts": {"implementer": {"recovered_candidate": candidate}},
                    "activation_packet_bundle": {"path": str(bundle_path),
                        "sha256": hashlib.sha256(bundle_path.read_bytes()).hexdigest()}}
        (root / "role_bindings.json").write_text(json.dumps(bindings))
        self.assertEqual(prepare._continued_candidate(root, bindings), candidate)
        altered = dict(bindings, recovered_candidate={**candidate, "baseline_revision": "other"})
        with self.assertRaisesRegex(ValueError, "continuation_candidate_binding_invalid"):
            prepare._continued_candidate(root, altered)
        try:
            recovery = importlib.import_module("recovery_candidate")
        except ModuleNotFoundError:
            recovery = importlib.import_module("scripts.recovery_candidate")
        with patch.object(recovery, "verify_edit_authorization"), patch.object(recovery, "replay_candidate", return_value=contents):
            result = prepare._recover_preserved_candidate(root, packet, worktree)
            self.assertEqual(result["_contents"], contents)
            (snapshot_root / hashes["new.txt"]).write_text("tampered")
            with self.assertRaisesRegex(ValueError, "candidate_recovery_snapshot_invalid"):
                prepare._recover_preserved_candidate(root, packet, worktree)
            (snapshot_root / hashes["new.txt"]).write_bytes(contents["new.txt"])
            legacy_root = root / ("recovery_candidate." + previous)
            legacy = {**candidate, "snapshot_files": {str(legacy_root / name): digest for name, digest in hashes.items()}}
            for name, data in contents.items():
                digest = hashes[name]
                (archive / digest).write_bytes(data)
                entries.append({"path": (legacy_root / name).relative_to(root).as_posix(),
                                "snapshot": digest, "sha256": digest})
            (archive / "archive_manifest.json").write_text(json.dumps({"run_id": previous, "files": entries}))
            legacy_result = prepare._recover_candidate_archive(root, packet, worktree, legacy, visited=set(), check_checkout=True)
            self.assertEqual(legacy_result["_contents"], contents)
            (archive / "trace_worker.json").write_text("tampered")
            with self.assertRaisesRegex(ValueError, "candidate_recovery_archive_evidence_invalid"):
                prepare._recover_preserved_candidate(root, packet, worktree)
            (archive / "trace_worker.json").write_bytes(json.dumps(trace).encode())
            for name, data in contents.items():
                (worktree / name).write_bytes(data)
            candidate["source_already_present"] = True
            bundle_path.write_text(json.dumps({"packets": {"implementer": {"worker_contract": {"recovered_candidate": candidate}}}}))
            bindings["activation_packet_bundle"]["sha256"] = hashlib.sha256(bundle_path.read_bytes()).hexdigest()
            (root / "role_bindings.json").write_text(json.dumps(bindings))
            result = prepare._recover_preserved_candidate(root, packet, worktree)
            self.assertTrue(result["source_already_present"])
            self.assertEqual(result["_contents"], contents)
            later_snapshot = candidate_snapshot_root(root, "current")
            snapshot_replayed_candidate(later_snapshot, hashes, contents)
            candidate["snapshot_run_id"] = "current"
            candidate["snapshot_files"] = candidate_snapshot_files(later_snapshot, hashes)
            bundle_path.write_text(json.dumps({"packets": {"implementer": {"worker_contract": {"recovered_candidate": candidate}}}}))
            bindings["activation_packet_bundle"]["sha256"] = hashlib.sha256(bundle_path.read_bytes()).hexdigest()
            (root / "role_bindings.json").write_text(json.dumps(bindings))
            self.assertEqual(prepare._recover_preserved_candidate(root, packet, worktree)["_contents"], contents)
            (worktree / "new.txt").write_text("tampered")
            with self.assertRaisesRegex(ValueError, "candidate_content_changed"):
                prepare._recover_preserved_candidate(root, packet, worktree)

    def test_repeated_recovery_replays_verified_followup_and_rejects_tampering(self):
        root = self.root / "artifacts"
        root.mkdir()
        before = {"tracked.txt": b"one\nthree\n", "new.txt": b"new\n"}
        after = {"tracked.txt": b"one\nfour\n", "new.txt": b"new\n"}
        hashes = lambda values: {name: hashlib.sha256(data).hexdigest() for name, data in values.items()}
        def archive(run, values):
            directory = root / "runs" / run
            directory.mkdir(parents=True, exist_ok=True)
            rows = []
            for name, value in values.items():
                data = value if isinstance(value, bytes) else json.dumps(value).encode()
                (directory / name).write_bytes(data)
                rows.append({"path": name, "snapshot": name, "sha256": hashlib.sha256(data).hexdigest()})
            (directory / "archive_manifest.json").write_text(json.dumps({"run_id": run, "files": rows}))
        def snapshot(run, values):
            directory = candidate_snapshot_root(root, run)
            snapshot_replayed_candidate(directory, hashes(values), values)
            return candidate_snapshot_files(directory, hashes(values))
        base_trace = {"run_id": "first", "worker": "implementer", "audit": {"status": "rejected"},
                      "trace_retrieval": str(self.session), "thread_id": "worker", "spawn": {"provider_handle": "/root/first"}}
        parent = {"provider_session": str(self.session), "parent_thread_id": "parent"}
        bindings = {"execution_repository": str(self.repo), "source_checkout": str(self.repo),
                    "parent_context": parent, "runtime_evidence": {"run_started_at": "start"},
                    "worker_runtime_guard": "/guard"}
        archive("first", {"trace_first.json": base_trace, "trace_copy.json": base_trace, "role_bindings.json": bindings,
                          "finalization_packet.json": {"identity": {"Run ID": "first"}, "reentry": {"Approved plan SHA256": "plan"}}})
        base = {"prior_run_id": "first", "status": "unaccepted", "baseline_revision": self.revision,
                "trace_sha256": hashlib.sha256(json.dumps(base_trace).encode()).hexdigest(), "files": hashes(before),
                "source_already_present": True, "snapshot_files": snapshot("first", before)}
        self.rows[1]["payload"]["item"]["changes"] = {
            str(self.repo / "tracked.txt"): {"type": "update", "unified_diff": "@@ -1,2 +1,2 @@\n one\n-three\n+four\n"}}
        self.write_session()
        (self.repo / "tracked.txt").write_bytes(after["tracked.txt"])
        dispatch = {"run_id": "second", "agent": "implementer", "coordinator_execution": {"source_checkout": str(self.repo)},
                    "worker_contract": {"recovered_candidate": base, "before_source_change_guard": "/guard"}}
        raw = ("Coordinator initialization: complete\n" + json.dumps(dispatch) + "\nTyped assignment:\n{}").encode()
        dispatch_sha = hashlib.sha256(raw).hexdigest()
        trace = {"run_id": "second", "worker": "implementer", "audit": {"status": "rejected"},
                 "trace_retrieval": str(self.session), "thread_id": "worker", "last_dispatch_at": "time",
                 "spawn": {"provider_handle": "/root/followup", "dispatch_file": str(root / "dispatch.txt"), "dispatch_file_sha256": dispatch_sha}}
        accepted = {"run_id": "second", "worker": "implementer", "audit": {"status": "passed"},
                    "spawn": {"dispatch_file": str(root / "dispatch.txt"), "dispatch_file_sha256": dispatch_sha}}
        trace_sha = hashlib.sha256(json.dumps(trace).encode()).hexdigest()
        repair = {"Attempt": 1, "Provider handle": "/root/followup", "Last dispatch at": "time",
                  "Rejected trace SHA256": trace_sha, "Corrected dispatch SHA256": dispatch_sha}
        archived_packet = {"identity": {"Run ID": "second"}, "reentry": {"Approved plan SHA256": "plan"},
                           "activation_repairs": {"implementer": repair},
                           "runtime_audits": [{"Worker": "implement", "Trace path": str(root / "trace_accepted.json")}]}
        receipts = {"dispatch.txt": {"sha256": dispatch_sha, "run_id": "second", "agent": "implementer"}}
        archive("second", {"trace_followup.json": trace, "trace_accepted.json": accepted, "dispatch.txt": raw,
                           "activation_receipts.json": receipts, "role_bindings.json": bindings,
                           "finalization_packet.json": archived_packet})
        candidate = {"prior_run_id": "second", "status": "unaccepted", "trace_sha256": trace_sha,
                     "baseline_revision": self.revision, "files": hashes(after), "source_already_present": True,
                     "snapshot_files": snapshot("second", after), "base_candidate": base}
        prior = {"reentry": {"Approved plan SHA256": "plan"}}
        try:
            recovery = importlib.import_module("recovery_candidate")
        except ModuleNotFoundError:
            recovery = importlib.import_module("scripts.recovery_candidate")
        with patch.object(recovery, "verify_edit_authorization"), patch.object(recovery, "verify_candidate", return_value=hashes(before)):
            result = prepare._recover_candidate_archive(root, prior, self.repo, candidate, visited=set(), check_checkout=True)
            self.assertEqual(result["_contents"], after)
            accepted_trace = {**trace, "worker": "implement", "audit": {"status": "passed"}}
            accepted_sha = hashlib.sha256(json.dumps(accepted_trace).encode()).hexdigest()
            accepted_packet = {**archived_packet, "worker_results": [{"Worker": "implement", "Outcome": "complete"}],
                "runtime_audits": [{"Worker": "implement", "Trace path": str(root / "trace_accepted.json"),
                                    "Provider handle": "/root/followup", "Thread ID": "worker", "Last dispatch at": "time"}]}
            archive("second", {"trace_accepted.json": accepted_trace, "dispatch.txt": raw,
                               "activation_receipts.json": receipts, "role_bindings.json": bindings,
                               "finalization_packet.json": accepted_packet})
            candidate["trace_sha256"] = accepted_sha
            self.assertEqual(prepare._recover_candidate_archive(root, prior, self.repo, candidate,
                                                                visited=set(), check_checkout=True)["_contents"], after)
            unmerged_packet = {"identity": {"Run ID": "second"}, "reentry": {"Approved plan SHA256": "plan"},
                               "workers": [], "worker_results": [], "runtime_audits": []}
            packet_sha = hashlib.sha256(json.dumps(unmerged_packet).encode()).hexdigest()
            failure = {"status": "failed", "stage": "workflow", "reported_by": "Coordinator",
                       "runtime_closure": "terminal", "run_id": "second", "snapshot_sha256": packet_sha,
                       "packet_sha256": packet_sha, "errors": ["parent_context_nonconformant:example"]}
            observation = {"Provider status": "completed", "Provider handle": "/root/followup", "Thread ID": "worker",
                           "Last dispatch at": "time"}
            ledger = {"thread_mappings": {"/root/followup": "worker"}, "timing": {"open_worker_intervals": 0}}
            archive("second", {"trace_accepted.json": accepted_trace, "dispatch.txt": raw,
                               "activation_receipts.json": receipts, "role_bindings.json": bindings,
                               "finalization_packet.json": unmerged_packet, "finalization_failure.json": failure,
                               "runtime_closure.json": {"terminal_observations": [observation]}, "runtime_dispatches.json": ledger})
            candidate["unmerged_parent_failure"] = True
            self.assertEqual(prepare._recover_candidate_archive(root, prior, self.repo, candidate,
                                                                visited=set(), check_checkout=True)["_contents"], after)
            archive("second", {"trace_accepted.json": accepted_trace, "dispatch.txt": raw,
                               "activation_receipts.json": receipts, "role_bindings.json": bindings,
                               "finalization_packet.json": unmerged_packet,
                               "finalization_failure.json": {**failure, "runtime_closure": "unverified"},
                               "runtime_closure.json": {"terminal_observations": [observation]}, "runtime_dispatches.json": ledger})
            with self.assertRaisesRegex(ValueError, "candidate_followup_trace_unverified"):
                prepare._recover_candidate_archive(root, prior, self.repo, candidate, visited=set(), check_checkout=True)
            archive("second", {"trace_accepted.json": accepted_trace, "dispatch.txt": raw,
                               "activation_receipts.json": receipts, "role_bindings.json": bindings,
                               "finalization_packet.json": unmerged_packet, "finalization_failure.json": failure,
                               "runtime_closure.json": {"terminal_observations": [observation]}, "runtime_dispatches.json": ledger})
            (root / "runs" / "second" / "dispatch.txt").write_text("tampered")
            with self.assertRaisesRegex(ValueError, "candidate_recovery_archive_evidence_invalid"):
                prepare._recover_candidate_archive(root, prior, self.repo, candidate, visited=set(), check_checkout=True)
            first = {"run_id": "second", "worker": "implementer", "audit": {"status": "rejected"},
                     "thread_id": "first-thread", "last_dispatch_at": "first-time",
                     "spawn": {"provider_handle": "/root/first"}}
            first_sha = hashlib.sha256(json.dumps(first).encode()).hexdigest()
            correction_packet = {**unmerged_packet, "activation_repairs": {"implementer": {
                "Attempt": 1, "Provider handle": "/root/first", "Last dispatch at": "first-time",
                "Rejected trace SHA256": first_sha, "Corrected dispatch SHA256": dispatch_sha}}}
            correction_sha = hashlib.sha256(json.dumps(correction_packet).encode()).hexdigest()
            correction_failure = {**failure, "snapshot_sha256": correction_sha, "packet_sha256": correction_sha,
                                  "errors": ["implementer_corrected_result_rejected:context"]}
            correction_ledger = {"thread_mappings": {"/root/first": "first-thread", "/root/followup": "worker"},
                "timing": {"open_worker_intervals": 0}, "rejected_results": {"implementer": {
                    "trace": str(root / "trace_first.json"), "run_id": "second", "sha256": first_sha,
                    "Provider handle": "/root/first", "Last dispatch at": "first-time"}}}
            archive("second", {"trace_first.json": first, "trace_followup.json": trace, "dispatch.txt": raw,
                               "activation_receipts.json": receipts, "role_bindings.json": bindings,
                               "finalization_packet.json": correction_packet, "finalization_failure.json": correction_failure,
                               "runtime_closure.json": {"terminal_observations": [observation]},
                               "runtime_dispatches.json": correction_ledger})
            candidate.pop("unmerged_parent_failure")
            candidate.update({"rejected_correction": True, "trace_sha256": trace_sha})
            self.assertEqual(prepare._recover_candidate_archive(root, prior, self.repo, candidate,
                                                                visited=set(), check_checkout=True)["_contents"], after)
            (root / "runs" / "second" / "trace_first.json").write_text("tampered")
            with self.assertRaisesRegex(ValueError, "candidate_recovery_archive_evidence_invalid"):
                prepare._recover_candidate_archive(root, prior, self.repo, candidate, visited=set(), check_checkout=True)

    def test_reviewer_archive_recovers_candidate_through_accepted_implementer_trace(self):
        from scripts.review_evidence import PLAN_FIXTURE, delivery_evidence_fixture

        repository, review, _ = delivery_evidence_fixture(self.root)
        root = self.root / "reviewed-artifacts"
        root.mkdir()
        run_id = "reviewed-run"
        artifact_archive = root / "runs" / run_id
        artifact_archive.mkdir(parents=True)
        contents = {"asset.py": (repository / "asset.py").read_bytes()}
        hashes = {name: hashlib.sha256(data).hexdigest() for name, data in contents.items()}
        snapshot_root = candidate_snapshot_root(root, run_id)
        snapshot_replayed_candidate(snapshot_root, hashes, contents)

        implement_dispatch_path = root / "implement_dispatch.md"
        review_dispatch_path = root / "review_dispatch.md"

        def dispatch(agent, recovered_candidate):
            packet = {"run_id": run_id, "agent": agent,
                      "coordinator_execution": {"source_checkout": str(repository)},
                      "worker_contract": {"recovered_candidate": recovered_candidate}}
            return ("Coordinator initialization: complete\n" + json.dumps(packet)
                    + "\nTyped assignment:\n{}\n").encode()

        implement_dispatch = dispatch("implementer", None)
        review_dispatch = dispatch("reviewer", None)
        implement_dispatch_path.write_bytes(implement_dispatch)
        review_dispatch_path.write_bytes(review_dispatch)
        implement_time = "2026-11-01T10:00:00Z"
        review_time = "2026-11-01T10:05:00Z"
        implement_trace = {
            "run_id": run_id, "worker": "implementer", "audit": {"status": "passed"},
            "trace_retrieval": str(self.session), "thread_id": "worker", "last_dispatch_at": implement_time,
            "status_observation": {"Provider handle": "/root/implement", "Thread ID": "worker",
                                   "Last dispatch at": implement_time},
            "spawn": {"agent": "implementer", "provider_handle": "/root/implement", "thread_id": "worker",
                      "dispatch_file": str(implement_dispatch_path),
                      "dispatch_file_sha256": hashlib.sha256(implement_dispatch).hexdigest()},
        }
        review_trace = {
            "run_id": run_id, "worker": "reviewer", "audit": {"status": "passed"},
            "result_artifact": {"output_sha256": hashlib.sha256(review.encode()).hexdigest()},
            "trace_retrieval": str(self.session), "thread_id": "review-worker", "last_dispatch_at": review_time,
            "status_observation": {"Provider handle": "/root/review", "Thread ID": "review-worker",
                                   "Last dispatch at": review_time},
            "spawn": {"agent": "reviewer", "provider_handle": "/root/review", "thread_id": "review-worker",
                      "dispatch_file": str(review_dispatch_path),
                      "dispatch_file_sha256": hashlib.sha256(review_dispatch).hexdigest()},
        }
        implement_path = root / "implement.trace.json"
        review_path = root / "review-proof.capture"
        implement_audit = {"Worker": "implement", "Provider handle": "/root/implement",
                           "Provider status": "completed", "Thread ID": "worker",
                           "Last dispatch at": implement_time, "Trace path": str(implement_path)}
        review_audit = {"Worker": "review", "Provider handle": "/root/review",
                        "Provider status": "completed", "Thread ID": "review-worker",
                        "Last dispatch at": review_time, "Trace path": str(review_path)}
        original = {
            "source_checkout": str(repository), "execution_repository": str(repository),
            "parent_context": {"provider_session": str(self.session), "parent_thread_id": "parent"},
            "runtime_evidence": {"run_started_at": "start"},
            "worker_runtime_guard": str(root / "worker-runtime-guard"),
        }
        original_packet = {
            "identity": {"Run ID": run_id}, "reentry": {"Approved plan SHA256": "plan"},
            "worker_results": [{"Worker": "implement", "Outcome": "complete"},
                               {"Worker": "review", "Outcome": "complete"}],
            "runtime_audits": [implement_audit, review_audit],
        }
        receipts = {
            implement_dispatch_path.name: {"sha256": hashlib.sha256(implement_dispatch).hexdigest(),
                                           "run_id": run_id, "agent": "implementer"},
            review_dispatch_path.name: {"sha256": hashlib.sha256(review_dispatch).hexdigest(),
                                        "run_id": run_id, "agent": "reviewer"},
        }

        archived_files = {
            "code_review.md": review.encode(), "implementation_plan.md": PLAN_FIXTURE.encode(),
            "role_bindings.json": json.dumps(original).encode(),
            "finalization_packet.json": json.dumps(original_packet).encode(),
            "activation_receipts.json": json.dumps(receipts).encode(),
            "implement.trace.json": json.dumps(implement_trace).encode(),
            "review-proof.capture": json.dumps(review_trace).encode(),
            implement_dispatch_path.name: implement_dispatch,
            review_dispatch_path.name: review_dispatch,
        }
        manifest_rows = []
        for name, data in archived_files.items():
            (artifact_archive / name).write_bytes(data)
            manifest_rows.append({"path": name, "snapshot": name, "sha256": hashlib.sha256(data).hexdigest()})
        (artifact_archive / "archive_manifest.json").write_text(
            json.dumps({"run_id": run_id, "files": manifest_rows}))
        candidate = {
            "prior_run_id": run_id, "status": "unaccepted",
            "trace_sha256": hashlib.sha256(archived_files["review-proof.capture"]).hexdigest(),
            "baseline_revision": subprocess.check_output(
                ["git", "-C", str(repository), "rev-parse", "HEAD"], text=True).strip(),
            "files": hashes, "source_already_present": True,
            "snapshot_run_id": run_id,
            "snapshot_files": candidate_snapshot_files(snapshot_root, hashes),
        }
        prior = {"reentry": {"Approved plan SHA256": "plan"}}
        with patch.dict(sys.modules, {"recovery_candidate": recovery}), \
                patch.object(recovery, "verify_edit_authorization") as edit_authorization, \
                patch.object(recovery, "verify_candidate") as candidate_replay:
            result = prepare._recover_candidate_archive(root, prior, repository, candidate,
                                                        visited=set(), check_checkout=True)
        self.assertEqual(result["_contents"], contents)
        self.assertTrue(result["source_already_present"])
        edit_authorization.assert_not_called()
        candidate_replay.assert_not_called()

        invalid_packet = json.loads(archived_files["finalization_packet.json"])
        invalid_packet["runtime_audits"][0]["Provider status"] = "failed"
        invalid_packet_bytes = json.dumps(invalid_packet).encode()
        (artifact_archive / "finalization_packet.json").write_bytes(invalid_packet_bytes)
        manifest_path = artifact_archive / "archive_manifest.json"
        manifest = json.loads(manifest_path.read_text())
        packet_row = next(row for row in manifest["files"] if row["path"] == "finalization_packet.json")
        packet_row["sha256"] = hashlib.sha256(invalid_packet_bytes).hexdigest()
        manifest_path.write_text(json.dumps(manifest))
        with patch.dict(sys.modules, {"recovery_candidate": recovery}), \
                patch.object(recovery, "verify_edit_authorization"):
            with self.assertRaisesRegex(ValueError, "candidate_recovery_archive_evidence_invalid"):
                prepare._recover_candidate_archive(root, prior, repository, candidate,
                                                   visited=set(), check_checkout=True)

    def test_activation_requires_assigned_unchanged_snapshot(self):
        worktree = self.root / "worktree"
        self.git("worktree", "add", "--detach", str(worktree), self.revision)
        candidate = self.root / "candidate.txt"
        candidate.write_text("verified")
        digest = hashlib.sha256(candidate.read_bytes()).hexdigest()
        packet = {"finalization_packet": str(self.root / "packet.json"), "required_prefix": "Ready",
                  "run_id": "new-run", "agent": "implementer", "coordinator_execution": {"source_checkout": str(worktree)},
                  "worker_contract": {"recovered_candidate": {"status": "unaccepted",
                                                               "baseline_revision": self.revision,
                                                               "snapshot_files": {str(candidate): digest}}}}
        with self.assertRaisesRegex(ValueError, "recovered_candidate_assignment_required"):
            activation_message(packet, {"objective": "implement"})
        assignment = {"objective": "implement", "input_paths": [str(candidate)]}
        self.assertIn(str(candidate), activation_message(packet, assignment))
        (worktree / "unexpected.txt").write_text("dirty")
        with self.assertRaisesRegex(ValueError, "recovered_candidate_source_checkout_changed"):
            activation_message(packet, assignment)
        (worktree / "unexpected.txt").unlink()
        candidate.write_text("tampered")
        with self.assertRaisesRegex(ValueError, "recovered_candidate_snapshot_changed"):
            activation_message(packet, assignment)

    def test_activation_accepts_only_the_exact_existing_candidate(self):
        hashes = self.verify()
        snapshot = self.root / "snapshot"
        snapshot_candidate(self.repo, snapshot, hashes)
        files = candidate_snapshot_files(snapshot, hashes)
        packet = {"finalization_packet": str(self.root / "packet.json"), "required_prefix": "Ready",
                  "run_id": "new-run", "agent": "implementer", "coordinator_execution": {"source_checkout": str(self.repo)},
                  "worker_contract": {"recovered_candidate": {"status": "unaccepted", "baseline_revision": self.revision,
                      "files": hashes, "snapshot_files": files, "source_already_present": True}}}
        assignment = {"objective": "review and complete"}
        self.assertIn("unaccepted", activation_message(packet, assignment))
        (self.repo / "tracked.txt").write_text("tampered")
        with self.assertRaisesRegex(ValueError, "recovered_candidate_source_checkout_changed"):
            activation_message(packet, assignment)
        (self.repo / "tracked.txt").write_text("one\nthree\n")
        (self.repo / "extra.txt").write_text("unrelated work")
        with self.assertRaisesRegex(ValueError, "recovered_candidate_source_checkout_changed"):
            activation_message(packet, assignment)
        (self.repo / "extra.txt").unlink()
        self.git("add", "tracked.txt")
        with self.assertRaisesRegex(ValueError, "recovered_candidate_source_checkout_changed"):
            activation_message(packet, assignment)
        Path(next(iter(files))).write_text("tampered snapshot")
        with self.assertRaisesRegex(ValueError, "recovered_candidate_snapshot_changed"):
            activation_message(packet, assignment)

    def test_preparation_supplies_unaccepted_snapshot_to_implementer(self):
        hashes = self.verify()
        initial = prepare.prepare_run(self.repo, "CASE-1", "techops_issue_remediation", None, False)
        root = Path(initial["artifact_root"])
        (root / "implementation_plan.md").write_text("approved plan\n")
        (root / "runtime_dispatches.json").write_text('{"rejected_results":{"worker":"preserve"}}\n')
        (root / "activation_receipts.json").write_text('{"old":"preserve"}\n')
        packet = json.loads(Path(initial["finalization_packet"]).read_text())
        contents = {name: (self.repo / name).read_bytes() for name in hashes}
        packet["_recovered_candidate"] = {"prior_run_id": packet["identity"]["Run ID"],
                                          "status": "unaccepted", "files": hashes, "baseline_revision": self.revision,
                                          "_contents": contents}
        self.git("checkout", "--", "tracked.txt")
        (self.repo / "new.txt").unlink()
        (self.repo / "unrelated.txt").write_text("unrelated work")
        worktree = self.root / "worktree"
        self.git("worktree", "add", "--detach", str(worktree), self.revision)
        with patch.object(prepare, "_reentry_source", return_value=packet), \
             patch.object(prepare, "resolve_repository_paths", return_value=(self.repo, worktree)):
            recovered = prepare.prepare_run(self.repo, "CASE-1", "techops_issue_remediation", None, True,
                                            remediation_reentry=True, approval_reference="approved")
        contract = recovered["worker_contracts"]["implementer"]
        snapshot = contract["recovered_candidate"]
        self.assertEqual(snapshot["status"], "unaccepted")
        self.assertEqual(set(snapshot["snapshot_files"].values()), set(hashes.values()))
        bundle = json.loads(Path(recovered["activation_packet_bundle"]["path"]).read_text())
        launch = bundle["packets"]["implementer"]
        assignment = {"objective": "verify and implement", "input_paths": list(snapshot["snapshot_files"])}
        self.assertIn("unaccepted", activation_message(launch, assignment))
        self.assertEqual(json.loads(Path(recovered["finalization_packet"]).read_text())["worker_results"], [])
        archive = Path(recovered["archived_prior_run"])
        manifest = json.loads((archive / "archive_manifest.json").read_text())
        for name in ("runtime_dispatches.json", "activation_receipts.json"):
            self.assertFalse((root / name).exists())
            entry = next(row for row in manifest["files"] if row["path"] == name)
            self.assertEqual(hashlib.sha256((archive / entry["snapshot"]).read_bytes()).hexdigest(), entry["sha256"])

    def test_preparation_and_activation_keep_an_existing_unaccepted_candidate(self):
        hashes = self.verify()
        contents = {name: (self.repo / name).read_bytes() for name in hashes}
        initial = prepare.prepare_run(self.repo, "CASE-EXISTING", "techops_issue_remediation", None, False)
        root = Path(initial["artifact_root"])
        (root / "implementation_plan.md").write_text("approved plan\n")
        prior = json.loads(Path(initial["finalization_packet"]).read_text())
        prior["_recovered_candidate"] = {"prior_run_id": prior["identity"]["Run ID"], "status": "unaccepted",
            "files": hashes, "baseline_revision": self.revision, "source_already_present": True, "_contents": contents}
        worktree = self.root / "worktree"
        self.git("worktree", "add", "--detach", str(worktree), self.revision)
        for name, data in contents.items():
            (worktree / name).write_bytes(data)
        with patch.object(prepare, "_reentry_source", return_value=prior), \
             patch.object(prepare, "resolve_repository_paths", return_value=(self.repo, worktree)):
            recovered = prepare.prepare_run(self.repo, "CASE-EXISTING", "techops_issue_remediation", None, True,
                                            remediation_reentry=True, approval_reference="approved")
        candidate = recovered["worker_contracts"]["implementer"]["recovered_candidate"]
        self.assertTrue(candidate["source_already_present"])
        self.assertIn("Do not reset or reapply it", recovered["worker_contracts"]["implementer"]["instructions"])
        bundle = json.loads(Path(recovered["activation_packet_bundle"]["path"]).read_text())
        assignment = {"objective": "review candidate", "input_paths": list(candidate["snapshot_files"])}
        self.assertIn("unaccepted", activation_message(bundle["packets"]["implementer"], assignment))
        for name, data in contents.items():
            self.assertEqual((worktree / name).read_bytes(), data)

    def test_feature_preparation_assigns_user_candidate(self):
        (self.repo / ".git/info/exclude").write_text(".thoughts/\n")
        inputs = {"inputs": [{"Input ID": "IN-1", "Input or artifact": "task",
                              "Source or path": "Current user request", "Authority": "User", "Status": "Approved"}]}
        candidate_input = {"Input ID": "IN-2", "Input or artifact": "existing changes",
                           "Source or path": "Current user request and checkout", "Authority": "User", "Status": "Approved",
                           "Classification": "unaccepted source candidate"}
        for mode in ("fresh", "recovered"):
            with self.subTest(mode=mode):
                item = "CASE-" + mode
                initial = prepare.prepare_run(self.repo, item, "feature_delivery", None, False, input_data=inputs)
                root = Path(initial["artifact_root"])
                (root / "implementation_plan.md").write_text("approved plan\n")
                prior = json.loads(Path(initial["finalization_packet"]).read_text())
                prior["identity"]["Lifecycle"] = "planning" if mode == "fresh" else "remediation"
                prior["_recovered_candidate"] = recovery.user_candidate(self.repo, self.revision, prior["identity"]["Run ID"])
                for field, value in (("Authority", "Other"), ("Status", "Pending")):
                    with patch.object(prepare, "_reentry_source", side_effect=ValueError("stop")) as reentry:
                        with self.assertRaisesRegex(ValueError, "stop"):
                            prepare.prepare_run(self.repo, item, "feature_delivery", None, True,
                                remediation_reentry=True, approval_reference="approved",
                                input_data={"inputs": [inputs["inputs"][0], {**candidate_input, field: value}]})
                    self.assertFalse(reentry.call_args.kwargs["user_source_candidate"])
                with patch.object(prepare, "_reentry_source", return_value=prior) as reentry:
                    prepared = prepare.prepare_run(self.repo, item, "feature_delivery", None, True,
                        remediation_reentry=True, approval_reference="approved",
                        input_data={"inputs": [*inputs["inputs"], candidate_input]})
                self.assertTrue(reentry.call_args.kwargs["user_source_candidate"])
                candidate = prepared["worker_contracts"]["implementer"]["recovered_candidate"]
                self.assertEqual(candidate["provenance"], "user-provided")
                bundle = json.loads(Path(prepared["activation_packet_bundle"]["path"]).read_text())
                assignment = {"objective": "review candidate", "input_paths": list(candidate["snapshot_files"])}
                self.assertIn("unaccepted", activation_message(bundle["packets"]["implementer"], assignment))
                self.assertEqual(json.loads(Path(prepared["finalization_packet"]).read_text())["worker_results"], [])
                (self.repo / "tracked.txt").write_text("changed after preparation\n")
                with self.assertRaisesRegex(ValueError, "recovered_candidate_source_checkout_changed"):
                    activation_message(bundle["packets"]["implementer"], assignment)
                (self.repo / "tracked.txt").write_text("one\nthree\n")
                (self.repo / "tracked.txt").chmod(candidate["modes"]["tracked.txt"] ^ 0o100)
                with self.assertRaisesRegex(ValueError, "recovered_candidate_source_checkout_changed"):
                    activation_message(bundle["packets"]["implementer"], assignment)
                (self.repo / "tracked.txt").chmod(candidate["modes"]["tracked.txt"])

    def test_linked_worktree_candidate_snapshot_uses_source_checkout(self):
        (self.repo / ".git/info/exclude").write_text(".thoughts/\n")
        worktree = self.root / "worktree"
        self.git("worktree", "add", "--detach", str(worktree), self.revision)
        inputs = {"inputs": [{"Input ID": "task", "Input or artifact": "task", "Source or path": "User",
                              "Authority": "User", "Status": "Approved"}]}
        initial = prepare.prepare_run(worktree, "CASE-LINKED", "feature_delivery", None, False, input_data=inputs)
        root = Path(initial["artifact_root"])
        (root / "implementation_plan.md").write_text("approved plan\n")
        prior = json.loads(Path(initial["finalization_packet"]).read_text())
        (worktree / "tracked.txt").write_text("candidate from worktree\n")
        prior["_recovered_candidate"] = recovery.user_candidate(worktree, self.revision, prior["identity"]["Run ID"])
        candidate_input = {"Input ID": "candidate", "Input or artifact": "changes", "Source or path": "User",
                           "Authority": "User", "Status": "Approved", "Classification": "unaccepted source candidate"}
        with patch.object(prepare, "_reentry_source", return_value=prior):
            result = prepare.prepare_run(worktree, "CASE-LINKED", "feature_delivery", None, True,
                remediation_reentry=True, approval_reference="approved", input_data={"inputs": [candidate_input]})
        candidate = result["worker_contracts"]["implementer"]["recovered_candidate"]
        self.assertEqual(Path(next(iter(candidate["snapshot_files"]))).read_text(), "candidate from worktree\n")
        self.assertEqual((self.repo / "tracked.txt").read_text(), "one\nthree\n")

    def test_planning_reentry_reconciles_source_checkout_before_mutation(self):
        (self.repo / ".git/info/exclude").write_text(".thoughts/\n")
        worktree = self.root / "worktree"
        self.git("worktree", "add", "--detach", str(worktree), self.revision)
        inputs = {"inputs": [{"Input ID": "task", "Input or artifact": "task", "Source or path": "User",
                              "Authority": "User", "Status": "Approved"}]}
        initial = prepare.prepare_run(worktree, "CASE-SOURCE", "feature_delivery", None, False, input_data=inputs)
        root = Path(initial["artifact_root"])
        (root / "implementation_plan.md").write_text("approved plan\n")
        prior = json.loads(Path(initial["finalization_packet"]).read_text())
        before = Path(initial["finalization_packet"]).read_bytes()
        with patch.object(prepare, "_reentry_source", return_value=prior):
            for mode in ("remediation_reentry", "planning_recovery"):
                with self.subTest(mode=mode), self.assertRaisesRegex(ValueError, "reentry_source_checkout_mismatch"):
                    prepare.prepare_run(self.repo, "CASE-SOURCE", "feature_delivery", None, True,
                        approval_reference="approved", input_data=inputs, **{mode: True})
            self.assertEqual(Path(initial["finalization_packet"]).read_bytes(), before)
            subprocess.run(["git", "-C", str(worktree), "commit", "--allow-empty", "-qm", "new revision"], check=True)
            with self.assertRaisesRegex(ValueError, "reentry_source_checkout_mismatch"):
                prepare.prepare_run(worktree, "CASE-SOURCE", "feature_delivery", None, True,
                    remediation_reentry=True, approval_reference="approved", input_data=inputs)
            subprocess.run(["git", "-C", str(worktree), "reset", "--hard", self.revision], check=True, capture_output=True)
            self.git("checkout", "--", "tracked.txt")
            (self.repo / "new.txt").unlink()
            result = prepare.prepare_run(self.repo, "CASE-SOURCE", "feature_delivery", None, True,
                remediation_reentry=True, approval_reference="approved", input_data=inputs)
        self.assertEqual(result["source_checkout"], str(self.repo))

    def test_source_revision_advance_is_explicit_and_requires_unchanged_candidate_baseline(self):
        (self.repo / "unrelated.txt").write_text("other\n")
        self.git("add", "unrelated.txt")
        self.git("commit", "-qm", "unrelated")
        with self.assertRaisesRegex(ValueError, "candidate_revision_changed"):
            self.verify()
        paths = ["tracked.txt", "new.txt"]
        self.assertEqual(set(verify_candidate(self.repo, self.revision, self.session, "worker", paths,
                                              allow_source_revision_advance=True)), set(paths))
        self.git("add", "tracked.txt")
        self.git("commit", "-qm", "changed candidate baseline")
        with self.assertRaisesRegex(ValueError, "candidate_baseline_files_changed"):
            verify_candidate(self.repo, self.revision, self.session, "worker", paths,
                             allow_source_revision_advance=True)

    def test_rejects_tampering_extra_files_and_wrong_session(self):
        (self.repo / "tracked.txt").write_text("one\nother\n")
        with self.assertRaisesRegex(ValueError, "candidate_content_changed"):
            self.verify()
        (self.repo / "tracked.txt").write_text("one\nthree\n")
        (self.repo / "extra.txt").write_text("unexpected")
        with self.assertRaisesRegex(ValueError, "candidate_changed_paths_mismatch"):
            self.verify()
        (self.repo / "extra.txt").unlink()
        with self.assertRaisesRegex(ValueError, "candidate_worker_session_mismatch"):
            self.verify(thread="other")
        with self.assertRaisesRegex(ValueError, "candidate_path_invalid"):
            self.verify(paths=["../outside"])

    def test_rejects_missing_records_and_staged_changes(self):
        self.rows.pop()
        self.write_session()
        with self.assertRaisesRegex(ValueError, "candidate_edit_records_missing"):
            self.verify()
        self.git("add", "tracked.txt")
        with self.assertRaisesRegex(ValueError, "candidate_staged_changes"):
            self.verify()

    def test_rejects_patch_headers_and_symlink_paths(self):
        change = self.rows[1]["payload"]["item"]["changes"][str(self.repo / "tracked.txt")]
        change["unified_diff"] += "--- /tmp/other\n+++ /tmp/other\n"
        self.write_session()
        with self.assertRaisesRegex(ValueError, "candidate_patch_invalid"):
            self.verify()
        (self.repo / "new.txt").unlink()
        (self.repo / "new.txt").symlink_to(self.root / "outside")
        with self.assertRaisesRegex(ValueError, "candidate_path_invalid"):
            self.verify()

    def test_source_guard_must_precede_edits_and_remain_allowed(self):
        guard, packet = self.root / "guard.py", self.root / "packet.json"
        parent = self.root / "parent.jsonl"
        self.rows[1]["timestamp"] = "2026-01-01T00:00:02Z"
        self.write_session()
        action = {"type": "event_msg", "timestamp": "2026-01-01T00:00:01Z", "payload": {
            "type": "item_completed", "item": {"type": "CommandExecution",
                "command": ["bash", "-lc", f"python3 {guard} --before-source-change {packet} "
                            "--implementer-handle /root/worker --provider-status running"],
                "status": "completed", "exit_code": 0, "aggregated_output": '{"status":"allowed"}'}}}
        def write_parent(*events):
            parent.write_text("".join(json.dumps(row) + "\n" for row in [
                {"type": "session_meta", "payload": {"id": "parent"}}, *events]))
        bindings = {"parent_context": {"provider_session": str(parent), "parent_thread_id": "parent"},
                    "runtime_evidence": {"run_started_at": "2026-01-01T00:00:00Z"}}
        def check():
            return verify_edit_authorization(bindings, self.session, "worker", guard, packet,
                                             "/root/worker", self.repo, ["tracked.txt", "new.txt"])
        write_parent(action)
        self.assertIsNone(check())
        earlier = self.root / "earlier-parent.jsonl"
        earlier.write_bytes(parent.read_bytes())
        write_parent()
        with self.assertRaisesRegex(ValueError, "candidate_source_guard_missing"):
            check()
        bindings["runtime_evidence"]["identity_sessions"] = [str(earlier)]
        self.assertIsNone(check())
        denied = json.loads(json.dumps(action))
        denied["timestamp"] = "2026-01-01T00:00:01.5Z"
        denied["payload"]["item"]["exit_code"] = 2
        write_parent(denied)
        with self.assertRaisesRegex(ValueError, "candidate_source_guard_missing"):
            check()
        del bindings["runtime_evidence"]["identity_sessions"]
        write_parent(action)
        for path in (parent, self.session):
            with path.open("a") as stream:
                stream.write("{")
        self.assertIsNone(check())
        with parent.open("a") as stream:
            stream.write("\n")
        with self.assertRaisesRegex(ValueError, "candidate_authorization_evidence_unavailable"):
            check()
        self.write_session()
        malformed = {"type": "event_msg", "timestamp": "2026-01-01T00:00:01.5Z", "payload": {
            "type": "item_completed", "item": {"type": "CommandExecution",
                "command": ["bash", "-lc", "printf 'unclosed"], "status": "completed"}}}
        write_parent(action, malformed)
        self.assertIsNone(check())
        malformed["payload"]["item"]["command"][2] = f"python3 {guard} 'unclosed"
        write_parent(action, malformed)
        with self.assertRaisesRegex(ValueError, "candidate_source_guard_missing"):
            check()
        warning = ("WARNING: proceeding, even though we could not create PATH aliases: "
                   "Operation not permitted (os error 1)\n")
        action["payload"]["item"]["aggregated_output"] = warning + '{"status":"allowed"}'
        write_parent(action)
        self.assertIsNone(check())
        action["payload"]["item"]["aggregated_output"] = "Unexpected output\n" + warning + '{"status":"allowed"}'
        write_parent(action)
        with self.assertRaisesRegex(ValueError, "candidate_source_guard_missing"):
            check()
        action["payload"]["item"]["aggregated_output"] = '{"status":"allowed"}'
        action["timestamp"] = "2026-01-01T00:00:03Z"
        write_parent(action)
        with self.assertRaisesRegex(ValueError, "candidate_source_guard_missing"):
            check()
        action["timestamp"] = "2026-01-01T00:00:01Z"
        action["payload"]["item"]["exit_code"] = 2
        write_parent(action)
        with self.assertRaisesRegex(ValueError, "candidate_source_guard_missing"):
            check()

    def test_same_worker_keeps_source_guard_evidence_after_package_refresh(self):
        from scripts import runtime_checks as checks

        packet, parent = self.root / "finalization_packet.json", self.root / "parent.jsonl"
        old_guard = self.root / "old" / "validate_worker_runtime.py"
        new_guard = self.root / "new" / "validate_worker_runtime.py"
        handle = "/root/implementer"
        activation = {"run_id": "current", "coordinator_execution": {"source_checkout": str(self.repo)},
                      "worker_contract": {"recovered_candidate": {"files": {"tracked.txt": "digest"}},
                                          "before_source_change_guard": str(new_guard)}}
        previous = {**activation, "worker_contract": {**activation["worker_contract"],
                                                      "before_source_change_guard": str(old_guard)}}
        ledger = {"provider_session": str(parent), "parent_thread_id": "parent", "identity_sessions": [],
                  "run_started_at": "2026-01-01T00:00:00Z", "thread_mappings": {handle: "worker"}, "events": [
            {"Provider handle": handle, "Thread ID": "worker", "Operation": "spawn_agent",
             "Last dispatch at": "2026-01-01T00:00:01Z"},
            {"Provider handle": handle, "Thread ID": "worker", "Operation": "followup_task",
             "Last dispatch at": "2026-01-01T00:00:04Z"},
        ]}
        def write_parent(approved_handle, status, when):
            command = f"python3 {old_guard} --before-source-change {packet} --implementer-handle {approved_handle} --provider-status running"
            rows = [{"type": "session_meta", "payload": {"id": "parent"}},
                    {"type": "event_msg", "timestamp": when, "payload": {"type": "item_completed", "item": {
                        "type": "CommandExecution", "command": ["bash", "-lc", command],
                        "status": "completed", "exit_code": status, "aggregated_output": '{"status":"allowed"}'}}}]
            parent.write_text("".join(json.dumps(row) + "\n" for row in rows))

        def check():
            return checks._candidate_source_guard_already_allowed(packet, ledger, handle, activation,
                                                                  "2026-01-01T00:00:05Z")

        with patch.object(checks, "live_dispatch_binding", return_value={"dispatch_file": "old"}) as binding, \
                patch.object(checks, "_verified_dispatch_content") as verify:
            verify.return_value = "header\n" + json.dumps(previous)
            write_parent(handle, 0, "2026-01-01T00:00:02Z")
            self.assertTrue(check())
            binding.assert_called_with(ledger["events"][0], "implementer", packet.parent, activation["run_id"],
                                       ledger["events"][1]["Last dispatch at"])
            for who, status, when in (("/root/other", 0, "2026-01-01T00:00:02Z"),
                                      (handle, 2, "2026-01-01T00:00:02Z"),
                                      (handle, 0, "2026-01-01T00:00:06Z")):
                write_parent(who, status, when)
                self.assertFalse(check())
            write_parent(handle, 0, "2026-01-01T00:00:02Z")
            verify.return_value = None
            self.assertFalse(check())
            verify.return_value = "header\n" + json.dumps({**previous, "coordinator_execution": {"source_checkout": "/elsewhere"}})
            self.assertFalse(check())

    def test_recovery_requires_format_only_rejection_and_native_mapping(self):
        root = self.root / "artifacts"
        root.mkdir()
        error = "worker_result_contract_invalid:implementer:bad format"
        trace = {"run_id": "run", "worker": "implementer", "thread_id": "child",
                 "spawn": {"provider_handle": "/root/worker"}, "trace_retrieval": str(self.session),
                 "audit": {"status": "rejected", "errors": [error, "worker_fan_in_rejected"]}}
        (root / "implementer-proof.capture").write_text(json.dumps(trace))
        (root / "implementation_conformance.json").write_text(json.dumps({"files": [{"path": "tracked.txt"}]}))
        (root / "role_bindings.json").write_text(json.dumps({"execution_repository": str(self.repo),
            "parent_context": {"provider_session": str(self.session), "parent_thread_id": "parent"},
            "runtime_evidence": {"run_started_at": "2026-01-01T00:00:00Z"},
            "worker_runtime_guard": str(self.root / "guard.py")}))
        prior = {"identity": {"Run ID": "run"}, "reentry": {"Approved plan SHA256": "plan"},
                 "repositories": [{"Repository role": "Execution repository", "Full revision": self.revision}]}
        failure = {"historical_errors": [error]}
        ledger = {"thread_mappings": {"/root/worker": "child"}}
        try:
            checks = importlib.import_module("runtime_checks")
            recovery = importlib.import_module("recovery_candidate")
        except ModuleNotFoundError:
            checks = importlib.import_module("scripts.runtime_checks")
            recovery = importlib.import_module("scripts.recovery_candidate")
        with patch.object(checks, "trace_identity_errors", return_value=[error]), \
             patch.object(checks, "trace_errors", return_value=[error, "worker_fan_in_rejected"]), \
             patch.object(checks, "techops_conformance_errors", return_value=[]), \
             patch.object(recovery, "verify_edit_authorization"), \
             patch.object(recovery, "verify_candidate", return_value={"tracked.txt": "digest"}), \
             patch.object(recovery, "replay_candidate", return_value={"tracked.txt": b"candidate"}):
            result = _verify_rejected_delivery_candidate(root, prior, failure, ledger)
            self.assertEqual(result["status"], "unaccepted")
            with self.assertRaisesRegex(ValueError, "candidate_worker_mapping_mismatch"):
                _verify_rejected_delivery_candidate(root, prior, failure, {"thread_mappings": {}})
            with self.assertRaisesRegex(ValueError, "candidate_worker_trace_not_format_only"):
                _verify_rejected_delivery_candidate(root, prior, {"historical_errors": []}, ledger)
            worktree = self.root / "worktree"
            self.git("worktree", "add", "--detach", str(worktree), self.revision)
            result = _verify_rejected_delivery_candidate(root, prior, failure, ledger, source_checkout=worktree)
            self.assertEqual(result["baseline_revision"], self.revision)
            (worktree / "unrelated.txt").write_text("dirty")
            with self.assertRaisesRegex(ValueError, "candidate_recovery_source_checkout_invalid"):
                _verify_rejected_delivery_candidate(root, prior, failure, ledger, source_checkout=worktree)
            (worktree / "unrelated.txt").unlink()
            candidate_data = b"candidate"
            (worktree / "tracked.txt").write_bytes(candidate_data)
            trace["last_dispatch_at"] = "dispatch"
            trace["audit"]["errors"] = [error, "worker_fan_in_rejected", "forbidden_context_reference:archived_artifact"]
            trace_path = root / "implementer-proof.capture"
            trace_path.write_text(json.dumps(trace))
            receipt = {"trace": str(trace_path), "run_id": "run", "sha256": hashlib.sha256(trace_path.read_bytes()).hexdigest(),
                       "Provider handle": "/root/worker", "Last dispatch at": "dispatch"}
            prior["repositories"][0]["Resolved path"] = str(self.repo)
            rejected = {**ledger, "rejected_results": {"implementer": receipt}}
            with patch.object(checks, "trace_errors", return_value=trace["audit"]["errors"]), \
                 patch.object(recovery, "verify_candidate", return_value={"tracked.txt": hashlib.sha256(candidate_data).hexdigest()}):
                result = _verify_rejected_delivery_candidate(root, prior, failure, rejected,
                    source_checkout=worktree, source_already_present=True)
                self.assertTrue(result["source_already_present"])
                self.assertEqual(result["_contents"], {"tracked.txt": candidate_data})
                (worktree / "tracked.txt").write_text("tampered")
                with self.assertRaisesRegex(ValueError, "candidate_content_changed"):
                    _verify_rejected_delivery_candidate(root, prior, failure, rejected,
                        source_checkout=worktree, source_already_present=True)
                (worktree / "tracked.txt").write_bytes(candidate_data)
                receipt["sha256"] = "tampered"
                with self.assertRaisesRegex(ValueError, "candidate_rejected_receipt_invalid"):
                    _verify_rejected_delivery_candidate(root, prior, failure, rejected,
                        source_checkout=worktree, source_already_present=True)


if __name__ == "__main__":
    unittest.main()
