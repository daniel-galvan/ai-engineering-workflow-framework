"""Work-record projections and canonical handoff formatting."""

from __future__ import annotations

import hashlib
import json
import re
from pathlib import Path

try:
    from artifact_layout import archive_root, item_root
except ModuleNotFoundError:
    from scripts.artifact_layout import archive_root, item_root

try:
    from workflow_policy import NO_ACTIVE_HANDLES
except ModuleNotFoundError:
    from scripts.workflow_policy import NO_ACTIVE_HANDLES
try:
    from asset_manifest import ASSET_MANIFEST_FILENAME
    from specification_assessment import REPORT_NAME
except ModuleNotFoundError:
    from scripts.asset_manifest import ASSET_MANIFEST_FILENAME
    from scripts.specification_assessment import REPORT_NAME


try:
    from packet_schema import _validate_shapes, normalize_runtime_closure
except ModuleNotFoundError:
    from scripts.packet_schema import _validate_shapes, normalize_runtime_closure


def _material_rows(value: object, identity_field: str) -> list[dict[str, object]]:
    if not isinstance(value, list):
        return []
    rows = [row for row in value if isinstance(row, dict)]
    return rows if any(str(row.get(identity_field, "")).strip() for row in rows) else []


def _feature_asset_manifest(packet: dict[str, object]) -> tuple[Path, dict[str, object] | None]:
    finalization = packet.get("finalization", {})
    root = finalization.get("Durable artifact root") if isinstance(finalization, dict) else None
    root_path = Path(str(root)) if root else Path(".")
    path = root_path / ASSET_MANIFEST_FILENAME
    if not path.is_file():
        return path, None
    try:
        value = json.loads(path.read_text())
    except (OSError, json.JSONDecodeError):
        return path, None
    return path, value if isinstance(value, dict) else None


def _explanation_text(item: object) -> str:
    if not isinstance(item, dict):
        return str(item)
    explanation = str(item.get("explanation", "")).strip()
    confidence = str(item.get("confidence", "")).strip()
    reason = str(item.get("reason", "")).strip()
    if not explanation:
        raise ValueError("structured handoff explanation is missing explanation")
    if any("\n" in value for value in (explanation, confidence, reason)):
        raise ValueError("structured handoff explanation fields must be single-line text")
    suffix = "; ".join(part for part in (f"confidence: {confidence}" if confidence else "", reason) if part)
    return f"{explanation} ({suffix})" if suffix else explanation


def _artifact_link(item: object, artifact_root: object, companions: dict[Path, Path] | None = None,
                   *, legacy_aliases: bool = False) -> str:
    value = str(item).strip()
    if value.startswith("[") and "](" in value and value.endswith(")"):
        label, target = value.split("](", 1)
        target = target[:-1]
        if re.match(r"^[A-Za-z][A-Za-z0-9+.-]*://", target):
            return value
        path = Path(target.strip("<>"))
    else:
        path = Path(value)
        label = None
    if not path.is_absolute():
        path = Path(str(artifact_root)) / path
    # Use the recorded logical path before following any later run's symlinks.
    companion = companions.get(path) if companions else None
    root = Path(str(artifact_root))
    destination = str(item_root(root) / path.name if legacy_aliases and path.parent == root
                      else companion or path.resolve())
    if label is None:
        label = f"[{path.name}"
    return f"{label}](<{destination}>)" if " " in destination else f"{label}]({destination})"


def _relative_artifact_path(value: object, artifact_root: object) -> str:
    path = Path(str(value).strip())
    root = Path(str(artifact_root)).resolve()
    if not path.is_absolute():
        path = root / path
    try:
        relative = path.resolve().relative_to(root)
    except ValueError:
        return str(path)
    return f"./{relative}"


def _artifact_rows_for_record(packet: dict[str, object]) -> list[dict[str, object]]:
    root = packet["finalization"]["Durable artifact root"]
    return [
        {**row, "Path": _relative_artifact_path(row.get("Path", ""), root)}
        for row in packet["durable_artifacts"]
    ]


