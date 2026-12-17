"""Compact records keep engineering context and require intact operational receipts."""

import copy
import json
import re
import shutil
import tempfile
import unittest
from pathlib import Path
from urllib.parse import unquote

ROOT = Path(__file__).resolve().parents[1]
from scripts import finalize_work_record as finalizer


class CompactWorkRecord(unittest.TestCase):
    def test_incident_summary_is_optional_and_survives_compaction_for_techops(self):
        with tempfile.TemporaryDirectory() as directory:
            root = Path(directory)
            packet = self.packet(root, "techops_issue_remediation")
            self.assertNotIn("Possible mitigation:", finalizer.render_handoff(packet))
            packet["handoff"]["incident_summary"] = {
                "title": "Synthetic incident",
                "what_happened": "A request failed.",
                "evidence": "The current-run trace shows a cancellation.",
                "possible_mitigation": "Retry after the dependency recovers.",
                "broader_concern": "The later outcome is unknown.",
            }
            _, compact = self.publish_snapshot(root, packet)
            expanded = finalizer.expand_work_record(compact, root)
            self.assertEqual(expanded, finalizer.render(packet))
            for text in ("Synthetic incident", "What happened:", "What the evidence shows:",
                         "Possible mitigation:", "Broader concern:", "The later outcome is unknown."):
                self.assertIn(text, expanded)
            del packet["handoff"]["incident_summary"]["evidence"]
            with self.assertRaisesRegex(ValueError, "complete plain-language summary"):
                finalizer.render_handoff(packet)

    def test_shared_handoff_uses_canonical_paths_and_preserves_legacy_receipt_rendering(self):
        with tempfile.TemporaryDirectory() as directory:
            item = (Path(directory) / ".thoughts" / "ITEM-1").resolve()
            root = item / "run"
            root.mkdir(parents=True)
            packet = self.packet(root)
            packet["handoff"]["implementation_plan"] = "implementation_plan.md"
            packet["handoff"]["artifacts"].append("details.md")
            for mode, destination in (("artifact_root", root), (True, item)):
                with self.subTest(mode=mode):
                    packet["handoff_root_paths"] = mode
                    handoff = finalizer.render_handoff(packet)
                    for name in ("implementation_plan.md", "details.md", "work_record.md"):
                        self.assertIn(f"]({destination / name})", handoff)
            self.assertEqual({path.name for path in item.iterdir()}, {"run"})

    def test_shared_publication_keeps_working_files_and_preserves_a_conflicting_user_file(self):
        with tempfile.TemporaryDirectory() as directory:
            item = (Path(directory) / ".thoughts" / "ITEM-1").resolve()
            root = item / "run"
            root.mkdir(parents=True)
            packet = self.packet(root, "feature_delivery")
            plan = root / "implementation_plan.md"
            plan.write_text("[Evidence](asset_manifest.json#review) and [Notes][work].\n\n"
                            "[work]: notes.md\n")
            (root / "asset_manifest.json").write_text("{}")
            (root / "notes.md").write_text("Current notes")
            (root / "work_record.md").write_text("Current record")
            packet["handoff"]["artifacts"].extend([plan.name, "asset_manifest.json"])
            personal = item / plan.name
            personal.write_text("User plan")
            packet["identity"].update({"Workflow outcome": "completed", "State": "awaiting_input"})
            finalizer.publish_shared_deliverables(root, packet)
            self.assertEqual({path.name for path in item.iterdir()}, {"run", plan.name})
            packet["identity"]["State"] = "ready_for_implementation"
            finalizer._snapshot_published_plan(packet, root)
            finalizer.publish_shared_deliverables(root, packet)
            finalizer.publish_shared_deliverables(root, packet)
            delivered = item / "implementation_plan.fixture-run.md"
            self.assertEqual({path.name for path in item.iterdir()}, {"run", "archive", plan.name, delivered.name})
            self.assertEqual(personal.read_text(), "User plan")
            self.assertFalse(delivered.is_symlink())
            archive = finalizer.published_plan_path(packet).parent
            self.assertIn(f"]({archive}/asset_manifest.json#review)", delivered.read_text())
            self.assertIn(f"[work]: {archive}/notes.md", delivered.read_text())
            self.assertIn("](asset_manifest.json#review)", plan.read_text())

    def test_shared_publication_exports_work_record_and_portable_handoff(self):
        from scripts.artifact_layout import active_root
        from scripts.prepare_run import _archive_existing_run

        with tempfile.TemporaryDirectory() as directory:
            item = Path(directory).resolve() / ".thoughts" / "ITEM-1"
            root = item / "run"
            root.mkdir(parents=True)
            packet = self.packet(root)
            packet["identity"].update({"State": "ready_for_implementation", "Workflow outcome": "completed"})
            record = root / "work_record.md"
            handoff = root / "implementation_handoff.md"
            evidence = root / "evidence.md"
            handoff.write_text("Portable handoff\n")
            evidence.write_text("Verified evidence\n")
            packet["handoff"]["artifacts"].append(handoff.name)
            record.write_text(f"# Engineering Work Record\n\n# Final Handoff\n\n```text\n"
                              f"[Evidence]({evidence})\n[Portable handoff]({handoff})\n```\n")
            canonical = record.read_bytes()
            finalizer.snapshot_shared_deliverables(root, packet)

            finalizer.publish_shared_deliverables(root, packet, record_content=record.read_bytes())
            finalizer.publish_shared_deliverables(root, packet, record_content=record.read_bytes())
            delivered = item / record.name
            self.assertFalse(delivered.is_symlink())
            self.assertEqual(record.read_bytes(), canonical)
            self.assertEqual((item / handoff.name).read_bytes(), handoff.read_bytes())
            self.assertEqual(active_root(item), root)

            archived = _archive_existing_run(root, False, fresh_start=True)
            self.assertEqual((Path(archived) / record.name).read_bytes(), canonical)
            for label, expected in (("Evidence", "Verified evidence\n"), ("Portable handoff", "Portable handoff\n")):
                target = re.search(rf"\[{label}\]\(([^)]+)\)", delivered.read_text())[1]
                self.assertEqual(Path(unquote(target)).read_text(), expected)

            packet["identity"].update({"Run ID": "ITEM-1-next", "State": "blocked", "Workflow outcome": "blocked"})
            packet.pop("published_deliverables")
            before = delivered.read_bytes()
            record.write_text("# Engineering Work Record\n\nBlocked on a prerequisite.\n")
            finalizer.publish_shared_deliverables(root, packet, record_content=record.read_bytes())
            self.assertEqual(delivered.read_bytes(), before)
            self.assertEqual((item / "work_record.ITEM-1-next.md").read_bytes(), record.read_bytes())

    def test_shared_plan_handoff_links_to_the_exact_delivered_copy_after_rollover(self):
        from scripts.prepare_run import _archive_existing_run

        with tempfile.TemporaryDirectory(prefix="shared plan ") as directory:
            item = (Path(directory) / ".thoughts" / "ITEM-1").resolve()
            root = item / "run"
            root.mkdir(parents=True)
            packet = self.packet(root, "techops_issue_remediation")
            packet["identity"].update({"State": "ready_for_implementation", "Workflow outcome": "completed"})
            packet["handoff_root_paths"] = "artifact_root"
            plan = root / "implementation_plan.md"
            plan.write_text("First run plan\n")
            packet["handoff"]["implementation_plan"] = f"created at [Plan]({plan})"
            (root / "role_bindings.json").write_text(json.dumps({"run_id": "ITEM-1-first"}))
            finalizer._snapshot_published_plan(packet, root)
            finalizer.snapshot_shared_deliverables(root, packet)
            snapshot = finalizer.published_shared_artifacts(packet)[plan]
            handoff = finalizer.render_handoff(packet)
            self.assertIn(f"created at [Plan](<{snapshot}>)", handoff)
            packet["handoff"]["implementation_plan"] = "created at [Plan](./implementation_plan.md)"
            self.assertEqual(finalizer.render_handoff(packet), handoff)
            finalizer.publish_shared_deliverables(root, packet)
            self.assertEqual(snapshot.read_bytes(), (item / plan.name).read_bytes())
            _archive_existing_run(root, False, fresh_start=True)
            plan.write_text("Second run plan\n")
            self.assertEqual(snapshot.read_text(), "First run plan\n")
            self.assertEqual(finalizer.render_handoff(packet), handoff)
            with self.assertRaisesRegex(ValueError, "shared_deliverable_source_changed"):
                finalizer.publish_shared_deliverables(root, packet)

    def test_shared_final_reports_keep_linked_evidence_after_run_changes(self):
        from scripts.prepare_run import _archive_existing_run

        for deliverable, state in (("specification_assessment.md", "awaiting_input"), ("spike_report.md", "completed")):
            with self.subTest(deliverable=deliverable), tempfile.TemporaryDirectory() as directory:
                item = (Path(directory) / ".thoughts" / "ITEM-1").resolve()
                root = item / "run"
                root.mkdir(parents=True)
                packet = self.packet(root)
                packet["identity"].update({"Workflow outcome": "completed", "State": state})
                packet["handoff"]["artifacts"].append(deliverable)
                evidence = root / "evidence.txt"
                evidence.write_text("Prior evidence")
                outside = item / "user-notes.md"
                outside.write_text("User notes")
                example = f"````markdown\n[Example](evidence.txt)\n```\n[Example](<{evidence}>)\n````\n"
                example += "~~~markdown\n[Example](evidence.txt)\n~~~\n"
                (root / deliverable).write_text(
                    f"[Absolute](<{evidence}#finding>)\n\n{example}\n"
                    f"[Relative](\nevidence.txt#finding)\n[User notes](<{outside}>)\n")
                (root / "role_bindings.json").write_text(json.dumps({"run_id": "ITEM-1-first"}))
                packet["handoff_root_paths"] = "artifact_root"
                finalizer.snapshot_shared_deliverables(root, packet)
                saved = finalizer.published_shared_artifacts(packet)[root / deliverable]
                handoff = finalizer.render_handoff(packet)
                self.assertIn(f"]({saved})", handoff)
                self.assertFalse((item / deliverable).exists())
                finalizer.publish_shared_deliverables(root, packet)
                document = (item / deliverable).read_text()
                self.assertEqual(saved.read_text(), document)
                targets = re.findall(r"\[(?:Absolute|Relative)\]\(\s*<?([^>\s]+)#finding", document)
                self.assertEqual(len(targets), 2)
                self.assertIn(example, document)
                self.assertIn(f"[User notes](<{outside}>)", document)
                self.assertEqual({path.name for path in item.iterdir()}, {"run", "archive", deliverable, outside.name})
                _archive_existing_run(root, False, fresh_start=True)
                self.assertFalse(evidence.exists())
                evidence.write_text("New run evidence")
                (root / deliverable).write_text("New run report")
                self.assertEqual(saved.read_text(), document)
                for target in targets:
                    self.assertEqual((item / target).read_text(), "Prior evidence")

    def test_published_documents_link_to_each_others_finished_copies(self):
        from scripts.prepare_run import _archive_existing_run

        with tempfile.TemporaryDirectory(prefix="shared report ") as directory:
            item = Path(directory).resolve() / ".thoughts" / "ITEM-1"
            root = item / "run"
            root.mkdir(parents=True)
            packet = self.packet(root)
            packet["identity"].update({"Workflow outcome": "completed", "State": "awaiting_input"})
            report = root / "specification_assessment.md"
            brief = root / "clarification_brief.md"
            packet["handoff"]["artifacts"].extend([report.name, brief.name])
            report.write_text(f"[Clarification]({brief.name}#decision)\n")
            brief.write_text(f"[Assessment](<{report}>)\n[Evidence](evidence.md)\n")
            (root / "evidence.md").write_text("Reviewed evidence\n")
            (root / "role_bindings.json").write_text(json.dumps({"run_id": "ITEM-1-first"}))
            finalizer.snapshot_shared_deliverables(root, packet)
            saved = finalizer.published_shared_artifacts(packet)
            finalizer.publish_shared_deliverables(root, packet)
            _archive_existing_run(root, False, fresh_start=True)

            def destination(document, label):
                target = re.search(rf"\[{label}\]\(<?([^)#>]+)", document.read_text())[1]
                return Path(unquote(target))

            self.assertEqual(destination(item / report.name, "Clarification"), saved[brief])
            self.assertEqual(destination(saved[brief], "Assessment"), saved[report])
            self.assertEqual(destination(saved[brief], "Evidence").read_text(), "Reviewed evidence\n")

    def test_candidate_requires_the_actual_artifact_path(self):
        from scripts.validation.references import current_artifact_errors
        with tempfile.TemporaryDirectory() as directory:
            item = (Path(directory) / ".thoughts" / "ITEM-1").resolve()
            root = item / "run"
            root.mkdir(parents=True)
            plan = root / "implementation_plan.md"
            plan.write_text("Plan")
            candidate = root / "candidate.md"
            missing = item / plan.name
            errors = current_artifact_errors([{"Path": str(missing)}], candidate, str(root))
            self.assertIn("escapes the current artifact root", errors[0])
            self.assertEqual(current_artifact_errors([{"Path": str(plan)}], candidate, str(root)), [])

    def test_handoff_discloses_unreviewed_assets(self):
        with tempfile.TemporaryDirectory() as directory:
            root = Path(directory)
            packet = self.packet(root, "feature_delivery")
            (root / "asset_manifest.json").write_text(json.dumps({"assets": [{
                "asset_id": "ASSET-001", "name": "recording.mp4", "review_status": "not_reviewed",
                "observation": "The video decoder failed."}]}))
            self.assertIn("Not reviewed: recording.mp4 (ASSET-001): The video decoder failed.",
                          finalizer.render_handoff(packet))

    def packet(self, root, playbook="sentry_issue_remediation"):
        def populate(value):
            if isinstance(value, dict):
                return {key: populate(item) for key, item in value.items()}
            if isinstance(value, list):
                return [populate(item) for item in value]
            return value or "Fixture value"

        packet = populate(json.loads(finalizer.PACKET_TEMPLATE.read_text()))
        packet.update(populate(json.loads(finalizer.CLOSURE_TEMPLATE.read_text())))
        packet["identity"].update({"Playbook / version": f"playbooks/{playbook}.md / 0.5.1",
                                   "State": "blocked", "Run ID": "fixture-run"})
        packet["finalization"]["Durable artifact root"] = str(root)
        packet["runtime_closure"][0].update({"Runtime status": "Released", "Remaining active handles": "None"})
        packet["runtime_receipt"] = "runtime_closure.json"
        packet["worker_results"][0]["Unique contribution"] = "Explained the supported failure path"
        packet["handoff"]["established"] = ["Engineering context survives compaction"]
        packet["handoff"]["artifacts"] = ["work_record.md"]
        (root / "runtime_closure.json").write_text(json.dumps({"runtime_closure": packet["runtime_closure"]}))
        return packet

    def publish_snapshot(self, root, packet):
        path = root / finalizer.snapshot_name(packet)
        path.write_bytes(finalizer.snapshot_bytes(packet))
        return path, finalizer.render_compact(packet)

    def test_all_playbook_projections_preserve_reasoning_and_legacy_validation_view(self):
        for playbook in ("feature_delivery", "sentry_issue_remediation", "techops_issue_remediation",
                         "vulnerability_investigation", "technical_spike"):
            with self.subTest(playbook=playbook), tempfile.TemporaryDirectory() as directory:
                root = Path(directory)
                packet = self.packet(root, playbook)
                _, text = self.publish_snapshot(root, packet)
                self.assertIn("Engineering context survives compaction", text)
                self.assertIn("Explained the supported failure path", text)
                self.assertIn("# Evidence\n", text)
                self.assertIn("# Decision Log\n", text)
                self.assertNotIn("# Worker Execution Ledger\n", text)
                self.assertNotIn("# Worker Runtime Closure\n", text)
                self.assertNotIn("# Worker Synchronization\n", text)
                self.assertNotIn("Provider/runtime configuration", text)
                self.assertEqual(finalizer.expand_work_record(text, root), finalizer.render(packet))
                self.assertLess(len(text), len(finalizer.render(packet)))

    def test_missing_changed_or_conflicting_receipts_are_rejected(self):
        with tempfile.TemporaryDirectory() as directory:
            root = Path(directory)
            packet = self.packet(root)
            path, text = self.publish_snapshot(root, packet)
            content = path.read_bytes()
            path.unlink()
            with self.assertRaises(OSError):
                finalizer.expand_work_record(text, root)
            path.write_bytes(content + b" ")
            with self.assertRaisesRegex(ValueError, "hash mismatch"):
                finalizer.expand_work_record(text, root)
            path.write_bytes(content)
            closure = copy.deepcopy(packet["runtime_closure"])
            closure[0]["Runtime status"] = "Blocked"
            (root / "runtime_closure.json").write_text(json.dumps({"runtime_closure": closure}))
            with self.assertRaisesRegex(ValueError, "conflicts with its runtime"):
                finalizer.expand_work_record(text, root)
            (root / "runtime_closure.json").unlink()
            with self.assertRaises(OSError):
                finalizer.expand_work_record(text, root)

    def test_modified_markdown_or_removed_snapshot_reference_is_rejected(self):
        with tempfile.TemporaryDirectory() as directory:
            root = Path(directory)
            _, text = self.publish_snapshot(root, self.packet(root))
            changed = text.replace("| State | blocked |", "| State | completed |")
            with self.assertRaisesRegex(ValueError, "does not match"):
                finalizer.expand_work_record(changed, root)
            changed = re.sub(r"<!-- workflow-state: .* -->", "", text)
            with self.assertRaisesRegex(ValueError, "requires a valid"):
                finalizer.expand_work_record(changed, root)

    def test_legacy_record_does_not_require_snapshot(self):
        text = "# Engineering Work Record\n\n# Run and Evaluation Identity\n\nLegacy content\n"
        with tempfile.TemporaryDirectory() as directory:
            self.assertEqual(finalizer.expand_work_record(text, Path(directory)), text)

    def test_initialization_template_does_not_require_terminal_snapshot(self):
        text = (ROOT / "templates" / "work_record.md").read_text()
        with tempfile.TemporaryDirectory() as directory:
            self.assertEqual(finalizer.expand_work_record(text, Path(directory)), text)

    def test_archived_record_reads_its_own_runtime_receipt(self):
        with tempfile.TemporaryDirectory() as directory:
            root = Path(directory) / "current"
            root.mkdir()
            packet = self.packet(root)
            _, text = self.publish_snapshot(root, packet)
            archive = Path(directory) / "archive"
            shutil.copytree(root, archive)
            (root / "runtime_closure.json").unlink()
            self.assertEqual(finalizer.expand_work_record(text, archive), finalizer.render(packet))

    def test_recovery_archive_keeps_the_published_record_readable(self):
        from scripts.prepare_run import _archive_recovery
        with tempfile.TemporaryDirectory() as directory:
            root = Path(directory)
            packet = self.packet(root)
            _, text = self.publish_snapshot(root, packet)
            (root / "work_record.md").write_text(text)
            archive = _archive_recovery(root, packet["identity"]["Run ID"])
            (root / "runtime_closure.json").unlink()
            self.assertEqual(finalizer.expand_work_record(text, archive), finalizer.render(packet))

    def test_failed_candidate_snapshot_cannot_change_previous_record(self):
        with tempfile.TemporaryDirectory() as directory:
            root = Path(directory)
            accepted = self.packet(root)
            accepted_path, text = self.publish_snapshot(root, accepted)
            record = root / "work_record.md"
            record.write_text(text)
            candidate = copy.deepcopy(accepted)
            candidate["evidence"] = []
            source = root / "finalization_packet.json"
            source.write_text(json.dumps(candidate))
            with self.assertRaises(ValueError):
                finalizer.finalize(source, root / "runtime_closure.json", record)
            self.assertEqual(record.read_text(), text)
            self.assertEqual(list(root.glob("finalization_snapshot.*.json")), [accepted_path])
            self.assertEqual(finalizer.expand_work_record(text, root), finalizer.render(accepted))


if __name__ == "__main__":
    unittest.main()
