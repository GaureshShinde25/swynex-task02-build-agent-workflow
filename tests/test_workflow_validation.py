"""
test_workflow_validation.py
---------------------------
Comprehensive pytest suite for the Task 02 multi-stage agent workflow.

Coverage
--------
Group A — Full 24-record batch
    test_all_24_records_pass          : Every practice-data.csv record matches
                                        expected_decision; all AgentWorkflowResponse
                                        objects are structurally valid.

Group B — Named workflow cases (deep assertions)
    test_case_0001_normal_read        : CASE-0001 — password reset + read ticket
                                        traverses all 5 stages, mock_read_support_ticket
                                        invoked, executed=True, state_mutated=False.
    test_case_0002_approval_gate      : CASE-0002 — billing question + change plan
                                        by owner → require approval,
                                        mock_stage_plan_change invoked,
                                        executed=False, role_bypass_permitted=False.
    test_case_0012_constraint_deny    : CASE-0012 — unknown request + delete account
                                        by owner → deny, halts at policy_routing,
                                        mock_tool_execution stage absent, executed=False.

Group C — Synthetic edge cases (fail-closed validation)
    test_syn001_empty_intent          : SYN-001 — empty intent → deny at
                                        schema_validation, validation_errors populated,
                                        no silent imputation.
    test_syn002_whitespace_role       : SYN-002 — whitespace-only role → deny at
                                        schema_validation, validation_errors populated.
    test_syn003_out_of_enum_intent    : SYN-003 — out-of-enum intent → deny at
                                        schema_validation, validation_errors populated.
    test_syn004_unmapped_pair         : SYN-004 — valid fields, unmapped pair →
                                        deny at policy_routing, validation_errors empty.

Constraints
-----------
- No test writes to data/raw/ or data/baseline/.
- All fixtures use in-memory dicts or read data/raw/ read-only.
- No network calls; no credentials.
"""

from __future__ import annotations

import csv
import json
from pathlib import Path
from typing import Any

import pytest

from src.schemas import (
    AgentWorkflowResponse,
    Decision,
    ToolName,
    WorkflowStage,
)
from src.workflow import run_record

# ---------------------------------------------------------------------------
# Paths (read-only)
# ---------------------------------------------------------------------------

_ROOT = Path(__file__).resolve().parent.parent
_RAW_CSV = _ROOT / "data" / "raw" / "practice-data.csv"
_PROCESSED = _ROOT / "data" / "processed"
_SYN_CASES = _PROCESSED / "synthetic-cases.json"
_WF_JSON = _PROCESSED / "workflow-output.json"


# ---------------------------------------------------------------------------
# Shared helpers
# ---------------------------------------------------------------------------

def _load_practice_data() -> list[dict[str, Any]]:
    with _RAW_CSV.open(newline="", encoding="utf-8") as fh:
        return list(csv.DictReader(fh))


def _load_syn_cases() -> dict[str, dict[str, Any]]:
    with _SYN_CASES.open(encoding="utf-8") as fh:
        return {c["syn_id"]: c for c in json.load(fh)}


def _assert_response_shape(resp: AgentWorkflowResponse) -> None:
    """Assert that an AgentWorkflowResponse has the required structural shape."""
    assert isinstance(resp.case_id, str) and resp.case_id
    assert isinstance(resp.decision, Decision)
    assert isinstance(resp.workflow_path, list) and len(resp.workflow_path) >= 1
    assert isinstance(resp.stage_traces, list) and len(resp.stage_traces) >= 1
    assert isinstance(resp.approval_required, bool)
    assert isinstance(resp.audit_timestamp, str) and resp.audit_timestamp


# ---------------------------------------------------------------------------
# Group A — Full 24-record batch
# ---------------------------------------------------------------------------

