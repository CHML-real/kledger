"""Typed relations between claims and contradiction detection."""
from __future__ import annotations

from collections import defaultdict
from collections.abc import Hashable
from dataclasses import dataclass

from .core import Ledger, LedgerError

__all__ = ["KINDS", "Contradiction", "ContradictionDetector", "RelationEdge", "RelationGraph"]

KINDS = ("supports", "contradicts", "refines", "derives", "precedes")


@dataclass(frozen=True, slots=True)
class RelationEdge:
    src: int
    dst: int
    kind: str
    weight: float = 1.0

    def __post_init__(self) -> None:
        if self.kind not in KINDS:
            raise ValueError(f"kind must be one of {KINDS}")
        if self.src == self.dst:
            raise ValueError("a relation needs two different entries")
        if not 0.0 < self.weight <= 1.0:
            raise ValueError("weight must lie in (0, 1]")


@dataclass(frozen=True, slots=True)
class RelationGraph:
    """A view of the relations stored in a ledger."""

    ledger: Ledger

    @property
    def edges(self) -> tuple[RelationEdge, ...]:
        return tuple(self.ledger._relations)

    def relate(self, src: int, dst: int, kind: str, weight: float = 1.0, *, rnd: int = 0) -> RelationEdge:
        edge = RelationEdge(src, dst, kind, weight)
        self.ledger._add_relation(edge, rnd)
        return edge

    def of_kind(self, kind: str) -> list[RelationEdge]:
        return [e for e in self.edges if e.kind == kind]

    def neighbours(self, key: int) -> list[RelationEdge]:
        return [e for e in self.edges if key in (e.src, e.dst)]


@dataclass(frozen=True, slots=True)
class Contradiction:
    kind: str                 # "functional" | "explicit"
    keys: tuple[int, ...]
    query: Hashable | None = None


class ContradictionDetector:
    """Finds conflicts among *verified* entries.

    functional : one query, two or more different verified answers
                 (for queries that admit a single answer)
    explicit   : a `contradicts` relation between two verified entries
    """

    def __init__(self, multi_answer_queries: set[Hashable] | None = None) -> None:
        self.multi = multi_answer_queries or set()

    def find(self, ledger: Ledger, graph: RelationGraph | None = None) -> list[Contradiction]:
        out: list[Contradiction] = []
        groups: dict[Hashable, dict[Hashable, list[int]]] = defaultdict(lambda: defaultdict(list))
        for e in ledger.verified():
            groups[e.query][e.answer].append(e.key)
        for q, answers in groups.items():
            if q not in self.multi and len(answers) > 1:
                keys = tuple(sorted(k for ks in answers.values() for k in ks))
                out.append(Contradiction("functional", keys, q))
        graph = _ledger_graph(ledger, graph)
        for r in graph.of_kind("contradicts"):
            if ledger.entries[r.src].is_verified and ledger.entries[r.dst].is_verified:
                out.append(Contradiction("explicit", tuple(sorted((r.src, r.dst)))))
        return out


def _ledger_graph(ledger: Ledger, graph: RelationGraph | None) -> RelationGraph:
    if graph is None:
        return ledger.relations
    if graph.ledger is not ledger:
        raise LedgerError("relation graph belongs to a different ledger")
    return graph
