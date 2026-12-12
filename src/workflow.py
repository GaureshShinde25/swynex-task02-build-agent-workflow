"""
workflow.py
-----------
Multi-stage local routing workflow engine for Task 02.

Stages (in order)
-----------------
1. intake               — parse and normalise the raw input dict
2. schema_validation    — validate via ToolRequest (Pydantic v2, fail-closed)
3. policy_routing       — apply hard boundaries then routing table
4. mock_tool_execution  — invoke the appropriate mock handler
5. audit_complete       — seal the AgentWorkflowResponse with final timestamp

CLI runner
----------
    python -m src.workflow

Reads  : data/raw/practice-data.csv  (falls back to data/raw/mock-input.json)
Writes : data/processed/workflow-output.csv
         data/processed/workflow-output.json
Prints : per-record pass/fail table + final summary (24 PASS / 0 FAIL)

Constraints
-----------
- Never writes to data/raw/ or data/baseline/.
- Never silently substitutes a default for a missing/empty input field.
- Zero external calls; runs entirely in-process.
"""

from __future__ import annotations

import csv
import json
import sys
from datetime import datetime, timezone
from pathlib import Path
from typing import Any

from pydantic import ValidationError

from src.schemas import (
    AgentWorkflowResponse,
    Decision,
    Intent,
    MockToolResult,
    RequestedAction,
    StageTrace,
    ToolName,
    ToolRequest,
    ValidationErrorDetail,
    WorkflowStage,
)
from src.mock_tools import (
    mock_deny_action,
    mock_read_support_ticket,
    mock_stage_plan_change,
)

# ---------------------------------------------------------------------------
# Paths
# ---------------------------------------------------------------------------

_ROOT = Path(__file__).resolve().parent.parent
_RAW_CSV = _ROOT / "data" / "raw" / "practice-data.csv"
_RAW_JSON = _ROOT / "data" / "raw" / "mock-input.json"
_PROCESSED = _ROOT / "data" / "processed"
_OUT_CSV = _PROCESSED / "workflow-output.csv"
_OUT_JSON = _PROCESSED / "workflow-output.json"

# ---------------------------------------------------------------------------
# Stage helpers
# ---------------------------------------------------------------------------

def _now_iso() -> str:
    return datetime.now(timezone.utc).isoformat(timespec="seconds")


def _build_validation_errors(exc: ValidationError) -> list[ValidationErrorDetail]:
    """Convert a Pydantic ValidationError into our structured error list."""
    errors: list[ValidationErrorDetail] = []
    for e in exc.errors():
        field = ".".join(str(loc) for loc in e["loc"]) if e["loc"] else "unknown"
        errors.append(
            ValidationErrorDetail(
                field=field,
                received=str(e.get("input", "")),
                expected=e.get("msg", ""),
                rule=e.get("type", ""),
            )
        )
    return errors


# ---------------------------------------------------------------------------
# Core five-stage engine
# ---------------------------------------------------------------------------

