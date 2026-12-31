"""Structural evidence gates; source correctness remains an independent review obligation."""

from __future__ import annotations

import argparse
import hashlib
import json
import re
import subprocess
import tempfile
from pathlib import Path


try:
    from validation.common import REFERENCE_ID, URL_REFERENCE
    from validation.markdown import _fence_state, markdown_table, table_cells
except ModuleNotFoundError:
    from scripts.validation.common import REFERENCE_ID, URL_REFERENCE
    from scripts.validation.markdown import _fence_state, markdown_table, table_cells


PLAN_COLUMNS = (
    "Behavior", "Authority / condition", "Applicability evidence", "Counterexample check / result",
    "Disposition", "Planned action / exclusion",
)
DESIGN_COLUMNS = (
    "Change / mechanism", "Required outcome", "Existing handling / evidence",
    "Smallest alternative / check", "Selected change / reason", "Additional cost",
)
SOLUTION_COLUMNS = (
    "Component / boundary", "Required outcome", "Status", "Evidence / limitation",
    "Owner / next action", "Completion effect",
)
REVIEW_COLUMNS = (
    "Behavior", "Applicability evidence", "Caller / producer", "Consumer / contract", "Lifecycle / invariant",
    "Counterexample check / result", "Regression evidence", "Result",
)
VALIDATION_COLUMNS = ("Check", "Result", "Environment / revision", "What it proves", "Remaining limits")
AFFECTED_TEST_COLUMNS = (
    "Changed behavior / contract", "Caller / existing tests", "Test target / command", "Discovery evidence",
    "Result", "Execution evidence", "Reason / reviewer",
)
PLACEHOLDERS = {"", "unknown", "todo", "tbd", "pending", "not applicable", "none"}


def _section(text: str, heading: str) -> str:
    match = re.search(rf"^{re.escape(heading)}\s*\n(.*?)(?=^#{{1,2}} |\Z)", text, re.M | re.S)
    return match.group(1).strip() if match else ""


def _rows(text: str, heading: str, columns: tuple[str, ...]) -> tuple[list[list[str]], list[str]]:
    lines = [line.strip() for line in _section(text, heading).splitlines() if line.strip().startswith("|")]
    rows = [
        table_cells(line)
        for line in lines
    ]
    if (len(rows) < 3 or tuple(rows[0]) != columns or len(rows[1]) != len(columns)
            or any(not re.fullmatch(r":?-{3,}:?", cell) for cell in rows[1])):
        return [], [f"{heading} requires its exact table header and populated evidence rows"]
    errors = []
    for index, row in enumerate(rows[2:], 1):
        if len(row) != len(columns) or any(not cell for cell in row):
            errors.append(f"{heading} row {index} requires all {len(columns)} columns")
    return [row for row in rows[2:] if len(row) == len(columns)], errors


def _heading_errors(text: str, headings: tuple[str, ...]) -> list[str]:
    return [
        f"requires exactly one {heading}"
        for heading in headings
        if len(re.findall(rf"^{re.escape(heading)}\s*$", text, re.M)) != 1
    ]


def applicability_errors(text: str, *, require_ready: bool = True) -> list[str]:
    heading = "# Behavior Applicability"
    errors = _heading_errors(text, (heading,))
    rows, row_errors = _rows(text, heading, PLAN_COLUMNS)
    errors.extend(row_errors)
    for index, row in enumerate(rows, 1):
        disposition = row[4]
        if disposition not in {"required", "conditional", "deferred", "excluded", "unverified"}:
            errors.append(f"applicability row {index} has invalid disposition; use required, conditional, deferred, excluded, or unverified")
        elif disposition == "unverified" and require_ready:
            errors.append(f"ready plan cannot contain unverified applicability row {index}")
        if any(row[column].strip("`").lower() in PLACEHOLDERS for column in (0, 1, 2, 3, 5)):
            errors.append(f"applicability row {index} requires authority, evidence, observed check and consequence")
    errors.extend(plan_design_errors(text))
    return errors