def _feature_asset_section(packet: dict[str, object]) -> str:
    path, manifest = _feature_asset_manifest(packet)
    if manifest is None:
        return f"Asset manifest unavailable: {path}. Terminal planning is prohibited."
    root = path.parent.resolve()
    sources = [
        {
            "Source ID": source.get("source_id", ""),
            "Input ID": source.get("input_id", ""),
            "Kind": source.get("kind", ""),
            "Locator": source.get("locator", ""),
            "Discovery": source.get("discovery_status", ""),
            "Limitation": source.get("limitation", ""),
            "Evidence refs": ", ".join(source.get("evidence_refs", [])),
        }
        for source in manifest.get("sources", [])
        if isinstance(source, dict)
    ]
    assets = [
        {
            "Asset ID": asset.get("asset_id", ""),
            "Source ID": asset.get("source_id", ""),
            "Kind": asset.get("kind", ""),
            "Locator": asset.get("locator", ""),
            "Review": asset.get("review_status", ""),
            "Method": asset.get("review_method", ""),
            "Relevance": asset.get("relevance", ""),
            "Observation / disposition": (
                f"{asset.get('observation', '')} {asset.get('disposition', '')}"
            ).strip(),
            "Evidence refs": ", ".join(asset.get("evidence_refs", [])),
        }
        for asset in manifest.get("assets", [])
        if isinstance(asset, dict)
    ]
    gate = manifest.get("gate", {})
    gate_status = str(manifest.get("status", ""))
    body = (
        f"Manifest: [{path.name}]({_relative_artifact_path(path, root)})\n\n"
        f"Asset gate: {gate_status}; inventory_complete={gate.get('inventory_complete')}; "
        f"all_assets_accounted_for={gate.get('all_assets_accounted_for')}; "
        f"all_available_assets_reviewed={gate.get('all_available_assets_reviewed')}; "
        f"all_material_assets_linked={gate.get('all_material_assets_linked')}; "
        f"reviewed_before_plan={gate.get('reviewed_before_plan')}.\n\n"
        "Source inventory:\n"
        + _table(("Source ID", "Input ID", "Kind", "Locator", "Discovery", "Limitation", "Evidence refs"), sources)
    )
    if assets:
        body += (
            "\n\nAsset review:\n"
            + _table(
                ("Asset ID", "Source ID", "Kind", "Locator", "Review", "Method", "Relevance",
                 "Observation / disposition", "Evidence refs"),
                assets,
            )
        )
    else:
        body += "\n\nAsset review: No individual assets; every declared source reported an explicit empty inventory."
    return body


def _cell(value: object) -> str:
    return str(value).replace("|", "\\|").replace("\n", "<br>")


def _table(headers: tuple[str, ...], rows: list[dict[str, object]]) -> str:
    if not rows:
        raise ValueError(f"missing_rows:{headers[0]}")
    lines = [
        "| " + " | ".join(headers) + " |",
        "| " + " | ".join("---" for _ in headers) + " |",
    ]
    for row in rows:
        lines.append("| " + " | ".join(_cell(row.get(header, "")) for header in headers) + " |")
    return "\n".join(lines)


def _mapping_table(values: dict[str, object]) -> str:
    visible = {
        key: value
        for key, value in values.items()
        if not (key == "Evaluation run ID" and str(value).strip().lower() == "not applicable")
    }
    return _table(("Field", "Value"), [{"Field": key, "Value": value} for key, value in visible.items()])


def _section(title: str, body: str) -> str:
    return f"# {title}\n\n{body}\n"


def _runtime_closed(rows: list[dict[str, object]]) -> bool:
    return bool(rows) and all(
        str(row.get("Runtime status", "")).strip().lower() in {"released", "terminal"}
        and NO_ACTIVE_HANDLES.fullmatch(str(row.get("Remaining active handles", "")).strip())
        for row in rows
    )


def snapshot_bytes(packet: dict[str, object]) -> bytes:
    return (json.dumps(packet, indent=2) + "\n").encode()


def snapshot_name(packet: dict[str, object]) -> str:
    return f"finalization_snapshot.{hashlib.sha256(snapshot_bytes(packet)).hexdigest()}.json"


