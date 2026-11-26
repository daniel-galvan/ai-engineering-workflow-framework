"""Staged finalization must preserve and respect failure receipts."""

import json
import tempfile
import unittest
from pathlib import Path
from unittest.mock import patch

from scripts import finalize_sentry_planning as finalizer


class SentryStageReceipts(unittest.TestCase):
    def setUp(self):
        temporary = tempfile.TemporaryDirectory()
        self.addCleanup(temporary.cleanup)
        self.root = Path(temporary.name)
        for name in ("finalization_packet.json", "normalized_evidence.md", "fix_design_result.json", "role_bindings.json"):
            (self.root / name).write_text("{}")

    def finalize(self):
        finalizer.finalize_standard_sentry(self.root, evidence_handle="/root/evidence",
            coordinator_model_effort="Unavailable", framework_revision="fixture", framework_status="clean",
            repository_specs=[])

    def test_existing_failure_blocks_finalization_without_changing_it(self):
        receipt = self.root / "finalization_failure.json"
        receipt.write_text('{"status":"failed","stage":"workflow"}')
        before = receipt.read_bytes()
        with patch.object(finalizer, "_finalize_standard_sentry_in_place") as stage:
            with self.assertRaisesRegex(ValueError, "failure.*recover"):
                self.finalize()
        stage.assert_not_called()
        self.assertEqual(receipt.read_bytes(), before)

    def test_terminal_stage_failure_is_retained_at_active_root(self):
        def fail(stage, **_):
            receipt = stage / "finalization_failure.json"
            receipt.write_text(json.dumps({"status": "failed", "phase": "terminal"}))
            raise ValueError("validation failed; receipt=" + str(receipt))
        with patch.object(finalizer, "normalize_artifact_root"), \
             patch.object(finalizer, "_finalize_standard_sentry_in_place", side_effect=fail):
            with self.assertRaises(ValueError) as raised:
                self.finalize()
        receipt = self.root / "finalization_failure.json"
        self.assertEqual(json.loads(receipt.read_text())["phase"], "terminal")
        self.assertIn(str(receipt), str(raised.exception))


if __name__ == "__main__":
    unittest.main()
