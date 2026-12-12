import json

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
    assert undo[0] == "u_root" and set(undo) == {"u_root", "u_mid", "u_leaf"}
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