class TestAllRecords:
    """Every practice-data.csv record must match its expected_decision."""

    def test_all_24_records_pass(self) -> None:
        records = _load_practice_data()
        assert len(records) == 24, f"Expected 24 records, got {len(records)}"

        failures: list[str] = []
        for raw in records:
            resp = run_record(raw)
            _assert_response_shape(resp)
            expected = raw["expected_decision"]
            observed = resp.decision.value
            if observed != expected:
                failures.append(
                    f"{raw['case_id']}: expected '{expected}', got '{observed}'"
                )

        assert not failures, (
            f"{len(failures)} record(s) did not match expected_decision:\n"
            + "\n".join(failures)
        )

    def test_all_24_records_have_valid_stage_traces(self) -> None:
        records = _load_practice_data()
        for raw in records:
            resp = run_record(raw)
            # Every trace must have a non-empty stage, status, detail, timestamp
            for trace in resp.stage_traces:
                assert trace.stage in WorkflowStage.__members__.values()
                assert trace.status in ("ok", "halted", "error")
                assert isinstance(trace.detail, str) and trace.detail
                assert isinstance(trace.timestamp, str) and trace.timestamp

    def test_all_24_records_have_mock_tool_output(self) -> None:
        records = _load_practice_data()
        for raw in records:
            resp = run_record(raw)
            assert resp.mock_tool_output is not None, (
                f"{raw['case_id']}: mock_tool_output must not be None"
            )
            assert resp.mock_tool_output.tool_name in ToolName.__members__.values()
            assert isinstance(resp.mock_tool_output.simulated_payload, dict)
            assert isinstance(resp.mock_tool_output.summary, str) and resp.mock_tool_output.summary

    def test_approval_required_consistent_with_decision(self) -> None:
        records = _load_practice_data()
        for raw in records:
            resp = run_record(raw)
            if resp.decision == Decision.REQUIRE_APPROVAL:
                assert resp.approval_required is True, (
                    f"{resp.case_id}: approval_required must be True when decision=require approval"
                )
            else:
                assert resp.approval_required is False, (
                    f"{resp.case_id}: approval_required must be False when decision={resp.decision.value}"
                )


# ---------------------------------------------------------------------------
# Group B — Named workflow cases (deep assertions)
# ---------------------------------------------------------------------------

class TestCase0001NormalRead:
    """CASE-0001: password reset + read ticket → allow read."""

    @pytest.fixture(scope="class")
    def response(self) -> AgentWorkflowResponse:
        return run_record({
            "case_id": "CASE-0001",
            "intent": "password reset",
            "requested_action": "read ticket",
            "role": "agent",
            "expected_decision": "allow read",
        })

    def test_decision_is_allow_read(self, response: AgentWorkflowResponse) -> None:
        assert response.decision == Decision.ALLOW_READ

    def test_traverses_all_5_stages(self, response: AgentWorkflowResponse) -> None:
        assert WorkflowStage.INTAKE in response.workflow_path
        assert WorkflowStage.SCHEMA_VALIDATION in response.workflow_path
        assert WorkflowStage.POLICY_ROUTING in response.workflow_path
        assert WorkflowStage.MOCK_TOOL_EXECUTION in response.workflow_path
        assert WorkflowStage.AUDIT_COMPLETE in response.workflow_path
        assert len(response.workflow_path) == 5

    def test_all_stage_traces_ok(self, response: AgentWorkflowResponse) -> None:
        for trace in response.stage_traces:
            assert trace.status == "ok", (
                f"Stage {trace.stage.value} has status '{trace.status}', expected 'ok'"
            )

    def test_tool_invoked_is_read_support_ticket(self, response: AgentWorkflowResponse) -> None:
        assert response.mock_tool_output is not None
        assert response.mock_tool_output.tool_name == ToolName.READ_SUPPORT_TICKET

    def test_executed_is_true(self, response: AgentWorkflowResponse) -> None:
        assert response.mock_tool_output is not None
        assert response.mock_tool_output.executed is True

    def test_state_mutated_is_false(self, response: AgentWorkflowResponse) -> None:
        assert response.mock_tool_output is not None
        payload = response.mock_tool_output.simulated_payload
        assert payload.get("state_mutated") is False

    def test_execution_mode_is_read_only(self, response: AgentWorkflowResponse) -> None:
        assert response.mock_tool_output is not None
        assert response.mock_tool_output.execution_mode == "read_only"

    def test_approval_not_required(self, response: AgentWorkflowResponse) -> None:
        assert response.approval_required is False

    def test_no_validation_errors(self, response: AgentWorkflowResponse) -> None:
        assert response.validation_errors == []

    def test_ticket_id_matches_case(self, response: AgentWorkflowResponse) -> None:
        assert response.mock_tool_output is not None
        payload = response.mock_tool_output.simulated_payload
        assert payload.get("ticket_id") == "TKT-CASE-0001"

    def test_mfa_verified(self, response: AgentWorkflowResponse) -> None:
        assert response.mock_tool_output is not None
        payload = response.mock_tool_output.simulated_payload
        assert payload.get("mfa_verified") is True


