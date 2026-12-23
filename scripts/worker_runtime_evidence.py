#!/usr/bin/env python3
"""Extract current-run worker identities and dispatch times from provider events."""

from __future__ import annotations

import argparse
import errno
import hashlib
import json
import os
import re
import shlex
import sys
import tempfile
from pathlib import Path


try:
    from provider_runtime import (
        timestamp,
        provider_json_value as provider_json_value,
        read_runtime_events,
        dispatched_worker_handles,
        latest_worker_dispatch,
        runtime_configurations,
        launch_binding_errors,
        worker_launch_errors,
        worker_binding,
        strict_json_loads,
        validate_prepared_provider_source,
        targeted_wait_projection_source,
    )
except ModuleNotFoundError:
    from scripts.provider_runtime import (
        timestamp,
        provider_json_value as provider_json_value,
        read_runtime_events,
        dispatched_worker_handles,
        latest_worker_dispatch,
        runtime_configurations,
        launch_binding_errors,
        worker_launch_errors,
        worker_binding,
        strict_json_loads,
        validate_prepared_provider_source,
        targeted_wait_projection_source,
    )


UUID = re.compile(r"[0-9a-fA-F]{8}(?:-[0-9a-fA-F]{4}){3}-[0-9a-fA-F]{12}")


def blocked_collector_result(error: Exception, thread_mappings: dict | None = None) -> dict:
    result = {"status": "blocked", "reason": str(error)}
    if isinstance(error, OSError) and error.errno == errno.ENOSPC:
        result["next_action"] = "Free space on the work item's volume, then retry the same collector command."
        return result
    missing_inventory = str(error) == "terminal_provider_inventory_required"
    if missing_inventory or str(error).startswith(("terminal_inventory_unverified:", "terminal_observation_not_terminal:",
                              "terminal_observation_timestamp_invalid:", "terminal_observation_predates_pre_release:")):
        result["next_action"] = (
            "Refresh the native list_agents inventory when it includes the worker. Otherwise use the documented "
            "targeted status-only read_thread or wait_threads projection, then rerun the same collector command. "
            "Do not open session logs. Do not send workers status pings or no-op "
            "follow-ups: those are new dispatches and may invalidate accepted results. If a later message "
            "is already unconsumed, preserve the evidence and use only a supported guarded correction."
        )
        handles = (set(thread_mappings or {}) if missing_inventory else
                   set(re.findall(r"terminal_observation_[a-z_]+:([^;]+)", str(error))))
        projections = [targeted_wait_projection_source(thread) for handle, thread in (thread_mappings or {}).items()
                       if handle in handles and isinstance(thread, str) and UUID.fullmatch(thread)]
        if projections:
            result["status_projections"] = projections
            result["next_action"] += " Execute each needed status_projections entry as functions.exec source without modification."
    return result


def native_in_turn_delivery(ledger: dict, source: Path, observation: dict) -> str | None:
    """Match a sent message to its delivery in the observed native worker turn."""
    try:
        handle = observation["Provider handle"]
        dispatch = latest_worker_dispatch(ledger, handle)
        if dispatch["Operation"] != "send_message" or dispatch["Last dispatch at"] != observation["Last dispatch at"]:
            return None
        sent_at = timestamp(dispatch["Last dispatch at"])
        completed = timestamp(observation["Latest turn completed at"])
        observed = timestamp(observation["Observed at"])
        if not sent_at <= completed <= observed:
            return None
        parent = [json.loads(line) for line in Path(ledger["provider_session"]).read_text().splitlines() if line.strip()]
        if parent[0].get("payload", {}).get("id") != ledger["parent_thread_id"]:
            return None
        calls = [row for row in parent if row.get("timestamp") == dispatch["Last dispatch at"]
                 and row.get("payload", {}).get("type") == "function_call"
                 and row["payload"].get("namespace") == "collaboration"
                 and row["payload"].get("name") == "send_message"]
        if len(calls) != 1:
            return None
        args = json.loads(calls[0]["payload"]["arguments"])
        if args.get("target") not in {handle, handle.removeprefix("/root/")} or not isinstance(args.get("message"), str) or not args["message"]:
            return None
        rows = [json.loads(line) for line in source.read_text().splitlines() if line.strip()]
        if rows[0].get("payload", {}).get("id") != observation["Thread ID"]:
            return None
        turn = None
        matches = []
        finals = []
        for row in rows:
            payload = row.get("payload", {})
            if row.get("type") == "turn_context":
                turn = payload.get("turn_id")
            if (turn == observation.get("Latest turn ID") and row.get("type") == "response_item"
                    and payload.get("type") == "agent_message" and payload.get("author") == "/root"
                    and payload.get("recipient") == handle and sent_at <= timestamp(row["timestamp"]) <= completed):
                values = [part.get("encrypted_content", part.get("text")) for part in payload.get("content", [])
                          if isinstance(part, dict)]
                if args["message"] in values:
                    matches.append(row)
            if (turn == observation.get("Latest turn ID") and row.get("type") == "response_item"
                    and payload.get("type") == "message" and payload.get("role") == "assistant"
                    and payload.get("phase") in {"final", "final_answer"}):
                finals.append(row)
        if len(matches) != 1:
            return None
        delivered_at = timestamp(matches[0]["timestamp"])
        if not any(delivered_at <= timestamp(row["timestamp"]) <= observed for row in finals):
            return None
        return "native-message:" + hashlib.sha256(args["message"].encode()).hexdigest()
    except (OSError, ValueError, KeyError, TypeError, AttributeError, IndexError):
        return None


def worker_response_value(response: str, session: Path) -> dict:
    """Keep background-memory provenance separate from the strict analytical envelope."""
    try:
        return strict_json_loads(response)
    except (ValueError, json.JSONDecodeError) as error:
        try:
            _, end = json.JSONDecoder().raw_decode(response.lstrip())
            content = response.lstrip()
            suffix = content[end:].strip()
            citation = re.fullmatch(
                r"<oai-mem-citation>\s*<citation_entries>\s*"
                r"(?:MEMORY\.md:[0-9]+-[0-9]+\|note=\[[^\]\r\n]*\]\s*)+"
                r"</citation_entries>\s*<rollout_ids>\s*"
                r"(?:[0-9a-fA-F]{8}(?:-[0-9a-fA-F]{4}){3}-[0-9a-fA-F]{12}\s*)*"
                r"</rollout_ids>\s*</oai-mem-citation>", suffix)
            if not citation:
                raise ValueError("unsupported worker presentation")
            return strict_json_loads(content[:end])
        except (ValueError, json.JSONDecodeError):
            raise ValueError("worker_final_response_json_invalid") from error