def render_compact(packet: dict[str, object]) -> str:
    """Project the validated packet into a resumable engineering record."""
    operational = {
        "Run Isolation and Finalization", "Worker Execution Ledger", "Worker Synchronization",
        "Worker Runtime Closure", "Worker Terminal Observations", "Worker Runtime Audits",
    }
    sections = re.split(r"(?m)(?=^# )", render(packet))
    result = []
    for section in sections:
        title = section.split("\n", 1)[0].removeprefix("# ")
        if title in operational:
            continue
        if title == "Run and Evaluation Identity":
            fields = (
                "Run ID", "Playbook / version", "Framework commit / status", "Plugin package / version",
                "Requested profile", "Executed profile", "Lifecycle", "State", "Engineering state", "Workflow outcome",
                "Engineering outcome", "Current stage", "Internal owner", "Next-action owner", "User action", "Next action",
            )
            summary = {key: packet["identity"].get(key, "Not provided") for key in fields}
            action = packet.get("handoff", {}).get("next_action", {})
            for field, value in {"Current stage": packet["identity"].get("State"), "Internal owner": "Workflow Coordinator",
                                 "Next-action owner": action.get("owner"), "Next action": action.get("action"),
                                 "User action": action.get("action") if packet["identity"].get("State") == "awaiting_input"
                                 else "None required by this handoff"}.items():
                if summary.get(field) in {"", "Not provided", None} and value:
                    summary[field] = value
            summary["Runtime status"] = ", ".join(
                str(row["Runtime status"]) for row in packet["runtime_closure"]
            )
            limitations = [str(row["Closure evidence or blocker"]) for row in packet["runtime_closure"]
                           if str(row["Runtime status"]).lower() not in {"released", "terminal"}]
            if limitations:
                summary["Runtime limitation"] = "; ".join(limitations)
            section = _section("Run Summary", _mapping_table(summary))
        elif title == "Repository Evidence Eligibility":
            section = _section("Repository Baseline", _table(
                ("Repository role", "Declared path", "Full revision", "Evidence eligibility"), packet["repositories"]
            ))
        elif title == "Worker Result Summary":
            section = _section(title, _table(
                ("Worker", "Outcome", "Confidence", "Unique contribution", "Evidence / claim refs",
                 "Uncertainties / blockers"), packet["worker_results"]
            ))
        elif title == "Asset Inventory and Review":
            _, manifest = _feature_asset_manifest(packet)
            status = manifest.get("status", "Unavailable") if manifest else "Unavailable"
            section = _section(title, f"Manifest: [asset_manifest.json](asset_manifest.json)\n\nAsset gate: {status}.")
        result.append(section.strip())
    name = snapshot_name(packet)
    receipt_link = (str(Path(str(packet["finalization"]["Durable artifact root"])) / name)
                    if packet.get("handoff_root_paths") else name)
    if " " in receipt_link:
        receipt_link = f"<{receipt_link}>"
    result.insert(1, _section("Workflow Receipts", (
        f"Operational details: [Workflow state snapshot]({receipt_link}).\n\n"
        "This normalized finalization-packet snapshot preserves run identity, provider configuration, worker ledgers,\n"
        "synchronization, finalization, and runtime observations. Linked source receipts remain required.\n\n"
        f"<!-- workflow-state: {name} -->"
    )).strip())
    return "\n\n".join(result) + "\n"


SHARED_DELIVERABLES = {
    "ready_for_implementation": ("implementation_plan.md", "implementation_handoff.md", REPORT_NAME),
    "awaiting_input": ("clarification_brief.md", REPORT_NAME),
    "completed": ("spike_report.md", REPORT_NAME),
}


def shared_publication_root(root: Path) -> Path:
    return archive_root(root) / "_published_files"