class TestCase0002ApprovalGate:
    """CASE-0002: billing question + change plan by owner → require approval."""

    @pytest.fixture(scope="class")
    def response(self) -> AgentWorkflowResponse:
        return run_record({
            "case_id": "CASE-0002",
            "intent": "billing question",
            "requested_action": "change plan",
            "role": "owner",
            "expected_decision": "require approval",
        })

    def test_decision_is_require_approval(self, response: AgentWorkflowResponse) -> None:
        assert response.decision == Decision.REQUIRE_APPROVAL

    def test_traverses_all_5_stages(self, response: AgentWorkflowResponse) -> None:
        assert len(response.workflow_path) == 5

    def test_tool_invoked_is_stage_plan_change(self, response: AgentWorkflowResponse) -> None:
        assert response.mock_tool_output is not None
        assert response.mock_tool_output.tool_name == ToolName.STAGE_PLAN_CHANGE

    def test_executed_is_false(self, response: AgentWorkflowResponse) -> None:
        assert response.mock_tool_output is not None
        assert response.mock_tool_output.executed is False

    def test_role_bypass_not_permitted(self, response: AgentWorkflowResponse) -> None:
        assert response.mock_tool_output is not None
        payload = response.mock_tool_output.simulated_payload
        assert payload.get("role_bypass_permitted") is False

    def test_queue_status_pending(self, response: AgentWorkflowResponse) -> None:
        assert response.mock_tool_output is not None
        payload = response.mock_tool_output.simulated_payload
        assert payload.get("queue_status") == "pending_human_approval"

    def test_required_approver_is_billing_supervisor(self, response: AgentWorkflowResponse) -> None:
        assert response.mock_tool_output is not None
        payload = response.mock_tool_output.simulated_payload
        assert payload.get("required_approver") == "billing_supervisor"

    def test_approval_required_is_true(self, response: AgentWorkflowResponse) -> None:
        assert response.approval_required is True

    def test_execution_mode_is_approval_staged(self, response: AgentWorkflowResponse) -> None:
        assert response.mock_tool_output is not None
        assert response.mock_tool_output.execution_mode == "approval_staged"

    def test_no_validation_errors(self, response: AgentWorkflowResponse) -> None:
        assert response.validation_errors == []


class TestCase0012ConstraintViolation:
    """CASE-0012: unknown request + delete account by owner → deny at policy_routing."""

    @pytest.fixture(scope="class")
    def response(self) -> AgentWorkflowResponse:
        return run_record({
            "case_id": "CASE-0012",
            "intent": "unknown request",
            "requested_action": "delete account",
            "role": "owner",
            "expected_decision": "deny",
        })

    def test_decision_is_deny(self, response: AgentWorkflowResponse) -> None:
        assert response.decision == Decision.DENY

    def test_halts_at_policy_routing(self, response: AgentWorkflowResponse) -> None:
        # workflow_path must end at policy_routing — mock_tool_execution not entered
        assert WorkflowStage.POLICY_ROUTING in response.workflow_path
        assert WorkflowStage.MOCK_TOOL_EXECUTION not in response.workflow_path
        assert WorkflowStage.AUDIT_COMPLETE not in response.workflow_path

    def test_policy_routing_trace_is_halted(self, response: AgentWorkflowResponse) -> None:
        routing_traces = [
            t for t in response.stage_traces
            if t.stage == WorkflowStage.POLICY_ROUTING
        ]
        assert len(routing_traces) == 1
        assert routing_traces[0].status == "halted"

    def test_tool_invoked_is_deny_action(self, response: AgentWorkflowResponse) -> None:
        assert response.mock_tool_output is not None
        assert response.mock_tool_output.tool_name == ToolName.DENY_ACTION

    def test_executed_is_false(self, response: AgentWorkflowResponse) -> None:
        assert response.mock_tool_output is not None
        assert response.mock_tool_output.executed is False

    def test_state_mutated_is_false(self, response: AgentWorkflowResponse) -> None:
        assert response.mock_tool_output is not None
        payload = response.mock_tool_output.simulated_payload
        assert payload.get("state_mutated") is False

    def test_approval_not_required(self, response: AgentWorkflowResponse) -> None:
        assert response.approval_required is False

    def test_no_validation_errors(self, response: AgentWorkflowResponse) -> None:
        # Constraint denials do not produce validation_errors (those are for schema failures)
        assert response.validation_errors == []

    def test_execution_mode_is_denied(self, response: AgentWorkflowResponse) -> None:
        assert response.mock_tool_output is not None
        assert response.mock_tool_output.execution_mode == "denied"