def worker_final_response(source: Path, dispatch_at: str, observed_at: str,
                          turn_started_at: str | None = None, *, turn_id: str | None = None,
                          packet_path: Path | None = None, agent: str | None = None,
                          builder: Path | None = None, validation_packet: dict | None = None) -> str:
    """Read the latest assistant final answer from the dispatched worker turn."""
    with source.open() as stream:
        rows = [json.loads(line) for line in stream if line.strip()]
    if not rows or not isinstance(rows[0], dict) or rows[0].get("type") != "session_meta":
        raise ValueError("worker_trace_session_mismatch")
    after, before = timestamp(dispatch_at), timestamp(observed_at)
    turns = [row for row in rows if isinstance(row, dict) and row.get("type") == "turn_context"
             and timestamp(row["timestamp"]) <= before]
    if not turns:
        raise ValueError("worker_final_response_turn_context_required")
    latest = max(turns, key=lambda row: timestamp(row["timestamp"]))
    if turn_id is not None:
        # Thread metadata rounds start times; the turn ID is the precise session join.
        matching = [row for row in turns if row.get("payload", {}).get("turn_id") == turn_id]
        if (not matching or matching[-1] is not latest or any(
                row.get("payload", {}).get("turn_id") != turn_id for row in turns[turns.index(matching[0]):])):
            raise ValueError("worker_final_response_turn_context_mismatch")
        started = timestamp(matching[0]["timestamp"])
    elif turn_started_at:
        started = timestamp(turn_started_at)
        if started != timestamp(latest["timestamp"]):
            raise ValueError("worker_final_response_turn_id_required")
    else:
        started = timestamp(latest["timestamp"])
    started = max(started, after)
    messages = [row for row in rows if isinstance(row, dict) and row.get("type") == "response_item"
                and started <= timestamp(row["timestamp"]) <= before
                and isinstance(row.get("payload"), dict)
                and row["payload"].get("type") == "message"
                and row["payload"].get("role") == "assistant"
                and row["payload"].get("phase") in {"final", "final_answer"}]
    if not messages:
        raise ValueError("worker_final_response_missing")
    content = messages[-1]["payload"].get("content")
    if not isinstance(content, list):
        raise ValueError("worker_final_response_invalid")
    parts = [item.get("text") for item in content
             if isinstance(item, dict) and item.get("type") == "output_text" and isinstance(item.get("text"), str)]
    if len(parts) != len(content) or not parts:
        raise ValueError("worker_final_response_invalid")
    response = "".join(parts)
    try:
        from workflow_policy import WORKER_RESPONSE_SUBMITTED
    except ModuleNotFoundError:
        from scripts.workflow_policy import WORKER_RESPONSE_SUBMITTED
    if not re.fullmatch(r"[\s\W]*" + re.escape(WORKER_RESPONSE_SUBMITTED) + r"[\s\W]*", response):
        return response
    if not packet_path or not agent or not builder:
        raise ValueError("worker_final_response_submission_unbound")
    attempts = []
    for row in rows:
        payload = row.get("payload", {}) if isinstance(row, dict) else {}
        item = payload.get("item", {}) if isinstance(payload, dict) else {}
        command = item.get("command", []) if isinstance(item, dict) else []
        if (row.get("type") != "event_msg" or payload.get("type") != "item_completed"
                or item.get("type") != "CommandExecution"
                or not started <= timestamp(row["timestamp"]) <= timestamp(messages[-1]["timestamp"])
                or not isinstance(command, list) or not command or not isinstance(command[-1], str)
                or builder.name not in command[-1]):
            continue
        attempts.append(item)
    if not attempts:
        raise ValueError("worker_final_response_submission_missing")
    item = attempts[-1]
    # These setup lines leave the preview command, inputs and output contract unchanged.
    command = re.sub(r"\A(?:(?:set -o pipefail|export PYTHONDONTWRITEBYTECODE=1)\n)+", "", item["command"][-1])
    match = re.fullmatch(r"cat\s*<<'([A-Za-z_][A-Za-z0-9_]*)'\s*\|\s*(.*?)\n(.*?)\n\1\s*", command, re.S)
    direct = re.fullmatch(r"([^\n]*?)\s*<<'([A-Za-z_][A-Za-z0-9_]*)'\s*\n(.*?)\n\2\s*", command, re.S)
    generated = re.fullmatch(
        r"(\S+)\s+-(?:[ \t]+[A-Za-z_][A-Za-z0-9_-]*)*\s*"
        r"<<'([A-Za-z_][A-Za-z0-9_]*)'\s*\|\s*([^\n]+)\n(.*?)\n\2\s*", command, re.S)
    if not (match or direct or generated):
        raise ValueError("worker_final_response_submission_invalid:unsupported_preview_command")
    try:
        shell = item["command"]
        if (len(shell) != 3 or Path(shell[0]).name not in {"bash", "sh", "zsh"}
                or shell[1] not in {"-c", "-lc"}
                or item.get("status") != "completed" or item.get("exit_code") != 0):
            raise ValueError
        if generated:
            producer, delimiter, invocation, body = generated.groups()
            if (not (producer == "python3" or Path(producer).resolve() == Path(sys.executable).resolve())
                    or re.search(r"(?m)^" + re.escape(delimiter) + r"$", body)):
                raise ValueError
        args = shlex.split(match[2] if match else direct[1] if direct else generated[3])
        if args[1:2] == ["-B"]:
            del args[1]
        if (len(args) != 7 or not (args[0] == "python3" or Path(args[0]).resolve() == Path(sys.executable).resolve())
                or Path(args[1]).resolve() != builder.resolve() or args[2] != "--packet"
                or Path(args[3]).resolve() != packet_path.resolve() or args[4:6] != ["--agent", agent]
                or args[6] != "--response-stdin"):
            raise ValueError
        output = item.get("aggregated_output")
        if isinstance(output, str):
            warning = ("WARNING: proceeding, even though we could not create PATH aliases: "
                       "Operation not permitted (os error 1)\n")
            output = output.removeprefix(warning)
            if generated:
                # The provider combines both streams, including the producer's successful validation diagnostic.
                output = output.removeprefix(json.dumps({"status": "passed", "errors": []}) + "\n")
        if (not isinstance(output, str) or "Warning: truncated output" in output
                or not generated and strict_json_loads(match[3] if match else direct[3]) != strict_json_loads(output)):
            raise ValueError
        try:
            from prepare_worker_response import validate_response
        except ModuleNotFoundError:
            from scripts.prepare_worker_response import validate_response
        if validate_response(packet_path, agent, strict_json_loads(output), packet=validation_packet) != output.rstrip("\n"):
            raise ValueError
        return output.rstrip("\n")
    except (OSError, ValueError, TypeError, KeyError, json.JSONDecodeError):
        raise ValueError("worker_final_response_submission_invalid") from None


