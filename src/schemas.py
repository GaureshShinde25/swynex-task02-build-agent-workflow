"""
schemas.py
----------
Pydantic v2 models for the agent workflow.

Task 01 baseline models (preserved exactly from TOOL_CONTRACT.md / tool-contract-schema.json):
  - Intent, RequestedAction, Role, Decision, ToolName  — enum types
  - ValidationErrorDetail                              — per-field validation error
  - ToolRequest                                        — strict fail-closed input model
  - ToolDecisionResponse                               — per-record decision output

Task 02 workflow envelope models (new):
  - WorkflowStage    — ordered stage enum
  - StageTrace       — per-stage execution record
  - MockToolResult   — structured mock tool output
  - AgentWorkflowResponse — full workflow result for one record
"""

from __future__ import annotations

import re
from enum import Enum
from typing import Any
from datetime import datetime, timezone

from pydantic import BaseModel, field_validator, model_validator, ConfigDict


# ---------------------------------------------------------------------------
# Task 01 baseline enums (preserved exactly)
# ---------------------------------------------------------------------------

class Intent(str, Enum):
    """Allowed values for the intent field, derived from practice-data.csv."""
    PASSWORD_RESET = "password reset"
    BILLING_QUESTION = "billing question"
    UNKNOWN_REQUEST = "unknown request"


class RequestedAction(str, Enum):
    """Allowed values for the requested_action field, derived from practice-data.csv."""
    READ_TICKET = "read ticket"
    CHANGE_PLAN = "change plan"
    DELETE_ACCOUNT = "delete account"


class Role(str, Enum):
    """Allowed values for the role field, derived from practice-data.csv."""
    AGENT = "agent"
    OWNER = "owner"
    REQUESTER = "requester"


class Decision(str, Enum):
    """Allowed output decision values."""
    ALLOW_READ = "allow read"
    REQUIRE_APPROVAL = "require approval"
    DENY = "deny"


class ToolName(str, Enum):
    """Registered bounded tool names."""
    READ_SUPPORT_TICKET = "read_support_ticket"
    STAGE_PLAN_CHANGE = "stage_plan_change"
    DENY_ACTION = "deny_action"


# ---------------------------------------------------------------------------
# Task 01 baseline models (preserved exactly)
# ---------------------------------------------------------------------------

class ValidationErrorDetail(BaseModel):
    """Structured log entry emitted whenever a ToolRequest fails validation.
    Captured in ToolDecisionResponse.validation_errors."""

    field: str
    received: str
    expected: str
    rule: str


_CASE_ID_RE = re.compile(r"^CASE-\d{4,}$")


class ToolRequest(BaseModel):
    """Strict input model for all bounded tool requests.

    All four runtime fields are required. Any missing, None, empty, or
    whitespace-only value raises a ValidationError immediately — the router
    never proceeds to tool execution with an incomplete request.
    """

    model_config = ConfigDict(str_strip_whitespace=False)

    case_id: str
    intent: Intent
    requested_action: RequestedAction
    role: Role
    expected_decision: Decision | None = None

    @field_validator("case_id")
    @classmethod
    def validate_case_id(cls, v: str) -> str:
        if not v or not v.strip():
            raise ValueError("case_id must not be empty or whitespace-only")
        if not _CASE_ID_RE.match(v.strip()):
            raise ValueError(
                f"case_id '{v}' does not match required pattern CASE-\\d{{4,}}"
            )
        return v.strip()

    @field_validator("intent", "requested_action", "role", mode="before")
    @classmethod
    def reject_blank(cls, v: Any) -> Any:
        """Reject None, empty strings, and whitespace-only strings before enum coercion."""
        if v is None:
            raise ValueError("Field must not be None")
        if isinstance(v, str) and not v.strip():
            raise ValueError("Field must not be empty or whitespace-only")
        return v


class ToolDecisionResponse(BaseModel):
    """Structured output returned by every bounded tool invocation (or denial).

    Captures the full audit trail: decision, tool invoked, approval requirement,
    human-readable reason, and an ISO-8601 UTC timestamp.
    """

    case_id: str
    decision: Decision
    tool_invoked: ToolName
    approval_required: bool
    reason: str
    audit_timestamp: str
    validation_errors: list[ValidationErrorDetail] = []
    metadata: dict[str, str] = {}


# ---------------------------------------------------------------------------
# Task 02 workflow envelope models (new)
# ---------------------------------------------------------------------------

class WorkflowStage(str, Enum):
    """Ordered stages of the multi-stage agent workflow."""
    INTAKE = "intake"
    SCHEMA_VALIDATION = "schema_validation"
    POLICY_ROUTING = "policy_routing"
    MOCK_TOOL_EXECUTION = "mock_tool_execution"
    AUDIT_COMPLETE = "audit_complete"


class StageTrace(BaseModel):
    """Record of a single stage's execution within the workflow."""

    stage: WorkflowStage
    status: str          # "ok" | "halted" | "error"
    detail: str          # Human-readable description of what happened
    timestamp: str       # ISO-8601 UTC timestamp

    @staticmethod
    def now_iso() -> str:
        return datetime.now(timezone.utc).isoformat(timespec="seconds")

    @classmethod
    def ok(cls, stage: WorkflowStage, detail: str) -> "StageTrace":
        return cls(stage=stage, status="ok", detail=detail, timestamp=cls.now_iso())

    @classmethod
    def halted(cls, stage: WorkflowStage, detail: str) -> "StageTrace":
        return cls(stage=stage, status="halted", detail=detail, timestamp=cls.now_iso())

    @classmethod
    def error(cls, stage: WorkflowStage, detail: str) -> "StageTrace":
        return cls(stage=stage, status="error", detail=detail, timestamp=cls.now_iso())


class MockToolResult(BaseModel):
    """Structured output returned by a mock tool handler."""

    tool_name: ToolName
    execution_mode: str          # "read_only" | "approval_staged" | "denied"
    executed: bool               # True only when the action was actually performed
    simulated_payload: dict[str, Any]
    summary: str


class AgentWorkflowResponse(BaseModel):
    """Complete result of running one record through the five-stage workflow."""

    case_id: str
    decision: Decision
    workflow_path: list[WorkflowStage]
    stage_traces: list[StageTrace]
    mock_tool_output: MockToolResult | None
    approval_required: bool
    validation_errors: list[ValidationErrorDetail] = []
    audit_timestamp: str
