"""Two-store knowledge ledger.

Claims enter as conjectures. Only a recorded verification moves a claim into
the verified store. Every state change is an event in an append-only log, so
the ledger can be replayed, audited and rolled back. An admission may carry
an opaque `update` (for example the model-weight change it caused); retraction
and rollback return those updates so the caller can undo them.
"""
from __future__ import annotations

from collections.abc import Hashable, Iterable
from dataclasses import dataclass, field
from enum import Enum
from typing import Any

__all__ = ["Entry", "Event", "Ledger", "LedgerError", "Status"]


class LedgerError(RuntimeError):
    """Raised on an illegal state transition."""


class Status(str, Enum):
    CONJECTURE = "conjecture"
    VERIFIED = "verified"
    REJECTED = "rejected"
    RETRACTED = "retracted"


@dataclass
class Entry:
    """One claim: `answer` for `query`, with provenance."""

    key: int
    query: Hashable
    answer: Hashable
    source: str
    round: int
    evidence: dict[str, Any] = field(default_factory=dict)
    parents: tuple[int, ...] = ()
    status: Status = Status.CONJECTURE
    verifier: str | None = None
    update: Any = None
    oracle_truth: float | None = None   # metrics only; never read by admission logic

    @property
    def is_verified(self) -> bool:
        return self.status is Status.VERIFIED


@dataclass(frozen=True)
class Event:
    kind: str            # propose | admit | reject | retract | demote
    key: int
    round: int
    detail: str = ""


