#!/usr/bin/env python3
"""Validate the current-run inventory and review state for Feature Delivery assets."""

from __future__ import annotations

import argparse
import copy
import json
import os
import re
from datetime import datetime, timezone
from pathlib import Path
from typing import Iterable

try:
    from run_input_manifest import is_code_scope, is_engineering_guidance, load_manifest, local_input_paths
except ModuleNotFoundError:  # Imported as scripts.asset_manifest from the repository root.
    from scripts.run_input_manifest import is_code_scope, is_engineering_guidance, load_manifest, local_input_paths


try:
    from validation.markdown import table_cells
except ModuleNotFoundError:
    from scripts.validation.markdown import table_cells


SCHEMA_VERSION = 1
ASSET_MANIFEST_FILENAME = "asset_manifest.json"
ASSET_MANIFEST_STATUSES = {"passed", "awaiting_input"}
SOURCE_KINDS = {"jira_issue_attachments", "directory", "file", "url", "other"}
SOURCE_STATUSES = {"complete", "empty", "not_selected", "unavailable", "permission_denied", "partial", "conflict"}
REQUIREDNESS = {"required", "supporting"}
ASSET_AVAILABILITY = {"available", "unavailable", "permission_denied", "redacted", "not_found"}
REVIEW_METHODS = {
    "visual_inspection", "rendered_read", "text_read", "metadata_read", "binary_inspection",
}
REVIEW_STATUSES = {
    "consumed", "reviewed_not_relevant", "unavailable", "permission_denied", "redacted",
    "conflict", "not_reviewed",
}
RELEVANCE = {"material", "non_material"}
IMAGE_KINDS = {"image", "screenshot", "photo", "diagram"}
JIRA_KEY = re.compile(r"\b[A-Z][A-Z0-9]+-\d+\b")
GATE_FIELDS = (
    "inventory_complete",
    "all_assets_accounted_for",
    "all_available_assets_reviewed",
    "all_material_assets_linked",
    "reviewed_before_plan",
    "unresolved_asset_ids",
    "blocking_source_ids",
)


def _string(value: object, field: str) -> str:
    if not isinstance(value, str) or not value.strip():
        raise ValueError(f"asset_manifest_{field}_empty")
    return value.strip()


def _strings(value: object, field: str, *, required: bool = True) -> list[str]:
    if not isinstance(value, list) or (required and not value):
        raise ValueError(f"asset_manifest_{field}_missing")
    if any(not isinstance(item, str) or not item.strip() for item in value):
        raise ValueError(f"asset_manifest_{field}_invalid")
    return [item.strip() for item in value]


def _absolute_locator(value: str) -> str:
    return os.path.abspath(os.path.expanduser(value))


def _directory_entries(root: Path) -> tuple[set[str], list[str]]:
    """List every file or symlink, including hidden entries, without following directory symlinks."""
    entries: set[str] = set()
    walk_errors: list[str] = []

    def onerror(error: OSError) -> None:
        walk_errors.append(f"{error.__class__.__name__}: {error}")

    for current, directories, files in os.walk(
        root, topdown=True, followlinks=False, onerror=onerror,
    ):
        current_path = Path(current)
        followed_directories: list[str] = []
        for name in sorted(directories):
            candidate = current_path / name
            if candidate.is_symlink():
                entries.add(_absolute_locator(str(candidate)))
            else:
                followed_directories.append(name)
        directories[:] = followed_directories
        entries.update(
            _absolute_locator(str(current_path / name))
            for name in sorted(files)
        )
    return entries, walk_errors


def _source_assets(source: dict[str, object], assets_by_id: dict[str, dict[str, object]]) -> list[dict[str, object]]:
    return [assets_by_id[asset_id] for asset_id in source["asset_ids"] if asset_id in assets_by_id]


def _jira_embedded_link(source: dict[str, object]) -> bool:
    """Recognize a link found in an issue description or comment."""
    method = str(source["discovery_method"])
    return (source["kind"] == "url" and bool(re.search(r"\b(?:jira|issue)\b", method, re.IGNORECASE))
            and bool(re.search(r"\b(?:descriptions?|comments?)\b", method, re.IGNORECASE)))