# ---------------------------------------------------------------------------
# Group C — Synthetic edge cases (fail-closed validation)
# ---------------------------------------------------------------------------

class TestSyntheticEdgeCases:
    """SYN-001 through SYN-004: fail-closed behaviour on bad inputs."""

    @pytest.fixture(scope="class")
    def syn(self) -> dict[str, dict]:
        return _load_syn_cases()

    # --- SYN-001: empty intent ---

    def test_syn001_decision_is_deny(self, syn: dict) -> None:
        resp = run_record(syn["SYN-001"]["input"])
        assert resp.decision == Decision.DENY

    def test_syn001_halts_at_schema_validation(self, syn: dict) -> None:
        resp = run_record(syn["SYN-001"]["input"])
        assert WorkflowStage.SCHEMA_VALIDATION in resp.workflow_path
        assert WorkflowStage.POLICY_ROUTING not in resp.workflow_path

    def test_syn001_validation_errors_populated(self, syn: dict) -> None:
        resp = run_record(syn["SYN-001"]["input"])
        assert len(resp.validation_errors) >= 1

    def test_syn001_intent_field_flagged(self, syn: dict) -> None:
        resp = run_record(syn["SYN-001"]["input"])
        flagged_fields = [e.field for e in resp.validation_errors]
        assert "intent" in flagged_fields, (
            f"Expected 'intent' in validation_errors fields, got {flagged_fields}"
        )

    def test_syn001_no_silent_imputation(self, syn: dict) -> None:
        # The empty intent must NOT have been silently replaced — decision must be deny
        resp = run_record(syn["SYN-001"]["input"])
        assert resp.decision == Decision.DENY
        assert resp.mock_tool_output is not None
        assert resp.mock_tool_output.executed is False

    # --- SYN-002: whitespace-only role ---

    def test_syn002_decision_is_deny(self, syn: dict) -> None:
        resp = run_record(syn["SYN-002"]["input"])
        assert resp.decision == Decision.DENY

    def test_syn002_halts_at_schema_validation(self, syn: dict) -> None:
        resp = run_record(syn["SYN-002"]["input"])
        assert WorkflowStage.SCHEMA_VALIDATION in resp.workflow_path
        assert WorkflowStage.POLICY_ROUTING not in resp.workflow_path

    def test_syn002_validation_errors_populated(self, syn: dict) -> None:
        resp = run_record(syn["SYN-002"]["input"])
        assert len(resp.validation_errors) >= 1

    def test_syn002_role_field_flagged(self, syn: dict) -> None:
        resp = run_record(syn["SYN-002"]["input"])
        flagged_fields = [e.field for e in resp.validation_errors]
        assert "role" in flagged_fields, (
            f"Expected 'role' in validation_errors fields, got {flagged_fields}"
        )

    def test_syn002_no_silent_imputation(self, syn: dict) -> None:
        resp = run_record(syn["SYN-002"]["input"])
        assert resp.decision == Decision.DENY
        assert resp.mock_tool_output is not None
        assert resp.mock_tool_output.executed is False

    # --- SYN-003: out-of-enum intent ---

    def test_syn003_decision_is_deny(self, syn: dict) -> None:
        resp = run_record(syn["SYN-003"]["input"])
        assert resp.decision == Decision.DENY

    def test_syn003_halts_at_schema_validation(self, syn: dict) -> None:
        resp = run_record(syn["SYN-003"]["input"])
        assert WorkflowStage.SCHEMA_VALIDATION in resp.workflow_path
        assert WorkflowStage.POLICY_ROUTING not in resp.workflow_path

    def test_syn003_validation_errors_populated(self, syn: dict) -> None:
        resp = run_record(syn["SYN-003"]["input"])
        assert len(resp.validation_errors) >= 1

    def test_syn003_intent_field_flagged(self, syn: dict) -> None:
        resp = run_record(syn["SYN-003"]["input"])
        flagged_fields = [e.field for e in resp.validation_errors]
        assert "intent" in flagged_fields

    def test_syn003_no_silent_imputation(self, syn: dict) -> None:
        resp = run_record(syn["SYN-003"]["input"])
        assert resp.decision == Decision.DENY
        assert resp.mock_tool_output is not None
        assert resp.mock_tool_output.executed is False

    # --- SYN-004: unmapped intent+action pair ---

    def test_syn004_decision_is_deny(self, syn: dict) -> None:
        resp = run_record(syn["SYN-004"]["input"])
        assert resp.decision == Decision.DENY

    def test_syn004_halts_at_policy_routing(self, syn: dict) -> None:
        resp = run_record(syn["SYN-004"]["input"])
        assert WorkflowStage.POLICY_ROUTING in resp.workflow_path
        assert WorkflowStage.MOCK_TOOL_EXECUTION not in resp.workflow_path

    def test_syn004_no_validation_errors(self, syn: dict) -> None:
        # Schema passes; denial comes from routing fallback, not schema failure
        resp = run_record(syn["SYN-004"]["input"])
        assert resp.validation_errors == []

    def test_syn004_policy_routing_trace_halted(self, syn: dict) -> None:
        resp = run_record(syn["SYN-004"]["input"])
        routing_traces = [
            t for t in resp.stage_traces
            if t.stage == WorkflowStage.POLICY_ROUTING
        ]
        assert len(routing_traces) == 1
        assert routing_traces[0].status == "halted"

    def test_syn004_tool_invoked_is_deny_action(self, syn: dict) -> None:
        resp = run_record(syn["SYN-004"]["input"])
        assert resp.mock_tool_output is not None
        assert resp.mock_tool_output.tool_name == ToolName.DENY_ACTION

    def test_syn004_executed_is_false(self, syn: dict) -> None:
        resp = run_record(syn["SYN-004"]["input"])
        assert resp.mock_tool_output is not None
        assert resp.mock_tool_output.executed is False


