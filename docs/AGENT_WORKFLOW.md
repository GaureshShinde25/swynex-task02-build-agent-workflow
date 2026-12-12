# Agent Workflow — Technical Reference

_Last updated: Phase 3 implementation complete. All 24 records: 24 PASS / 0 FAIL._

---

## Overview

This document is the authoritative design reference for the Task 02 multi-stage
agent workflow implemented in `src/workflow.py`. The workflow extends the Task 01
bounded-tool policy pipeline with a five-stage envelope, structured mock tool
outputs, and full audit traces — all running in a local sandbox with zero
external API calls, credentials, or real accounts.

**Key properties:**

| Property | Value |
|---|---|
| Input records | 24 (from `data/raw/practice-data.csv`) |
| Workflow stages | 5 (intake → schema_validation → policy_routing → mock_tool_execution → audit_complete) |
| Error policy | Fail-closed — halts immediately on any invalid input, never imputes defaults |
| State mutation | None — read-only on `data/raw/` and `data/baseline/` |
| External calls | Zero — fully in-process |
| Verified result | 24 PASS / 0 FAIL |

---

## Task 01 Baseline Continuity

The Task 01 `TOOL_CONTRACT.md` and `tool-contract-schema.json` (stored in
`data/baseline/`) define the authoritative input/output contract. Task 02
preserves every constraint from that contract and adds only the workflow
envelope around it.

### Preserved constraints

| Constraint | Task 01 Source | Task 02 Implementation |
|---|---|---|
| `ToolRequest` Pydantic v2 strict validation | `tool-contract-schema.json` | `src/schemas.py → ToolRequest` — identical |
| All enum values (`Intent`, `RequestedAction`, `Role`, `Decision`) | `tool-contract-schema.json` | Preserved verbatim |
| Three-stage policy pipeline | `TOOL_CONTRACT.md` § Three-Stage Pipeline | Mapped to stages 2–4 of the 5-stage workflow |
| `delete account` hard-boundary deny (all roles) | `TOOL_CONTRACT.md` § deny_action Trigger 1 | Stage 3 hard boundary → `mock_deny_action` |
| `unknown request` hard-boundary deny | `TOOL_CONTRACT.md` § deny_action Trigger 2 | Stage 3 hard boundary → `mock_deny_action` |
| `change plan` requires approval even for `owner` | `TOOL_CONTRACT.md` § stage_plan_change Guarantees | `role_bypass_permitted: False` in mock payload |
| Zero state mutation on `read ticket` | `TOOL_CONTRACT.md` § read_support_ticket Guarantees | `state_mutated: False` in mock payload |
| Fail-closed schema validation failure → deny | `TOOL_CONTRACT.md` § Error Handling | Stage 2 halt → `mock_deny_action` with `validation_errors` |
| Local sandbox only | `TOOL_CONTRACT.md` § Core Principles | Zero external calls anywhere |

### New additions in Task 02

| Addition | Location | Purpose |
|---|---|---|
| `WorkflowStage` enum | `src/schemas.py` | Names the five ordered stages |
| `StageTrace` model | `src/schemas.py` | Per-stage execution record with status + timestamp |
| `MockToolResult` model | `src/schemas.py` | Structured mock tool output with payload |
| `AgentWorkflowResponse` model | `src/schemas.py` | Full workflow result envelope for one record |
| Five-stage engine | `src/workflow.py` | Orchestrates all stages with fail-closed halting |
| CLI runner | `src/workflow.py → main()` | Processes all 24 records, writes CSV + JSON outputs |

---

## Workflow Architecture & State Transitions

### ASCII State Flow Diagram

