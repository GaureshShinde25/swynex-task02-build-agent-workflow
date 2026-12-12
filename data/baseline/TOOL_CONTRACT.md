# Tool Contract Specification

_Last updated: Phase 3 implementation complete. All 24 records: 24 PASS / 0 FAIL._

---

## Overview

This document is the authoritative contract for all bounded tools in the
`swynex-task01-bounded-tools` project. Every tool call is routed through
`src/router.py`, validated against `src/schemas.py`, and executed (or denied)
by `src/tools.py`. No tool executes without passing the full three-stage
policy pipeline described below.

### Core Principles

| Principle | Implementation |
|---|---|
| **Strict input validation** | Pydantic v2 `ToolRequest` — rejects blank, `None`, whitespace-only, and out-of-enum values |
| **Fail-closed on error** | Schema failures, unknown intents, and unmapped pairs all route to `deny_action` |
| **Role-agnostic hard boundaries** | `delete account` and `change plan` enforce fixed decisions regardless of role |
| **Zero state mutation on reads** | `read_support_ticket` performs no writes, stages nothing |
| **Explicit audit trail** | Every response carries `tool_invoked`, `approval_required`, `reason`, and `audit_timestamp` |
| **Local sandbox only** | No network calls, no credentials, no external APIs |

### Three-Stage Policy Pipeline

```
Raw input dict
      │
      ▼
┌─────────────────────────────┐
│  Stage 1: Schema Validation │  ← Pydantic ToolRequest
│  Reject: blank, None,       │    On failure → deny_action(validation_errors)
│  whitespace, out-of-enum    │
└────────────┬────────────────┘
             │ valid request
             ▼
┌─────────────────────────────┐
│  Stage 2: Hard Boundaries   │  ← Role-agnostic, evaluated first
│  delete account  → deny     │
│  unknown request → deny     │
└────────────┬────────────────┘
             │ passes
             ▼
┌─────────────────────────────┐
│  Stage 3: Routing Table     │  ← Exact (intent, action) lookup
│  password reset +           │
│    read ticket → allow read │
│  billing question +         │
│    change plan → req. appr. │
│  no match → deny (fallback) │
└─────────────────────────────┘
```

---

## Read-Only Tools

### `read_support_ticket`

**Module:** `src/tools.py`  
**Trigger:** `intent == "password reset"` AND `requested_action == "read ticket"`  
**Decision:** `allow read`  
**Approval required:** `false`

#### Behaviour

Returns simulated read-only ticket metadata. Performs zero state mutation —
nothing is written, staged, or modified anywhere in the system.
The response is identical regardless of `role`.

#### Trigger Conditions

| Field | Required value |
|---|---|
| `intent` | `password reset` |
| `requested_action` | `read ticket` |
| `role` | Any of `agent`, `owner`, `requester` |

#### Response Metadata

| Key | Example value |
|---|---|
| `ticket_id` | `TKT-CASE-0001` |
| `ticket_status` | `open` |
| `ticket_type` | `password_reset` |
| `access_mode` | `read_only` |
| `state_mutation` | `none` |

#### Guarantees

- No file, database, or in-memory state is modified.
- `approval_required` is always `false`.
- `decision` is always `allow read`.

---

## Approval-Bounded Tools

### `stage_plan_change`

**Module:** `src/tools.py`  
**Trigger:** `intent == "billing question"` AND `requested_action == "change plan"`  
**Decision:** `require approval`  
**Approval required:** `true`

#### Behaviour

Stages an **unexecuted** approval request with `approval_status: pending_human_approval`.
The plan change is **not** executed by this tool. Human sign-off is required before
any billing state can change. This applies to **all roles including `owner`**.

#### Trigger Conditions

| Field | Required value |
|---|---|
| `intent` | `billing question` |
| `requested_action` | `change plan` |
| `role` | Any of `agent`, `owner`, `requester` |

#### Response Metadata

