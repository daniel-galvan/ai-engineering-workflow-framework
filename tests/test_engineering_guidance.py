"""Purpose-based guidance routing preserves provenance without requiring early asset review."""

import hashlib
import json
import shlex
import tempfile
import unittest
from datetime import datetime, timezone
from pathlib import Path

from scripts import asset_manifest, prepare_run
from scripts.validate_worker_runtime import activation_message, context_trace_errors, dispatch_message
from tests.worker_response_support import shared_test_scope


class EngineeringGuidance(unittest.TestCase):
    def test_missing_reported_readable_path_is_recorded_truthfully(self):
        from scripts.run_input_manifest import validate_manifest
        with tempfile.TemporaryDirectory() as directory:
            actual = Path(directory) / "guide (v1).md"
            actual.write_text("Guidance")
            row = {"Input ID": "GUIDE", "Input or artifact": "Guide", "Authority": "User",
                   "Source or path": str(actual) + " (description)", "Status": "Readable; checked"}
            result = validate_manifest({"inputs": [row]}, explicit=True)["inputs"][0]
            self.assertEqual(result["availability"], "unavailable")
            self.assertTrue(result["Status"].startswith("Unavailable"))
            self.assertEqual(result["Reported status"], "Readable; checked")
            row["availability"] = "unavailable"
            reused = validate_manifest({"inputs": [row]}, explicit=True)["inputs"][0]
            self.assertEqual(reused, result)
            row["Source or path"] = str(actual)
            result = validate_manifest({"inputs": [row]}, explicit=True)["inputs"][0]
            self.assertEqual(result["availability"], "available")
            self.assertEqual(result["Status"], "Readable; checked")

    def test_all_playbooks_deliver_snapshot_references_and_defer_guidance_contents(self):
        test_scope = shared_test_scope()
        with tempfile.TemporaryDirectory() as directory:
            repository = Path(directory).resolve()
            guide = repository / "engineering.md"
            contents = "# Tests\nRun only focused checks.\n# Deployment\nINTERNAL_GUIDANCE_CONTENT\n"
            guide.write_text(contents)
            supplied = {"schema_version": 1, "status": "explicit", "inputs": [
                {"Input ID": "GUIDE", "Input or artifact": "Engineering reference",
                 "Source or path": str(guide), "Authority": "User", "Status": "Readable; content deferred",
                 "Classification": "engineering guidance"},
            ]}
            for index, playbook in enumerate(("feature_delivery", "techops_issue_remediation",
                    "sentry_issue_remediation", "technical_spike", "vulnerability_investigation")):
                with self.subTest(playbook=playbook):
                    run = prepare_run.prepare_run(repository, f"ITEM-{index}", playbook, None, False,
                        input_data=supplied, started_at=datetime.now(timezone.utc).isoformat(), timebox_minutes=20,
                        primary_question="Which source boundary needs investigation?"
                        if playbook == "technical_spike" else None)
                    manifest = json.loads(Path(run["run_input_manifest"]["path"]).read_text())
                    row = next(row for row in manifest["inputs"] if row["Input ID"] == "GUIDE")
                    self.assertEqual(row["Original source path"], str(guide))
                    self.assertEqual(Path(row["path"]).read_text(), contents)
                    self.assertEqual(row["sha256"], hashlib.sha256(contents.encode()).hexdigest())
                    self.assertIn("otherwise defer", row["Expected use"])
                    self.assertNotIn("Asset source", row)
                    packets = json.loads(Path(run["activation_packet_bundle"]["path"]).read_text())["packets"]
                    for role, packet in packets.items():
                        with self.subTest(role=role):
                            delivered = next(item for item in packet["run_input_manifest"]["inputs"]
                                             if item["Input ID"] == "GUIDE")
                            self.assertEqual(delivered, row)
                            message = activation_message(packet, {"objective": "Inspect assigned scope"})
                            activation = json.loads(message.splitlines()[1])
                            guidance = activation["developer_instructions"]
                            self.assertIn(test_scope, guidance)
                            self.assertIn("close your own resolved review actions", guidance)
                            if role == "documenter":
                                self.assertIn("starting state, trigger and expected result", guidance)
                                self.assertEqual("Epic and child tickets" in guidance, playbook == "feature_delivery")
                            contract = packet.get("worker_contract") or {}
                            if contract.get("result_response") == "strict_json_final_answer":
                                self.assertIn("A pending audit alone does not make", contract["result_instructions"])
                            self.assertIn(row["path"], message)
                            self.assertIn("Read only relevant sections", message)
                            self.assertIn("Documenter uses accepted findings", message)
                            self.assertNotIn("INTERNAL_GUIDANCE_CONTENT", message)

    def test_context_audit_checks_the_same_snapshot_bytes_for_absolute_and_relative_reads(self):
        with tempfile.TemporaryDirectory() as directory:
            repository = Path(directory).resolve()
            guidance = repository / "AGENTS.md"
            guidance.write_text("Read the assigned engineering guidance.\n")
            run = prepare_run.prepare_run(repository, "ITEM-1", "techops_issue_remediation", None, False,
                input_data={"inputs": [{"Input ID": "GUIDE", "Input or artifact": "Engineering guidance",
                    "Source or path": str(guidance), "Authority": "User", "Status": "Readable",
                    "Classification": "engineering guidance"}]})
            root = Path(run["artifact_root"])
            bundle = json.loads(Path(run["activation_packet_bundle"]["path"]).read_text())
            role = "solution_architect"
            packet = bundle["packets"][role]
            snapshot = Path(packet["run_input_manifest"]["inputs"][0]["path"])
            preserved = root / "input_snapshots" / "directories" / ("0" * 64) / "support" / "input.txt"
            preserved.parent.mkdir(parents=True)
            preserved.write_text("Preserved supporting input.\n")
            dispatch = root / "activation.txt"
            message = activation_message(packet, {"objective": "Read guidance",
                                                 "input_paths": [str(snapshot), str(preserved)]})
            dispatch_message(packet, message, dispatch)
            spawn = {"agent": role, "dispatch_file": str(dispatch),
                     "dispatch_file_sha256": hashlib.sha256(dispatch.read_bytes()).hexdigest()}

            def audit(path):
                return context_trace_errors({"run_id": run["run_id"], "spawn": spawn, "tool_trace": [{
                    "type": "function_call", "name": "exec_command",
                    "arguments": {"cmd": "cat " + shlex.quote(str(path)), "workdir": str(repository)},
                }]})

            locators = (snapshot, snapshot.relative_to(repository))
            for path in locators:
                self.assertEqual(audit(path), [])
            self.assertEqual(audit(preserved), [])
            archive = root.parent / "archive" / "old-run" / "AGENTS.md"
            self.assertIn("forbidden_context_reference:archived_artifact", audit(archive))
            snapshot.write_text("Changed guidance")
            for path in locators:
                self.assertIn("forbidden_context_reference:unverified_input_snapshot", audit(path))

    def test_guidance_does_not_block_asset_gate_but_product_specification_does(self):
        manifest = {"schema_version": 1, "status": "passed", "work_item": "ITEM-1", "sources": [{
            "source_id": "JIRA", "input_id": "ISSUE", "kind": "jira_issue_attachments",
            "locator": "Jira ITEM-1 attachments", "requiredness": "required", "discovery_status": "empty",
            "discovery_method": "Query attachment collection", "limitation": "No attachments",
            "remote_link_inventory": {"status": "empty", "method": "Query remote links", "locators": []},
            "asset_ids": [], "evidence_refs": ["EV-1"],
        }], "assets": [], "gate": {
            "inventory_complete": True, "all_assets_accounted_for": True, "all_available_assets_reviewed": True,
            "all_material_assets_linked": True, "reviewed_before_plan": True,
            "unresolved_asset_ids": [], "blocking_source_ids": [],
        }}
        inputs = {
            "ISSUE": {"Input or artifact": "Jira ITEM-1", "Classification": "work item"},
            "GUIDE": {"Source or path": "/engineering.md", "Authority": "User-supplied context",
                      "Classification": "engineering guidance", "Asset source": True},
        }

        def errors():
            return asset_manifest.validate_asset_manifest(manifest, work_item="ITEM-1", expected_inputs=inputs,
                expected_input_ids=inputs, expected_evidence_ids=["EV-1"], require_jira_source=True,
                require_passed=True)

        self.assertEqual(errors(), [])
        inputs["SPEC"] = {"Source or path": "/requirements.md", "Classification": "supporting artifact",
                          "Authority": "User-supplied context", "Asset source": True}
        self.assertIn("declared asset source input SPEC is missing from asset_manifest sources", errors())
        del inputs["SPEC"]["Asset source"]
        self.assertIn("declared asset source input SPEC is missing from asset_manifest sources", errors())
        del inputs["SPEC"]
        issue_url = "https://example.atlassian.net/browse/ITEM-1"
        inputs["ISSUE"].update({"Source or path": issue_url, "Classification": "task evidence",
                                "Authority": "User-supplied work item"})
        manifest["sources"][0]["locator"] = issue_url
        self.assertEqual(errors(), [])