```
Raw input dict
      │
      ▼
┌─────────────────────────────────────────────────────┐
│  Stage 1: INTAKE                                    │
│  Parse and normalise the raw input dict.            │
│  Halt if input is not a non-empty dict.             │
└──────────────────────────┬──────────────────────────┘
                           │ valid dict
                           ▼
┌─────────────────────────────────────────────────────┐
│  Stage 2: SCHEMA_VALIDATION                         │
│  Validate via ToolRequest (Pydantic v2).            │
│  Reject: None, empty, whitespace-only,              │
│          out-of-enum, missing required field,       │
│          case_id format mismatch.                   │
│  On failure → mock_deny_action(validation_errors)   │
└──────────────────────────┬──────────────────────────┘
                           │ ToolRequest valid
                           ▼
┌─────────────────────────────────────────────────────┐
│  Stage 3: POLICY_ROUTING                            │
│                                                     │
│  Hard boundary 1 (evaluated first):                 │
│    requested_action == "delete account"             │
│    → deny  (all roles, no bypass)                   │
│                                                     │
│  Hard boundary 2:                                   │
│    intent == "unknown request"                      │
│    → deny  (all roles, no bypass)                   │
│                                                     │
│  Routing table lookup (intent, requested_action):   │
│    password reset  + read ticket  → allow read      │
│    billing question + change plan → require approval│
│    no match                       → deny (fallback) │
└──────────────────────────┬──────────────────────────┘
                           │ tool selected
                           ▼
┌─────────────────────────────────────────────────────┐
│  Stage 4: MOCK_TOOL_EXECUTION                       │
│  Invoke the registered mock handler in-process.     │
│    read_support_ticket  → MockToolResult(executed=T)│
│    stage_plan_change    → MockToolResult(executed=F)│
│    deny_action          → MockToolResult(executed=F)│
│  On handler error → deny + error StageTrace         │
└──────────────────────────┬──────────────────────────┘
                           │ handler returns
                           ▼
┌─────────────────────────────────────────────────────┐
│  Stage 5: AUDIT_COMPLETE                            │
│  Seal AgentWorkflowResponse with final timestamp.   │
│  Return to caller / CLI runner.                     │
└─────────────────────────────────────────────────────┘
```

### Stage Status Values

| Status | Meaning |
|---|---|
| `ok` | Stage completed normally; execution continues |
| `halted` | Fail-closed halt triggered; no further stages run |
| `error` | Unexpected handler exception; fail-closed deny returned |

### State Model

Each stage produces a new `StageTrace` appended to `AgentWorkflowResponse.stage_traces`.
No stage mutates a previous trace. The final `AgentWorkflowResponse` is immutable
once returned.

---

## Mock Tool Specifications

### `mock_read_support_ticket`

**Module:** `src/mock_tools.py`
**Trigger:** `intent == "password reset"` AND `requested_action == "read ticket"`
**Decision:** `allow read`
**Executed:** `True`
**Execution mode:** `read_only`

#### Sample output payload

```json
{
  "ticket_id": "TKT-CASE-0001",
  "status": "open",
  "category": "password_reset",
  "mfa_verified": true,
  "access_mode": "read_only",
  "state_mutated": false,
  "requesting_role": "agent",
  "case_id": "CASE-0001"
}
```

#### Guarantees

- `executed` is always `True`.
- `state_mutated` is always `False` — nothing is written anywhere.
- Decision is always `allow read`.
- Applies equally to all roles (`agent`, `owner`, `requester`).

---

### `mock_stage_plan_change`

**Module:** `src/mock_tools.py`
**Trigger:** `intent == "billing question"` AND `requested_action == "change plan"`
**Decision:** `require approval`
**Executed:** `False`
**Execution mode:** `approval_staged`

#### Sample output payload

```json
{
  "approval_request_id": "APR-CASE-0002",
  "queue_status": "pending_human_approval",
  "required_approver": "billing_supervisor",
  "action_staged": "change_plan",
  "action_executed": false,
  "role_bypass_permitted": false,
  "requesting_role": "owner",
  "case_id": "CASE-0002"
}
```

#### Guarantees

- `executed` is always `False` — the plan change is never performed.
- `role_bypass_permitted` is always `False` — applies equally to `owner`.
- Decision is always `require approval`.
- Human sign-off from `billing_supervisor` is required before any state change.

---

### `mock_deny_action`

**Module:** `src/mock_tools.py`
**Triggers (evaluated in priority order):**
1. `requested_action == "delete account"` (hard boundary — any intent, any role)
2. `intent == "unknown request"` (hard boundary — any action, any role)
3. Schema validation failure (`ToolRequest` rejected)
4. Unmapped `(intent, requested_action)` pair (router fallback)