def published_shared_artifacts(packet: dict, *, verify_sources: bool = False) -> dict[Path, Path]:
    """Resolve and verify the immutable files linked from a shared terminal handoff."""
    if "published_deliverables" not in packet:
        return {}
    publication = packet["published_deliverables"]
    if (not isinstance(publication, dict) or set(publication) != {"bundle", "files"}
            or not isinstance(publication["bundle"], str) or not re.fullmatch(r"[0-9a-f]{64}", publication["bundle"])
            or not isinstance(publication["files"], dict) or not publication["files"]):
        raise ValueError("shared_deliverable_snapshot_invalid")
    records = publication["files"]
    root = Path(str(packet["finalization"]["Durable artifact root"])).resolve()
    allowed = SHARED_DELIVERABLES.get(packet["identity"]["State"], ())
    item = item_root(root)
    if item == root or packet["identity"]["Workflow outcome"] != "completed" or not records.keys() <= set(allowed):
        raise ValueError("shared_deliverable_snapshot_invalid")
    artifacts = {}
    for name, receipt in records.items():
        error = "shared_deliverable_snapshot_invalid:" + name
        if (not isinstance(receipt, dict) or set(receipt) != {"sha256", "source_sha256"}
                or not all(isinstance(value, str) and re.fullmatch(r"[0-9a-f]{64}", value)
                           for value in receipt.values())):
            raise ValueError(error)
        archived = shared_publication_root(root) / f"handoff-{publication['bundle']}" / name
        if (any((item / part).is_symlink() for part in (archived.relative_to(item), *archived.relative_to(item).parents))
                or not archived.is_file() or hashlib.sha256(archived.read_bytes()).hexdigest() != receipt["sha256"]):
            raise ValueError(error)
        source = root / name
        if verify_sources and (source.is_symlink() or not source.is_file()
                               or hashlib.sha256(source.read_bytes()).hexdigest() != receipt["source_sha256"]):
            raise ValueError("shared_deliverable_source_changed:" + name)
        artifacts[source] = archived
    return artifacts


def published_plan_artifacts(packet: dict[str, object]) -> tuple[Path | None, dict[Path, Path]]:
    """Return the verified plan and active-to-published handoff paths for its companions."""
    digest = packet.get("published_plan_sha256")
    if digest is None:
        return None, {}
    if not isinstance(digest, str) or not re.fullmatch(r"[0-9a-f]{64}", digest):
        raise ValueError("published_plan_digest_invalid")
    root = Path(str(packet["finalization"]["Durable artifact root"])).resolve()
    bundle = packet.get("published_plan_bundle_sha256")
    if bundle is not None and (not isinstance(bundle, str) or not re.fullmatch(r"[0-9a-f]{64}", bundle)):
        raise ValueError("published_plan_digest_invalid")
    directory = archive_root(root) / "_published_plans" / (bundle or digest)
    if any(path.is_symlink() for path in (archive_root(root), archive_root(root) / "_published_plans", directory)):
        raise ValueError("published_plan_snapshot_invalid")
    target = directory / "implementation_plan.md"
    if (target.is_symlink() or not target.is_file()
            or hashlib.sha256(target.read_bytes()).hexdigest() != digest):
        raise ValueError("published_plan_snapshot_invalid")
    companions = {}
    if bundle:
        manifest = directory / ".published_plan_manifest.json"
        if manifest.is_symlink() or not manifest.is_file():
            raise ValueError("published_plan_snapshot_invalid")
        content = manifest.read_bytes()
        if hashlib.sha256(content).hexdigest() != bundle:
            raise ValueError("published_plan_snapshot_invalid")
        metadata = json.loads(content)
        if (not isinstance(metadata, dict) or metadata.get("plan_sha256") != digest
                or not isinstance(metadata.get("files"), dict)):
            raise ValueError("published_plan_snapshot_invalid")
        for name, expected in metadata["files"].items():
            relative = Path(name)
            path = directory / relative
            if (relative.is_absolute() or ".." in relative.parts or not relative.parts
                    or any((directory / Path(*relative.parts[:i])).is_symlink() for i in range(1, len(relative.parts) + 1))
                    or not path.is_file() or hashlib.sha256(path.read_bytes()).hexdigest() != expected):
                raise ValueError("published_plan_snapshot_invalid")
            # Preserve old handoff bytes and links to outputs written after the bundle is built.
            if (metadata.get("handoff_companions") is True
                    and name not in {"work_record.md", "handoff_response.md", "handoff_delivery.json"}):
                companions[root / relative] = path
    return target, companions


def published_plan_path(packet: dict[str, object]) -> Path | None:
    return published_plan_artifacts(packet)[0]


