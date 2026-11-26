"""Locations for the flat layout and the opt-in shared layout pilot."""

import json
import re
from pathlib import Path


def item_root(root: Path) -> Path:
    if root.name == "run" and root.parent.parent.name == ".thoughts":
        return root.parent
    return root


def archive_root(root: Path) -> Path:
    item = item_root(root)
    return item / ("runs" if item == root else "archive")


def active_root(item: Path, *, shared: bool = False) -> Path:
    run = item / "run"
    prepared = (run / "role_bindings.json").is_file() or (run / "finalization_packet.json").is_file()
    if not shared and not prepared:
        return item
    if any(path.is_symlink() for path in (item, run, archive_root(run))):
        raise ValueError("shared_layout_directory_symlink")
    if any((item / name).exists() for name in ("finalization_packet.json", "role_bindings.json", "runs")):
        raise ValueError("shared_layout_requires_fresh_item")
    if not prepared and item.exists() and any(path != run for path in item.iterdir()):
        raise ValueError("shared_layout_requires_fresh_item")
    review_links(run, check_only=True)
    return run


def review_link_names(root: Path, artifacts: tuple[str, ...] = ()) -> set[str]:
    """Find the review files declared by the current handoff."""
    item = item_root(root)
    if item == root:
        return set()
    names = {"work_record.md", "implementation_plan.md", "clarification_brief.md", "spike_report.md",
             "code_review.md", "validation_report.md", "asset_manifest.json"}
    packet = root / "finalization_packet.json"
    if packet.is_file():
        try:
            recorded = json.loads(packet.read_text()).get("handoff", {}).get("artifacts", [])
            if isinstance(recorded, list):
                artifacts = (*artifacts, *recorded)
        except (OSError, ValueError, TypeError, AttributeError):
            pass
    for value in artifacts:
        if not isinstance(value, str):
            continue
        match = re.fullmatch(r"\[[^]]+\]\(<?([^)>]+)>?\)", value.strip())
        path = Path(match.group(1) if match else value)
        path = path if path.is_absolute() else root / path
        if path.parent == item:
            path = root / path.name
        if (path.parent == root and path.name not in {"finalization_packet.json", "role_bindings.json", "runs"}
                and not path.is_symlink()):
            names.add(path.name)
    for name in tuple(names):
        source = root / name
        if name == "work_record.md" or source.suffix != ".md" or source.is_symlink() or not source.is_file():
            continue
        try:
            links = re.findall(r"\]\(\s*<?([^>\s)#?]+)", source.read_text())
        except (OSError, UnicodeError):
            continue
        for link in links:
            target = Path(link)
            if (target.name != link or target.name in {"run_inputs.json", "runtime_closure.json",
                                                       "role_bindings.json", "finalization_packet.json"}):
                continue
            if (root / target).is_file() and not (root / target).is_symlink():
                names.add(target.name)
    return names


def review_links(root: Path, *, check_only: bool = False, artifacts: tuple[str, ...] = (),
                 stale_names: set[str] | None = None) -> None:
    """Expose existing review documents without duplicating their working copies."""
    item = item_root(root)
    if item == root:
        return
    names = review_link_names(root, artifacts)
    if item.is_dir() and not check_only:
        for path in item.iterdir():
            if (path.name in ({"handoff_failure.md", "run_inputs.json", "runtime_closure.json"} | (stale_names or set()))
                    and path.name not in names
                    and path.is_symlink() and path.readlink() == Path("run") / path.name):
                path.unlink()
    for name in sorted(names):
        link = item / name
        target = Path("run") / name
        if link.is_symlink():
            if link.readlink() != target:
                raise ValueError("shared_layout_review_path_conflict:" + name)
            if not check_only and not (root / name).is_file():
                link.unlink()
        elif link.exists():
            raise ValueError("shared_layout_review_path_conflict:" + name)
        elif not check_only and (root / name).is_file():
            link.symlink_to(target)
