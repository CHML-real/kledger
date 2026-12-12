"""Two-store knowledge ledger.

Claims enter as conjectures. Only a recorded verification moves a claim into
the verified store. Every state change is an event in an append-only log, so
the ledger can be replayed, audited and rolled back. An admission may carry
an opaque `update` (for example the model-weight change it caused); retraction
and rollback return those updates so the caller can undo them.
"""
from __future__ import annotations

from collections.abc import Hashable, Iterable, Mapping
from dataclasses import dataclass, field
from enum import Enum
from graphlib import CycleError, TopologicalSorter
from types import MappingProxyType
from typing import TYPE_CHECKING, Any

from . import _snapshot

if TYPE_CHECKING:
    from .relations import RelationEdge, RelationGraph

__all__ = ["Entry", "Event", "Ledger", "LedgerError", "Status"]


class LedgerError(RuntimeError):
    """Raised on an illegal state transition."""


class Status(str, Enum):
    CONJECTURE = "conjecture"
    VERIFIED = "verified"
    REJECTED = "rejected"
    RETRACTED = "retracted"


@dataclass(frozen=True, slots=True)
class Entry:
    """One claim: `answer` for `query`, with provenance."""

    key: int
    query: Hashable
    answer: Hashable
    source: str
    round: int
    evidence: Mapping[str, Any] = field(default_factory=dict)
    parents: tuple[int, ...] = ()
    status: Status = Status.CONJECTURE
    verifier: str | None = None
    update: Any = None
    oracle_truth: float | None = None   # metrics only; never read by admission logic

    @property
    def is_verified(self) -> bool:
        return self.status is Status.VERIFIED


@dataclass(frozen=True, slots=True)
class Event:
    kind: str            # propose | admit | reject | retract | demote | relate
    key: int
    round: int
    detail: str = ""