def validation_case_errors(plan: str, design: str) -> list[str]:
    """Match declared design cases to test rows. Reviewers check the meaning of each assertion."""
    section = _section(design, "## Validation")
    if not re.search(r"^\|\s*Case ID\s*\|", section, re.M):
        return []  # Legacy designs and plans without named cases.
    rows = markdown_table(design, "## Validation")
    if not rows or any(not row.get(key, "").strip() for row in rows
                       for key in ("Case ID", "Starting state and input", "Expected result")):
        return ["design validation requires populated Case ID, Starting state and input, Expected result columns"]
    ids = [row["Case ID"].strip("` ") for row in rows]
    token = re.compile(r"[A-Za-z0-9_]+(?:[.-][A-Za-z0-9_]+)*")
    if not all(token.fullmatch(case) for case in ids) or len(set(ids)) != len(ids):
        return ["design validation requires one distinct ID per case, such as V1 or V1a"]
    covered = set()
    in_tests = False
    fence = None
    for line in plan.splitlines():
        fence, marker = _fence_state(line, fence)
        if fence or marker:
            continue
        if re.match(r"^#{1,2} ", line):
            in_tests = line.lstrip("# ").strip() == "4. Test and Validation Plan"
        elif in_tests and line.strip().startswith("|"):
            covered.update(token.findall(URL_REFERENCE.sub("", line)))
    return [f"implementation_plan.md missing validation row for {case}" for case in ids if case not in covered]


def plan_reference_errors(text: str, packet: dict, root: Path | None = None) -> list[str]:
    """Resolve plan citations against the planning run that owns the evidence."""
    if not isinstance(packet, dict) or not isinstance(packet.get("evidence"), list):
        return ["Missing or invalid planning evidence table"]
    known = {str(row.get("Evidence ID", "")) for row in packet["evidence"] if isinstance(row, dict)}
    errors = []
    fence = column = None
    for number, line in enumerate(text.splitlines(), 1):
        fence, marker = _fence_state(line, fence)
        if fence or marker:
            continue
        line = URL_REFERENCE.sub("", line)
        cells = table_cells(line) if line.lstrip().startswith("|") else []
        if not cells:
            column = None
        elif "Evidence refs" in cells:
            column = cells.index("Evidence refs")
        refs = {ref for ref in REFERENCE_ID.findall(line)
                if re.match(r"E-(?:\d|[A-Z0-9_]+-)", ref)}
        if column is not None and column < len(cells):
            refs.update(REFERENCE_ID.findall(cells[column]))
        for ref in sorted(refs - known):
            if ref.startswith(("DE-", "CL-", "A-")):
                errors.append(f"implementation_plan.md:{number} use an Evidence ID in Evidence refs instead of {ref}")
            else:
                errors.append(f"implementation_plan.md:{number} references missing evidence {ref}")
    if root is not None:
        for row in packet.get("worker_results", []):
            if not isinstance(row, dict) or row.get("Outcome") != "complete":
                continue
            if row.get("Worker") in {"feature-design", "fix-design"}:
                design = root / (row["Worker"].replace("-", "_") + ".md")
                if design.is_file() and not design.is_symlink():
                    errors.extend(validation_case_errors(text, design.read_text()))
    return errors


def draft_plan_errors(text: str) -> list[str]:
    """A partial plan records useful work without granting full readiness or approval."""
    errors = applicability_errors(text, require_ready=False)
    if re.search(r"^\|\s*Plan status\s*\|\s*(?:Approved|Ready for implementation)\b", text, re.M | re.I):
        errors.append("awaiting_input partial plan cannot claim approved or ready metadata")
    if not re.search(r"^status:\s*Draft\s*$", text, re.M):
        errors.append("awaiting_input partial plan requires status: Draft")
    rows, row_errors = _rows(text, "# Open Questions and Decisions", (
        "Question or decision", "Why it matters", "Owner", "Status", "Evidence refs",
    ))
    errors.extend(row_errors)
    if any(row[index].strip("` ").lower() in PLACEHOLDERS for row in rows for index in (0, 1, 2, 4)):
        errors.append("Draft partial plan decisions require concrete questions, owners and evidence")
    if not rows or not any(row[3].lower() in {"pending", "open", "awaiting_input"} for row in rows):
        errors.append("Draft partial plan requires an unresolved decision with an owner")
    return errors


def plan_design_errors(text: str, *, require_complete: bool = False, validation_text: str = "") -> list[str]:
    """Check recorded design choices and dependencies; independent review establishes their truth."""
    errors = _heading_errors(text, ("# Design Justification", "# Complete Solution"))
    for heading, columns in (("# Design Justification", DESIGN_COLUMNS), ("# Complete Solution", SOLUTION_COLUMNS)):
        rows, row_errors = _rows(text, heading, columns)
        errors.extend(row_errors)
        for index, row in enumerate(rows, 1):
            evidence_cells = row if heading == "# Design Justification" else [row[i] for i in (0, 1, 3, 4)]
            if any(cell.strip("`").lower() in PLACEHOLDERS for cell in evidence_cells):
                errors.append(f"{heading} row {index} requires concrete evidence, alternative and disposition; explain zero cost instead of using None")
            if heading == "# Complete Solution":
                if row[2] not in {"verified", "planned", "assumed", "unverified", "not_applicable"}:
                    errors.append(f"complete solution row {index} has invalid status; use verified, planned, assumed, unverified, or not_applicable")
                if row[5] not in {"required_for_completion", "release_only", "follow_up", "none"}:
                    errors.append(f"complete solution row {index} has invalid completion effect")
        if require_complete and heading == "# Complete Solution":
            errors.extend(_solution_completion_errors(rows, validation_text))
    return errors