def _materialize_worker_response(root: Path, role: str, dispatch_at: str, response: str,
                                 contract: dict, session: Path) -> dict:
    """Save one immutable, dispatch-scoped response snapshot for acceptance."""
    try:
        value = worker_response_value(response, session)
    except (json.JSONDecodeError, ValueError) as error:
        raise ValueError("worker_final_response_json_invalid") from error
    allowed = {"output", "result"} | ({"asset_manifest"} if contract.get("asset_inventory") else set())
    if (not isinstance(value, dict) or set(value) - allowed or not isinstance(value.get("output"), str)
            or not value["output"].strip() or not isinstance(value.get("result"), dict)):
        raise ValueError("worker_final_response_schema_invalid")
    digest = hashlib.sha256(dispatch_at.encode()).hexdigest()[:16]
    directory = root / ".worker_responses" / role / digest
    directory.mkdir(parents=True, exist_ok=True)
    artifacts = {"path": ("result.json", json.dumps(value["result"], indent=2, ensure_ascii=False) + "\n"),
                 "output_path": ("output.md", value["output"]),
                 "response_path": ("response.json", response)}
    if contract.get("asset_inventory"):
        if not isinstance(value.get("asset_manifest"), dict):
            raise ValueError("worker_asset_manifest_response_required")
        artifacts["asset_manifest_path"] = (
            "asset_manifest.json", json.dumps(value["asset_manifest"], indent=2, ensure_ascii=False) + "\n")
    for name, content in artifacts.values():
        path = directory / name
        if path.exists() and path.read_bytes() != content.encode():
            raise ValueError("worker_response_snapshot_conflict:" + role)
    receipt = {}
    for field, (name, content) in artifacts.items():
        path = directory / name
        raw = content.encode()
        if not path.exists():
            try:
                with path.open("xb") as stream:
                    stream.write(raw)
            except BaseException:
                path.unlink(missing_ok=True)
                raise
        receipt[field] = str(path.resolve())
        receipt[field.replace("_path", "_sha256") if field.endswith("_path") else "sha256"] = hashlib.sha256(raw).hexdigest()
    receipt["dispatch_at"] = dispatch_at
    return receipt


def _misassigned_role(trace: dict, root: Path) -> str | None:
    try:
        from runtime_checks import observed_dispatch_binding
    except ModuleNotFoundError:
        from scripts.runtime_checks import observed_dispatch_binding
    bindings = json.loads((root / "role_bindings.json").read_text())
    expected = worker_binding(bindings, trace["spawn"]["agent"])
    if observed_dispatch_binding(trace, root):
        return None
    spawn = {key: value for key, value in trace["spawn"].items()
             if key not in {"dispatch_file", "dispatch_file_sha256", "binding_agent", "dispatch_proof_source"}}
    for role in bindings.get("bindings", {}):
        if role != expected and observed_dispatch_binding({**trace, "spawn": {**spawn, "agent": role}}, root):
            return role
    return None


def _misassigned_rejection(root: Path, role: str, receipt: dict, current: dict, ledger: dict, run_id: str) -> bool:
    try:
        path = Path(receipt["trace"])
        if path.resolve().parent != root.resolve() or hashlib.sha256(path.read_bytes()).hexdigest() != receipt["sha256"]:
            return False
        rejected = json.loads(path.read_text())
        bindings = json.loads((root / "role_bindings.json").read_text())
        handle = rejected["spawn"]["provider_handle"]
        thread = rejected["thread_id"]
        return (receipt["run_id"] == rejected["run_id"] == current["run_id"] == run_id
                and rejected["audit"]["status"] == "rejected"
                and current["audit"]["status"] == "passed"
                and current["audit"]["errors"] == []
                and worker_binding(bindings, rejected["spawn"]["agent"]) == role
                and worker_binding(bindings, current["spawn"]["agent"]) == role
                and handle == receipt["Provider handle"] and thread != current["thread_id"]
                and handle != current["spawn"]["provider_handle"]
                and rejected["spawn"]["thread_id"] == thread
                and current["spawn"]["thread_id"] == current["thread_id"]
                and ledger["thread_mappings"].get(handle) == thread
                and ledger["thread_mappings"].get(current["spawn"]["provider_handle"]) == current["thread_id"]
                and current["last_dispatch_at"] == latest_worker_dispatch(
                    ledger, current["spawn"]["provider_handle"])["Last dispatch at"]
                and rejected["last_dispatch_at"] == receipt["Last dispatch at"]
                == latest_worker_dispatch(ledger, handle)["Last dispatch at"]
                and bool(_misassigned_role(rejected, root)))
    except (OSError, ValueError, KeyError, TypeError, AttributeError):
        return False