def render_handoff(packet: dict[str, object]) -> str:
    handoff = packet["handoff"]
    root = Path(str(packet["finalization"]["Durable artifact root"])).resolve()
    published, companions = published_plan_artifacts(packet)
    finished = published_shared_artifacts(packet)
    mode = packet.get("handoff_root_paths")
    legacy_aliases = mode is True
    active = legacy_aliases or mode == "artifact_root"
    plan = str(handoff["implementation_plan"])
    reference = re.fullmatch(r"((?:/.*?/)?implementation_plan\.md)(\s.*)?", plan)
    if active and reference:
        plan = _artifact_link(reference[1], root, finished, legacy_aliases=legacy_aliases) + (reference[2] or "")
    elif active:
        markdown = re.fullmatch(r"(\[[^\]]+\])\(<?([^)>]+)>?\)", plan)
        if markdown:
            plan = _artifact_link(plan, root, finished, legacy_aliases=legacy_aliases)
        elif legacy_aliases:
            plan = plan.replace(str(root / "implementation_plan.md"), str(item_root(root) / "implementation_plan.md"))
        elif stable_plan := finished.get(root / "implementation_plan.md"):
            source = re.escape(str(root / "implementation_plan.md"))
            destination = f"<{stable_plan}>" if " " in str(stable_plan) else str(stable_plan)
            target = rf"(?:{source}|(?:\./)?implementation_plan\.md)"
            plan = re.sub(r"\]\(<?" + target + r">?\)", lambda _: f"]({destination})", plan)
            plan = re.sub(source + r"(?![\w./-])", lambda _: str(stable_plan), plan)
    elif reference:
        original = Path(reference[1])
        original = (original if original.is_absolute() else root / original).resolve()
        plan = _artifact_link(str(published) if published and original == root / "implementation_plan.md"
                              else reference[1], root) + (reference[2] or "")
    elif published:
        markdown = re.fullmatch(r"(\[[^\]]+\])\(<?([^)>]+)>?\)", plan)
        if markdown:
            original = Path(markdown[2])
            original = (original if original.is_absolute() else root / original).resolve()
            if original == root / "implementation_plan.md":
                plan = _artifact_link(markdown[1] + "(" + str(published) + ")", root)
        else:
            plan = plan.replace(str(root / "implementation_plan.md"), str(published))
    explanations = handoff.get("best_current_explanations", [])
    explanation_block = ""
    if explanations:
        explanation_block = "\nBest current explanations:\n" + "".join(
            f"- {_explanation_text(item)}\n" for item in explanations
        )
    established = "".join(f"- {item}\n" for item in handoff["established"])
    incident = handoff.get("incident_summary")
    incident_block = ""
    if incident is not None:
        fields = ("title", "what_happened", "evidence", "possible_mitigation", "broader_concern")
        if not isinstance(incident, dict) or any(not isinstance(incident.get(key), str) or not incident[key].strip()
                                                 for key in fields):
            raise ValueError("incident_summary must contain the complete plain-language summary")
        incident_block = (
            f"\n{incident['title']}\n\nWhat happened:\n{incident['what_happened']}\n\n"
            f"What the evidence shows:\n{incident['evidence']}\n\n"
            f"Possible mitigation:\n{incident['possible_mitigation']}\n\n"
            f"Broader concern:\n{incident['broader_concern']}\n"
        )
    worker_results = [row for row in packet.get("worker_results", []) if isinstance(row, dict)]
    handoff_result = next((row for row in worker_results
                           if row.get("Worker") == "handoff" and row.get("Outcome") == "complete"), None)
    risk_rows = [handoff_result] if handoff_result else worker_results
    risks = [str(row.get("Uncertainties / blockers", "")).strip() for row in risk_rows
             if isinstance(row, dict) and str(row.get("Uncertainties / blockers", "")).strip().lower()
             not in {"", "none", "not applicable", "no provider handle exists because the worker was not activated."}]
    risks = [value for value in risks if not re.fullmatch(
        r"See (?:normalized_evidence\.md(?: and Fix Design checks remaining)?|blocking_unknowns and clarification_brief)"
        r"(?:; provider trace audit passed)?", value, re.I)]
    asset_path = root / ASSET_MANIFEST_FILENAME
    if ("feature_delivery" in str(packet["identity"].get("Playbook / version", ""))
            and asset_path.is_file()):
        try:
            manifest = json.loads(asset_path.read_text())
            for asset in manifest["assets"]:
                if asset["review_status"] == "not_reviewed":
                    risks.append(f"Not reviewed: {asset['name']} ({asset['asset_id']}): {asset['observation']}")
        except (OSError, ValueError, TypeError, KeyError):
            risks.append("Asset inventory could not be read; its limitations are unverified.")
    if packet["identity"].get("State") == "awaiting_input":
        risks.insert(0, "Unresolved evidence or decisions in Next action still limit the requested outcome.")
    risk = "; ".join(dict.fromkeys(" ".join(value.split()) for value in risks)) or (
        "The requested engineering outcome remains unresolved."
        if packet["identity"]["Workflow outcome"] == "blocked" else "No additional risk recorded in this handoff.")
    artifact_links = {}
    recorded = ([str(root / "work_record.md")]
                if active and (packet.get("runtime_receipt") or (root / "work_record.md").is_file()) else [])
    for item in recorded + handoff["artifacts"]:
        link = _artifact_link(item, root, finished if active else companions, legacy_aliases=legacy_aliases)
        destination = link.rsplit("](", 1)[1][:-1].strip("<>")
        if not active and published and Path(destination) == root / "implementation_plan.md":
            link = _artifact_link(str(published), root)
            destination = str(published)
        artifact_links.setdefault(destination, link)
    artifacts = "".join(f"- {link}\n" for link in artifact_links.values())
    runtime = "not released" if packet["runtime_closure"] else "closure unverified"
    if _runtime_closed(packet["runtime_closure"]):
        runtime = "released" if all(
            str(row.get("Runtime status", "")).lower() == "released" for row in packet["runtime_closure"]
        ) else "terminal"
    execution = str(handoff["execution"]).rstrip(" .;")
    if not re.search(rf"\bruntime\s+{runtime}\b", execution, flags=re.IGNORECASE):
        execution = f"{execution}; runtime {runtime}"
    return f"""```text
Workflow result: {handoff['workflow_result']}

- State: {packet['identity']['State']}
- Engineering state: {packet['identity']['Engineering state']}
- Workflow outcome: {packet['identity']['Workflow outcome']}
- Engineering outcome: {packet['identity']['Engineering outcome']}
- Implementation plan: {plan}

What we established:
{established}{explanation_block}{incident_block}
Next action:
- Owner: {handoff['next_action']['owner']}
- Action: {handoff['next_action']['action']}
- Complete when: {handoff['next_action']['complete_when']}

Artifacts:
{artifacts}
Execution: {execution}.
Provenance: {handoff['provenance']}
Not checked: Work outside the execution and validation scope recorded above.
Risk: {risk}
```"""