def _solution_completion_errors(plan_rows: list[list[str]], validation_text: str) -> list[str]:
    """Check unfinished outcomes against passed criteria in the accepted validation report."""
    required = {(row[0], row[1]): (index, row[2]) for index, row in enumerate(plan_rows, 1)
                if row[5] == "required_for_completion" and row[2] != "verified"}
    if not required:
        return []
    heading = "## Complete Solution Verification"
    errors, covered = [], set()
    if re.search(rf"^{re.escape(heading)}\s*$", validation_text, re.M):
        errors.extend(_heading_errors(validation_text, (heading,)))
        mappings, table_errors = _rows(validation_text, heading, (*SOLUTION_COLUMNS[:2], "Passed coverage criterion"))
        coverage, coverage_errors = _rows(validation_text, "## Behavior Coverage", COVERAGE_COLUMNS)
        errors.extend(table_errors + coverage_errors)
        passed = {row[0] for row in coverage if row[2] == "pass"}
        for component, outcome, criterion in mappings:
            key = (component, outcome)
            if key not in required:
                errors.append(f"complete solution verification has an unrecognized required outcome: {component} / {outcome}")
            elif criterion not in passed:
                errors.append(f"complete solution verification requires a passed coverage criterion: {criterion}")
            else:
                covered.add(key)
    errors.extend(f"complete solution required outcome remains {status} in row {index}"
                  for key, (index, status) in required.items() if key not in covered)
    return errors


def affected_test_errors(text: str, *, validation: bool = False, accepted: bool = False) -> list[str]:
    heading = "## Affected Tests"
    errors = _heading_errors(text, (heading,))
    rows, row_errors = _rows(text, heading, AFFECTED_TEST_COLUMNS)
    errors.extend(row_errors)
    identities = [(row[0], row[2]) for row in rows]
    if len(identities) != len(set(identities)):
        errors.append("affected tests has duplicate behavior/target rows")
    for index, row in enumerate(rows, 1):
        if any(cell.strip("` ").lower() in PLACEHOLDERS for cell in row):
            errors.append(f"affected test row {index} requires discovery, execution or deferral evidence and reviewer reason")
        if row[4] not in {"pass", "fail", "blocked", "deferred", "excluded"}:
            errors.append(f"affected test row {index} has invalid result")
        if validation and row[4] == "deferred":
            errors.append(f"affected test row {index} is runnable deferred work; return to Implementer/Reviewer/Tester")
        if accepted and row[4] in {"fail", "blocked"}:
            errors.append(f"accepted review has unresolved affected test row {index}")
        if not re.search(r"\bReviewer:", row[6]):
            errors.append(f"affected test row {index} requires explicit Reviewer verification of scope/exclusion")
    return errors


def plan_review_coverage_errors(plan_text: str, review_text: str) -> list[str]:
    planned, errors = _rows(plan_text, "# Behavior Applicability", PLAN_COLUMNS)
    reviewed, review_errors = _rows(review_text, "## Behavior Review", REVIEW_COLUMNS)
    errors.extend(review_errors)
    covered = {row[0] for row in reviewed}
    missing = {row[0] for row in planned if row[4] in {"required", "conditional"}} - covered
    if missing:
        errors.append("review omits required plan behaviors: " + ", ".join(sorted(missing)))
    return errors


