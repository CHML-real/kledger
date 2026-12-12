# Changelog

## [0.1.0] - 2026-12-12

### Added
- `Ledger`: propose / admit / reject / retract / rollback with an append-only event log.
- Admission guard: a named verifier and verified parents are required.
- Cascading retraction of derived claims; undo payloads returned on retract and rollback.
- `replay_state`, JSON `to_dict` / `from_dict`.
- `RelationGraph`, `RelationEdge` with five relation kinds; `ContradictionDetector`.
- Exporters: `to_networkx`, `to_sna`, `to_tbg`.