def _check_source_files(
    source: dict[str, object], assets_by_id: dict[str, dict[str, object]],
    paths: list[Path] | None = None,
) -> list[str]:
    errors: list[str] = []
    kind = source["kind"]
    locator = source["locator"]
    declared_assets = _source_assets(source, assets_by_id)
    if kind == "directory":
        root = Path(locator)
        if not root.is_dir():
            if source["discovery_status"] in {"complete", "empty"}:
                errors.append(f"asset source {source['source_id']} directory is unavailable: {locator}")
            return errors
        discovered, walk_errors = _directory_entries(root)
        if walk_errors:
            if source["discovery_status"] in {"complete", "empty"}:
                errors.append(
                    f"asset source {source['source_id']} directory inventory is incomplete: "
                    + "; ".join(walk_errors)
                )
            return errors
        if source["discovery_status"] not in {"complete", "empty"}:
            return errors
        declared = {_absolute_locator(str(asset["locator"])) for asset in declared_assets}
        if discovered != declared:
            missing = sorted(discovered - declared)
            extra = sorted(declared - discovered)
            if missing:
                errors.append(
                    f"asset source {source['source_id']} omitted directory entries: " + ", ".join(missing)
                )
            if extra:
                errors.append(
                    f"asset source {source['source_id']} declared paths outside the directory: " + ", ".join(extra)
                )
        expected_status = "empty" if not discovered else "complete"
        if source["discovery_status"] != expected_status:
            errors.append(
                f"asset source {source['source_id']} discovery_status must be {expected_status} for its contents"
            )
    elif kind == "file":
        path = Path(locator)
        exists = path.is_file() or path.is_symlink()
        if exists and len(declared_assets) != 1:
            errors.append(f"asset source {source['source_id']} must inventory exactly one file")
        if not exists and source["discovery_status"] in {"complete", "empty"}:
            errors.append(f"asset source {source['source_id']} file is unavailable: {locator}")
        if not exists or source["discovery_status"] not in {"complete", "empty"}:
            return errors
        if exists and declared_assets and _absolute_locator(str(declared_assets[0]["locator"])) != _absolute_locator(locator):
            errors.append(f"asset source {source['source_id']} asset locator does not match the file source")
    elif kind == "other" and paths and len(paths) > 1 and source["discovery_status"] in {"complete", "empty"}:
        expected = set()
        for path in paths:
            if path.is_dir():
                entries, walk_errors = _directory_entries(path)
                expected.update(entries)
                if walk_errors:
                    errors.append(f"asset source {source['source_id']} grouped inventory is incomplete: " + "; ".join(walk_errors))
            elif path.is_file() or path.is_symlink():
                expected.add(_absolute_locator(str(path)))
            else:
                errors.append(f"asset source {source['source_id']} grouped path is unavailable: {path}")
        declared = {_absolute_locator(str(asset["locator"])) for asset in declared_assets}
        if expected - declared:
            errors.append(f"asset source {source['source_id']} omitted grouped paths: " + ", ".join(sorted(expected - declared)))
        if declared - expected:
            errors.append(f"asset source {source['source_id']} declared paths outside the grouped input: " + ", ".join(sorted(declared - expected)))
        if source["discovery_status"] != ("complete" if expected else "empty"):
            errors.append(f"asset source {source['source_id']} discovery_status disagrees with grouped contents")
    elif kind in {"url", "other"} and source["discovery_status"] in {"complete", "empty"}:
        if not declared_assets:
            errors.append(f"asset source {source['source_id']} must inventory at least one asset")
    return errors


def _expected_jira_input_ids(expected_inputs: object, work_item: str) -> set[str]:
    if not isinstance(expected_inputs, dict):
        return set()
    result = set()
    for input_id, row in expected_inputs.items():
        if (not isinstance(row, dict) or is_engineering_guidance(row)
                or str(row.get("Classification", "")).strip().lower() == "decision continuity"):
            continue
        text = " ".join(str(row.get(field, "")) for field in ("Input or artifact", "Source or path"))
        if "jira" in text.lower() or "atlassian" in text.lower() or work_item in text:
            result.add(str(input_id))
    return result


def _expected_asset_input_ids(expected_inputs: object) -> set[str]:
    if not isinstance(expected_inputs, dict):
        return set()
    return {
        str(input_id)
        for input_id, row in expected_inputs.items()
        if isinstance(row, dict) and not is_code_scope(row) and not is_engineering_guidance(row)
        and (row.get("Asset source") is True or _supplied_asset_reference(row))
    }


