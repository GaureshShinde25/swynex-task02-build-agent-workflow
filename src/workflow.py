"""
workflow.py
-----------
Multi-stage local routing workflow engine.

Responsibilities:
  - Define the ordered stage graph (e.g. INTAKE → VALIDATE → ROUTE →
    EXECUTE → AGGREGATE → OUTPUT).
  - Maintain a WorkflowState (see schemas.py) across stage transitions,
    never mutating completed-stage data in place.
  - Route each stage to the appropriate mock tool handler (mock_tools.py)
    based on the current state and tool contract.
  - Enforce fail-closed error handling: any stage that receives a missing
    or empty required input halts the workflow and records a structured
    error on WorkflowState rather than continuing with partial data.
  - Write structured output logs to data/processed/ after each run.
  - Local sandbox only — no external calls, no credentials.

Entry point (to be implemented):
  run_workflow(input_payload: dict) -> WorkflowState
"""