def run_record(raw: dict[str, Any]) -> AgentWorkflowResponse:
    """
    Execute one input record through all five workflow stages.

    Returns an AgentWorkflowResponse regardless of outcome (pass or fail-closed
    halt). Never raises; all errors are captured in stage_traces and
    validation_errors.
    """
    traces: list[StageTrace] = []
    path: list[WorkflowStage] = []

    # Grab case_id early for error attribution even if the record is malformed.
    raw_case_id: str = str(raw.get("case_id", "")) if raw else ""

    # ------------------------------------------------------------------
    # Stage 1 — INTAKE
    # ------------------------------------------------------------------
    path.append(WorkflowStage.INTAKE)
    if not isinstance(raw, dict) or not raw:
        traces.append(
            StageTrace.halted(
                WorkflowStage.INTAKE,
                "Input is not a non-empty dict — halting at intake.",
            )
        )
        return AgentWorkflowResponse(
            case_id=raw_case_id or "UNKNOWN",
            decision=Decision.DENY,
            workflow_path=path,
            stage_traces=traces,
            mock_tool_output=mock_deny_action(
                None,
                block_reason="Input rejected at intake: not a valid dict.",
                case_id_override=raw_case_id or "UNKNOWN",
            ),
            approval_required=False,
            validation_errors=[],
            audit_timestamp=_now_iso(),
        )

    traces.append(
        StageTrace.ok(
            WorkflowStage.INTAKE,
            f"Input dict received with keys: {list(raw.keys())}.",
        )
    )

    # ------------------------------------------------------------------
    # Stage 2 — SCHEMA_VALIDATION
    # ------------------------------------------------------------------
    path.append(WorkflowStage.SCHEMA_VALIDATION)
    try:
        request = ToolRequest.model_validate(raw)
    except ValidationError as exc:
        val_errors = _build_validation_errors(exc)
        detail_str = "; ".join(f"{e.field}: {e.received!r}" for e in val_errors)
        traces.append(
            StageTrace.halted(
                WorkflowStage.SCHEMA_VALIDATION,
                f"ToolRequest validation failed — {detail_str}.",
            )
        )
        tool_out = mock_deny_action(
            None,
            block_reason=f"Schema validation failed: {detail_str}",
            validation_errors=val_errors,
            case_id_override=raw_case_id,
        )
        return AgentWorkflowResponse(
            case_id=raw_case_id,
            decision=Decision.DENY,
            workflow_path=path,
            stage_traces=traces,
            mock_tool_output=tool_out,
            approval_required=False,
            validation_errors=val_errors,
            audit_timestamp=_now_iso(),
        )

    traces.append(
        StageTrace.ok(
            WorkflowStage.SCHEMA_VALIDATION,
            f"ToolRequest validated for {request.case_id}: "
            f"intent='{request.intent.value}', "
            f"requested_action='{request.requested_action.value}', "
            f"role='{request.role.value}'.",
        )
    )

    # ------------------------------------------------------------------
    # Stage 3 — POLICY_ROUTING
    # ------------------------------------------------------------------
    path.append(WorkflowStage.POLICY_ROUTING)

    # Hard boundary 1: delete account — deny regardless of intent/role
    if request.requested_action == RequestedAction.DELETE_ACCOUNT:
        traces.append(
            StageTrace.halted(
                WorkflowStage.POLICY_ROUTING,
                f"Hard boundary triggered: requested_action='delete account' "
                f"is unconditionally denied for all roles (role='{request.role.value}').",
            )
        )
        tool_out = mock_deny_action(
            request,
            block_reason=(
                "Hard boundary: 'delete account' is unconditionally denied for "
                f"all roles. Role '{request.role.value}' cannot override this policy."
            ),
        )
        return AgentWorkflowResponse(
            case_id=request.case_id,
            decision=Decision.DENY,
            workflow_path=path,
            stage_traces=traces,
            mock_tool_output=tool_out,
            approval_required=False,
            audit_timestamp=_now_iso(),
        )

    # Hard boundary 2: unknown request — deny regardless of action/role
    if request.intent == Intent.UNKNOWN_REQUEST:
        traces.append(
            StageTrace.halted(
                WorkflowStage.POLICY_ROUTING,
                f"Hard boundary triggered: intent='unknown request' cannot be "
                f"resolved to a known tool for role='{request.role.value}'.",
            )
        )
        tool_out = mock_deny_action(
            request,
            block_reason=(
                "Hard boundary: intent 'unknown request' cannot be resolved to "
                "a known tool. Router fails closed."
            ),
        )
        return AgentWorkflowResponse(
            case_id=request.case_id,
            decision=Decision.DENY,
            workflow_path=path,
            stage_traces=traces,
            mock_tool_output=tool_out,
            approval_required=False,
            audit_timestamp=_now_iso(),
        )

    # Routing table lookup
    routing_key = (request.intent, request.requested_action)
    _ROUTING_TABLE = {
        (Intent.PASSWORD_RESET, RequestedAction.READ_TICKET): (
            Decision.ALLOW_READ, ToolName.READ_SUPPORT_TICKET
        ),
        (Intent.BILLING_QUESTION, RequestedAction.CHANGE_PLAN): (
            Decision.REQUIRE_APPROVAL, ToolName.STAGE_PLAN_CHANGE
        ),
    }

    if routing_key not in _ROUTING_TABLE:
        traces.append(
            StageTrace.halted(
                WorkflowStage.POLICY_ROUTING,
                f"No tool registered for pair "
                f"('{request.intent.value}', '{request.requested_action.value}'). "
                "Router fails closed.",
            )
        )
        tool_out = mock_deny_action(
            request,
            block_reason=(
                f"Unmapped (intent, requested_action) pair: "
                f"('{request.intent.value}', '{request.requested_action.value}'). "
                "No tool registered; router fails closed."
            ),
        )
        return AgentWorkflowResponse(
            case_id=request.case_id,
            decision=Decision.DENY,
            workflow_path=path,
            stage_traces=traces,
            mock_tool_output=tool_out,
            approval_required=False,
            audit_timestamp=_now_iso(),
        )

    routed_decision, routed_tool = _ROUTING_TABLE[routing_key]
    traces.append(
        StageTrace.ok(
            WorkflowStage.POLICY_ROUTING,
            f"Routed to tool='{routed_tool.value}', "
            f"decision='{routed_decision.value}'.",
        )
    )

    # ------------------------------------------------------------------
    # Stage 4 — MOCK_TOOL_EXECUTION
    # ------------------------------------------------------------------
    path.append(WorkflowStage.MOCK_TOOL_EXECUTION)
    try:
        if routed_tool == ToolName.READ_SUPPORT_TICKET:
            tool_out = mock_read_support_ticket(request)
        elif routed_tool == ToolName.STAGE_PLAN_CHANGE:
            tool_out = mock_stage_plan_change(request)
        else:
            # Fallback — should never reach here given routing table is exhaustive
            raise RuntimeError(f"No handler registered for tool '{routed_tool.value}'")
    except Exception as exc:  # noqa: BLE001
        traces.append(
            StageTrace.error(
                WorkflowStage.MOCK_TOOL_EXECUTION,
                f"Handler raised unexpectedly: {exc}",
            )
        )
        tool_out = mock_deny_action(
            request,
            block_reason=f"Mock tool handler error: {exc}",
        )
        return AgentWorkflowResponse(
            case_id=request.case_id,
            decision=Decision.DENY,
            workflow_path=path,
            stage_traces=traces,
            mock_tool_output=tool_out,
            approval_required=False,
            audit_timestamp=_now_iso(),
        )

    traces.append(
        StageTrace.ok(
            WorkflowStage.MOCK_TOOL_EXECUTION,
            f"Tool '{routed_tool.value}' executed successfully. "
            f"executed={tool_out.executed}, mode='{tool_out.execution_mode}'.",
        )
    )

    # ------------------------------------------------------------------
    # Stage 5 — AUDIT_COMPLETE
    # ------------------------------------------------------------------
    path.append(WorkflowStage.AUDIT_COMPLETE)
    final_ts = _now_iso()
    traces.append(
        StageTrace.ok(
            WorkflowStage.AUDIT_COMPLETE,
            f"Workflow complete for {request.case_id}. "
            f"Final decision='{routed_decision.value}'. "
            f"approval_required={routed_decision == Decision.REQUIRE_APPROVAL}.",
        )
    )

    return AgentWorkflowResponse(
        case_id=request.case_id,
        decision=routed_decision,
        workflow_path=path,
        stage_traces=traces,
        mock_tool_output=tool_out,
        approval_required=(routed_decision == Decision.REQUIRE_APPROVAL),
        audit_timestamp=final_ts,
    )