def _supplied_asset_reference(row: dict[str, object]) -> bool:
    """Do not let a directly supplied artifact bypass inventory by omitting its marker."""
    classification = str(row.get("Classification", "")).strip().lower()
    if is_code_scope(row) or is_engineering_guidance(row) or classification in {"work item", "decision continuity"}:
        return False
    locator = str(row.get("Source or path", "")).strip()
    direct = locator.startswith(("/", "https://", "http://", "codex://threads/"))
    return direct and (
        locator.startswith("codex://threads/")
        or str(row.get("Authority", "")).strip().lower().startswith("user-supplied")
    )


def validate_asset_manifest(
    value: object,
    *,
    work_item: str | None = None,
    expected_input_ids: Iterable[str] | None = None,
    expected_inputs: dict[str, object] | None = None,
    expected_evidence_ids: Iterable[str] | None = None,
    material_claim_evidence_ids: Iterable[str] | None = None,
    require_jira_source: bool = False,
    require_passed: bool = False,
    require_material_linkage: bool = True,
) -> list[str]:
    """Return contract errors; the caller decides whether they are fatal for its lifecycle."""
    errors: list[str] = []
    if not isinstance(value, dict):
        return ["asset_manifest must contain one object"]
    if value.get("schema_version") != SCHEMA_VERSION:
        errors.append(f"asset_manifest schema_version must be {SCHEMA_VERSION}")
    status = value.get("status")
    if status not in ASSET_MANIFEST_STATUSES:
        errors.append("asset_manifest status must be passed or awaiting_input")
    if work_item is not None and value.get("work_item") != work_item:
        errors.append("asset_manifest work_item must match the Feature Delivery work item")

    raw_sources = value.get("sources")
    raw_assets = value.get("assets")
    if not isinstance(raw_sources, list) or not raw_sources:
        errors.append("asset_manifest sources must be a non-empty list")
        raw_sources = []
    if not isinstance(raw_assets, list):
        errors.append("asset_manifest assets must be a list")
        raw_assets = []

    sources: list[dict[str, object]] = []
    source_ids: set[str] = set()
    for index, raw in enumerate(raw_sources, start=1):
        if not isinstance(raw, dict):
            errors.append(f"asset_manifest source {index} must be an object")
            continue
        try:
            source_id = _string(raw.get("source_id"), f"source_{index}_id")
            source = {
                "source_id": source_id,
                "input_id": _string(raw.get("input_id"), f"source_{index}_input_id"),
                "kind": _string(raw.get("kind"), f"source_{index}_kind"),
                "locator": _string(raw.get("locator"), f"source_{index}_locator"),
                "requiredness": _string(raw.get("requiredness"), f"source_{index}_requiredness"),
                "discovery_status": _string(raw.get("discovery_status"), f"source_{index}_discovery_status"),
                "discovery_method": _string(raw.get("discovery_method"), f"source_{index}_discovery_method"),
                "limitation": _string(raw.get("limitation"), f"source_{index}_limitation"),
                "asset_ids": _strings(raw.get("asset_ids"), f"source_{index}_asset_ids", required=False),
                "evidence_refs": _strings(raw.get("evidence_refs"), f"source_{index}_evidence_refs"),
            }
        except ValueError as error:
            errors.append(str(error))
            continue
        if source_id in source_ids:
            errors.append(f"duplicate asset source_id {source_id}")
        source_ids.add(source_id)
        if source["kind"] not in SOURCE_KINDS:
            errors.append(f"asset source {source_id} has invalid kind")
        if source["requiredness"] not in REQUIREDNESS:
            errors.append(f"asset source {source_id} has invalid requiredness")
        if source["discovery_status"] not in SOURCE_STATUSES:
            errors.append(f"asset source {source_id} has invalid discovery_status")
        if (
            source["discovery_status"] not in {"complete", "empty"}
            and source["limitation"].lower().rstrip(".") in {"none", "no limitation"}
        ):
            errors.append(f"asset source {source_id} must record its retrieval limitation")
        if source["kind"] in {"directory", "file"} and not Path(source["locator"]).is_absolute():
            errors.append(f"asset source {source_id} filesystem locator must be absolute")
        if source["kind"] == "url" and not source["locator"].lower().startswith((
            "http://", "https://", "codex://threads/",
        )):
            errors.append(f"asset source {source_id} URL locator must use http, https, or codex://threads/")
        if source["kind"] == "jira_issue_attachments":
            if not JIRA_KEY.search(source["locator"]):
                errors.append(f"asset source {source_id} Jira locator must identify an issue key")
            if require_jira_source:
                remote = raw.get("remote_link_inventory")
                if not isinstance(remote, dict):
                    errors.append(f"asset source {source_id} requires a Jira remote link inventory")
                else:
                    remote_status = remote.get("status")
                    remote_method = remote.get("method")
                    remote_locators = remote.get("locators")
                    if remote_status not in SOURCE_STATUSES - {"not_selected"}:
                        errors.append(f"asset source {source_id} remote link inventory has invalid status")
                    if remote_status not in {"complete", "empty"} and source["limitation"].lower().rstrip(".") in {
                        "none", "no limitation",
                    }:
                        errors.append(f"asset source {source_id} must record its remote link retrieval limitation")
                    # Retrieval descriptions vary by provider; tool-name vocabulary does not prove execution.
                    if not isinstance(remote_method, str) or not remote_method.strip():
                        errors.append(f"asset source {source_id} must record a remote link retrieval method")
                    if not isinstance(remote_locators, list) or any(
                        not isinstance(locator, str) or not locator.startswith(("http://", "https://"))
                        for locator in remote_locators
                    ):
                        errors.append(f"asset source {source_id} remote link locators must be URLs")
                    elif remote_status in {"complete", "empty"} and bool(remote_locators) != (remote_status == "complete"):
                        errors.append(f"asset source {source_id} remote link status disagrees with locators")
        sources.append(source)

    assets: list[dict[str, object]] = []
    assets_by_id: dict[str, dict[str, object]] = {}
    for index, raw in enumerate(raw_assets, start=1):
        if not isinstance(raw, dict):
            errors.append(f"asset_manifest asset {index} must be an object")
            continue
        try:
            asset_id = _string(raw.get("asset_id"), f"asset_{index}_id")
            asset = {
                "asset_id": asset_id,
                "source_id": _string(raw.get("source_id"), f"asset_{index}_source_id"),
                "name": _string(raw.get("name"), f"asset_{index}_name"),
                "kind": _string(raw.get("kind"), f"asset_{index}_kind"),
                "locator": _string(raw.get("locator"), f"asset_{index}_locator"),
                "availability": _string(raw.get("availability"), f"asset_{index}_availability"),
                "requiredness": _string(raw.get("requiredness"), f"asset_{index}_requiredness"),
                "review_method": _string(raw.get("review_method"), f"asset_{index}_review_method"),
                "review_status": _string(raw.get("review_status"), f"asset_{index}_review_status"),
                "relevance": _string(raw.get("relevance"), f"asset_{index}_relevance"),
                "observation": _string(raw.get("observation"), f"asset_{index}_observation"),
                "used_by": _strings(raw.get("used_by"), f"asset_{index}_used_by", required=False),
                "evidence_refs": _strings(raw.get("evidence_refs"), f"asset_{index}_evidence_refs", required=False),
                "disposition": _string(raw.get("disposition"), f"asset_{index}_disposition"),
            }
        except ValueError as error:
            errors.append(str(error))
            continue
        if asset_id in assets_by_id:
            errors.append(f"duplicate asset_id {asset_id}")
        assets_by_id[asset_id] = asset
        assets.append(asset)
        if asset["source_id"] not in source_ids:
            errors.append(f"asset {asset_id} references missing source {asset['source_id']}")
        if asset["availability"] not in ASSET_AVAILABILITY:
            errors.append(f"asset {asset_id} has invalid availability")
        if asset["availability"] != "available" and not asset["evidence_refs"]:
            errors.append(f"unavailable asset {asset_id} requires evidence_refs for its limitation")
        if asset["requiredness"] not in REQUIREDNESS:
            errors.append(f"asset {asset_id} has invalid requiredness")
        if asset["review_method"] not in REVIEW_METHODS:
            errors.append(f"asset {asset_id} has invalid review_method")
        if asset["review_status"] not in REVIEW_STATUSES:
            errors.append(f"asset {asset_id} has invalid review_status")
        if asset["relevance"] not in RELEVANCE:
            errors.append(f"asset {asset_id} has invalid relevance")
        if (
            str(asset["kind"]).lower() in IMAGE_KINDS
            and asset["availability"] == "available"
            and asset["review_status"] in {"consumed", "reviewed_not_relevant"}
            and asset["review_method"] not in {"visual_inspection", "rendered_read"}
        ):
            errors.append(f"image asset {asset_id} requires visual_inspection or rendered_read")
        unresolved_review = (status == "awaiting_input" and asset["availability"] == "available"
                             and asset["review_status"] == "not_reviewed")
        if unresolved_review and asset["used_by"]:
            errors.append(f"unreviewed asset {asset_id} cannot be marked used")
        if asset["availability"] == "available" and asset["review_status"] not in {"consumed", "reviewed_not_relevant"} and not unresolved_review:
            errors.append(f"available asset {asset_id} is not reviewed")
        if asset["relevance"] == "material":
            if asset["review_status"] != "consumed" and not unresolved_review:
                errors.append(f"material asset {asset_id} must be consumed")
            if require_material_linkage and not unresolved_review and not set(asset["used_by"]) & {"feature-design", "planning-review"}:
                errors.append(f"material asset {asset_id} must reach feature-design or planning-review")
            if not asset["evidence_refs"]:
                errors.append(f"material asset {asset_id} requires evidence_refs")
        elif asset["review_status"] == "consumed" and not asset["used_by"]:
            errors.append(f"consumed non-material asset {asset_id} requires used_by")

    declared_input_ids = set(str(item) for item in (expected_input_ids or ()))
    expected_evidence = set(str(item) for item in (expected_evidence_ids or ()))
    claim_evidence = set(str(item) for item in (material_claim_evidence_ids or ()))
    jira_inputs = _expected_jira_input_ids(expected_inputs or {}, work_item or "")
    asset_inputs = _expected_asset_input_ids(expected_inputs or {})
    if not expected_inputs:
        # When only IDs are supplied, membership is the available provenance check.
        jira_inputs = set(declared_input_ids)
    source_input_ids = [str(source["input_id"]) for source in sources]
    expected_rows = expected_inputs if isinstance(expected_inputs, dict) else {}
    for input_id, row in expected_rows.items():
        if isinstance(row, dict) and is_code_scope(row) and (
            row.get("Asset source") is True or str(input_id) in source_input_ids
        ):
            errors.append(f"code scope input {input_id} cannot be declared as an asset source")
    if expected_inputs is not None:
        for input_id in sorted(set(source_input_ids) - set(expected_rows)):
            errors.append(f"asset source input {input_id} is not declared in run_inputs.json")
    for input_id in sorted(asset_inputs - set(source_input_ids)):
        errors.append(f"declared asset source input {input_id} is missing from asset_manifest sources")
    for input_id in sorted(asset_inputs | (jira_inputs & set(source_input_ids))):
        row = expected_rows.get(input_id)
        matching = [source for source in sources if source["input_id"] == input_id]
        jira = [source for source in matching if source["kind"] == "jira_issue_attachments"]
        if len(matching) > 1:
            raw_jira = next((raw for raw in raw_sources if isinstance(raw, dict) and len(jira) == 1
                             and raw.get("source_id") == jira[0]["source_id"]), {})
            inventory = raw_jira.get("remote_link_inventory", {})
            locators = inventory.get("locators", []) if isinstance(inventory, dict) else []
            locators = {locator for locator in locators if isinstance(locator, str)} if isinstance(locators, list) else set()
            children = [source for source in matching if source not in jira]
            if (len(jira) != 1 or any(source["kind"] != "url" or (
                    source["locator"] not in locators and not _jira_embedded_link(source)) for source in children)
                    or len({source["locator"] for source in children}) != len(children)):
                errors.append(f"declared asset source input {input_id} has multiple manifest sources")
            if len(jira) == 1:
                matching = jira
        if isinstance(row, dict) and matching:
            expected_locator = str(row.get("path") or row.get("Source or path") or "").strip()
            if expected_locator.startswith(("/", "http://", "https://", "codex://threads/")):
                actual_locator = str(matching[0]["locator"])
                if matching[0]["kind"] in {"directory", "file"}:
                    expected_locator = os.path.realpath(_absolute_locator(expected_locator))
                    actual_locator = os.path.realpath(_absolute_locator(actual_locator))
                if actual_locator != expected_locator:
                    errors.append(
                        f"asset source {matching[0]['source_id']} locator does not match declared input {input_id}"
                    )
    for source in sources:
        if declared_input_ids and source["input_id"] not in declared_input_ids:
            errors.append(f"asset source {source['source_id']} input_id is not in run_inputs.json")
        if expected_evidence:
            missing = sorted(set(source["evidence_refs"]) - expected_evidence)
            if missing:
                errors.append(f"asset source {source['source_id']} references missing evidence: " + ", ".join(missing))
        row = expected_rows.get(source["input_id"], {})
        if not isinstance(row, dict) or not is_code_scope(row):
            errors.extend(_check_source_files(source, assets_by_id, local_input_paths(row) if isinstance(row, dict) else []))
    jira_sources = [source for source in sources if source["kind"] == "jira_issue_attachments"]
    for source in sources:
        if source["discovery_status"] != "not_selected":
            continue
        jira = jira_sources[0] if len(jira_sources) == 1 else None
        raw_jira = next((raw for raw in raw_sources if isinstance(raw, dict) and jira
                         and raw.get("source_id") == jira["source_id"]), {})
        remote = raw_jira.get("remote_link_inventory", {})
        locators = remote.get("locators", []) if isinstance(remote, dict) else []
        if not isinstance(locators, list):
            locators = []
        if (source["kind"] != "url" or source["requiredness"] != "supporting" or source["asset_ids"]
                or not jira or source["input_id"] != jira["input_id"]
                or (source["locator"] not in locators and not _jira_embedded_link(source))):
            errors.append(f"asset source {source['source_id']} not_selected requires an inventoried optional link with no assets")
    if require_jira_source:
        if len(jira_sources) != 1:
            errors.append("Feature Delivery requires exactly one Jira attachment source")
        elif declared_input_ids and jira_sources[0]["input_id"] not in jira_inputs:
            errors.append("Jira attachment source must point to the declared Jira work-item input")
        if len(jira_sources) == 1:
            remote = next((raw.get("remote_link_inventory") for raw in raw_sources
                           if isinstance(raw, dict) and raw.get("source_id") == jira_sources[0]["source_id"]), None)
            if isinstance(remote, dict) and isinstance(remote.get("locators"), list):
                represented = {str(source["locator"]) for source in sources if source is not jira_sources[0]}
                represented.update(str(asset["locator"]) for asset in assets)
                for locator in remote["locators"]:
                    if isinstance(locator, str) and locator not in represented:
                        errors.append(f"Jira remote link is missing from asset sources: {locator}")
    for source in sources:
        for asset_id in source["asset_ids"]:
            if asset_id not in assets_by_id:
                errors.append(f"asset source {source['source_id']} references missing asset {asset_id}")
        if len(set(source["asset_ids"])) != len(source["asset_ids"]):
            errors.append(f"asset source {source['source_id']} contains duplicate asset IDs")
    for asset in assets:
        if asset["asset_id"] not in {
            asset_id for source in sources for asset_id in source["asset_ids"]
        }:
            errors.append(f"asset {asset['asset_id']} is not linked from a source")
        if expected_evidence:
            missing = sorted(set(asset["evidence_refs"]) - expected_evidence)
            if missing:
                errors.append(f"asset {asset['asset_id']} references missing evidence: " + ", ".join(missing))
        if (require_material_linkage and asset["relevance"] == "material" and asset["review_status"] == "consumed"
                and not set(asset["evidence_refs"]) & claim_evidence):
            errors.append(f"material asset {asset['asset_id']} is not linked from a claim")

    unresolved_sources = [source["source_id"] for source in sources if source["discovery_status"] not in {"complete", "empty", "not_selected"}]
    if require_jira_source:
        for raw in raw_sources:
            if isinstance(raw, dict) and raw.get("kind") == "jira_issue_attachments":
                remote = raw.get("remote_link_inventory")
                if not isinstance(remote, dict) or remote.get("status") not in {"complete", "empty"}:
                    source_id = str(raw.get("source_id", "unknown"))
                    if source_id not in unresolved_sources:
                        unresolved_sources.append(source_id)
    unresolved_assets = [
        asset["asset_id"] for asset in assets
        if asset["availability"] != "available" or asset["review_status"] not in {"consumed", "reviewed_not_relevant"}
    ]
    all_accounted = not any(
        error.startswith("asset source ") and (
            "omitted directory entries" in error
            or "grouped" in error
            or "declared paths outside" in error
            or "discovery_status must be" in error
        )
        for error in errors
    ) and all(
        set(source["asset_ids"]) == {asset_id for asset_id, asset in assets_by_id.items() if asset["source_id"] == source["source_id"]}
        for source in sources
    )
    inventory_complete = not unresolved_sources and all_accounted
    review_complete = not unresolved_assets
    material_linked = all(
        asset["relevance"] != "material"
        or (
            asset["review_status"] == "consumed"
            and bool(asset["evidence_refs"])
            and bool(set(asset["used_by"]) & {"feature-design", "planning-review"})
        )
        for asset in assets
    )

    gate = value.get("gate")
    if not isinstance(gate, dict):
        errors.append("asset_manifest gate must be an object")
        gate = {}
    for field in GATE_FIELDS:
        if field not in gate:
            errors.append(f"asset_manifest gate is missing {field}")
    expected_gate = {
        "inventory_complete": inventory_complete,
        "all_assets_accounted_for": all_accounted,
        "all_available_assets_reviewed": review_complete,
        "all_material_assets_linked": material_linked,
        "reviewed_before_plan": gate.get("reviewed_before_plan") is True,
        "unresolved_asset_ids": unresolved_assets,
        "blocking_source_ids": unresolved_sources,
    }
    for field, expected in expected_gate.items():
        if field not in gate:
            continue
        if gate[field] != expected:
            errors.append(f"asset_manifest gate {field} does not match the inventory")

    if status == "passed":
        if (unresolved_sources or unresolved_assets or not inventory_complete or not review_complete
                or (require_material_linkage and not material_linked)):
            errors.append("asset_manifest passed requires complete inventory and review"
                          + (" and material linkage" if require_material_linkage else ""))
        if gate.get("reviewed_before_plan") is not True:
            errors.append("asset_manifest passed requires reviewed_before_plan=true")
    elif status == "awaiting_input" and not (unresolved_sources or unresolved_assets):
        errors.append("asset_manifest awaiting_input requires an unresolved source or asset")
    if require_passed and status != "passed":
        errors.append("Feature Delivery asset gate requires asset_manifest status passed")
    return list(dict.fromkeys(errors))


