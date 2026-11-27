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
    history = archive_root(run)
    if any(path.is_symlink() for path in (item, run, history)):
        raise ValueError("shared_layout_directory_symlink")
    if history.exists() and not history.is_dir():
        raise ValueError("shared_layout_archive_not_directory")
    if any((item / name).exists() for name in ("finalization_packet.json", "role_bindings.json", "runs")):
        raise ValueError("shared_layout_requires_fresh_item")
    if not prepared and run.exists() and (not run.is_dir() or any(run.iterdir())):
        raise ValueError("shared_layout_requires_fresh_item")
    return run