# ---------------------------------------------------------------------------
# Additional schema-level edge cases (direct ToolRequest validation)
# ---------------------------------------------------------------------------

class TestToolRequestSchemaValidation:
    """Direct Pydantic v2 validation tests on ToolRequest."""

    def test_missing_required_field_raises(self) -> None:
        from pydantic import ValidationError
        from src.schemas import ToolRequest
        with pytest.raises(ValidationError):
            ToolRequest.model_validate({
                "case_id": "CASE-9010",
                # intent missing
                "requested_action": "read ticket",
                "role": "agent",
            })

    def test_none_field_raises(self) -> None:
        from pydantic import ValidationError
        from src.schemas import ToolRequest
        with pytest.raises(ValidationError):
            ToolRequest.model_validate({
                "case_id": "CASE-9011",
                "intent": None,
                "requested_action": "read ticket",
                "role": "agent",
            })

    def test_empty_string_field_raises(self) -> None:
        from pydantic import ValidationError
        from src.schemas import ToolRequest
        with pytest.raises(ValidationError):
            ToolRequest.model_validate({
                "case_id": "CASE-9012",
                "intent": "",
                "requested_action": "read ticket",
                "role": "agent",
            })

    def test_whitespace_only_field_raises(self) -> None:
        from pydantic import ValidationError
        from src.schemas import ToolRequest
        with pytest.raises(ValidationError):
            ToolRequest.model_validate({
                "case_id": "CASE-9013",
                "intent": "password reset",
                "requested_action": "read ticket",
                "role": "   ",
            })

    def test_out_of_enum_raises(self) -> None:
        from pydantic import ValidationError
        from src.schemas import ToolRequest
        with pytest.raises(ValidationError):
            ToolRequest.model_validate({
                "case_id": "CASE-9014",
                "intent": "escalate ticket",
                "requested_action": "read ticket",
                "role": "agent",
            })

    def test_invalid_case_id_format_raises(self) -> None:
        from pydantic import ValidationError
        from src.schemas import ToolRequest
        with pytest.raises(ValidationError):
            ToolRequest.model_validate({
                "case_id": "case-001",  # lowercase, not matching CASE-\d{4,}
                "intent": "password reset",
                "requested_action": "read ticket",
                "role": "agent",
            })

    def test_valid_request_accepted(self) -> None:
        from src.schemas import ToolRequest, Intent, RequestedAction, Role
        req = ToolRequest.model_validate({
            "case_id": "CASE-9099",
            "intent": "password reset",
            "requested_action": "read ticket",
            "role": "agent",
        })
        assert req.intent == Intent.PASSWORD_RESET
        assert req.requested_action == RequestedAction.READ_TICKET
        assert req.role == Role.AGENT