def asset_plan_errors(plan_text: str, manifest: dict[str, object]) -> list[str]:
    """Require an individually traceable consequence for each material asset."""
    errors: list[str] = []
    match = re.search(r"(?ms)^#{1,6} Asset Baseline\s*\n(.*?)(?=^#{1,6} |\Z)", plan_text)
    if match is None:
        errors.append("implementation_plan.md requires an Asset Baseline section")
    section = match.group(1) if match else ""
    if ASSET_MANIFEST_FILENAME not in section:
        errors.append("implementation_plan.md Asset Baseline must link asset_manifest.json")
    material = [asset for asset in manifest.get("assets", [])
                if isinstance(asset, dict) and asset.get("relevance") == "material"]
    rows: list[dict[str, str]] = []
    headers: list[str] = []
    for line in section.splitlines():
        if not line.startswith("|") or not line.endswith("|"):
            continue
        cells = table_cells(line)
        if cells == ["Asset ID", "Evidence refs", "Observation", "Planning consequence"]:
            headers = cells
        elif headers and len(cells) == len(headers) and not all(set(cell) <= {"-", ":", " "} for cell in cells):
            rows.append(dict(zip(headers, cells)))
    for asset in material:
        asset_id = str(asset.get("asset_id", ""))
        matching = [row for row in rows if row["Asset ID"] == asset_id]
        if len(matching) != 1:
            errors.append(f"material asset {asset_id} requires its own Asset Baseline row")
            continue
        row = matching[0]
        refs = asset.get("evidence_refs", [])
        if isinstance(refs, list) and refs and not any(
            str(ref) in row["Evidence refs"].replace(",", " ").split() for ref in refs
        ):
            errors.append(f"material asset {asset_id} requires its evidence ref in its Asset Baseline row")
        if not row["Observation"] or not row["Planning consequence"]:
            errors.append(f"material asset {asset_id} requires an observation and planning consequence")
    return errors