def review_report_errors(text: str, *, require_accepted: bool = False) -> list[str]:
    headings = (
        "# Code Review", "## Scope", "## Behavior Review", "## Findings", "## Validation",
        "## Reconciliation and Next Action",
    )
    errors = _heading_errors(text, headings)
    for heading in ("## Scope", "## Findings", "## Reconciliation and Next Action"):
        if not _section(text, heading):
            errors.append(f"review requires evidence under {heading}")
    dispositions = re.findall(r"^Disposition:\s*(.+)$", text, re.M)
    disposition = dispositions[0].strip() if len(dispositions) == 1 else ""
    if disposition not in {"accepted", "changes_required", "replanning_required", "blocked"}:
        errors.append("review requires one valid Disposition")
    if require_accepted and disposition != "accepted":
        errors.append("completed delivery requires accepted code review")
    errors.extend(affected_test_errors(text, accepted=disposition == "accepted"))
    rows, row_errors = _rows(text, "## Behavior Review", REVIEW_COLUMNS)
    errors.extend(row_errors)
    for index, row in enumerate(rows, 1):
        result = row[7]
        if result not in {"verified", "defect", "unverified"}:
            errors.append(f"behavior review row {index} has invalid result")
        if disposition == "accepted":
            if result != "verified":
                errors.append(f"accepted review cannot contain {result} behavior row {index}")
            if any(cell.strip("`").lower() in PLACEHOLDERS for cell in row[:7]):
                errors.append(f"accepted behavior row {index} requires concrete lifecycle and counterexample evidence")
    affected, _ = _rows(text, "## Affected Tests", AFFECTED_TEST_COLUMNS)
    if {row[0] for row in affected} != {row[0] for row in rows}:
        errors.append("affected tests must cover every reviewed behavior using its exact name")
    validation, validation_errors = _rows(text, "## Validation", VALIDATION_COLUMNS)
    errors.extend(validation_errors)
    for index, row in enumerate(validation, 1):
        if row[1] not in {"pass", "fail", "blocked", "deferred", "not_applicable"}:
            errors.append(f"validation row {index} has invalid result")
        if disposition == "accepted" and row[1] in {"fail", "blocked"}:
            errors.append(f"accepted review has unresolved validation row {index}; resolve or record Tester deferral")
        if row[1] in {"deferred", "not_applicable"} and row[4].lower() in PLACEHOLDERS:
            errors.append(f"validation row {index} requires a deferral or non-applicability reason")
    if "Create `code_review.md` in the active run root" in text:
        errors.append("review still contains template instructions")
    return errors


RELEASE_COLUMNS = ("Check", "Environment / dependency", "Additional proof", "Owner / next action")
COVERAGE_COLUMNS = (
    "Criterion / behavior", "Test / check", "Result", "Evidence / environment",
    "Gap / reason", "Owner / next action",
)


def source_tree_fingerprint(repository: Path) -> str:
    """Record tracked and untracked source state, excluding Framework artifacts."""
    def git(*args):
        try:
            return subprocess.check_output(["git", "-c", "core.fsmonitor=false", "-C", str(repository), *args],
                                           stderr=subprocess.PIPE)
        except subprocess.SubprocessError as error:
            raise ValueError("source_read_only_baseline_unavailable") from error
    files = git("ls-files", "--others", "--exclude-standard", "-z").decode().split("\0")
    new_files = []
    for name in sorted(name for name in files if name and Path(name).parts[0] != ".thoughts"):
        path = repository / name
        data = str(path.readlink()).encode() if path.is_symlink() else path.read_bytes()
        new_files.append((name, hashlib.sha256(data).hexdigest()))
    state = {"head": git("rev-parse", "HEAD").decode().strip(),
             "diff": hashlib.sha256(git("diff", "HEAD", "--binary", "--no-ext-diff", "--no-textconv",
                                       "--", ".", ":(exclude).thoughts/**")).hexdigest(),
             "untracked": new_files}
    return hashlib.sha256(json.dumps(state, sort_keys=True).encode()).hexdigest()


def candidate_fingerprint(repository: Path, base: str, untracked: list[str]) -> str:
    """Bind review to commits, tracked edits and explicitly included new files."""
    def git(*args: str) -> bytes:
        return subprocess.check_output(["git", "-c", "core.fsmonitor=false", "-C", str(repository), *args],
                                       stderr=subprocess.PIPE)
    head = git("rev-parse", "HEAD").strip().decode()
    revision = git("rev-parse", "--verify", f"{base}^{{commit}}").strip().decode()
    files = []
    root = repository.resolve()
    if len(untracked) != len(set(untracked)):
        raise ValueError("duplicate untracked candidate file")
    available = set(git("ls-files", "--others", "--exclude-standard", "-z").decode().split("\0"))
    for name in sorted(untracked):
        path = (root / name).resolve()
        if Path(name).is_absolute() or not path.is_relative_to(root) or name not in available:
            raise ValueError(f"not an untracked candidate file: {name}")
        files.append([name, hashlib.sha256(path.read_bytes()).hexdigest()])
    content = {"base": revision, "head": head,
               "diff": hashlib.sha256(git("diff", "--binary", "--no-ext-diff", "--no-textconv", revision, "--")).hexdigest(),
               "untracked": files}
    return hashlib.sha256(json.dumps(content, sort_keys=True).encode()).hexdigest()


