"""Application trace dispositions for Sentry evidence."""

import json
from pathlib import Path
import tempfile
import unittest

from scripts.validation.api import checked
from scripts.validation.contracts import sentry_application_trace_errors
from scripts.validation.finalization import validate_sentry_artifacts


class ApplicationTraceDisposition(unittest.TestCase):
    def test_empty_sentry_trace_does_not_dispose_of_application_trace(self):
        trace_id = "0123456789abcdef0123456789abcdef"
        evidence = ("Sentry trace fedcba9876543210fedcba9876543210 returned no spans.\n"
                    f"The selected event has application trace {trace_id}.\n")
        self.assertTrue(sentry_application_trace_errors(evidence))
        self.assertEqual(sentry_application_trace_errors(
            evidence + f"- Application trace {trace_id} | inspected | Tempo returned a sequence of calls.\n"), [])

    def test_unavailable_or_irrelevant_trace_does_not_require_a_search(self):
        trace_id = "0123456789abcdef"
        evidence = f"Selected event application trace ID: {trace_id}\n"
        for disposition in ("unavailable | Connector access was denied.",
                            "not_needed | The completed request already establishes the outcome."):
            with self.subTest(disposition=disposition):
                self.assertEqual(sentry_application_trace_errors(
                    evidence + f"- Application trace {trace_id} | {disposition}\n"), [])

    def test_each_recorded_trace_needs_details_without_inventing_an_id(self):
        first, second = "0123456789abcdef", "fedcba9876543210"
        evidence = (f"Application trace {first}; application trace {second}.\n"
                    f"- Application trace {first} | inspected | The matching trace was empty.\n")
        self.assertEqual(len(sentry_application_trace_errors(evidence)), 1)
        self.assertTrue(sentry_application_trace_errors(
            evidence + f"- Application trace {second} | unavailable | unknown\n"))
        self.assertTrue(sentry_application_trace_errors(
            evidence + f"- Application trace {second} | not_needed | Not applicable.\n"))
        self.assertEqual(sentry_application_trace_errors("No application trace ID was available."), [])
        self.assertEqual(sentry_application_trace_errors("Application trace abcdef0123456789-not-a-hex-id"), [])

    def test_uuid_trace_can_be_dispositioned(self):
        trace_id = "01234567-89ab-cdef-0123-456789abcdef"
        evidence = f"Application trace: {trace_id}\n"
        self.assertTrue(sentry_application_trace_errors(evidence))
        self.assertEqual(sentry_application_trace_errors(
            evidence + f"- Application trace {trace_id} | unavailable | The connector returned no access.\n"), [])

    def test_finalization_rejects_missing_disposition_and_accepts_corrected_evidence(self):
        fixture = json.loads((Path(__file__).parent / "fixtures" / "sentry_deterministic_finalization.json").read_text())
        trace_id = "0123456789abcdef0123456789abcdef"
        with tempfile.TemporaryDirectory() as directory:
            root = Path(directory)
            evidence = root / "normalized_evidence.md"
            evidence.write_text(fixture["normalized_evidence"] + f"\nApplication trace {trace_id}\n")
            (root / "fix_design_result.json").write_text(json.dumps(fixture["fix_design_result"]))
            with self.assertRaisesRegex(ValueError, "application trace"):
                checked(validate_sentry_artifacts, root, allow_unreleased=True)
            with evidence.open("a") as stream:
                stream.write(f"- Application trace {trace_id} | unavailable | The trace connector denied access.\n")
            checked(validate_sentry_artifacts, root, allow_unreleased=True)


if __name__ == "__main__":
    unittest.main()
