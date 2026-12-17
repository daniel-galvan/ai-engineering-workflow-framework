"""Verify every playbook resolves and enforces the shared worker model policy."""

import unittest

from scripts.prepare_run import resolve_bindings
from scripts.provider_runtime import worker_launch_errors
from scripts.validation.provider_policy import validate_provider_policy


class WorkerModelPolicy(unittest.TestCase):
    def test_each_playbook_uses_policy_bindings_for_all_delegated_roles(self):
        policy = validate_provider_policy()
        for playbook in ("feature_delivery", "techops_issue_remediation", "sentry_issue_remediation",
                         "technical_spike", "vulnerability_investigation"):
            manifest = resolve_bindings(playbook, None)
            self.assertEqual(manifest["coordinator_execution"]["mode"], "active_parent")
            for role, binding in manifest["bindings"].items():
                if role in {"orchestrator", "sentry_orchestrator"}:
                    continue
                with self.subTest(playbook=playbook, role=role):
                    expected = policy[role]
                    self.assertEqual((binding["model"], binding["effort"]),
                                     (expected["model"], expected["model_reasoning_effort"]))
                    if role in {"solution_architect", "sentry_solution_architect", "reviewer"}:
                        self.assertEqual((binding["model"], binding["effort"]), ("gpt-6.3-astra", "medium"))
                    launch = {"fork_turns": "none", "model": binding["model"],
                              "reasoning_effort": binding["effort"]}
                    self.assertEqual(worker_launch_errors(launch, binding, "configured", role), [])
                    self.assertIn("worker_model_policy_requires_configured:" + role,
                                  worker_launch_errors({"fork_turns": "none"}, binding, "inherited", role))


if __name__ == "__main__":
    unittest.main()