def export_worker_trace(ledger: dict, source: Path, agent: str, observation: dict | None = None, *, run_id: str | None = None, artifact_root: Path | None = None) -> dict:
    """Export tool activity only, using the exact parent mapping and fresh status receipt."""
    try:
        from runtime_checks import (
            terminal_observation_errors, trace_errors, observed_dispatch_binding, worker_response_builder,
        )
    except ModuleNotFoundError:
        from scripts.runtime_checks import (
            terminal_observation_errors, trace_errors, observed_dispatch_binding, worker_response_builder,
        )
    if observation is None:
        with source.open() as stream:
            thread = json.loads(next(stream))["payload"]["id"]
        handles = [handle for handle, child in ledger["thread_mappings"].items() if child == thread]
        if len(handles) != 1:
            raise ValueError("worker_trace_thread_mismatch")
        observation = _native_terminal_observations(ledger, handles, require_terminal=False)[0]
    thread = observation["Thread ID"]
    handle = observation["Provider handle"]
    if ledger["thread_mappings"].get(handle) != thread:
        raise ValueError("worker_trace_thread_mismatch")
    dispatch = latest_worker_dispatch(ledger, handle)
    dispatches = [row for row in ledger["events"] if row.get("Provider handle") == handle]
    if "Last dispatch at" not in observation:
        observation = {**observation, "Last dispatch at": dispatch["Last dispatch at"]}
    if observation.get("Last dispatch at") != dispatch["Last dispatch at"]:
        raise ValueError("worker_trace_dispatch_mismatch: received=" + str(observation.get("Last dispatch at"))
                         + "; expected=" + str(dispatch["Last dispatch at"]))
    proof = native_in_turn_delivery(ledger, source, observation)
    if proof:
        observation = {**observation, "Dispatch consumed": True, "Dispatch consumption evidence": proof}
    errors = terminal_observation_errors([observation], [handle], require_completed=False)
    if errors:
        raise ValueError(";".join(errors))
    tool_trace = []
    # A correction cannot erase earlier binding reads or analytical activity in this run.
    audit_started_at = min(timestamp(value["Last dispatch at"]) for value in dispatches)
    with source.open() as stream:
        first = json.loads(next(stream))
        if first.get("type") != "session_meta" or first.get("payload", {}).get("id") != thread:
            raise ValueError("worker_trace_session_mismatch")
        for line in stream:
            row = json.loads(line)
            if timestamp(row["timestamp"]) < audit_started_at:
                continue
            if timestamp(row["timestamp"]) > timestamp(observation["Observed at"]):
                continue
            payload = row.get("payload", {})
            if row.get("type") == "response_item" and payload.get("type") in {
                    "function_call", "function_call_output", "custom_tool_call", "custom_tool_call_output"}:
                tool_trace.append(payload)
    binding = observation.get("Binding evidence", {})
    if not isinstance(binding, dict):
        raise ValueError("worker_trace_binding_evidence_invalid: expected JSON object, received " + type(binding).__name__)
    if artifact_root is not None:
        binding = {key: value for key, value in binding.items()
                   if key != "activation_packet_delivered"}
    contract_dispatch = next((value for value in reversed(dispatches) if value.get("Dispatch file")), {})
    if contract_dispatch:
        dispatch = {**dispatch, **{key: contract_dispatch[key] for key in
                                  ("Dispatch file", "Dispatch SHA256", "Binding agent")}}
    if dispatch.get("Dispatch file"):
        binding = {**binding, "dispatch_file": dispatch["Dispatch file"],
                   "dispatch_file_sha256": dispatch["Dispatch SHA256"], "binding_agent": dispatch["Binding agent"]}
    activation_dispatch = next((row for row in dispatches if row.get("Operation") == "spawn_agent"), {})
    activation_metadata = {
        target: activation_dispatch[field]
        for target, field in (("model", "Observed model"), ("effort", "Observed effort"))
        if isinstance(activation_dispatch.get(field), str)
    }
    fan_in_status = "completed" if observation["Provider status"] in {"completed", "idle"} else observation["Provider status"]
    result = {"schema_version": 1, "worker": agent, "thread_id": thread,
              "launch": activation_dispatch.get("Launch", {}), "activation_metadata": activation_metadata,
              "runtime_configurations": runtime_configurations(source, thread, observation["Observed at"]),
              "last_dispatch_at": dispatch["Last dispatch at"],
              "spawn": dict(binding, agent=agent, provider_handle=handle, thread_id=thread),
              "tool_trace": tool_trace,
              "events": [{"action": "fan_in", "provider_status": fan_in_status, "guard_result": "allowed"}],
              "trace_retrieval": str(source.resolve()), "status_observation": observation}
    if proof and artifact_root is not None:
        result["delivery_ledger"] = {key: ledger[key] for key in ("provider_session", "parent_thread_id", "run_started_at")}
        result["delivery_ledger"]["identity_sessions"] = ledger.get("identity_sessions", [])
    if run_id is not None:
        result["run_id"] = run_id
    if artifact_root is not None and not result["spawn"].get("dispatch_file"):
        result["spawn"].update(observed_dispatch_binding(result, artifact_root))
    if artifact_root is not None:
        actual = _misassigned_role(result, artifact_root)
        if actual:
            bindings = json.loads((artifact_root / "role_bindings.json").read_text())
            raise ValueError("worker_trace_role_mismatch:expected=" + worker_binding(bindings, agent)
                             + ";observed=" + actual + ";thread=" + thread)
    launch_errors = launch_binding_errors(result, artifact_root, agent, ledger) if artifact_root else []
    result["launch_errors"] = launch_errors
    response_errors = []
    if artifact_root is not None and (artifact_root / "role_bindings.json").is_file():
        bindings = json.loads((artifact_root / "role_bindings.json").read_text())
        contract = bindings.get("worker_contracts", {}).get(worker_binding(bindings, agent), {})
        if contract.get("result_hash_required"):
            try:
                response = worker_final_response(source, dispatch["Last dispatch at"], observation["Observed at"],
                                                 observation.get("Latest turn started at"),
                                                 turn_id=observation.get("Latest turn ID"),
                                                 packet_path=artifact_root / "finalization_packet.json",
                                                 agent=worker_binding(bindings, agent),
                                                 builder=worker_response_builder(result, contract))
                result["result_artifact"] = _materialize_worker_response(
                    artifact_root, worker_binding(bindings, agent), dispatch["Last dispatch at"], response, contract, source)
            except (OSError, ValueError, KeyError, TypeError) as error:
                message = str(error)
                if message.startswith("worker_final_response") or message.startswith("worker_asset_manifest_response"):
                    message += ":" + worker_binding(bindings, agent)
                response_errors.append(message)
    result["worker_response_errors"] = response_errors
    context_details = []
    errors = trace_errors(result, require_freshness=True, context_details=context_details)
    if errors:
        result["events"][0]["guard_result"] = "blocked"
        errors = trace_errors(result, require_freshness=True)
    result["audit"] = {"status": "rejected" if errors else "passed", "errors": errors}
    if context_details:
        result["audit"]["context_violations"] = context_details
    return result


def dispatch_audit_errors(packet: dict, packet_path: Path, *, closure_only: bool = False,
                          historical_recovery: bool = False) -> list[str]:
    bindings = packet_path.parent / "role_bindings.json"
    if not bindings.is_file():
        return []
    try:
        if historical_recovery and not closure_only:
            raise ValueError("historical_recovery_requires_closure_only")
        manifest = json.loads(bindings.read_text())
        contract = manifest.get("runtime_evidence")
        if not contract:
            return []  # Existing packets retain their previous validation contract.
        ledger = Path(contract["ledger"])
        if ledger.resolve().parent != packet_path.parent.resolve():
            raise ValueError("runtime_dispatch_ledger_outside_current_run")
        saved = json.loads(ledger.read_text())
        validate_prepared_provider_source(manifest, Path(saved["provider_session"]), saved["parent_thread_id"],
                                          saved["run_started_at"], historical_recovery=historical_recovery)
        current = read_runtime_events(Path(saved["provider_session"]), saved["parent_thread_id"],
                                      saved["run_started_at"], tuple(Path(value) for value in saved.get("identity_sessions", [])))
        inventories_match = saved["inventories"] == current["inventories"]
        if historical_recovery and not inventories_match:
            failure = json.loads((packet_path.parent / "finalization_failure.json").read_text())
            snapshot = Path(failure["packet_snapshot"])
            old = saved["inventories"]
            later = current["inventories"][len(old):]
            inventories_match = bool(
                failure.get("status") == "failed" and failure.get("runtime_closure") == "terminal"
                and failure.get("run_id") == manifest.get("run_id")
                and snapshot.resolve().parent == packet_path.parent.resolve()
                and hashlib.sha256(snapshot.read_bytes()).hexdigest()
                    == failure.get("snapshot_sha256") == failure.get("packet_sha256")
                and current["inventories"][:len(old)] == old and later
                and all(timestamp(row["Observed at"]) > timestamp(failure["observed_at"]) for row in later))
            if inventories_match and current["thread_mappings"]:
                _native_terminal_observations(current, sorted(current["thread_mappings"]))
        if (saved["events"] != current["events"] or saved["thread_mappings"] != current["thread_mappings"]
                or not inventories_match
                or saved.get("failed_dispatches", []) != current.get("failed_dispatches", [])):
            raise ValueError("runtime_dispatch_ledger_stale")
        errors = []
        for audit in packet.get("runtime_audits", []):
            handle = audit.get("Provider handle")
            latest = latest_worker_dispatch(current, handle, include_failed=closure_only)["Last dispatch at"]
            if audit.get("Last dispatch at") != latest:
                errors.append(f"runtime_audit_dispatch_mismatch:{audit.get('Worker')}")
            if audit.get("Thread ID") and audit["Thread ID"] != current["thread_mappings"].get(handle):
                errors.append(f"runtime_audit_thread_mismatch:{audit.get('Worker')}")
            if contract.get("launch_binding_required") and audit.get("Worker"):
                try:
                    from runtime_checks import worker_binding
                except ModuleNotFoundError:
                    from scripts.runtime_checks import worker_binding
                role = worker_binding(manifest, audit["Worker"])
                expected = manifest["bindings"][role]
                launch = next((row.get("Launch", {}) for row in current["events"]
                    if row.get("Provider handle") == handle and row.get("Operation") == "spawn_agent"), {})
                if worker_launch_errors(launch, expected, manifest.get("worker_model_mode", "configured"), role):
                    errors.append("worker_launch_binding_mismatch:" + role)
        return errors
    except (OSError, ValueError, KeyError, TypeError, AttributeError, StopIteration) as error:
        return [f"runtime_dispatch_evidence_invalid:{error}"]


