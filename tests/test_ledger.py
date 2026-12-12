import json
from dataclasses import FrozenInstanceError

import numpy as np
import pytest

from kledger import ContradictionDetector, Ledger, LedgerError, RelationGraph, Status


def test_lifecycle_and_counts():
    led = Ledger()
    a = led.propose("q1", "A", "gen0", 0, conf=0.8, oracle_truth=1.0)
    b = led.propose("q2", "B", "gen1", 0, oracle_truth=0.0)
    led.admit(a.key, "verifier", 1)
    led.reject(b.key, 1, "verifier said no")
    assert a.status is Status.VERIFIED and a.verifier == "verifier"
    assert led.counts() == {"conjecture": 0, "verified": 1, "rejected": 1, "retracted": 0}
    assert led.precision() == 1.0
    assert a.evidence == {"conf": 0.8}


def test_admission_requires_verifier_and_conjecture():
    led = Ledger()
    a = led.propose("q", "A", "g")
    with pytest.raises(LedgerError):
        led.admit(a.key, "")
    led.admit(a.key, "v")
    with pytest.raises(LedgerError):
        led.admit(a.key, "v")           # already verified
    with pytest.raises(LedgerError):
        led.reject(a.key)               # only conjectures can be rejected
    with pytest.raises(LedgerError):
        led.admit(99, "v")


def test_verified_claim_cannot_rest_on_a_conjecture():
    led = Ledger()
    p = led.propose("q", "A", "g")
    c = led.propose("q2", "B", "g", parents=[p.key])
    with pytest.raises(LedgerError):
        led.admit(c.key, "v")
    led.admit(p.key, "v")
    led.admit(c.key, "v")
    with pytest.raises(LedgerError):
        led.propose("q3", "C", "g", parents=[42])


def test_retract_cascades_to_descendants_and_returns_updates():
    led = Ledger()
    root = led.propose("q", "A", "g")
    mid = led.propose("q2", "B", "g", parents=[root.key])
    leaf = led.propose("q3", "C", "g", parents=[mid.key])
    side = led.propose("q4", "D", "g")
    led.admit(root.key, "v", 0, update="u_root")
    led.admit(mid.key, "v", 1, update="u_mid")
    led.admit(leaf.key, "v", 2, update="u_leaf")
    led.admit(side.key, "v", 2, update="u_side")
    undo = led.retract(root.key, 3, "audit failed")
    assert undo == ["u_leaf", "u_mid", "u_root"]
    assert root.status is Status.RETRACTED
    assert mid.status is Status.CONJECTURE and leaf.status is Status.CONJECTURE
    assert side.status is Status.VERIFIED
    assert led.retract(side.key) == ["u_side"]
    with pytest.raises(LedgerError):
        led.retract(side.key)


def test_rollback_restores_model_weights_exactly():
    rng = np.random.default_rng(0)
    W0 = rng.normal(size=(4, 3))
    W = W0.copy()
    led = Ledger()
    for t in range(6):
        e = led.propose(f"q{t}", t, "g", t)
        dW = rng.normal(size=W.shape) * 0.1
        W += dW
        led.admit(e.key, "v", t, update=dW)
    W_at_2 = W0 + sum(led.entries[k].update for k in range(3))
    for u in led.rollback(to_round=2):
        W -= u
    assert np.allclose(W, W_at_2)
    assert [e.key for e in led.verified()] == [0, 1, 2]


def test_log_replay_matches_state():
    led = Ledger()
    keys = [led.propose(f"q{i}", i, "g", parents=[0] if i > 1 else []).key for i in range(5)]
    led.admit(keys[0], "v")
    for k in keys[2:4]:
        led.admit(k, "v")
    led.reject(keys[1])
    led.retract(keys[0])
    assert led.replay_state() == led.state()


def test_json_roundtrip():
    led = Ledger()
    a = led.propose("q", "A", "g", 0, oracle_truth=1.0, score=0.7)
    led.propose("q", "B", "g", 0, parents=[a.key])
    led.admit(a.key, "v", 1, update=np.ones(3))
    d = json.loads(json.dumps(led.to_dict()))
    back = Ledger.from_dict(d)
    assert back.state() == led.state()
    assert back.log == led.log
    assert back.entries[1].parents == (0,)
    assert back.propose("q9", "Z", "g").key == 2