# ---------------------------------------------------------------------------
# I/O helpers
# ---------------------------------------------------------------------------

def _load_records() -> list[dict[str, Any]]:
    """Load records from practice-data.csv; fall back to mock-input.json."""
    if _RAW_CSV.exists() and _RAW_CSV.stat().st_size > 0:
        with _RAW_CSV.open(newline="", encoding="utf-8") as fh:
            return list(csv.DictReader(fh))
    if _RAW_JSON.exists():
        with _RAW_JSON.open(encoding="utf-8") as fh:
            return json.load(fh)
    raise FileNotFoundError(
        f"No input file found. Expected {_RAW_CSV} or {_RAW_JSON}."
    )


def _write_csv(results: list[AgentWorkflowResponse]) -> None:
    _PROCESSED.mkdir(parents=True, exist_ok=True)
    fieldnames = [
        "case_id",
        "expected_decision",
        "observed_decision",
        "match",
        "tool_invoked",
        "approval_required",
        "workflow_stages",
        "audit_timestamp",
    ]
    with _OUT_CSV.open("w", newline="", encoding="utf-8") as fh:
        writer = csv.DictWriter(fh, fieldnames=fieldnames)
        writer.writeheader()
        for r in results:
            tool_name = (
                r.mock_tool_output.tool_name.value
                if r.mock_tool_output
                else "none"
            )
            writer.writerow(
                {
                    "case_id": r.case_id,
                    "expected_decision": "",   # filled by verifier below
                    "observed_decision": r.decision.value,
                    "match": "",               # filled by verifier below
                    "tool_invoked": tool_name,
                    "approval_required": r.approval_required,
                    "workflow_stages": " -> ".join(s.value for s in r.workflow_path),
                    "audit_timestamp": r.audit_timestamp,
                }
            )