def link_design_assets(manifest: dict, design_text: str, packet: dict) -> dict:
    """Derive consumption bookkeeping from the accepted design's per-asset evidence."""
    if not any(row.get("relevance") == "material" for row in manifest.get("assets", [])):
        return manifest
    errors = asset_plan_errors(design_text, manifest)
    candidate = copy.deepcopy(manifest)
    for asset in candidate["assets"]:
        if asset.get("relevance") == "material" and asset.get("review_status") == "consumed":
            asset["used_by"] = list(dict.fromkeys([*asset.get("used_by", []), "feature-design"]))
    candidate["gate"]["all_material_assets_linked"] = all(
        asset.get("relevance") != "material" or asset.get("review_status") == "consumed"
        for asset in candidate["assets"])
    errors.extend(validate_asset_manifest(candidate, work_item=packet["work_item"]["ID"],
        expected_evidence_ids={row["Evidence ID"] for row in packet["evidence"]},
        material_claim_evidence_ids={ref for row in packet["claims"]
            for ref in re.findall(r"\bE-[A-Za-z0-9_-]+\b", row.get("Evidence refs", ""))},
        require_passed=candidate.get("status") == "passed"))
    if errors:
        raise ValueError("design_asset_consumption_invalid:" + ";".join(errors))
    return candidate