def _candidate_fields(text: str) -> tuple[dict[str, str], list[str]]:
    fields = {}
    errors = []
    for name in ("Repository", "Base revision", "Candidate SHA256", "Untracked candidate files"):
        values = re.findall(rf"^{re.escape(name)}: (.+)$", text, re.M)
        if len(values) != 1:
            errors.append(f"requires exactly one {name} field")
        else:
            fields[name] = values[0].strip()
    if not re.fullmatch(r"[0-9a-f]{64}", fields.get("Candidate SHA256", "")):
        errors.append("requires a concrete Candidate SHA256")
    return fields, errors


def review_candidate_metadata_errors(text: str, *, expected_repository: Path | None = None) -> list[str]:
    """Check candidate metadata before accepting a review for Tester activation."""
    fields, errors = _candidate_fields(text)
    if "Repository" in fields and not Path(fields["Repository"]).is_absolute():
        errors.append("Repository must be an absolute path")
    if "Untracked candidate files" in fields:
        try:
            paths = json.loads(fields["Untracked candidate files"])
            if (not isinstance(paths, list) or any(not isinstance(name, str) or not name
                    or Path(name).is_absolute() or ".." in Path(name).parts for name in paths)
                    or len(paths) != len(set(paths))):
                raise ValueError
        except (ValueError, TypeError):
            errors.append("Untracked candidate files must be a JSON array of unique repository-relative paths")
    if not errors and expected_repository is not None:
        try:
            repository = Path(fields["Repository"])
            if repository.resolve() != expected_repository.resolve():
                errors.append("review repository must match the execution repository")
            elif candidate_fingerprint(repository, fields["Base revision"], paths) != fields["Candidate SHA256"]:
                errors.append("review candidate fingerprint does not match the current candidate")
        except (OSError, ValueError, subprocess.SubprocessError) as error:
            errors.append("review candidate verification unavailable: " + str(error))
    return errors


def validation_report_errors(text: str, review_text: str, *, require_solved: bool = False,
                             expected_repository: Path | None = None, require_accepted: bool = True) -> list[str]:
    """Reconcile Tester coverage with review and independently inspect the current candidate."""
    errors = review_report_errors(review_text, require_accepted=require_accepted)
    errors.extend(_heading_errors(text, ("# Validation Report", "## Behavior Coverage", "## Release Follow-up")))
    candidate, candidate_errors = _candidate_fields(text)
    reviewed, review_errors = _candidate_fields(review_text)
    errors.extend(candidate_errors + review_errors)
    if not candidate_errors and not review_errors:
        if candidate != reviewed:
            errors.append("validation candidate must match the accepted review candidate")
        try:
            repository = Path(candidate["Repository"])
            if not repository.is_absolute():
                raise ValueError("Repository must be an absolute path")
            if expected_repository is not None and repository.resolve() != expected_repository.resolve():
                errors.append("validation repository must match the execution repository")
            untracked = json.loads(candidate["Untracked candidate files"])
            if not isinstance(untracked, list) or any(not isinstance(name, str) for name in untracked):
                raise ValueError("Untracked candidate files must be a JSON list of paths")
            if candidate_fingerprint(repository, candidate["Base revision"], untracked) != candidate["Candidate SHA256"]:
                errors.append("candidate changed since review/validation; return to Implementer, Reviewer and Tester")
        except (OSError, ValueError, subprocess.CalledProcessError) as error:
            errors.append(f"candidate verification unavailable: {error}")
    rows, row_errors = _rows(text, "## Behavior Coverage", COVERAGE_COLUMNS)
    errors.extend(row_errors)
    behaviors, behavior_errors = _rows(review_text, "## Behavior Review", REVIEW_COLUMNS)
    errors.extend(behavior_errors)
    names = [row[0] for row in rows]
    if len(names) != len(set(names)):
        errors.append("validation coverage has duplicate behaviors")
    if set(names) != {row[0] for row in behaviors}:
        errors.append("validation coverage must reconcile every reviewed behavior without extra rows")
    for index, row in enumerate(rows, 1):
        if row[2] not in {"pass", "fail", "blocked", "not_applicable"}:
            errors.append(f"coverage row {index} has invalid result; runnable gaps cannot be deferred")
        if any(row[column].strip("` ").lower() in PLACEHOLDERS for column in (0, 1, 3, 4, 5)):
            errors.append(f"coverage row {index} requires a check, evidence, reason and owner/next action")
        if require_solved and row[2] in {"fail", "blocked"}:
            errors.append(f"solved delivery cannot contain unresolved coverage row {index}")
    errors.extend(affected_test_errors(text, validation=True))
    affected, _ = _rows(text, "## Affected Tests", AFFECTED_TEST_COLUMNS)
    reviewed_tests, _ = _rows(review_text, "## Affected Tests", AFFECTED_TEST_COLUMNS)
    def scope(row: list[str]) -> tuple[str, ...]:
        return tuple(row[:4]) + ("excluded" if row[4] == "excluded" else "required", row[6])
    if {scope(row) for row in affected} != {scope(row) for row in reviewed_tests}:
        errors.append("validation affected tests must match independently reviewed targets, discovery and exclusions")
    for index, row in enumerate(affected, 1):
        if require_solved and row[4] in {"fail", "blocked"}:
            errors.append(f"solved delivery has unresolved affected test row {index}")
    release = _section(text, "## Release Follow-up")
    if release != "No release checks required.":
        follow_up, follow_up_errors = _rows(text, "## Release Follow-up", RELEASE_COLUMNS)
        errors.extend(follow_up_errors)
        passed = {row[1] for row in rows if row[2] == "pass"}
        for index, row in enumerate(follow_up, 1):
            if any(cell.strip("` ").lower() in PLACEHOLDERS for cell in row):
                errors.append(f"release row {index} requires environment, additional proof and owner/next action")
            if row[0] in passed:
                errors.append(f"release row {index} repeats a passed local check")
    return list(dict.fromkeys(errors))