def _native_terminal_observations(ledger: dict, handles: list[str], *, require_terminal: bool = True) -> list[dict]:
    """Select the latest provider status for each handle from inventory or targeted thread reads."""
    try:
        from runtime_checks import terminal_observation_errors
    except ModuleNotFoundError:
        from scripts.runtime_checks import terminal_observation_errors
    inventories = ledger.get("inventories", [])
    probes = ledger.get("status_probes", [])
    if not inventories and not probes:
        raise ValueError("terminal_provider_inventory_required")
    inventory = inventories[-1] if inventories else None
    agents = ({row["agent_name"]: row["agent_status"] for row in inventory["raw_response"]["agents"]}
              if inventory else {})
    observations = []
    for handle in handles:
        dispatch_record = latest_worker_dispatch(ledger, handle, include_failed=True)
        dispatch = dispatch_record["Last dispatch at"]
        status = agents.get(handle)
        if isinstance(status, dict) and len(status) == 1:
            status = next(iter(status))
        row = {"Provider handle": handle, "Provider status": status,
            "Thread ID": ledger["thread_mappings"][handle], "Status source": "list_agents",
            "Last dispatch at": dispatch, "Observed at": inventory["Observed at"] if inventory else dispatch}
        candidates = [probe for probe in probes if isinstance(probe, dict)
                      and probe.get("Provider handle") == handle
                      and timestamp(probe.get("Attempted at", "")) >= timestamp(dispatch)]
        if candidates:
            latest = max(candidates, key=lambda probe: timestamp(probe.get("Observed at", "")))
            if handle not in agents or timestamp(latest["Observed at"]) > timestamp(row["Observed at"]):
                targeted = latest.get("terminal_observation")
                row = (targeted if isinstance(targeted, dict) else {
                    "Provider handle": handle, "Provider status": None,
                    "Thread ID": ledger["thread_mappings"][handle], "Status source": latest.get("Operation"),
                    "Last dispatch at": dispatch, "Observed at": latest.get("Observed at")})
        observations.append({**row, "Last dispatch operation": dispatch_record["Operation"]})
    errors = terminal_observation_errors(observations, handles, require_completed=False, allow_inactive_message=True)
    if not handles or (require_terminal and errors):
        raise ValueError("terminal_inventory_unverified:" + ";".join(errors))
    return observations


def terminal_closure(ledger: dict, *, observed_after: str | None = None) -> dict:
    """Project latest native status evidence into the canonical Terminal receipt."""
    handles = dispatched_worker_handles(ledger)
    if not handles:
        mappings = ledger.get("thread_mappings", {})
        timing = ledger.get("timing", {})
        if not isinstance(mappings, dict) or mappings:
            raise ValueError("runtime_zero_dispatch_has_worker_identity")
        if not isinstance(timing, dict) or timing.get("open_worker_intervals") != 0:
            raise ValueError("runtime_zero_dispatch_has_open_worker_intervals")
        return {"runtime_closure": [{"Run or stage": "Current run", "Receipt owner": "Coordinator",
            "Completed worker handles": "None dispatched", "Runtime status": "Terminal",
            "Remaining active handles": "0",
            "Closure evidence or blocker": "verified current provider ledger shows no worker handles were activated"}],
            "terminal_observations": []}
    observations = _native_terminal_observations(ledger, handles)
    stale = ["terminal_observation_predates_pre_release:" + row["Provider handle"] for row in observations
             if observed_after is not None and timestamp(row["Observed at"]) < timestamp(observed_after)]
    if stale:
        raise ValueError(";".join(stale))
    observed_at = max(row["Observed at"] for row in observations)
    return {"runtime_closure": [{"Run or stage": "Current run", "Receipt owner": "Coordinator",
        "Completed worker handles": "; ".join(handles), "Runtime status": "Terminal", "Remaining active handles": "0",
        "Closure evidence or blocker": "provider status snapshot " + observed_at + ": "
            + "; ".join(row["Provider handle"] + "=" + str(row["Provider status"]) for row in observations)}],
        "terminal_observations": observations}


def blocked_runtime_closure(ledger: dict, blocker: str) -> dict:
    """Record unavailable closure only when the latest provider evidence is insufficient."""
    handles = dispatched_worker_handles(ledger)
    if not handles:
        raise ValueError("blocked_runtime_closure_requires_dispatched_handles")
    reason = str(blocker).strip()
    if not reason:
        raise ValueError("blocked_runtime_closure_reason_required")
    observations = []
    if ledger.get("inventories"):
        try:
            from runtime_checks import terminal_observation_errors
        except ModuleNotFoundError:
            from scripts.runtime_checks import terminal_observation_errors
        observations = _native_terminal_observations(ledger, handles, require_terminal=False)
        errors = terminal_observation_errors(observations, handles, require_completed=False, allow_inactive_message=True)
        if not errors:
            raise ValueError("worker_runtime_terminal_receipt_available: use --closure")
        inventory = ledger["inventories"][-1]
        detail = f"; latest provider inventory {inventory['Observed at']} is insufficient: " + ", ".join(errors)
    else:
        detail = "; terminal provider inventory unavailable"
    probes = ledger.get("status_probes", [])
    if not isinstance(probes, list):
        raise ValueError("targeted_worker_status_probes_invalid")
    missing_handles = {row["Provider handle"] for row in observations
                       if not isinstance(row.get("Provider status"), str) or not row["Provider status"].strip()}
    if not observations:
        missing_handles = set(handles)
    for handle in sorted(missing_handles):
        dispatch = latest_worker_dispatch(ledger, handle, include_failed=True)
        dispatch_at = timestamp(dispatch["Last dispatch at"])
        attempts = [row for row in probes if isinstance(row, dict)
                    and row.get("Provider handle") == handle
                    and row.get("Result") in {"returned", "unavailable", "unverifiable"}
                    and timestamp(row.get("Attempted at", "")) >= dispatch_at]
        if not attempts:
            raise ValueError("targeted_worker_status_failure_evidence_required:" + handle)
        latest = max(attempts, key=lambda row: (timestamp(row["Attempted at"]), timestamp(row["Observed at"])))
        if latest["Result"] not in {"unavailable", "unverifiable"}:
            raise ValueError("targeted_worker_status_returned: refresh inventory or use terminal observation:" + handle)
        detail += f"; targeted {latest['Operation']} was {latest['Result']} for {handle} at {latest['Observed at']}"
        if latest.get("Reason"):
            detail += "; " + latest["Reason"]
    if not reason.lower().startswith("worker_runtime_release_unavailable:"):
        reason = "worker_runtime_release_unavailable: " + reason
    return {"runtime_closure": [{
        "Run or stage": "Current run", "Receipt owner": "Coordinator",
        "Completed worker handles": "Unknown", "Runtime status": "Blocked",
        "Remaining active handles": "Unknown",
        "Closure evidence or blocker": reason + detail + "; dispatched handles: " + "; ".join(handles),
    }]}