def rebind_asset_inputs(manifest: dict, inputs: list[dict]) -> dict:
    """Bind carried asset sources by their verified locator, rather than a previous run's input ID."""
    rebound = copy.deepcopy(manifest)
    sources = rebound.get("sources", [])
    jira_locators = {source["input_id"]: source["locator"] for source in sources
                     if source["kind"] == "jira_issue_attachments"}
    for source in sources:
        input_id = source["input_id"]
        locator = jira_locators.get(input_id, source["locator"])
        matches = [row["Input ID"] for row in inputs if locator in (row.get("path"), row.get("Source or path"))]
        if input_id in matches:
            continue
        if len(matches) > 1:
            raise ValueError(f"asset_manifest_input_binding_ambiguous:{source['source_id']}")
        if matches:
            source["input_id"] = matches[0]
    return rebound


def asset_gate_errors(manifest_path: Path, inputs_path: Path, work_item: str) -> list[str]:
    """Validate inventory and review before activating downstream workers."""
    try:
        manifest = json.loads(manifest_path.read_text())
        inputs = {
            str(row["Input ID"]): row
            for row in load_manifest(inputs_path, explicit=False)["inputs"]
        }
    except (OSError, ValueError, KeyError, TypeError) as error:
        return [f"asset gate input unavailable or invalid: {error}"]
    errors = validate_asset_manifest(
        manifest, work_item=work_item, expected_input_ids=inputs,
        expected_inputs=inputs, require_jira_source=True,
        require_material_linkage=False,
    )
    if errors:
        return errors
    if manifest.get("status") == "awaiting_input":
        gate = manifest.get("gate")
        if (not isinstance(gate, dict) or gate.get("blocking_source_ids") or any(
                asset.get("availability") != "available" for asset in manifest.get("assets", [])
                if isinstance(asset, dict))):
            errors.append("Feature Delivery asset inventory is incomplete")
    return errors


