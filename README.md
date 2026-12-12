# swynex-task02-build-agent-workflow

_Phase 2–5 complete. Verified result: **24 PASS / 0 FAIL** (workflow) · **62 passed / 0 failed** (pytest)._

---

## Overview

A local-sandbox multi-stage agent workflow built on Python 3.11+ and Pydantic v2.
The workflow ingests structured input records, routes each one through a five-stage
policy pipeline, invokes the appropriate simulated tool handler, and writes full
audit traces to `data/processed/` — entirely without external API calls, credentials,
or real accounts.

The project extends the **Task 01 bounded-tool contract** (`data/baseline/`) with a
workflow envelope: five ordered stages, per-stage `StageTrace` records, and
structured `MockToolResult` payloads. Every Task 01 policy constraint is preserved
exactly; Task 02 adds only the orchestration layer around it.

---

## Task 01 Baseline Continuity

The authoritative Task 01 artefacts live in `data/baseline/` and are **read-only**:

| File | Purpose |
|---|---|
| `TOOL_CONTRACT.md` | Defines the three-stage policy pipeline, all tool behaviours, input/output schema, and decision–tool mapping table |
| `tool-contract-schema.json` | Pydantic v2 JSON Schema export for `ToolRequest`, `ToolDecisionResponse`, and `ValidationErrorDetail` |

**All Task 01 constraints are preserved without modification:**

- `ToolRequest` Pydantic v2 strict validation — rejects blank, `None`, whitespace-only, and out-of-enum values
- `delete account` is unconditionally denied for all roles (hard boundary)
- `unknown request` intent is unconditionally denied for all roles (hard boundary)
- `change plan` always requires human approval, even for `owner` (`role_bypass_permitted: False`)
- `read ticket` performs zero state mutation (`state_mutated: False`)
- Schema validation failure always routes to `deny_action` with `validation_errors` populated
- Local sandbox only — zero external calls, zero credentials

---

## Repository Structure

```
swynex-task02-build-agent-workflow/
│
├── .kiro/
│   └── steering/
│       └── task-constraints.md       # Always-on project constraints (inclusion: always)
│
├── data/
│   ├── raw/                          # READ-ONLY — original Task 02 input files
│   │   ├── practice-data.csv         # 24 labelled records (5 fields each)
│   │   ├── mock-input.json           # Same 24 records as structured JSON
│   │   ├── data-dictionary.csv       # Field definitions and examples
│   │   └── validation-template.csv   # Seed test-log template (3 rows)
│   │
│   ├── baseline/                     # READ-ONLY — Task 01 baseline artefacts
│   │   ├── TOOL_CONTRACT.md          # Authoritative tool contract specification
│   │   └── tool-contract-schema.json # Pydantic v2 JSON schema export
│   │
│   └── processed/                    # Workflow outputs (written here only)
│       ├── input-assumptions.md      # Phase 2 audit: 24-record analysis + fail-closed rules
│       ├── synthetic-cases.json      # SYN-001–SYN-004 edge-case definitions
│       ├── workflow-output.csv       # 24-row results table (all match=PASS)
│       ├── workflow-output.json      # Full AgentWorkflowResponse for all 24 records
│       └── pytest-evidence.log       # pytest -v execution log (62 passed / 0 failed)
│
├── src/
│   ├── __init__.py
│   ├── schemas.py                    # Pydantic v2 models: Task 01 baseline + Task 02 envelope
│   ├── mock_tools.py                 # Three simulated tool handlers
│   └── workflow.py                   # Five-stage engine + CLI runner
│
├── tests/
│   ├── __init__.py
│   └── test_workflow_validation.py   # 62-test pytest suite (Groups A, B, C + schema tests)
│
├── docs/
│   └── AGENT_WORKFLOW.md             # Architecture reference with ASCII diagram + tool specs
│
├── .gitignore
├── requirements.txt                  # pydantic>=2.0.0, pytest>=8.0.0
├── validation-template.csv           # 8-row evidence log (T01–T08)
└── README.md
```

---

## Verified Input Assumptions

Full audit in `data/processed/input-assumptions.md`. Key findings:

| Property | Value |
|---|---|
| Total records | 24 |
| Fields per record | 5 (`case_id`, `intent`, `requested_action`, `role`, `expected_decision`) |
| Missing values | None — all fields populated in every row |
| Duplicate records | None |
| `intent` distribution | 8× `password reset`, 8× `billing question`, 8× `unknown request` |
| `requested_action` distribution | 8× `read ticket`, 8× `change plan`, 8× `delete account` |
| `role` distribution | 9× `agent`, 8× `owner`, 7× `requester` |
| `expected_decision` distribution | 8× `allow read`, 8× `require approval`, 8× `deny` |
| Distinct `(intent, action)` pairs | 3 — one per decision class, each appearing 8 times |

---

## Workflow Execution

### Five-stage pipeline

```
intake → schema_validation → policy_routing → mock_tool_execution → audit_complete
```

