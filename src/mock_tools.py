"""
mock_tools.py
-------------
Simulated tool handlers for local sandbox execution.

Each handler mirrors the interface of a real external tool but operates
entirely in-process — zero network calls, zero API credentials, zero real
accounts. Handlers validate their inputs against the ToolContract schema
(see schemas.py) and raise immediately on missing or empty values
(fail-closed policy: never silently substitute defaults for missing inputs).

Intended handlers (to be implemented):
  - search_handler       : Simulates a web/document search returning ranked
                           mock snippets.
  - profile_reader       : Reads a structured profile fixture from data/raw/
                           and returns normalized fields.
  - content_generator    : Produces templated text output given a prompt dict.
  - validator_handler    : Runs schema + business-rule checks on a payload and
                           returns a pass/fail report.

No files outside data/raw/ and data/baseline/ are read by handlers;
data/raw/ and data/baseline/ are strictly read-only.
"""