def record_asset_gate_failure(manifest_path: Path, work_item: str, errors: list[str]) -> Path:
    """Preserve the failed pre-fanout check without claiming the work record is terminal."""
    receipt = manifest_path.parent / "asset_gate_failure.json"
    receipt.write_text(json.dumps({
        "schema_version": 1,
        "status": "blocked",
        "phase": "asset_inventory",
        "work_item": work_item,
        "checked_at": datetime.now(timezone.utc).isoformat().replace("+00:00", "Z"),
        "errors": errors,
    }, indent=2) + "\n")
    return receipt


def self_test() -> None:
    try:
        from self_check import run_self_check
    except ModuleNotFoundError:
        from scripts.self_check import run_self_check
    run_self_check("asset_manifest", "self_test")


if __name__ == "__main__":
    parser = argparse.ArgumentParser(description=__doc__)
    parser.add_argument("--validate", type=Path, metavar="ASSET_MANIFEST")
    parser.add_argument("--run-inputs", type=Path)
    parser.add_argument("--work-item")
    parser.add_argument("--record-failure", action="store_true")
    args = parser.parse_args()
    if args.validate is None:
        if args.run_inputs or args.work_item or args.record_failure:
            parser.error("--run-inputs, --work-item, and --record-failure require --validate")
        self_test()
    else:
        if not args.run_inputs or not args.work_item:
            parser.error("--validate requires --run-inputs and --work-item")
        errors = asset_gate_errors(args.validate, args.run_inputs, args.work_item)
        receipt = record_asset_gate_failure(args.validate, args.work_item, errors) if errors and args.record_failure else None
        print(json.dumps({"status": "blocked" if errors else "passed", "errors": errors,
                          "receipt": str(receipt) if receipt else None}))
        raise SystemExit(2 if errors else 0)