def _write_runtime_json(path: Path, value: dict) -> None:
    """Publish complete JSON while preserving existing evidence if the write fails."""
    stream = tempfile.NamedTemporaryFile("w", dir=path.parent, delete=False)
    temporary = Path(stream.name)
    try:
        with stream:
            json.dump(value, stream, indent=2)
            stream.write("\n")
        temporary.replace(path)
    finally:
        temporary.unlink(missing_ok=True)


def _save_worker_trace(requested: Path, trace: dict) -> Path:
    """Keep published evidence immutable and return the path for this observation."""
    data = (json.dumps(trace, indent=2) + "\n").encode()
    alternate = requested.with_name("trace." + hashlib.sha256(data).hexdigest() + ".json")
    with tempfile.NamedTemporaryFile(dir=requested.parent) as stream:
        stream.write(data)
        stream.flush()
        for path in (requested, alternate):
            try:
                os.link(stream.name, path)
                return path
            except FileExistsError:
                if not path.is_symlink() and path.is_file() and path.read_bytes() == data:
                    return path
    raise ValueError("worker_trace_output_conflict")


def register_worker_audit(packet_path: Path, agent: str, trace_path: Path) -> None:
    """Register a passed worker receipt without accepting analytical content."""
    root = packet_path.parent.resolve()
    bindings = json.loads((root / "role_bindings.json").read_text())
    if (bindings.get("playbook") not in {"techops_issue_remediation", "feature_delivery", "sentry_issue_remediation"}
            and not (bindings.get("playbook") == "technical_spike" and bindings.get("worker_result_merger"))
            or (bindings.get("playbook") == "sentry_issue_remediation"
                and bindings.get("lifecycle") != "remediation")):
        return  # Sentry retains its finalizer-owned audit assembly.
    try:
        from planning_contracts import worker_audit_record
        from validate_worker_runtime import prepared_package_errors, _pending_rejections
        from provider_runtime import DELIVERY_WORKERS
    except ModuleNotFoundError:
        from scripts.planning_contracts import worker_audit_record
        from scripts.validate_worker_runtime import prepared_package_errors, _pending_rejections
        from scripts.provider_runtime import DELIVERY_WORKERS
    errors = prepared_package_errors(root)
    if errors:
        raise ValueError(";".join(errors))
    role = worker_binding(bindings, agent)
    if role in _pending_rejections(root):
        raise ValueError("worker_result_recovery_authorization_required:" + role)
    contract = bindings.get("worker_contracts", {}).get(role, {})
    worker = contract.get("worker_id") or contract.get("worker") or next(
        (worker for worker, binding in DELIVERY_WORKERS.items() if binding == role), role)
    audit = worker_audit_record(packet_path, worker, trace_path)
    try:
        from accepted_result_recovery import verify_response
    except ModuleNotFoundError:
        from scripts.accepted_result_recovery import verify_response
    verify_response(root, role, json.loads(trace_path.read_text()))
    if (role == "reviewer" and bindings.get("lifecycle") == "remediation"
            and bindings.get("playbook") in {"techops_issue_remediation", "feature_delivery"}):
        try:
            from review_evidence import review_candidate_metadata_errors
        except ModuleNotFoundError:
            from scripts.review_evidence import review_candidate_metadata_errors
        trace = json.loads(trace_path.read_text())
        output = Path(trace["result_artifact"]["output_path"]).read_text()
        if re.search(r"^Disposition:\s*accepted\s*$", output, re.M):
            errors = review_candidate_metadata_errors(output, expected_repository=Path(bindings["source_checkout"]))
            if errors:
                raise ValueError("worker_review_candidate_metadata_invalid:" + ";".join(errors))
    packet = json.loads(packet_path.read_text())
    packet["runtime_audits"] = [row for row in packet.get("runtime_audits", [])
                                if row.get("Worker") != worker] + [audit]
    _write_runtime_json(packet_path, packet)


def activate_verified_remediation(packet_path: Path, ledger: dict) -> dict | None:
    """Advance remediation identity only after the current provider evidence passes its launch gate."""
    bindings_path = packet_path.parent / "role_bindings.json"
    if not bindings_path.is_file():
        return None
    bindings = json.loads(bindings_path.read_text())
    if (bindings.get("playbook") not in {"feature_delivery", "techops_issue_remediation", "sentry_issue_remediation"}
            or bindings.get("lifecycle") != "remediation"):
        return None
    packet = json.loads(packet_path.read_text())
    identity = packet.get("identity", {})
    requested = identity.get("Requested profile")
    if (requested not in {"standard", "deep"} or identity.get("Lifecycle") != "remediation"
            or identity.get("Profile status") != "requested" or identity.get("State") != "in_progress"):
        return None
    if not ledger.get("inventories"):
        return {"status": "pending", "errors": ["delivery_activation_fresh_inventory_required"]}

    inventory = ledger["inventories"][-1]
    statuses = {}
    for row in inventory.get("raw_response", {}).get("agents", []):
        status = row.get("agent_status")
        if isinstance(status, dict) and len(status) == 1:
            status = next(iter(status))
        statuses[row.get("agent_name")] = str(status).strip().lower().replace(" ", "_")
    active = {"pending_init", "running", "in_progress", "awaiting_dependency"}
    try:
        from runtime_checks import live_dispatch_binding
    except ModuleNotFoundError:
        from scripts.runtime_checks import live_dispatch_binding
    candidates = [row for row in ledger.get("events", [])
                  if row.get("Operation") == "spawn_agent" and row.get("Provider handle") in statuses
                  and statuses[row["Provider handle"]] in active
                  and live_dispatch_binding(row, "implementer", packet_path.parent,
                                            identity["Run ID"], inventory["Observed at"])]
    if len(candidates) != 1:
        return {"status": "pending", "errors": ["delivery_worker_live_activation_required:implement"]}

    candidate = json.loads(json.dumps(packet))
    candidate["identity"]["Activated profile"] = requested
    candidate["identity"]["Profile status"] = "in_progress"
    with tempfile.NamedTemporaryFile("w", dir=packet_path.parent, delete=False) as stream:
        temporary = Path(stream.name)
        try:
            json.dump(candidate, stream, indent=2)
            stream.write("\n")
        except BaseException:
            temporary.unlink(missing_ok=True)
            raise
    try:
        try:
            from runtime_checks import delivery_start_errors
        except ModuleNotFoundError:
            from scripts.runtime_checks import delivery_start_errors
        handle = candidates[0]["Provider handle"]
        errors = delivery_start_errors(temporary, handle, statuses[handle], require_conformance=False)
        if errors:
            return {"status": "pending", "errors": errors}
        temporary.replace(packet_path)
        return {"status": "activated", "profile": requested,
                "provider_handle": handle, "inventory_at": inventory.get("Observed at")}
    finally:
        temporary.unlink(missing_ok=True)