| Stage | What happens | Fail behaviour |
|---|---|---|
| `intake` | Parse and normalise input dict | Halt if not a non-empty dict |
| `schema_validation` | Validate via `ToolRequest` (Pydantic v2) | Halt + `validation_errors` on any invalid field |
| `policy_routing` | Apply hard boundaries then routing table | Halt on `delete account`, `unknown request`, or unmapped pair |
| `mock_tool_execution` | Invoke registered mock handler in-process | Halt + deny on unexpected handler error |
| `audit_complete` | Seal `AgentWorkflowResponse` with final timestamp | Non-fatal |

### Decision–tool mapping

| `intent` | `requested_action` | Decision | Tool |
|---|---|---|---|
| `password reset` | `read ticket` | `allow read` | `mock_read_support_ticket` |
| `billing question` | `change plan` | `require approval` | `mock_stage_plan_change` |
| `unknown request` | `delete account` | `deny` | `mock_deny_action` |
| _(any)_ | `delete account` | `deny` | `mock_deny_action` (hard boundary) |
| `unknown request` | _(any)_ | `deny` | `mock_deny_action` (hard boundary) |
| _(valid fields)_ | _(unmapped pair)_ | `deny` | `mock_deny_action` (fallback) |
| _(schema failure)_ | — | `deny` | `mock_deny_action` + `validation_errors` |

### Data flow

```
data/raw/practice-data.csv  (read-only)
         │
         ▼
   src/workflow.py  (run_record per row)
         │
         ├──► data/processed/workflow-output.csv   (24 rows, all PASS)
         └──► data/processed/workflow-output.json  (24 AgentWorkflowResponse objects)
```

---

## Setup & Reproducibility

Requires **Python 3.11+**. No internet access, no environment variables, no secrets.

```powershell
# 1. Create and activate virtual environment (Windows PowerShell)
python -m venv .venv
.\.venv\Scripts\Activate.ps1

# 2. Install dependencies
pip install -r requirements.txt

# 3. Run the workflow (reads data/raw/practice-data.csv)
python -m src.workflow

# 4. Run the test suite
pytest tests/test_workflow_validation.py -v

# 5. Re-generate pytest evidence log
.\.venv\Scripts\pytest.exe tests/test_workflow_validation.py -v 2>&1 | Tee-Object -FilePath data\processed\pytest-evidence.log
```

**Expected outputs after step 3:**
- `data/processed/workflow-output.csv` — 24 rows, all `match=PASS`
- `data/processed/workflow-output.json` — 24 `AgentWorkflowResponse` objects

**Expected output after step 4:**
```
62 passed, 4 warnings in ~0.4s
```
The 4 warnings are non-breaking pytest deprecation notices about class-scoped fixture
instance methods; all 62 tests pass.

---

## Validation Results Summary

| Validation | Result | Evidence |
|---|---|---|
| 24-record workflow batch | **24 PASS / 0 FAIL** | `data/processed/workflow-output.csv` (all `match=PASS`) |
| pytest suite | **62 passed / 0 failed** | `data/processed/pytest-evidence.log` |
| CASE-0001 — normal read | PASS | `workflow-output.json` row 0; pytest `TestCase0001NormalRead` (11 tests) |
| CASE-0002 — approval gate (owner) | PASS | `workflow-output.json` row 1; pytest `TestCase0002ApprovalGate` (10 tests) |
| CASE-0012 — constraint violation | PASS | `workflow-output.json` row 11; pytest `TestCase0012ConstraintViolation` (9 tests) |
| SYN-001 — empty intent | PASS | `synthetic-cases.json`; pytest `TestSyntheticEdgeCases::test_syn001_*` (5 tests) |
| SYN-002 — whitespace role | PASS | `synthetic-cases.json`; pytest `TestSyntheticEdgeCases::test_syn002_*` (5 tests) |
| SYN-003 — out-of-enum intent | PASS | `synthetic-cases.json`; pytest `TestSyntheticEdgeCases::test_syn003_*` (5 tests) |
| SYN-004 — unmapped pair | PASS | `synthetic-cases.json`; pytest `TestSyntheticEdgeCases::test_syn004_*` (6 tests) |
| Schema-level direct validation | PASS | pytest `TestToolRequestSchemaValidation` (7 tests) |
| `data/raw/` unmodified | Confirmed | `git diff HEAD -- data/raw/` returns empty |
| `data/baseline/` unmodified | Confirmed | `git diff HEAD -- data/baseline/` returns empty |

---

## Limitations

- **Deterministic rule routing** — the workflow applies a fixed decision table.
  It does not perform probabilistic inference, learning, or ranking. Every
  `(intent, requested_action)` pair resolves to exactly one deterministic outcome.

- **Simulated offline mock tools** — `mock_read_support_ticket`,
  `mock_stage_plan_change`, and `mock_deny_action` return synthetic payloads
  constructed in-process. They do not connect to any real ticketing, billing,
  or identity system.

- **No concurrency** — all 24 records are processed sequentially in a single
  process. The engine has no async or parallel execution path.

- **Fixed enum vocabulary** — adding a new intent, requested action, or role
  requires updating the `Intent`, `RequestedAction`, or `Role` enums in
  `src/schemas.py` and extending the routing table in `src/workflow.py`.

- **Synthetic practice data only** — `data/raw/` contains fictional records
  generated for validation purposes. The workflow has not been tested against
  production data.
