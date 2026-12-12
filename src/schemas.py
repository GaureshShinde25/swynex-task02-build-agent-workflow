"""
schemas.py
----------
Pydantic v2 models for the agent workflow:

- ToolContract   : Formal specification of a tool's interface (name, inputs,
                   outputs, constraints). Derived from the Task 01 baseline
                   contract format for continuity.
- WorkflowState  : Immutable snapshot of the multi-stage workflow at any point
                   in time (current stage, accumulated context, error state).
- MockToolOutput : Structured response returned by every simulated tool handler,
                   carrying status, payload, and optional diagnostic metadata.

All models use Pydantic v2 (model_config, field validators). No external I/O
is performed here — this module is pure schema definition.
"""