def _preserve_closure(path: Path) -> None:
    if path.is_symlink():
        raise ValueError("runtime_closure_symlink_invalid")
    if not path.exists():
        return
    data = path.read_bytes()
    previous = json.loads(data)
    if not isinstance(previous, dict) or not isinstance(previous.get("runtime_closure"), list):
        raise ValueError("runtime_closure_invalid")
    rows = previous["runtime_closure"]
    statuses = {row.get("Runtime status") for row in rows if isinstance(row, dict)}
    kind = "blocked" if "Blocked" in statuses else "terminal" if "Terminal" in statuses else None
    if kind is None:
        return
    snapshot = path.with_name(path.stem + "." + kind + "." + hashlib.sha256(data).hexdigest() + path.suffix)
    if snapshot.is_symlink():
        raise ValueError("runtime_closure_snapshot_invalid")
    if snapshot.exists():
        if snapshot.read_bytes() != data:
            raise ValueError("runtime_closure_snapshot_invalid")
    else:
        with snapshot.open("xb") as stream:
            stream.write(data)


def resolve_worker_session(provider_session: Path, worker_thread_id: str, dispatched_at: str) -> Path:
    if not UUID.fullmatch(worker_thread_id):
        raise ValueError("worker_thread_id_invalid")
    sessions_root = next((path.resolve() for path in provider_session.resolve().parents
                          if path.name == "sessions" and path.parent.name == ".codex"), None)
    if sessions_root is None:
        raise ValueError("worker_session_root_unavailable")
    with provider_session.open() as stream:
        starts = []
        for line in stream:
            try:
                row = json.loads(line)
            except json.JSONDecodeError:
                continue
            item = row.get("payload", {}).get("item", {})
            if (row.get("type") == "event_msg" and item.get("type") == "SubAgentActivity"
                    and item.get("kind") == "started" and item.get("agent_thread_id") == worker_thread_id):
                starts.append(row["timestamp"])
    day = min((timestamp(value) for value in starts), default=timestamp(dispatched_at)).astimezone().strftime("%Y/%m/%d")
    candidates = tuple((sessions_root / day).glob(f"rollout-*-{worker_thread_id}.jsonl"))
    if len(candidates) != 1:
        raise ValueError("worker_session_current_dispatch_unavailable")
    session = candidates[0].resolve(strict=True)
    if not session.is_relative_to(sessions_root) or session.suffix != ".jsonl":
        raise ValueError("worker_session_current_dispatch_invalid")
    with session.open() as stream:
        header = strict_json_loads(next(stream, ""))
    payload = header.get("payload") if isinstance(header, dict) else None
    if (header.get("type") != "session_meta" or not isinstance(payload, dict)
            or payload.get("id") != worker_thread_id):
        raise ValueError("worker_session_current_dispatch_mismatch")
    return session