def completed_review_errors(
    identity: dict[str, str], root: Path, *,
    registered_paths: set[Path] | None = None, handoff_paths: set[Path] | None = None,
) -> list[str]:
    playbook = Path(str(identity.get("Playbook / version", "")).split(" / ", 1)[0]).stem
    if (playbook != "feature_delivery" or identity.get("Lifecycle") != "remediation"
            or identity.get("State") != "completed"):
        return []
    path = root / "code_review.md"
    try:
        errors = review_report_errors(path.read_text(), require_accepted=True)
    except OSError as error:
        return [f"completed Feature Delivery requires readable code_review.md: {error}"]
    if registered_paths is not None and path.resolve() not in registered_paths:
        errors.append("completed Feature Delivery must register code_review.md as a durable artifact")
    if handoff_paths is not None and path.resolve() not in handoff_paths:
        errors.append("completed Feature Delivery must link code_review.md in Final Handoff")
    return errors


PLAN_FIXTURE = (
    "# Behavior Applicability\n"
    "| " + " | ".join(PLAN_COLUMNS) + " |\n| " + " | ".join(["---"] * 6) + " |\n"
    "| Asset-only edit preserves publication | ITEM-1 current asset requirement | repo/assets.py:10 | "
    "Compared unchanged upload consumer; version must change | required | Update version atomically |\n"
    "# Design Justification\n| " + " | ".join(DESIGN_COLUMNS) + " |\n| "
    + " | ".join(["---"] * 6) + " |\n"
    "| Existing version update | ITEM-1 asset requirement | Current upload leaves version unchanged | "
    "Checked existing timestamp; consumer requires asset version | Update existing version; no new state | "
    "One existing write; no migration or external contract change |\n"
    "# Complete Solution\n| " + " | ".join(SOLUTION_COLUMNS) + " |\n| "
    + " | ".join(["---"] * 6) + " |\n"
    "| Asset consumer | Observe changed version | verified | Consumer source and focused check inspected | "
    "Implementer retains existing contract | required_for_completion |\n"
)
REVIEW_FIXTURE = (
    "# Code Review\n## Scope\nRepo candidate HEAD abc1234 / base def5678, worktree fingerprint sha256:example.\n"
    "Disposition: accepted\n## Behavior Review\n| " + " | ".join(REVIEW_COLUMNS)
    + " |\n| " + " | ".join(["---"] * 8) + " |\n"
    "| Asset-only edit preserves publication | ITEM-1 and unchanged review contract | api.upload | "
    "review payload omits assets | Published remains editable; version advances | "
    "Compared payload and UI lock: no review submission; pending would strand edit | "
    "tests/assets.py:20 version and published assertions | verified |\n"
    "## Affected Tests\n| " + " | ".join(AFFECTED_TEST_COLUMNS) + " |\n| "
    + " | ".join(["---"] * 7) + " |\n"
    "| Asset-only edit preserves publication | api.upload; tests/assets.py | "
    "python -m unittest tests.assets.TestVersion | asset.py caller search; test discovery | pass | "
    "tests/assets.py:20; fixture command output | Reviewer: traced upload consumer and owning tests |\n"
    "## Findings\nNo confirmed candidate defects.\n## Validation\n| "
    + " | ".join(VALIDATION_COLUMNS) + " |\n| " + " | ".join(["---"] * 5) + " |\n"
    "| Source path trace | pass | candidate abc1234 plus worktree | no orphan pending state | Runtime deferred |\n"
    "## Reconciliation and Next Action\nPlan reconciled; Tester owns runtime tests. Release readiness not assessed.\n"
)


