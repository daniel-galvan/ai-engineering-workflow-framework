"""Defer a Codex plugin refresh while a supplied checkout still uses the cached package."""

import argparse
from pathlib import Path
import subprocess

try:
    from provider_runtime import closed_run_id, strict_json_loads
except ModuleNotFoundError:
    from scripts.provider_runtime import closed_run_id, strict_json_loads


PLUGIN = "ai-engineering-workflows"
MARKETPLACE = "ai-engineering-workflow-framework"


def check_runs(repository: Path) -> None:
    # Only current runs pin builds. Archived receipts are historical.
    for item in (repository / ".thoughts").iterdir():
        if not item.is_dir():
            continue
        for root in (item, item / "run"):
            bindings = root / "role_bindings.json"
            if not bindings.exists() and not bindings.is_symlink():
                continue
            if item.is_symlink() or root.is_symlink() or bindings.is_symlink():
                raise ValueError(f"Cannot verify linked run metadata at {bindings}")
            package = Path(strict_json_loads(bindings.read_text())["framework_package"]["root"])
            if not package.is_absolute():
                raise ValueError(f"Invalid package path in {bindings}")
            if package.parent.name == PLUGIN and not closed_run_id(root):
                raise ValueError(f"Refresh deferred. Verify closure of {root} before replacing {package}")


def main() -> int:
    parser = argparse.ArgumentParser(description=__doc__)
    parser.add_argument("repositories", nargs="+", type=Path, help="Main checkout containing .thoughts")
    parser.add_argument("--check-only", action="store_true", help="Check run receipts without installing")
    args = parser.parse_args()
    try:
        for repo in args.repositories:
            check_runs(repo)
    except (OSError, ValueError, KeyError, TypeError) as error:
        parser.error(str(error))
    if args.check_only:
        return 0
    return subprocess.call(["codex", "plugin", "add", f"{PLUGIN}@{MARKETPLACE}"])


if __name__ == "__main__":
    raise SystemExit(main())
