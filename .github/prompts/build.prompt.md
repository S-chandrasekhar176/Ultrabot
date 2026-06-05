# Build — new module
Module: ${input:module}
Purpose: ${input:purpose}
Inputs: ${input:inputs}
Outputs: ${input:outputs} (must be dataclass from models/signals.py)

Rules from copilot-instructions.md apply.
- Return dataclass, never raw dict
- type hints + docstring on every function
- async def for all I/O
- Log every key decision
- __main__ test block at bottom
- No placeholders. No TODOs. Complete file.