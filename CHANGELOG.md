# Changelog

## [Unreleased]

### Documentation

- README: PyPI, Python, CI and license badges, a related-packages table and PyPI install commands.

## [0.1.1] - 2026-12-12

### Fixed
- Return undo payloads in reverse admission order when withdrawing verified entries.
- Persist undo payloads, typed query and answer values, and graph relations in JSON snapshots.
- Guard status transitions and the append-only event log through the public API.
- Enforce admission and retraction dependencies on explicit `derives` edges.
- Document GitHub installation and exercise optional exporters in CI.

## [0.1.0] - 2026-12-12

### Added
- `Ledger`: propose / admit / reject / retract / rollback with an append-only event log.
- Admission guard: a named verifier and verified parents are required.
- Cascading retraction of derived claims; undo payloads returned on retract and rollback.
- `replay_state`, JSON `to_dict` / `from_dict`.
- `RelationGraph`, `RelationEdge` with five relation kinds; `ContradictionDetector`.
- Exporters: `to_networkx`, `to_sna`, `to_tbg`.
