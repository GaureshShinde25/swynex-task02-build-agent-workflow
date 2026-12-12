"""
test_workflow_validation.py
---------------------------
Pytest suite for validating the multi-stage workflow engine and mock tools.

Coverage areas (to be implemented):
  - Schema validation: ToolContract, WorkflowState, and MockToolOutput models
    accept valid payloads and reject invalid ones (Pydantic v2 ValidationError).
  - Fail-closed inputs: workflow halts with a structured error when any required
    field is missing or empty — never silently substitutes a default.
  - Stage transitions: each stage advances WorkflowState correctly and records
    the right status (success / error / skipped).
  - Mock tool handlers: each handler returns a well-formed MockToolOutput for
    valid inputs and raises on invalid inputs.
  - End-to-end smoke test: a fully-specified input payload traverses all stages
    and produces a final WorkflowState with status="complete".
  - Read-only enforcement: no test may write to data/raw/ or data/baseline/.

All tests run fully locally — no network, no credentials, no real accounts.
Fixtures live in tests/ or use in-memory data only.
"""
