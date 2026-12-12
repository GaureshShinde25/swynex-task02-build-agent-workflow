---
inclusion: always
---

# Task 02 — Project Constraints (Always Enforced)

These constraints apply to every interaction in this workspace without exception.

## 1. Immutable Data Directories

**Never modify, overwrite, delete, or create files inside `data/raw/` or
`data/baseline/`.**

- `data/raw/` holds the original Task 02 input files dropped in by the user.
- `data/baseline/` holds the Task 01 baseline Tool Contract reference files.
- Both directories are strictly read-only from the workflow's perspective.
- Workflow outputs go to `data/processed/` only.

## 2. Fail-Closed Input Handling

**Never silently replace, default, or skip a missing or empty input value.**

- If any required field in an input payload is absent or empty, the workflow
  must halt immediately and record a structured error.
- No stage may substitute a placeholder, `None`, empty string, or any default
  value in place of a missing required input.
- This applies to all schema models, tool handlers, and routing logic.

## 3. Local Sandbox Execution Only

**Zero external API calls. Zero credentials. Zero real accounts.**

- All tool handlers are simulated in-process.
- No HTTP requests, no SDK clients, no subprocess calls to external services.
- No environment variables for secrets or API keys may be read or required.
- The workspace must be fully reproducible offline.

## 4. Runtime & Dependency Requirements

- **Python 3.11+** is required.
- **Pydantic v2** (`pydantic>=2.0.0`) is required for all schema models.
- **pytest** (`pytest>=8.0.0`) is required for the test suite.
- No other runtime dependencies may be added without updating `requirements.txt`
  and noting the rationale in a commit message.
