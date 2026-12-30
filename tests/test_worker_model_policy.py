"""Verify every playbook resolves and enforces the shared worker model policy."""

import json
import tempfile
import unittest
from pathlib import Path

from scripts.prepare_run import BUNDLED_AGENTS, _write_activation_packets, resolve_bindings
from scripts.provider_runtime import worker_launch_errors
from scripts.validation.provider_policy import validate_provider_policy


class WorkerModelPolicy(unittest.TestCase):
    def test_workers_receive_canonical_guidance_in_every_playbook(self):
        contract = (BUNDLED_AGENTS.parents[2] / "contracts" / "workflow_execution.md").read_text()
        headings = ("## Test Scope", "### Scoped Document Review", "## Worker Response Corrections",
                    "### Engineering recommendations")
        sections = [heading + "\n\n" + contract.split(heading + "\n\n", 1)[1].split("\n\n#", 1)[0].strip()
                    for heading in headings]
        provider = (BUNDLED_AGENTS.parents[2] / "providers" / "codex.md").read_text()
        sections.append(provider.split("## Browser Access\n\n", 1)[1].split("\n\n## ", 1)[0])
        with tempfile.TemporaryDirectory() as directory:
            root = Path(directory)
            for playbook in ("feature_delivery", "techops_issue_remediation", "sentry_issue_remediation",
                             "technical_spike", "vulnerability_investigation"):
                with self.subTest(playbook=playbook):
                    manifest = resolve_bindings(playbook, None)
                    manifest.update(playbook=playbook, framework_package={}, run_id="fixture", lifecycle="planning",
                                    execution_profile="standard", provider_tool_mapping={}, run_input_manifest={},
                                    source_checkout=str(root))
                    receipt = _write_activation_packets(root, manifest)
                    bundle = json.loads(Path(receipt["path"]).read_text())
                    self.assertTrue(bundle["packets"])
                    for packet in bundle["packets"].values():
                        instructions = packet["developer_instructions"]
                        for section in sections:
                            self.assertEqual(instructions.count(section), 1)

    def test_each_playbook_uses_policy_bindings_for_all_delegated_roles(self):
        policy = validate_provider_policy()
        for playbook in ("feature_delivery", "techops_issue_remediation", "sentry_issue_remediation",
                         "technical_spike", "vulnerability_investigation"):
            manifest = resolve_bindings(playbook, None)
            self.assertEqual(manifest["coordinator_execution"]["mode"], "active_parent")
            for role, binding in manifest["bindings"].items():
                if role in {"orchestrator", "sentry_orchestrator"}:
                    self.assertEqual((binding["model"], binding["effort"]), ("gpt-6.1-terra", "medium"))
                    continue
                with self.subTest(playbook=playbook, role=role):
                    expected = policy[role]
                    self.assertEqual((binding["model"], binding["effort"]),
                                     (expected["model"], expected["model_reasoning_effort"]))
                    if role in {"solution_architect", "sentry_solution_architect", "reviewer"}:
                        self.assertEqual((binding["model"], binding["effort"]), ("gpt-6.2-sol", "medium"))
                    launch = {"fork_turns": "none", "model": binding["model"],
                              "reasoning_effort": binding["effort"]}
                    self.assertEqual(worker_launch_errors(launch, binding, "configured", role), [])
                    self.assertIn("worker_model_policy_requires_configured:" + role,
                                  worker_launch_errors({"fork_turns": "none"}, binding, "inherited", role))

    def test_registered_workers_require_the_exact_role_without_overrides(self):
        with tempfile.TemporaryDirectory() as directory:
            agents = Path(directory)
            for source in BUNDLED_AGENTS.glob("*.toml"):
                (agents / source.name).write_bytes(source.read_bytes())
            for playbook in ("feature_delivery", "techops_issue_remediation", "sentry_issue_remediation",
                             "technical_spike", "vulnerability_investigation"):
                run = resolve_bindings(playbook, agents, native_workers=True)
                for role, binding in run["bindings"].items():
                    if role == run["coordinator_execution"]["role"]:
                        self.assertNotIn("agent_type", binding)
                        continue
                    launch = {"fork_turns": "none", "agent_type": role}
                    self.assertEqual(worker_launch_errors(launch, binding, "configured", role), [])
                    for change in ({"agent_type": "default"}, {"model": binding["model"]},
                                   {"reasoning_effort": "low"}, {"fork_turns": "all"}):
                        self.assertTrue(worker_launch_errors(launch | change, binding, "configured", role))
            reviewer = agents / "reviewer.toml"
            reviewer.unlink()
            reviewer.symlink_to(BUNDLED_AGENTS / reviewer.name)
            with self.assertRaisesRegex(ValueError, "native_worker_file_symlink:reviewer"):
                resolve_bindings("feature_delivery", agents, native_workers=True)
            reviewer.unlink()
            with self.assertRaisesRegex(ValueError, "native_worker_definition_mismatch:reviewer"):
                resolve_bindings("feature_delivery", agents, native_workers=True)
            reviewer.write_text((BUNDLED_AGENTS / reviewer.name).read_text().replace('name = "reviewer"', 'name = "other"'))
            with self.assertRaisesRegex(ValueError, "native_worker_definition_mismatch:reviewer"):
                resolve_bindings("feature_delivery", agents, native_workers=True)


if __name__ == "__main__":
    unittest.main()