def test_functional_and_explicit_contradictions():
    led = Ledger()
    a = led.propose("capital", "Paris", "g1")
    b = led.propose("capital", "Lyon", "g2")
    c = led.propose("tags", "x", "g1")
    d = led.propose("tags", "y", "g2")
    e = led.propose("claim", "p", "g1")
    f = led.propose("claim2", "not p", "g2")
    for x in (a, b, c, d, e, f):
        led.admit(x.key, "v")
    rg = RelationGraph(led)
    rg.relate(e.key, f.key, "contradicts")
    found = ContradictionDetector(multi_answer_queries={"tags"}).find(led, rg)
    kinds = sorted((x.kind, x.keys) for x in found)
    assert kinds == [("explicit", (4, 5)), ("functional", (0, 1))]
    led.retract(b.key)
    assert all(x.query != "capital" for x in ContradictionDetector({"tags"}).find(led, rg))


def test_relation_validation():
    led = Ledger()
    a, b = led.propose("q", 1, "g"), led.propose("q", 2, "g")
    rg = RelationGraph(led)
    with pytest.raises(ValueError):
        rg.relate(a.key, b.key, "loves")
    with pytest.raises(ValueError):
        rg.relate(a.key, a.key, "supports")
    with pytest.raises(ValueError):
        rg.relate(a.key, b.key, "supports", weight=0.0)
    with pytest.raises(LedgerError):
        rg.relate(a.key, 77, "supports")
    rg.relate(a.key, b.key, "supports", 0.6)
    assert len(rg.neighbours(a.key)) == 1


def test_exporters_if_installed():
    led = Ledger()
    a = led.propose("q", "A", "g")
    b = led.propose("q2", "B", "g", parents=[a.key])
    led.admit(a.key, "v")
    rg = RelationGraph(led)
    rg.relate(a.key, b.key, "precedes", 0.8)
    nx = pytest.importorskip("networkx")
    from kledger import to_networkx
    g = to_networkx(led, rg)
    assert isinstance(g, nx.MultiDiGraph) and g.number_of_edges() == 2
    pytest.importorskip("tbg")
    pytest.importorskip("sna")
    from kledger import to_sna, to_tbg
    tg = to_tbg(rg)
    assert tg.get_edge(f"c{a.key}", f"c{b.key}").p_forward == pytest.approx(0.9)
    nodes, edges = to_sna(led, rg)
    assert len(nodes) == 2 and len(edges) == 2
    from sna import NarrativeStabilityAnalyzer
    assert np.isfinite(NarrativeStabilityAnalyzer().analyze(nodes, edges).stability_score)


def test_retract_reverses_admissions_across_sibling_branches():
    led = Ledger()
    root = led.propose("root", 10, "g")
    first = led.propose("left", 20, "g", parents=[root.key])
    second = led.propose("right", 30, "g", parents=[root.key])
    leaf = led.propose("leaf", 40, "g", parents=[first.key, second.key])
    current = 0
    for entry in (root, second, first, leaf):
        led.admit(entry.key, "v", update=current)
        current = entry.answer
    undo = led.retract(root.key)
    assert undo == [20, 30, 10, 0]
    for previous in undo:
        current = previous
    assert current == 0
    assert led.replay_state() == led.state()


def test_snapshot_keeps_updates_for_rollback():
    led = Ledger()
    a = led.propose("root", "yes", "g")
    b = led.propose("derived", "yes", "g", parents=[a.key])
    array = np.array([[1, 2], [3, 4]], dtype=">i2")
    led.admit(a.key, "v", rnd=2, update={"previous": (0, 1)})
    led.admit(b.key, "v", rnd=3, update=array)
    back = Ledger.from_dict(json.loads(json.dumps(led.to_dict())))
    undo = back.rollback(1)
    np.testing.assert_array_equal(undo[0], array)
    assert undo[0].dtype == array.dtype
    assert undo[1] == {"previous": (0, 1)}
    assert back.rollback(1) == []
    assert back.replay_state() == back.state() == {0: "retracted", 1: "retracted"}