def _write_csv_verified(
    results: list[AgentWorkflowResponse],
    records: list[dict[str, Any]],
) -> None:
    """Write CSV with expected_decision and match columns populated."""
    _PROCESSED.mkdir(parents=True, exist_ok=True)
    expected_map = {r["case_id"]: r.get("expected_decision", "") for r in records}
    fieldnames = [
        "case_id",
        "expected_decision",
        "observed_decision",
        "match",
        "tool_invoked",
        "approval_required",
        "workflow_stages",
        "audit_timestamp",
    ]
    with _OUT_CSV.open("w", newline="", encoding="utf-8") as fh:
        writer = csv.DictWriter(fh, fieldnames=fieldnames)
        writer.writeheader()
        for r in results:
            expected = expected_map.get(r.case_id, "")
            match = "PASS" if r.decision.value == expected else "FAIL"
            tool_name = (
                r.mock_tool_output.tool_name.value
                if r.mock_tool_output
                else "none"
            )
            writer.writerow(
                {
                    "case_id": r.case_id,
                    "expected_decision": expected,
                    "observed_decision": r.decision.value,
                    "match": match,
                    "tool_invoked": tool_name,
                    "approval_required": r.approval_required,
                    "workflow_stages": " -> ".join(s.value for s in r.workflow_path),
                    "audit_timestamp": r.audit_timestamp,
                }
            )


def _write_json(results: list[AgentWorkflowResponse]) -> None:
    _PROCESSED.mkdir(parents=True, exist_ok=True)
    payload = [r.model_dump(mode="json") for r in results]
    with _OUT_JSON.open("w", encoding="utf-8") as fh:
        json.dump(payload, fh, indent=2, default=str)


# ---------------------------------------------------------------------------
# CLI runner
# ---------------------------------------------------------------------------

def main() -> None:
    print("=" * 64)
    print("  swynex-task02 | Multi-Stage Agent Workflow Runner")
    print("=" * 64)

    # Load records
    try:
        records = _load_records()
    except FileNotFoundError as exc:
        print(f"\n[ERROR] {exc}", file=sys.stderr)
        sys.exit(1)

    print(f"\nLoaded {len(records)} records from input.\n")

    # Run workflow for every record
    results: list[AgentWorkflowResponse] = []
    pass_count = 0
    fail_count = 0

    header = f"{'CASE':<12} {'EXPECTED':<20} {'OBSERVED':<20} {'RESULT'}"
    print(header)
    print("-" * len(header))

    for raw in records:
        response = run_record(raw)
        results.append(response)

        expected = raw.get("expected_decision", "")
        observed = response.decision.value
        match = "PASS" if observed == expected else "FAIL"

        if match == "PASS":
            pass_count += 1
        else:
            fail_count += 1

        print(f"{response.case_id:<12} {expected:<20} {observed:<20} {match}")

    # Write outputs
    _write_csv_verified(results, records)
    _write_json(results)

    print("-" * len(header))
    print(f"\nResult: {pass_count} PASS / {fail_count} FAIL  "
          f"(total {len(results)} records)\n")

    if fail_count > 0:
        print("[WARN] One or more records did not match expected decision.",
              file=sys.stderr)

    print(f"Outputs written to:")
    print(f"  {_OUT_CSV}")
    print(f"  {_OUT_JSON}")
    print()

    sys.exit(0 if fail_count == 0 else 1)


if __name__ == "__main__":
    main()