def delivery_evidence_fixture(root: Path) -> tuple[Path, str, str]:
    """Real Git candidate used by the evidence and finalization regressions."""
    repository = root / "candidate"
    repository.mkdir()
    def git(*args: str) -> str:
        return subprocess.check_output(["git", "-C", str(repository), *args], stderr=subprocess.PIPE).decode().strip()
    git("init")
    (repository / "asset.py").write_text("version = 1\n")
    git("add", "asset.py")
    git("-c", "user.name=Fixture", "-c", "user.email=fixture@example.invalid", "-c", "commit.gpgsign=false",
        "-c", "core.hooksPath=/dev/null", "commit", "-m", "baseline")
    base = git("rev-parse", "HEAD")
    (repository / "asset.py").write_text("version = 2\n")
    fields = (f"Repository: {repository}\nBase revision: {base}\n"
              f"Candidate SHA256: {candidate_fingerprint(repository, base, [])}\nUntracked candidate files: []\n")
    review = REVIEW_FIXTURE.replace("## Scope\n", "## Scope\n" + fields)
    validation = ("# Validation Report\n## Candidate\n" + fields + "## Behavior Coverage\n| "
                  + " | ".join(COVERAGE_COLUMNS) + " |\n| " + " | ".join(["---"] * 6) + " |\n"
                  "| Asset-only edit preserves publication | python -m unittest tests.assets.TestVersion | pass | "
                  "tests/assets.py:20; fixture command output; local Git candidate | "
                  "No remaining local gap | Tester: local check complete |\n"
                  "## Affected Tests\n" + _section(review, "## Affected Tests") + "\n"
                  "## Release Follow-up\nNo release checks required.\n")
    return repository, review, validation


def self_test() -> None:
    assert applicability_errors(PLAN_FIXTURE) == []
    packet = {"evidence": [{"Evidence ID": "E-FD-1"}]}
    refs = "Use E-FD-1 and DE-FD-2.\n```\nE-EXAMPLE-3\n```\n| Question | Evidence refs |\n| --- | --- |\n"
    assert not plan_reference_errors(refs + "| Why? | E-FD-1 |", packet)
    assert plan_reference_errors(refs + "| Why? | E-FD-1, E-FD-007 |", packet) == [
        "implementation_plan.md:7 references missing evidence E-FD-007"]
    assert "use an Evidence ID" in plan_reference_errors(refs + "| Why? | DE-FD-1 |", packet)[0]
    assert plan_reference_errors("See E-IA-unlinked.", packet)
    assert not plan_reference_errors(refs + "| Why? | [E-FD-1](https://example.test/E-404) |", packet)
    assert plan_reference_errors("Run [E-IA-002] before rollout.", packet)
    assert review_report_errors(REVIEW_FIXTURE, require_accepted=True) == []
    for value in ("unverified", "bogus"):
        assert applicability_errors(PLAN_FIXTURE.replace("| required |", f"| {value} |"))
    assert applicability_errors(PLAN_FIXTURE.replace("repo/assets.py:10", "Unknown"))
    assert applicability_errors("# Behavior Applicability\n")
    for result in ("defect", "unverified", "bogus"):
        assert review_report_errors(REVIEW_FIXTURE.replace("| verified |", f"| {result} |"))
    assert review_report_errors(REVIEW_FIXTURE.replace("review payload omits assets", "Unknown"))
    assert review_report_errors(REVIEW_FIXTURE.replace("## Scope\n", "## Scope\n## Scope\n"))
    assert review_report_errors(REVIEW_FIXTURE.replace("Disposition: accepted", "Disposition: blocked"),
                                require_accepted=True)
    for result in ("fail", "blocked"):
        assert review_report_errors(REVIEW_FIXTURE.replace("| pass |", f"| {result} |"))
    defect = REVIEW_FIXTURE.replace("Disposition: accepted", "Disposition: changes_required").replace(
        "| verified |", "| defect |",
    )
    assert review_report_errors(defect) == []
    assert review_report_errors(defect, require_accepted=True)
    # A source-review acceptance does not claim deferred runtime validation passed.
    deferred = REVIEW_FIXTURE.replace("| pass |", "| deferred |")
    assert review_report_errors(deferred) == []
    assert review_report_errors(deferred.replace("Runtime deferred", "None"))
    assert review_report_errors(REVIEW_FIXTURE.replace("## Behavior Review", "## Omitted"))
    assert review_report_errors(REVIEW_FIXTURE.replace("## Findings\nNo confirmed candidate defects.", "## Findings"))
    assert applicability_errors(PLAN_FIXTURE.replace("# Behavior Applicability", "# Omitted"))
    for disposition in ("conditional", "excluded", "deferred"):
        assert applicability_errors(PLAN_FIXTURE.replace("| required |", f"| {disposition} |")) == []
    identity = {"Playbook / version": "playbooks/feature_delivery.md / 0.5.4",
                "Lifecycle": "remediation", "State": "completed"}
    with tempfile.TemporaryDirectory(prefix="review-evidence-") as directory:
        root = Path(directory)
        assert completed_review_errors(identity, root)
        assert completed_review_errors({**identity, "State": "in_progress"}, root) == []
        assert completed_review_errors({**identity, "Lifecycle": "planning"}, root) == []
        report = root / "code_review.md"
        report.write_text(defect)
        assert completed_review_errors(identity, root)
        report.write_text(REVIEW_FIXTURE)
        assert completed_review_errors(identity, root) == []
        assert len(completed_review_errors(identity, root, registered_paths=set(), handoff_paths=set())) == 2
        assert completed_review_errors(identity, root, registered_paths={report.resolve()},
                                       handoff_paths={report.resolve()}) == []


