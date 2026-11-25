"""Locations for the flat layout and the opt-in shared layout pilot."""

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


def review_links(root: Path, *, check_only: bool = False) -> None:
    """Expose existing review documents without duplicating their working copies."""
    item = item_root(root)
    if item == root:
        return
    for name in ("work_record.md", "implementation_plan.md", "clarification_brief.md", "spike_report.md",
                 "code_review.md", "validation_report.md"):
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
