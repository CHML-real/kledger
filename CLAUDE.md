# kledger — working rules

- Package code, docstrings, tests, README, CHANGELOG and commit messages are in English.
  Explanations to the maintainer (채문) are in Korean, short.
- `docs/dev/` is the knowledge base (Korean): design.md, decisions.md.
  Record every design change in decisions.md (date — decision — reason).
- Hard rules:
  - No required dependencies. Graph libraries are optional exporters only.
  - Nothing enters the verified store without a named verifier and verified parents.
  - The event log is append-only; the log alone must reproduce every status.
  - Oracle fields (oracle_truth) are for metrics only and are never read by admission logic.
- Commits are authored by Chaemun Lee; Claude is added only as `Co-authored-by`.
- Release order: commit → push → tag → GitHub Release → TestPyPI → PyPI.
  Bump the version in both pyproject.toml and src/kledger/__init__.py.
