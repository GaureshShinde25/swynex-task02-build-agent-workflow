# swynex-task02-build-agent-workflow

## Overview

A local-sandbox multi-stage agent workflow built on Python 3.11+ and Pydantic v2.
The workflow routes structured input payloads through a sequence of simulated
tool handlers, enforces fail-closed error handling, and writes structured output
logs — entirely without external API calls, credentials, or real accounts.

---

## Repository Structure

```
swynex-task02-build-agent-workflow/
├── .kiro/steering/task-constraints.md   # Always-on project constraints
├── data/
│   ├── raw/          # Drop Task 02 input files here (read-only to workflow)
│   ├── baseline/     # Drop Task 01 baseline contract files here (read-only)
│   └── processed/    # Workflow output logs written here
├── src/
│   ├── __init__.py
│   ├── schemas.py        # ToolContract, WorkflowState, MockToolOutput models
│   ├── mock_tools.py     # Simulated tool handlers
│   └── workflow.py       # Multi-stage routing engine
├── tests/
│   ├── __init__.py
│   └── test_workflow_validation.py  # Pytest validation suite
├── docs/
│   └── AGENT_WORKFLOW.md   # Architecture & tool specifications
├── .gitignore
├── requirements.txt
├── validation-template.csv
└── README.md
```

---

## Input Assumptions

- Task 02 input files are plain-text or JSON/CSV and are placed in `data/raw/`
  before running the workflow. The workflow never writes to `data/raw/`.
- Task 01 baseline contract files are placed in `data/baseline/` before running.
  The workflow never writes to `data/baseline/`.
- All required fields in every input payload must be present and non-empty.
  The workflow halts immediately on any missing or empty required value.

---

## Workflow Execution

```bash
# Activate the virtual environment (Windows PowerShell)
.\.venv\Scripts\Activate.ps1

# Run the workflow (entry point to be wired up in src/workflow.py)
python -m src.workflow

# Run the test suite
pytest tests/
```

---

## Setup & Reproducibility

```bash
# Create and activate virtual environment
python -m venv .venv
.\.venv\Scripts\Activate.ps1   # Windows PowerShell

# Install dependencies
pip install -r requirements.txt
```

Requires **Python 3.11+**. All dependencies are pinned in `requirements.txt`.
No environment variables, secrets, or network access are needed.

---

## Limitations

- All tool handlers are **simulated** — they do not call real APIs or services.
- The workflow is designed for local validation of Task 02 logic only.
- Files in `data/raw/` and `data/baseline/` are treated as immutable inputs;
  the workflow will never modify or delete them.
- No concurrency or async execution — all stages run sequentially in a single
  process.