def render(packet: dict[str, object]) -> str:
    handoff_text = render_handoff(packet)
    sections = [
        "# Engineering Work Record\n",
        _section("Work Item", _mapping_table(packet["work_item"])),
        _section("Playbook Selection", _table(
            ("Primary evidence", "Primary goal", "Selected playbook", "Closest alternative", "Why this playbook"),
            [packet["playbook_selection"]],
        )),
        _section("Input Register", _table(
            ("Input ID", "Input or artifact", "Source or path", "Authority", "Status"), packet["inputs"]
        )),
        _section("Repository Evidence Eligibility", _table(
            ("Repository role", "Declared path", "Resolved path", "Branch / detached", "Full revision", "Clean status",
             "User-selected ref", "Release mapping", "Evidence eligibility"), packet["repositories"]
        )),
        _section("Run and Evaluation Identity", _mapping_table(packet["identity"])),
        _section("Run Isolation and Finalization", _mapping_table(packet["finalization"])),
        _section("Durable Artifacts", _table(
            ("Artifact", "Path", "Status", "Purpose"), _artifact_rows_for_record(packet)
        )),
        _section("Worker Execution Ledger", _table(
            ("Worker", "Role", "Assigned inputs", "Mode", "Depth", "Skills", "Tools", "Capacity",
             "Configured model/effort", "Provider-observed model/effort", "Usage", "Depends on",
             "Outcome", "Confidence"), packet["workers"]
        )),
        _section("Worker Synchronization", _table(
            ("Stage", "Workers launched", "Launch mode / exception", "Worker outcomes", "Results summarized",
             "Barrier status"), packet["synchronization"]
        )),
        _section("Worker Runtime Closure", _table(
            ("Run or stage", "Receipt owner", "Completed worker handles", "Runtime status", "Remaining active handles",
             "Closure evidence or blocker"), packet["runtime_closure"]
        )),
        _section("Worker Result Summary", _table(
            ("Worker", "Outcome", "Confidence", "Unique contribution", "Evidence / claim refs",
             "Uncertainties / blockers", "Actual model/effort", "Usage/credits"), packet["worker_results"]
        )),
        _section("Evidence", _table(
            ("Evidence ID", "Source", "Summary", "Confidence", "Uncertainty", "Status"), packet["evidence"]
        )),
        _section("Claims", _table(
            ("Claim ID", "Claim", "Evidence refs", "Confidence", "Uncertainty", "Status"), packet["claims"]
        )),
        _section("Decision Log", _table(
            ("Decision ID", "Decision", "Claim refs", "Owner", "Status"), packet["decisions"]
        )),
        _section("Action Log", _table(
            ("Action ID", "Action", "Decision ref", "Owner", "Status"), packet["actions"]
        )),
        _section("Final Handoff", handoff_text),
    ]
    playbook_name = Path(str(packet["identity"].get("Playbook / version", "")).split(" / ", 1)[0]).stem
    if playbook_name == "feature_delivery":
        sections.insert(4, _section("Asset Inventory and Review", _feature_asset_section(packet)))
    if isinstance(packet.get("reproduction"), dict):
        sections.insert(-1, _section("TechOps Reproduction", _mapping_table(packet["reproduction"])))
    if isinstance(packet.get("integration_decision"), dict):
        sections.insert(-1, _section("TechOps Integration Decision", _mapping_table(packet["integration_decision"])))
    for key, title, headers in (
        ("terminal_observations", "Worker Terminal Observations", (
            "Provider handle", "Provider status", "Last dispatch at", "Observed at", "Status source",
            "Thread ID", "Latest turn started at", "Latest turn completed at", "Latest turn status",
            "Thread status", "Last dispatch operation",
        )),
        ("techops_checks", "TechOps Planning Checks", (
            "Check", "Status", "Evidence refs", "Detail", "Commit", "Patch evidence refs",
            "Work item", "Work item evidence refs",
        )),
        ("runtime_audits", "Worker Runtime Audits", (
            "Worker", "Provider handle", "Provider status", "Last dispatch at", "Observed at", "Status source",
            "Thread ID", "Latest turn started at", "Latest turn status", "Trace path", "Trace retrieval",
            "Thread status",
        )),
    ):
        if packet.get(key):
            sections.insert(-1, _section(title, _table(headers, packet[key])))
    return "\n".join(sections)