if __name__ == "__main__":
    parser = argparse.ArgumentParser(description=__doc__)
    group = parser.add_mutually_exclusive_group(required=True)
    group.add_argument("--plan", type=Path)
    group.add_argument("--packet", type=Path, help="Check the handoff reasoning graph before submission")
    group.add_argument("--draft-plan", type=Path)
    group.add_argument("--review", type=Path)
    group.add_argument("--self-test", action="store_true")
    group.add_argument("--validation", type=Path)
    group.add_argument("--fingerprint", action="store_true")
    parser.add_argument("--review-report", type=Path)
    parser.add_argument("--repository", type=Path)
    parser.add_argument("--base")
    parser.add_argument("--untracked", nargs="*", action="extend", default=[])
    parser.add_argument("--require-solved", action="store_true")
    parser.add_argument("--require-accepted", action="store_true")
    args = parser.parse_args()
    if args.fingerprint:
        if not args.repository or not args.base:
            parser.error("--fingerprint requires --repository and --base")
        print(candidate_fingerprint(args.repository, args.base, args.untracked))
    elif args.self_test:
        self_test()
        print("review_evidence self-test: passed")
    else:
        try:
            if args.packet:
                try:
                    from planning_contracts import reasoning_graph_errors
                except ModuleNotFoundError:
                    from scripts.planning_contracts import reasoning_graph_errors
                packet = json.loads(args.packet.read_text())
                if not isinstance(packet, dict) or not all(isinstance(packet.get(key), list)
                        for key in ("evidence", "claims", "decisions", "actions")):
                    raise ValueError("Missing or invalid handoff reasoning tables")
                errors = reasoning_graph_errors(packet, playbook="Handoff")
            elif args.validation:
                if not args.review_report:
                    parser.error("--validation requires --review-report")
                errors = validation_report_errors(args.validation.read_text(), args.review_report.read_text(),
                                                  require_solved=args.require_solved,
                                                  expected_repository=args.repository)
            else:
                value = (args.plan or args.draft_plan or args.review).read_text()
                if args.draft_plan:
                    errors = draft_plan_errors(value)
                elif args.plan:
                    errors = applicability_errors(value)
                else:
                    errors = review_report_errors(value, require_accepted=args.require_accepted)
            if args.packet or args.plan or args.draft_plan:
                plan = args.plan or args.draft_plan or args.packet.with_name("implementation_plan.md")
                path = args.packet or plan.with_name("finalization_packet.json")
                if plan.is_file() and path.is_file():
                    owner = packet if args.packet else json.loads(path.read_text())
                    if not isinstance(owner, dict) or not isinstance(owner.get("identity", {}), dict):
                        raise ValueError("Invalid planning packet")
                    if owner.get("identity", {}).get("Lifecycle") == "planning":
                        errors.extend(plan_reference_errors(plan.read_text() if args.packet else value, owner, path.parent))
        except (OSError, ValueError) as error:
            errors = [str(error)]
        print(json.dumps({"status": "failed" if errors else "passed", "errors": errors}))
        raise SystemExit(bool(errors))