def test_legacy_snapshot_reads_but_withdrawal_requires_explicit_opt_in():
    led = Ledger()
    a = led.propose(("root", 1), "yes", "g")
    led.admit(a.key, "v", rnd=2)
    old = led.to_dict()
    old.pop("version")
    old.pop("relations")
    old["entries"][0]["query"] = ["root", 1]
    old["entries"][0].pop("update")
    back = Ledger.from_dict(json.loads(json.dumps(old)))
    assert back.by_query(("root", 1))[0].is_verified
    back = Ledger.from_dict(json.loads(json.dumps(back.to_dict())))
    log_before = back.log
    with pytest.raises(LedgerError, match="legacy snapshot lacks undo data"):
        back.rollback(1)
    assert back.entries[a.key].is_verified
    assert back.log == log_before
    assert back.rollback(1, allow_missing_updates=True) == []
    assert back.entries[a.key].status is Status.RETRACTED


def test_public_entries_and_event_log_are_read_only_live_views():
    led = Ledger()
    a = led.propose("q", 1, "g")
    entries = led.entries
    with pytest.raises(FrozenInstanceError):
        a.status = Status.VERIFIED
    with pytest.raises(TypeError):
        entries[a.key] = a
    with pytest.raises(AttributeError):
        led.log.append(led.log[0])
    assert not led.verified()
    led.admit(a.key, "v")
    assert entries[a.key].is_verified
    assert a.verifier == "v"
    snapshot = led.to_dict()
    snapshot["entries"][0]["verifier"] = "other verifier"
    with pytest.raises(LedgerError, match="invalid verification"):
        Ledger.from_dict(snapshot)


def test_hashable_values_and_relations_survive_json_round_trip():
    led = Ledger()
    q = ("capital", frozenset({"France"}))
    a = led.propose(q, ("Paris", b"75"), "g", __kledger_type__="custom")
    b = led.propose(q, ("Lyon", b"69"), "g")
    led.admit(a.key, "v")
    led.admit(b.key, "v")
    edge = RelationGraph(led).relate(a.key, b.key, "contradicts", 0.5, rnd=2)
    detector = ContradictionDetector()
    back = Ledger.from_dict(json.loads(json.dumps(led.to_dict())))
    assert [e.answer for e in back.by_query(q)] == [("Paris", b"75"), ("Lyon", b"69")]
    assert dict(back.entries[a.key].evidence) == {"__kledger_type__": "custom"}
    assert back.relations.edges == (edge,)
    assert set(detector.find(back)) == set(detector.find(led))
    assert {item.kind for item in detector.find(back)} == {"functional", "explicit"}
    assert back.log == led.log
    assert back.replay_state() == back.state()


def test_derives_relation_controls_admission_and_cascade():
    led = Ledger()
    a = led.propose("root", "yes", "g")
    b = led.propose("derived", "yes", "g")
    led.relations.relate(a.key, b.key, "derives")
    assert b.parents == (a.key,)
    with pytest.raises(LedgerError, match="cycle"):
        led.relations.relate(b.key, a.key, "derives")
    with pytest.raises(LedgerError, match="parents not verified"):
        led.admit(b.key, "v")
    led.admit(a.key, "v")
    led.admit(b.key, "v")
    graph = pytest.importorskip("networkx")
    from kledger import to_networkx

    exported = to_networkx(led)
    assert isinstance(exported, graph.MultiDiGraph)
    assert exported.number_of_edges() == 1
    back = Ledger.from_dict(json.loads(json.dumps(led.to_dict())))
    back.retract(a.key)
    assert back.entries[b.key].status is Status.CONJECTURE


def test_snapshot_does_not_silently_drop_opaque_updates():
    led = Ledger()
    a = led.propose("q", 1, "g")
    update = object()
    led.admit(a.key, "v", update=update)
    with pytest.raises(TypeError, match="unsupported snapshot value"):
        led.to_dict()
    assert led.retract(a.key) == [update]


def test_rollback_orders_cascading_and_independent_updates_together():
    led = Ledger()
    root = led.propose("root", 1, "g")
    child = led.propose("child", 2, "g", parents=[root.key])
    independent = led.propose("independent", 3, "g")
    led.admit(root.key, "v", rnd=3, update="root")
    led.admit(independent.key, "v", rnd=4, update="independent")
    led.admit(child.key, "v", rnd=1, update="child")
    assert led.rollback(2) == ["child", "independent", "root"]
    assert led.replay_state() == led.state()
    assert child.status is Status.CONJECTURE
    assert independent.status is Status.RETRACTED
