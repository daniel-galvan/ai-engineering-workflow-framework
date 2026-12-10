"""Locations for current runs and existing flat records."""

from pathlib import Path


def item_root(root: Path) -> Path:
    if root.name == "run" and root.parent.parent.name == ".thoughts":
        return root.parent
    return root


def archive_root(root: Path) -> Path:
    item = item_root(root)
    return item / ("runs" if item == root else "archive")


def active_root(item: Path) -> Path:
    run = item / "run"
    history = item / "archive"
    if any(path.is_symlink() for path in (item, run, history)):
        raise ValueError("shared_layout_directory_symlink")

    controls = ("role_bindings.json", "finalization_packet.json",
                "runtime_dispatches.json", "finalization_failure.json", "intake_inputs.json")
    shared = run.exists() or history.is_dir()
    flat = any((item / name).is_file() and not (item / name).is_symlink() for name in controls)
    if flat or (item / "runs").is_dir():
        if shared:
            raise ValueError("artifact_layout_conflict")
        return item
    record = item / "work_record.md"
    if not shared and record.is_file() and not record.is_symlink():
        return item

    if history.exists() and not history.is_dir():
        raise ValueError("shared_layout_archive_not_directory")
    if run.exists() and (not run.is_dir() or (
            not any((run / name).is_file() for name in (*controls, "work_record.md")) and any(run.iterdir()))):
        raise ValueError("shared_layout_unrecognized_run")
    return run
