"""Exporters to graph libraries (all optional imports)."""
from __future__ import annotations

from typing import Any

from .core import Ledger
from .relations import RelationGraph, _ledger_graph

__all__ = ["to_networkx", "to_sna", "to_tbg"]


def to_networkx(ledger: Ledger, graph: RelationGraph | None = None) -> Any:
    """networkx.MultiDiGraph: entries as nodes; provenance (`derives`) and relations as edges."""
    import networkx as nx

    edges = _ledger_graph(ledger, graph).edges
    explicit_derivations = {(edge.src, edge.dst) for edge in edges if edge.kind == "derives"}
    g = nx.MultiDiGraph()
    for e in ledger.entries.values():
        g.add_node(e.key, query=e.query, answer=e.answer, status=e.status.value, source=e.source)
        for p in e.parents:
            if (p, e.key) not in explicit_derivations:
                g.add_edge(p, e.key, kind="derives", weight=1.0)
    for r in edges:
        g.add_edge(r.src, r.dst, kind=r.kind, weight=r.weight)
    return g


def to_sna(ledger: Ledger, graph: RelationGraph | None = None) -> tuple[list[Any], list[Any]]:
    """(nodes, edges) for spectral-narrative-analysis. Node confidence = 0.9 if verified,
    0.5 if conjecture; rejected and retracted entries are left out."""
    from sna import NarrativeEdge, NarrativeNode

    relations = _ledger_graph(ledger, graph).edges
    explicit_derivations = {(edge.src, edge.dst) for edge in relations if edge.kind == "derives"}
    live = {k: e for k, e in ledger.entries.items() if e.status.value in ("verified", "conjecture")}
    nodes = [NarrativeNode(id=f"c{k}", label=f"{e.query}={e.answer}",
                           confidence=0.9 if e.is_verified else 0.5) for k, e in live.items()]
    edges = []
    for e in live.values():
        for p in e.parents:
            if p in live and (p, e.key) not in explicit_derivations:
                edges.append(NarrativeEdge(f"c{p}", f"c{e.key}", p_forward=0.9, confidence=0.9))
    for r in relations:
        if r.src in live and r.dst in live and r.kind in ("supports", "derives", "refines", "precedes"):
            edges.append(NarrativeEdge(f"c{r.src}", f"c{r.dst}", p_forward=0.5 + r.weight / 2,
                                       confidence=r.weight))
    return nodes, edges


def to_tbg(graph: RelationGraph) -> Any:
    """temporal-belief-graph BeliefGraph holding only `precedes` relations,
    which is the semantics tbg edges carry (P(source before target))."""
    from tbg import BeliefEdge, BeliefGraph, EventNode

    g = BeliefGraph()
    for e in graph.ledger.entries.values():
        g.add_node(EventNode(id=f"c{e.key}", label=f"{e.query}={e.answer}"))
    for r in graph.of_kind("precedes"):
        g.add_edge(BeliefEdge(source_id=f"c{r.src}", target_id=f"c{r.dst}", p_forward=0.5 + r.weight / 2))
    return g