@dataclass
class Ledger:
    entries: dict[int, Entry] = field(default_factory=dict)
    log: list[Event] = field(default_factory=list)
    _next: int = 0

    # ------------------------------------------------------------ transitions
    def propose(self, query: Hashable, answer: Hashable, source: str, rnd: int = 0, *,
                parents: Iterable[int] = (), oracle_truth: float | None = None,
                **evidence: Any) -> Entry:
        """Add a conjecture. Parents are the entries this claim was derived from."""
        ps = tuple(parents)
        for p in ps:
            if p not in self.entries:
                raise LedgerError(f"unknown parent {p}")
        e = Entry(self._next, query, answer, source, rnd, dict(evidence), ps,
                  oracle_truth=oracle_truth)
        self.entries[e.key] = e
        self._next += 1
        self.log.append(Event("propose", e.key, rnd, source))
        return e

    def admit(self, key: int, verifier: str, rnd: int = 0, update: Any = None) -> Entry:
        """Move a conjecture to the verified store. A verifier must be named, and
        every parent must already be verified (no verified claim rests on a guess)."""
        e = self._get(key)
        if e.status is not Status.CONJECTURE:
            raise LedgerError(f"entry {key} is {e.status.value}, not a conjecture")
        if not verifier or not verifier.strip():
            raise LedgerError("admission requires a named verifier")
        unverified = [p for p in e.parents if not self.entries[p].is_verified]
        if unverified:
            raise LedgerError(f"parents not verified: {unverified}")
        e.status, e.verifier, e.update = Status.VERIFIED, verifier.strip(), update
        self.log.append(Event("admit", key, rnd, e.verifier))
        return e

    def reject(self, key: int, rnd: int = 0, reason: str = "") -> Entry:
        e = self._get(key)
        if e.status is not Status.CONJECTURE:
            raise LedgerError(f"only conjectures can be rejected (entry {key} is {e.status.value})")
        e.status = Status.REJECTED
        self.log.append(Event("reject", key, rnd, reason))
        return e

    def retract(self, key: int, rnd: int = 0, reason: str = "") -> list[Any]:
        """Retract a verified entry and demote its verified descendants back to
        conjectures. Returns the updates to undo (retracted first, then descendants)."""
        e = self._get(key)
        if not e.is_verified:
            raise LedgerError(f"only verified entries can be retracted (entry {key} is {e.status.value})")
        undo = self._take_update(e)
        e.status = Status.RETRACTED
        self.log.append(Event("retract", key, rnd, reason))
        for d in self.descendants(key):
            de = self.entries[d]
            if de.is_verified:
                undo += self._take_update(de)
                de.status, de.verifier = Status.CONJECTURE, None
                self.log.append(Event("demote", d, rnd, f"parent {key} retracted"))
        return undo

    def rollback(self, to_round: int, reason: str = "rollback") -> list[Any]:
        """Retract every admission made after `to_round` (latest first)."""
        admitted_after = [ev.key for ev in self.log if ev.kind == "admit" and ev.round > to_round]
        undo: list[Any] = []
        for k in reversed(admitted_after):
            if self.entries[k].is_verified:
                undo += self.retract(k, to_round, reason)
        return undo

    # -------------------------------------------------------------- queries
    def verified(self) -> list[Entry]:
        return [e for e in self.entries.values() if e.status is Status.VERIFIED]

    def conjectures(self) -> list[Entry]:
        return [e for e in self.entries.values() if e.status is Status.CONJECTURE]

    def by_query(self, query: Hashable, status: Status | None = None) -> list[Entry]:
        return [e for e in self.entries.values()
                if e.query == query and (status is None or e.status is status)]

    def children(self, key: int) -> list[int]:
        return [e.key for e in self.entries.values() if key in e.parents]

    def descendants(self, key: int) -> list[int]:
        seen: list[int] = []
        stack = self.children(key)
        while stack:
            k = stack.pop()
            if k not in seen:
                seen.append(k)
                stack.extend(self.children(k))
        return seen

    def precision(self) -> float:
        """Share of verified entries whose oracle truth is 1 (metrics only)."""
        v = [e.oracle_truth for e in self.verified() if e.oracle_truth is not None]
        return sum(v) / len(v) if v else float("nan")

    def counts(self) -> dict[str, int]:
        out = {s.value: 0 for s in Status}
        for e in self.entries.values():
            out[e.status.value] += 1
        return out

    # ----------------------------------------------------------- replay/io
    def state(self) -> dict[int, str]:
        return {k: e.status.value for k, e in self.entries.items()}

    def replay_state(self) -> dict[int, str]:
        """Recompute every entry's status from the event log alone."""
        st: dict[int, str] = {}
        for ev in self.log:
            st[ev.key] = {"propose": "conjecture", "admit": "verified", "reject": "rejected",
                          "retract": "retracted", "demote": "conjecture"}[ev.kind]
        return st

    def to_dict(self) -> dict[str, Any]:
        """JSON-ready snapshot (updates are not serialised)."""
        return {
            "entries": [
                {"key": e.key, "query": e.query, "answer": e.answer, "source": e.source, "round": e.round,
                 "evidence": e.evidence, "parents": list(e.parents), "status": e.status.value,
                 "verifier": e.verifier, "oracle_truth": e.oracle_truth}
                for e in self.entries.values()
            ],
            "log": [[ev.kind, ev.key, ev.round, ev.detail] for ev in self.log],
            "next": self._next,
        }

    @classmethod
    def from_dict(cls, d: dict[str, Any]) -> Ledger:
        led = cls()
        for r in d["entries"]:
            led.entries[r["key"]] = Entry(r["key"], r["query"], r["answer"], r["source"], r["round"],
                                          r["evidence"], tuple(r["parents"]), Status(r["status"]),
                                          r["verifier"], None, r["oracle_truth"])
        led.log = [Event(*x) for x in d["log"]]
        led._next = d["next"]
        return led

    # ------------------------------------------------------------- helpers
    def _get(self, key: int) -> Entry:
        try:
            return self.entries[key]
        except KeyError as err:
            raise LedgerError(f"unknown entry {key}") from err

    @staticmethod
    def _take_update(e: Entry) -> list[Any]:
        u, e.update = e.update, None
        return [] if u is None else [u]