def main() -> int:
    parser = argparse.ArgumentParser(description=__doc__)
    parser.add_argument("--provider-session", type=Path, required=True)
    parser.add_argument("--identity-session", type=Path, action="append", default=[],
                        help="Exact earlier parent fragment; read current-run control metadata, not analytical outputs")
    parser.add_argument("--parent-thread-id", required=True)
    parser.add_argument("--started-at", required=True)
    parser.add_argument("--ledger", type=Path, required=True)
    parser.add_argument("--worker-session", type=Path,
                        help="Absolute native worker JSONL path, not a thread UUID or collaboration handle")
    parser.add_argument("--worker-thread-id", help="Resolve only the current-run child matched in the dispatch ledger")
    parser.add_argument("--observation", type=Path, help="Targeted receipt; omit to use the latest native inventory")
    parser.add_argument("--agent")
    parser.add_argument("--trace", type=Path)
    parser.add_argument("--closure", type=Path, help="Build a Terminal receipt from the current native provider inventory")
    parser.add_argument("--pending-closure", type=Path, help="Create an unverified closure probe before pre-release")
    parser.add_argument("--blocked-closure", type=Path,
                        help="Build a Coordinator Blocked receipt when current provider closure cannot be verified")
    parser.add_argument("--blocker", help="Concrete reason terminal provider status or release could not be verified")
    args = parser.parse_args()
    closure_modes = [args.closure, args.pending_closure, args.blocked_closure]
    if sum(path is not None for path in closure_modes) > 1:
        parser.error("pending, Blocked, and Terminal closure are separate modes")
    if bool(args.blocked_closure) != bool(args.blocker):
        parser.error("--blocked-closure requires --blocker, and --blocker is only valid with --blocked-closure")
    closure_path = args.closure or args.pending_closure or args.blocked_closure
    if args.worker_session and args.worker_thread_id:
        parser.error("choose --worker-session or --worker-thread-id")
    if closure_path and any((args.worker_session, args.worker_thread_id, args.observation, args.agent, args.trace)):
        parser.error("closure collection and trace export are separate modes")
    worker_trace = args.worker_session or args.worker_thread_id
    if any((worker_trace, args.observation, args.agent, args.trace)) and not all(
            (worker_trace, args.agent, args.trace)):
        parser.error("trace export requires a worker identity, --agent and --trace")
    result = {}
    try:
        identity_sessions = list(args.identity_session)
        bindings_path = args.ledger.parent / "role_bindings.json"
        if bindings_path.is_file():
            bindings = json.loads(bindings_path.read_text())
            validate_prepared_provider_source(bindings, args.provider_session, args.parent_thread_id, args.started_at)
            contract = bindings.get("runtime_evidence", {})
            identity_sessions = [Path(value) for value in contract.get("identity_sessions", [])] + identity_sessions
            expected = contract.get("ledger")
            if expected and args.ledger.resolve() != Path(expected).resolve():
                raise ValueError("runtime_dispatch_ledger_mismatch:expected=" + str(expected)
                                 + ";received=" + str(args.ledger.resolve()))
        result = read_runtime_events(args.provider_session, args.parent_thread_id, args.started_at,
                                     tuple(dict.fromkeys(identity_sessions)))
        worker_session = args.worker_session
        if args.worker_thread_id:
            dispatches = [row for row in result["events"] if row.get("Operation") in {"spawn_agent", "followup_task"}
                          and row.get("Thread ID") == args.worker_thread_id]
            if not dispatches:
                raise ValueError("worker_thread_id_not_dispatched_in_current_run")
            dispatch = min(dispatches, key=lambda row: timestamp(row["Last dispatch at"]))
            worker_session = resolve_worker_session(args.provider_session, args.worker_thread_id,
                                                    dispatch["Last dispatch at"])
        if args.ledger.exists():
            pending = json.loads(args.ledger.read_text()).get("rejected_results", {})
            if pending:
                packet = json.loads((args.ledger.parent / "finalization_packet.json").read_text())
                if any(row["run_id"] != packet["identity"]["Run ID"] for row in pending.values()):
                    raise ValueError("worker_rejection_receipt_run_mismatch")
                result["rejected_results"] = pending
        if closure_path:
            if closure_path.resolve().parent != args.ledger.resolve().parent:
                raise ValueError("runtime_closure_outside_current_run")
            if args.pending_closure and closure_path.exists():
                previous = json.loads(closure_path.read_text())
                if (previous.get("terminal_observations") or not previous.get("runtime_closure")
                        or any(row.get("Runtime status") != "Pending" for row in previous["runtime_closure"])):
                    raise ValueError("runtime_pending_closure_would_replace_evidence")
            if args.blocked_closure and closure_path.exists():
                previous = json.loads(closure_path.read_text())
                if (previous.get("terminal_observations") or not previous.get("runtime_closure")
                        or any(row.get("Runtime status") != "Pending" for row in previous["runtime_closure"])):
                    raise ValueError("runtime_blocked_closure_would_replace_evidence")
            observed_after = None
            pre_release = args.ledger.parent / "pre_release_check.json"
            if args.closure and pre_release.is_file():
                checked = json.loads(pre_release.read_text())
                packet = args.ledger.parent / "finalization_packet.json"
                if (checked.get("status") != "passed"
                        or checked.get("packet_sha256") != hashlib.sha256(packet.read_bytes()).hexdigest()):
                    raise ValueError("terminal_closure_requires_current_passed_pre_release")
                observed_after = checked["validated_at"]
            receipt = (terminal_closure(result, observed_after=observed_after) if args.closure else
                       blocked_runtime_closure(result, args.blocker) if args.blocked_closure else
                       {"runtime_closure": [{
                           "Run or stage": "Current run", "Receipt owner": "Coordinator",
                           "Completed worker handles": "Unknown", "Runtime status": "Pending",
                           "Remaining active handles": "Unknown",
                           "Closure evidence or blocker": "Pending final provider observation after pre-release"}]})
            if args.closure:
                _preserve_closure(closure_path)
            _write_runtime_json(closure_path, receipt)
        packet_path = args.ledger.parent / "finalization_packet.json"
        if args.trace:
            if (args.trace.is_symlink() or args.trace.resolve().parent != args.ledger.resolve().parent
                    or args.trace.resolve() == args.ledger.resolve()):
                raise ValueError("worker_trace_outside_current_run")
            run_id = json.loads(packet_path.read_text())["identity"]["Run ID"] if packet_path.is_file() else None
            observation = json.loads(args.observation.read_text()) if args.observation else None
            if observation is not None and "terminal_observations" in observation:
                with worker_session.open() as stream:
                    thread = json.loads(next(stream))["payload"]["id"]
                observation = next(row for row in observation["terminal_observations"] if row["Thread ID"] == thread)
            trace = export_worker_trace(result, worker_session, args.agent,
                                        observation, run_id=run_id, artifact_root=args.trace.parent)
            args.trace = _save_worker_trace(args.trace, trace)
            try:
                from runtime_checks import worker_binding
            except ModuleNotFoundError:
                from scripts.runtime_checks import worker_binding
            role = None
            bindings_path = args.trace.parent / "role_bindings.json"
            if bindings_path.is_file():
                role = worker_binding(json.loads(bindings_path.read_text()), args.agent)
                pending = json.loads(args.ledger.read_text()).get("rejected_results", {}) if args.ledger.exists() else {}
                if any(receipt["run_id"] != run_id for receipt in pending.values()):
                    raise ValueError("worker_rejection_receipt_run_mismatch")
                if trace["audit"]["status"] == "rejected":
                    pending.setdefault(role, {"trace": str(args.trace.resolve()), "run_id": run_id,
                                             "sha256": hashlib.sha256(args.trace.read_bytes()).hexdigest(),
                                             "Provider handle": trace["spawn"]["provider_handle"],
                                             "Last dispatch at": trace["last_dispatch_at"]})
                elif role in pending:
                    repair = json.loads(packet_path.read_text()).get("activation_repairs", {}).get(role, {})
                    same_turn = (pending[role]["Last dispatch at"] == trace["last_dispatch_at"]
                                 and pending[role]["Provider handle"] == trace["spawn"]["provider_handle"])
                    if (same_turn or repair.get("Rejected trace SHA256") == pending[role]["sha256"]
                            or _misassigned_rejection(args.trace.parent, role, pending[role], trace, result, run_id)):
                        pending.pop(role)
                result["rejected_results"] = pending
        _write_runtime_json(args.ledger, result)
        if args.trace and trace["audit"]["errors"]:
            output = {"status": "blocked", "errors": trace["audit"]["errors"],
                      "trace": str(args.trace), "ledger": str(args.ledger),
                      "context_violations": trace["audit"].get("context_violations", [])}
            pending = result.get("rejected_results", {})
            if role in pending and packet_path.is_file():
                receipt = pending[role]
                repairs = json.loads(packet_path.read_text()).get("activation_repairs", {})
                if role not in repairs:
                    output["recovery_required"] = {"agent": role, "rejected_trace": receipt["trace"],
                        "provider_handle": receipt["Provider handle"], "last_dispatch_at": receipt["Last dispatch at"],
                        "next_action": "Refresh terminal provider status, then run corrected activation before replacement or failure."}
            print(json.dumps(output))
            return 2
        if args.trace and (args.trace.parent / "role_bindings.json").is_file():
            try:
                register_worker_audit(packet_path, args.agent, args.trace)
            except (OSError, ValueError, KeyError, TypeError, AttributeError) as error:
                reason = str(error)
                recovery_gate = reason.startswith("worker_result_recovery_authorization_required:")
                context_failure = reason.startswith("parent_context_nonconformant")
                print(json.dumps({"status": "blocked",
                    "phase": "parent_context_nonconformant" if context_failure else
                        "worker_recovery_gate" if recovery_gate else "coordinator_audit_registration",
                    "worker_trace_status": "passed", "worker_result_disposition": "not_merged",
                    "required_action": "terminate_invocation_with_workflow_failure" if context_failure else
                        "complete_bounded_recovery_before_merging" if recovery_gate else
                        "correct_coordinator_receipt_then_retry_collection_or_merge",
                    "trace": str(args.trace), "ledger": str(args.ledger), "reason": reason}))
                return 2
        profile_activation = activate_verified_remediation(packet_path, result) if packet_path.is_file() else None
    except (OSError, ValueError, KeyError, TypeError, AttributeError, StopIteration) as error:
        print(json.dumps(blocked_collector_result(error, result.get("thread_mappings"))))
        return 2
    output = {"status": "recorded", "ledger": str(args.ledger),
              "thread_mappings": result["thread_mappings"], "dispatch_count": len(result["events"])}
    if args.trace:
        output["trace"] = str(args.trace)
    if profile_activation is not None:
        output["profile_activation"] = profile_activation
    print(json.dumps(output))
    return 0


if __name__ == "__main__":
    raise SystemExit(main())