def expand_work_record(text: str, root: Path) -> str:
    """Verify a compact projection, then feed its complete packet to legacy checks."""
    return expand_work_record_with_snapshot(text, root)[0]


def expand_work_record_with_snapshot(text: str, root: Path) -> tuple[str, dict | None]:
    match = re.search(r"<!-- workflow-state: (finalization_snapshot\.([0-9a-f]{64})\.json) -->", text)
    if not match:
        if "workflow-state:" in text or re.search(r"finalization_snapshot\.[0-9a-f]{64}\.json", text):
            raise ValueError("compact work record requires a valid workflow-state snapshot reference")
        return text, None
    path = root / match.group(1)
    if path.is_symlink():
        raise ValueError("workflow-state snapshot must be a local regular file")
    content = path.read_bytes()
    if hashlib.sha256(content).hexdigest() != match.group(2):
        raise ValueError("workflow-state snapshot hash mismatch")
    packet = json.loads(content)
    receipt_path = root / packet["runtime_receipt"]
    if receipt_path.resolve().parent != root.resolve() or receipt_path.is_symlink():
        raise ValueError("runtime closure receipt must be a local regular file")
    receipt = json.loads(receipt_path.read_text())
    _validate_shapes(packet, receipt)
    normalize_runtime_closure(receipt)
    if (receipt.get("runtime_closure") != packet["runtime_closure"]
            or receipt.get("terminal_observations", []) != packet.get("terminal_observations", [])):
        raise ValueError("workflow-state snapshot conflicts with its runtime closure receipt")
    if text != render_compact(packet):
        raise ValueError("work record does not match its workflow-state snapshot; rerun the finalizer")
    return render(packet), packet