class Ledger:
    def __init__(self) -> None:
        self._entries: dict[int, Entry] = {}
        self._log: list[Event] = []
        self._relations: list[RelationEdge] = []
        self._missing_updates: set[int] = set()
        self._next = 0

    @property
    def entries(self) -> Mapping[int, Entry]:
        return MappingProxyType(self._entries)

    @property
    def log(self) -> tuple[Event, ...]:
        return tuple(self._log)

    @property
    def relations(self) -> RelationGraph:
        from .relations import RelationGraph

        return RelationGraph(self)

    # ------------------------------------------------------------ transitions
    def propose(self, query: Hashable, answer: Hashable, source: str, rnd: int = 0, *,
                parents: Iterable[int] = (), oracle_truth: float | None = None,
                **evidence: Any) -> Entry:
        """Add a conjecture. Parents are the entries this claim was derived from."""
        ps = tuple(parents)
        for p in ps:
            if p not in self._entries:
                raise LedgerError(f"unknown parent {p}")
        hash(query)
        hash(answer)
        e = Entry(self._next, query, answer, source, rnd, MappingProxyType(evidence), ps,
                  oracle_truth=oracle_truth)
        self._entries[e.key] = e
        self._next += 1
        self._log.append(Event("propose", e.key, rnd, source))
        return e

    def admit(self, key: int, verifier: str, rnd: int = 0, update: Any = None) -> Entry:
        """Move a conjecture to the verified store. A verifier must be named, and
        every parent must already be verified (no verified claim rests on a guess)."""
        e = self._get(key)
        if e.status is not Status.CONJECTURE:
            raise LedgerError(f"entry {key} is {e.status.value}, not a conjecture")
        if not verifier or not verifier.strip():
            raise LedgerError("admission requires a named verifier")
        unverified = [p for p in e.parents if not self._entries[p].is_verified]
        if unverified:
            raise LedgerError(f"parents not verified: {unverified}")
        name = verifier.strip()
        object.__setattr__(e, "status", Status.VERIFIED)
        object.__setattr__(e, "verifier", name)
        object.__setattr__(e, "update", update)
        self._log.append(Event("admit", key, rnd, name))
        return e

    def reject(self, key: int, rnd: int = 0, reason: str = "") -> Entry:
        e = self._get(key)
        if e.status is not Status.CONJECTURE:
            raise LedgerError(f"only conjectures can be rejected (entry {key} is {e.status.value})")
        object.__setattr__(e, "status", Status.REJECTED)
        self._log.append(Event("reject", key, rnd, reason))
        return e

    def retract(self, key: int, rnd: int = 0, reason: str = "", *,
                allow_missing_updates: bool = False) -> list[Any]:
        """Retract a verified claim and demote its verified descendants.

        Updates are returned in reverse admission order. For legacy snapshots
        with unknown updates, opt in to a state-only withdrawal if appropriate.
        """
        if not self._get(key).is_verified:
            status = self._entries[key].status.value
            raise LedgerError(f"only verified entries can be retracted (entry {key} is {status})")
        return self._withdraw({key}, rnd, reason, allow_missing_updates)

    def rollback(self, to_round: int, reason: str = "rollback", *,
                 allow_missing_updates: bool = False) -> list[Any]:
        """Retract active admissions after the target round and return their undo data."""
        roots = {event.key for event in self._active_admissions() if event.round > to_round}
        return self._withdraw(roots, to_round, reason, allow_missing_updates)

    def _active_admissions(self) -> Iterable[Event]:
        verified = {e.key for e in self.verified()}
        for event in reversed(self._log):
            if not verified:
                break
            if event.kind == "admit" and event.key in verified:
                verified.remove(event.key)
                yield event

    def _withdraw(self, roots: set[int], rnd: int, reason: str,
                  allow_missing_updates: bool) -> list[Any]:
        if not roots:
            return []
        affected = dict.fromkeys(roots)
        for root in sorted(roots):
            for key in self.descendants(root):
                if self._entries[key].is_verified:
                    affected.setdefault(key, root)
        missing = self._missing_updates.intersection(affected)
        if missing and not allow_missing_updates:
            raise LedgerError(f"legacy snapshot lacks undo data for entries {sorted(missing)}")
        ordered = [event.key for event in self._active_admissions() if event.key in affected]
        undo = []
        for key in ordered:
            entry = self._entries[key]
            if entry.update is not None:
                undo.append(entry.update)
            object.__setattr__(entry, "update", None)
            self._missing_updates.discard(key)
            if key in roots:
                object.__setattr__(entry, "status", Status.RETRACTED)
                self._log.append(Event("retract", key, rnd, reason))
            else:
                object.__setattr__(entry, "status", Status.CONJECTURE)
                object.__setattr__(entry, "verifier", None)
                self._log.append(Event("demote", key, rnd, f"ancestor {affected[key]} retracted"))
        return undo

    def _add_relation(self, edge: RelationEdge, rnd: int) -> None:
        src, dst = self._get(edge.src), self._get(edge.dst)
        if edge.kind == "derives" and src.key not in dst.parents:
            if dst.status is not Status.CONJECTURE:
                raise LedgerError("a new derivation needs a conjecture as its target")
            if src.key in self.descendants(dst.key):
                raise LedgerError("a derivation cannot create a cycle")
            object.__setattr__(dst, "parents", (*dst.parents, src.key))
        self._relations.append(edge)
        self._log.append(Event("relate", dst.key, rnd, f"{edge.kind} from {src.key}"))

    # -------------------------------------------------------------- queries
    def verified(self) -> list[Entry]:
        return [e for e in self._entries.values() if e.status is Status.VERIFIED]

    def conjectures(self) -> list[Entry]:
        return [e for e in self._entries.values() if e.status is Status.CONJECTURE]

    def by_query(self, query: Hashable, status: Status | None = None) -> list[Entry]:
        return [e for e in self._entries.values()
                if e.query == query and (status is None or e.status is status)]

    def children(self, key: int) -> list[int]:
        return [e.key for e in self._entries.values() if key in e.parents]

    def descendants(self, key: int) -> list[int]:
        children: dict[int, list[int]] = {}
        for entry in self._entries.values():
            for parent in entry.parents:
                children.setdefault(parent, []).append(entry.key)
        seen: dict[int, None] = {}
        stack = children.get(key, []).copy()
        while stack:
            k = stack.pop()
            if k not in seen:
                seen[k] = None
                stack.extend(children.get(k, ()))
        return list(seen)

    def precision(self) -> float:
        """Share of verified entries whose oracle truth is 1 (metrics only)."""
        v = [e.oracle_truth for e in self.verified() if e.oracle_truth is not None]
        return sum(v) / len(v) if v else float("nan")

    def counts(self) -> dict[str, int]:
        out = {s.value: 0 for s in Status}
        for e in self._entries.values():
            out[e.status.value] += 1
        return out

    # ----------------------------------------------------------- replay/io
    def state(self) -> dict[int, str]:
        return {k: e.status.value for k, e in self._entries.items()}

    def replay_state(self) -> dict[int, str]:
        """Recompute every entry's status from the event log alone."""
        st: dict[int, str] = {}
        for ev in self._log:
            if ev.kind == "relate":
                continue
            st[ev.key] = {"propose": "conjecture", "admit": "verified", "reject": "rejected",
                          "retract": "retracted", "demote": "conjecture"}[ev.kind]
        return st

    def to_dict(self) -> dict[str, Any]:
        """Return a versioned JSON-ready snapshot with relations and active undo data."""
        rows = []
        for e in self._entries.values():
            row = {
                "key": e.key, "query": _snapshot.encode(e.query), "answer": _snapshot.encode(e.answer),
                "source": e.source, "round": e.round, "evidence": _snapshot.encode(dict(e.evidence)),
                "parents": list(e.parents), "status": e.status.value, "verifier": e.verifier,
                "oracle_truth": e.oracle_truth,
            }
            if e.key not in self._missing_updates:
                row["update"] = _snapshot.encode(e.update)
            rows.append(row)
        return {
            "version": 2,
            "entries": rows,
            "log": [[ev.kind, ev.key, ev.round, ev.detail] for ev in self._log],
            "relations": [[edge.src, edge.dst, edge.kind, edge.weight] for edge in self._relations],
            "next": self._next,
        }

    @classmethod
    def from_dict(cls, d: dict[str, Any]) -> Ledger:
        from .relations import RelationEdge

        version = d.get("version", 1)
        if version not in (1, 2):
            raise LedgerError(f"unsupported snapshot version: {version}")
        led = cls()
        for row in d["entries"]:
            query, answer = row["query"], row["answer"]
            status = Status(row["status"])
            if version == 2:
                query, answer = _snapshot.decode(query), _snapshot.decode(answer)
                evidence = _snapshot.decode(row["evidence"])
            else:
                # Tuples were written as JSON arrays by the legacy format.
                query, answer = cls._legacy_key(query), cls._legacy_key(answer)
                evidence = row["evidence"]
            hash(query)
            hash(answer)
            key = row["key"]
            if key in led._entries:
                raise LedgerError(f"duplicate snapshot entry {key}")
            if status is Status.VERIFIED and "update" not in row:
                led._missing_updates.add(key)
            led._entries[key] = Entry(
                key, query, answer, row["source"], row["round"], MappingProxyType(dict(evidence)),
                tuple(row["parents"]), status, row["verifier"], _snapshot.decode(row.get("update")),
                row["oracle_truth"],
            )
        led._log = [Event(*event) for event in d["log"]]
        led._next = d["next"]
        led._relations = [RelationEdge(*edge) for edge in d.get("relations", ())]
        led._validate_snapshot()
        return led

    @staticmethod
    def _legacy_key(value: Any) -> Any:
        if isinstance(value, list):
            return tuple(Ledger._legacy_key(item) for item in value)
        return value

    def _validate_snapshot(self) -> None:
        if self._next <= max(self._entries, default=-1):
            raise LedgerError("snapshot next key overlaps an existing entry")
        if self.replay_state() != self.state():
            raise LedgerError("snapshot entry statuses do not match the event log")
        try:
            tuple(TopologicalSorter({e.key: e.parents for e in self._entries.values()}).static_order())
        except CycleError as err:
            raise LedgerError("snapshot contains a derivation cycle") from err
        admissions = {event.key: event.detail for event in self._active_admissions()}
        for e in self._entries.values():
            parents = [self._get(key) for key in e.parents]
            if e.is_verified and (not e.verifier or not e.verifier.strip()
                                  or e.verifier != admissions.get(e.key)
                                  or any(not parent.is_verified for parent in parents)):
                raise LedgerError(f"snapshot entry {e.key} has invalid verification")
        for edge in self._relations:
            self._get(edge.src)
            if edge.kind == "derives" and edge.src not in self._get(edge.dst).parents:
                raise LedgerError("snapshot derivation is missing its parent")
            self._get(edge.dst)

    def _get(self, key: int) -> Entry:
        try:
            return self._entries[key]
        except KeyError as err:
            raise LedgerError(f"unknown entry {key}") from err