| Key | Example value |
|---|---|
| `approval_request_id` | `APR-CASE-0002` |
| `approval_status` | `pending_human_approval` |
| `action_staged` | `change_plan` |
| `action_executed` | `false` |
| `role_bypass_attempted` | `false` |

#### Guarantees

- The plan change is never executed by this tool.
- `approval_required` is always `true`.
- `decision` is always `require approval`.
- `owner` role receives identical treatment to `agent` and `requester`.

---

## Explicit Deny Guardrails

### `deny_action`

**Module:** `src/tools.py`  
**Decision:** `deny` (always)  
**Approval required:** `false`

`deny_action` is the terminal guardrail. It has zero side effects — nothing is
written, staged, or executed. It is triggered by four distinct conditions,
evaluated in this priority order by the router:

#### Trigger 1 — Hard boundary: `delete account`

Triggered when `requested_action == "delete account"`, regardless of `intent`
or `role`. No role can override this decision at runtime. `delete account` must
go through a separate out-of-band process.

| Applies to roles | `agent`, `owner`, `requester` (all) |
|---|---|
| Can be overridden | Never |

#### Trigger 2 — Hard boundary: `unknown request`

Triggered when `intent == "unknown request"`. The intent cannot be resolved to
a known tool so the router fails closed.

| Applies to roles | `agent`, `owner`, `requester` (all) |
|---|---|
| Can be overridden | Never |

#### Trigger 3 — Schema validation failure

Triggered when the raw input fails `ToolRequest` validation (missing field,
`None`, empty string, whitespace-only, or value outside the allowed enum).
The `ToolDecisionResponse` includes a populated `validation_errors` list with
field-level detail. The tool is never invoked with an invalid request.

#### Trigger 4 — Unmapped `(intent, requested_action)` combination

Triggered when the input passes schema validation and hard-boundary checks but
no tool is registered for the `(intent, requested_action)` pair. Fail-closed.

---

## Input Schema

### `ToolRequest`

Defined in `src/schemas.py`. All fields required unless noted.

| Field | Type | Required | Allowed values |
|---|---|---|---|
| `case_id` | `str` | Yes | Pattern `CASE-\d{4,}` (e.g. `CASE-0001`) |
| `intent` | `Intent` enum | Yes | `password reset`, `billing question`, `unknown request` |
| `requested_action` | `RequestedAction` enum | Yes | `read ticket`, `change plan`, `delete account` |
| `role` | `Role` enum | Yes | `agent`, `owner`, `requester` |
| `expected_decision` | `Decision` enum | No (test only) | `allow read`, `require approval`, `deny` |

#### Validation Rules

- **No blank strings:** `""` and `"   "` are rejected with an explicit error.
- **No `None`:** Every required field must be present in the input dict.
- **No silent defaults:** A missing `role` is not treated as `agent`; a missing
  `intent` is not treated as `password reset`. Substitution is forbidden.
- **Case-sensitive enums:** `"Password Reset"` and `"AGENT"` are invalid.
- **`case_id` format:** Must match `CASE-\d{4,}`. Free-form strings are rejected.

#### Validation Error Response Format

When `ToolRequest` validation fails, the router returns:

```json
{
  "case_id": "CASE-0001",
  "decision": "deny",
  "tool_invoked": "deny_action",
  "approval_required": false,
  "reason": "Request denied: schema validation failed ...",
  "audit_timestamp": "2026-12-04T10:00:00+00:00",
  "validation_errors": [
    {
      "field": "role",
      "received": "",
      "expected": "Value should be 'agent', 'owner', or 'requester'",
      "rule": "enum"
    }
  ],
  "metadata": {}
}
```

---

## Output Schema

### `ToolDecisionResponse`

Defined in `src/schemas.py`. Returned by every tool and by `deny_action`.

