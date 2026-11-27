# MediDoc AI - rules for Claude Code
- Source of truth: SPEC.md and docs/PHASE9_PLAN.txt and
  docs/phase9_contract.md. Do not change the contract without asking.
- Work only on the assigned task and only inside your owned folders.
- Synthetic data only. Never log or store raw text, transcripts or
  full phone numbers. Secrets only from environment variables.
- Python 3.12, type hints, docstrings, Pydantic for all API models.
- Pin every new dependency. For Pipecat, LangChain and any fast-moving
  library, read the INSTALLED version's source/docs, not memory.
  Do not upgrade existing packages.
- Every new module gets pytest tests. Run tests and show results
  before saying done.
- After each task add 3-5 lines to DECISIONS.md (what and why).
- Finish every task with: how to run it, how to verify it.
- Keep code simple; the developer must explain every file.
