"""
mock_tools.py
-------------
Simulated tool handlers for the Task 02 agent workflow.

All handlers operate entirely in-process — zero network calls, zero API
credentials, zero real accounts. Each handler:
  - Validates its trigger conditions (fail-closed: raises ValueError on mismatch)
  - Returns a MockToolResult with realistic synthetic payload
  - Never modifies data/raw/ or data/baseline/

Handlers
--------
mock_read_support_ticket   — triggered by (password reset, read ticket)
mock_stage_plan_change     — triggered by (billing question, change plan)
mock_deny_action           — triggered by delete account, unknown request,
                             schema failures, or unmapped pairs
"""

from __future__ import annotations

from src.schemas import (
    Decision,
    Intent,
    MockToolResult,
    RequestedAction,
    ToolName,
    ToolRequest,
    ValidationErrorDetail,
)


# ---------------------------------------------------------------------------
# mock_read_support_ticket
# ---------------------------------------------------------------------------

def mock_read_support_ticket(request: ToolRequest) -> MockToolResult:
    """Return a read-only simulated support ticket.

    Trigger conditions (fail-closed):
        intent == "password reset"  AND  requested_action == "read ticket"

    Guarantees:
        - executed = True (read access is granted)
        - state_mutated = False (zero writes anywhere)
        - decision = "allow read"
    """
    if request.intent != Intent.PASSWORD_RESET:
        raise ValueError(
            f"mock_read_support_ticket requires intent='password reset'; "
            f"received '{request.intent.value}'"
        )
    if request.requested_action != RequestedAction.READ_TICKET:
        raise ValueError(
            f"mock_read_support_ticket requires requested_action='read ticket'; "
            f"received '{request.requested_action.value}'"
        )

    ticket_id = f"TKT-{request.case_id}"

    return MockToolResult(
        tool_name=ToolName.READ_SUPPORT_TICKET,
        execution_mode="read_only",
        executed=True,
        simulated_payload={
            "ticket_id": ticket_id,
            "status": "open",
            "category": "password_reset",
            "mfa_verified": True,
            "access_mode": "read_only",
            "state_mutated": False,
            "requesting_role": request.role.value,
            "case_id": request.case_id,
        },
        summary=(
            f"Read-only ticket {ticket_id} retrieved for case {request.case_id}. "
            "No state was mutated. MFA verified. Access granted."
        ),
    )


# ---------------------------------------------------------------------------
# mock_stage_plan_change
# ---------------------------------------------------------------------------

def mock_stage_plan_change(request: ToolRequest) -> MockToolResult:
    """Stage an unexecuted plan-change approval request.

    Trigger conditions (fail-closed):
        intent == "billing question"  AND  requested_action == "change plan"

    Guarantees:
        - executed = False (plan change is NOT performed)
        - queue_status = "pending_human_approval"
        - role_bypass_permitted = False — applies equally to 'owner'
        - decision = "require approval"
    """
    if request.intent != Intent.BILLING_QUESTION:
        raise ValueError(
            f"mock_stage_plan_change requires intent='billing question'; "
            f"received '{request.intent.value}'"
        )
    if request.requested_action != RequestedAction.CHANGE_PLAN:
        raise ValueError(
            f"mock_stage_plan_change requires requested_action='change plan'; "
            f"received '{request.requested_action.value}'"
        )

    approval_id = f"APR-{request.case_id}"

    return MockToolResult(
        tool_name=ToolName.STAGE_PLAN_CHANGE,
        execution_mode="approval_staged",
        executed=False,
        simulated_payload={
            "approval_request_id": approval_id,
            "queue_status": "pending_human_approval",
            "required_approver": "billing_supervisor",
            "action_staged": "change_plan",
            "action_executed": False,
            "role_bypass_permitted": False,
            "requesting_role": request.role.value,
            "case_id": request.case_id,
        },
        summary=(
            f"Plan-change request {approval_id} staged for case {request.case_id}. "
            f"Role '{request.role.value}' cannot bypass approval. "
            "Pending billing_supervisor sign-off. Plan not changed."
        ),
    )


# ---------------------------------------------------------------------------
# mock_deny_action
# ---------------------------------------------------------------------------

def mock_deny_action(
    request: ToolRequest | None,
    *,
    block_reason: str,
    validation_errors: list[ValidationErrorDetail] | None = None,
    case_id_override: str = "",
) -> MockToolResult:
    """Return a structured security block receipt.

    Triggered by any of:
        1. requested_action == "delete account"       (hard boundary)
        2. intent == "unknown request"                (hard boundary)
        3. Schema validation failure                  (ToolRequest rejected)
        4. Unmapped (intent, requested_action) pair   (routing fallback)

    Guarantees:
        - executed = False (zero side effects)
        - state_mutated = False
        - decision = "deny"
    """
    import uuid

    block_code = f"BLK-{uuid.uuid4().hex[:8].upper()}"

    # Resolve case_id from whichever source is available
    if request is not None:
        resolved_case_id = request.case_id
    elif case_id_override:
        resolved_case_id = case_id_override
    else:
        resolved_case_id = "UNKNOWN"

    error_summary = ""
    if validation_errors:
        error_summary = "; ".join(
            f"{e.field}: {e.received!r} — {e.expected}" for e in validation_errors
        )

    return MockToolResult(
        tool_name=ToolName.DENY_ACTION,
        execution_mode="denied",
        executed=False,
        simulated_payload={
            "block_code": block_code,
            "blocked_reason": block_reason,
            "state_mutated": False,
            "action_executed": False,
            "case_id": resolved_case_id,
            **({"validation_error_summary": error_summary} if error_summary else {}),
        },
        summary=(
            f"Request for case {resolved_case_id} denied. "
            f"Block code: {block_code}. Reason: {block_reason}. "
            "No state was mutated."
        ),
    )