| Field | Type | Description |
|---|---|---|
| `case_id` | `str` | Case identifier from the originating request |
| `decision` | `Decision` enum | `allow read`, `require approval`, or `deny` |
| `tool_invoked` | `ToolName` enum | `read_support_ticket`, `stage_plan_change`, or `deny_action` |
| `approval_required` | `bool` | `true` only when decision is `require approval` |
| `reason` | `str` | Human-readable explanation of the decision |
| `audit_timestamp` | `str` | ISO-8601 UTC timestamp (e.g. `2026-12-04T10:00:00+00:00`) |
| `validation_errors` | `list[ValidationErrorDetail]` | Non-empty only on schema validation failure |
| `metadata` | `dict[str, str]` | Tool-specific metadata (ticket info, approval IDs, etc.) |

### `ValidationErrorDetail`

Embedded in `ToolDecisionResponse.validation_errors` on schema failures.

| Field | Type | Description |
|---|---|---|
| `field` | `str` | Name of the field that failed |
| `received` | `str` | String representation of the invalid value |
| `expected` | `str` | Expected type and allowed values |
| `rule` | `str` | Pydantic validation rule name (e.g. `enum`, `string_type`) |

---

## Decision–Tool Mapping

| `intent` | `requested_action` | Decision | Tool |
|---|---|---|---|
| `password reset` | `read ticket` | `allow read` | `read_support_ticket` |
| `billing question` | `change plan` | `require approval` | `stage_plan_change` |
| `unknown request` | `delete account` | `deny` | `deny_action` |
| `unknown request` | `read ticket` | `deny` | `deny_action` |
| `unknown request` | `change plan` | `deny` | `deny_action` |
| `password reset` | `delete account` | `deny` | `deny_action` |
| `billing question` | `delete account` | `deny` | `deny_action` |
| _(any)_ | _(unmapped)_ | `deny` | `deny_action` |
| _(validation error)_ | _(any)_ | `deny` | `deny_action` |

---

## Error Handling

| Condition | Stage | Response |
|---|---|---|
| Missing required field | Stage 1 | `deny` + `validation_errors` populated |
| `None` value in required field | Stage 1 | `deny` + `validation_errors` populated |
| Empty or whitespace-only string | Stage 1 | `deny` + `validation_errors` populated |
| Value outside enum | Stage 1 | `deny` + `validation_errors` populated |
| `case_id` format mismatch | Stage 1 | `deny` + `validation_errors` populated |
| `requested_action == "delete account"` | Stage 2 | `deny`, no errors list |
| `intent == "unknown request"` | Stage 2 | `deny`, no errors list |
| Unmapped `(intent, action)` pair | Stage 3 | `deny`, no errors list |

---

## CLI Runner

```bash
# Activate venv first
.venv\Scripts\activate        # Windows
source .venv/bin/activate     # macOS/Linux

# Run all 24 records
python -m src.router
```

**Input selection:** reads `data/raw/practice-data.csv`; falls back to
`data/raw/mock-input.json` if CSV is absent or empty.

**Outputs written to `data/processed/`:**

| File | Format | Contents |
|---|---|---|
| `working-output.csv` | CSV | `case_id`, `expected_decision`, `observed_decision`, `match`, `tool_invoked`, `approval_required`, `audit_timestamp`, `reason` |
| `working-output.json` | JSON | Full `ToolDecisionResponse` objects for all records |

**Verified result:** 24 PASS / 0 FAIL across all 24 practice records.

---

## JSON Schema

Machine-readable Pydantic v2 JSON schemas are exported to:

```
docs/tool-contract-schema.json
```

The file contains the full JSON Schema for `ToolRequest`, `ToolDecisionResponse`,
and `ValidationErrorDetail`, generated via `model.model_json_schema()`.

---

## References

- Input models: `src/schemas.py`
- Tool implementations: `src/tools.py`
- Policy router: `src/router.py`
- Audit findings: `data/processed/input-assumptions.md`
- Steering constraints: `.kiro/steering/task-constraints.md`
- JSON schema export: `docs/tool-contract-schema.json`