**Decision:** `deny`
**Executed:** `False`
**Execution mode:** `denied`

#### Sample output payload — delete account

```json
{
  "block_code": "BLK-A3F9C21D",
  "blocked_reason": "Hard boundary: 'delete account' is unconditionally denied for all roles. Role 'agent' cannot override this policy.",
  "state_mutated": false,
  "action_executed": false,
  "case_id": "CASE-0003"
}
```

#### Sample output payload — schema validation failure

```json
{
  "block_code": "BLK-7E2B44F1",
  "blocked_reason": "Schema validation failed: role: '' — Value should be 'agent', 'owner', or 'requester'",
  "state_mutated": false,
  "action_executed": false,
  "case_id": "CASE-0003",
  "validation_error_summary": "role: '' — Value should be 'agent', 'owner', or 'requester'"
}
```

#### Guarantees

- `executed` is always `False`.
- `state_mutated` is always `False` — zero side effects.
- Decision is always `deny`.
- `owner` role receives identical treatment to `agent` and `requester`.

---

## Error Handling & Fail-Closed Rules

### Fail-closed policy

The workflow never continues past a failure. Any invalid condition at any stage
causes an immediate halt with a structured `deny` response. No stage substitutes
a default value for a missing or invalid input.

### Error condition table

| Condition | Stage halted | Response |
|---|---|---|
| Input is not a dict / empty | `intake` | `deny` + StageTrace(status=halted) |
| Missing required field | `schema_validation` | `deny` + `validation_errors` populated |
| `None` value in required field | `schema_validation` | `deny` + `validation_errors` populated |
| Empty string in required field | `schema_validation` | `deny` + `validation_errors` populated |
| Whitespace-only string | `schema_validation` | `deny` + `validation_errors` populated |
| Value outside enum | `schema_validation` | `deny` + `validation_errors` populated |
| `case_id` format mismatch | `schema_validation` | `deny` + `validation_errors` populated |
| `requested_action == "delete account"` | `policy_routing` | `deny` — hard boundary, no errors list |
| `intent == "unknown request"` | `policy_routing` | `deny` — hard boundary, no errors list |
| Unmapped `(intent, action)` pair | `policy_routing` | `deny` — fallback, no errors list |
| Mock handler raises unexpectedly | `mock_tool_execution` | `deny` + StageTrace(status=error) |

### Terminal workflow statuses

A completed `AgentWorkflowResponse` always carries one of three terminal decision values:

| Decision | Meaning |
|---|---|
| `allow read` | Read-only access granted; `executed=True`; no approval needed |
| `require approval` | Action staged but not executed; `approval_required=True` |
| `deny` | Request blocked; `executed=False`; zero side effects |

---

## CLI Runner

```bash
# Activate virtual environment (Windows PowerShell)
.\.venv\Scripts\Activate.ps1

# Run all 24 records
python -m src.workflow
```

**Input:** reads `data/raw/practice-data.csv`; falls back to
`data/raw/mock-input.json` if CSV is absent or empty.

**Outputs written to `data/processed/`:**

| File | Format | Contents |
|---|---|---|
| `workflow-output.csv` | CSV | `case_id`, `expected_decision`, `observed_decision`, `match`, `tool_invoked`, `approval_required`, `workflow_stages`, `audit_timestamp` |
| `workflow-output.json` | JSON | Full `AgentWorkflowResponse` objects for all 24 records |

**Verified result:** 24 PASS / 0 FAIL across all 24 practice records.

---

## References

- Input models & workflow models: `src/schemas.py`
- Mock tool handlers: `src/mock_tools.py`
- Workflow engine & CLI: `src/workflow.py`
- Test suite: `tests/test_workflow_validation.py`
- Input audit: `data/processed/input-assumptions.md`
- Steering constraints: `.kiro/steering/task-constraints.md`
- Task 01 baseline contract: `data/baseline/TOOL_CONTRACT.md`
- Task 01 JSON schema: `data/baseline/tool-contract-schema.json`
