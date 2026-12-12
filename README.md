# kledger

A two-store knowledge ledger for generative systems: conjectures and verified knowledge are kept apart,
every claim carries provenance, and every change is an event in an append-only log.

- **Admission needs a named verifier**, and a claim can be verified only when all claims it was derived
  from are verified. Nothing unverified enters the verified store.
- **Cascading retraction**: retracting a claim demotes every verified claim derived from it back to a
  conjecture.
- **Rollback with undo payloads**: an admission can carry the update it caused (for example a model-weight
  change). `retract` and `rollback` return those updates so the caller can undo them exactly.
- **Typed relations** (`supports`, `contradicts`, `refines`, `derives`, `precedes`) and a
  **contradiction detector** (one query with several verified answers, or an explicit `contradicts` edge).
- **Replayable**: the event log alone reproduces every entry's status; JSON round trip.
- Exporters to networkx, spectral-narrative-analysis and temporal-belief-graph (optional).

No required dependencies.

## Install

```bash
pip install kledger
pip install "kledger[graph]"   # networkx exporter
pip install "kledger[chml]"    # tbg / sna exporters
```

## Quick start

```python
from kledger import Ledger, RelationGraph, ContradictionDetector

led = Ledger()
a = led.propose("capital_of_fr", "Paris", source="gen-0", rnd=0, confidence=0.82)
b = led.propose("capital_of_fr", "Lyon", source="gen-1", rnd=0, confidence=0.40)
led.admit(a.key, verifier="retrieval-check", rnd=1, update=None)
led.reject(b.key, rnd=1, reason="no supporting source")

d = led.propose("population_of_capital", 2.1e6, source="gen-0", rnd=2, parents=[a.key])
led.admit(d.key, verifier="census-lookup", rnd=2)

undo = led.retract(a.key, rnd=3, reason="audit")   # d is demoted to a conjecture
print(led.counts())
print(ContradictionDetector().find(led))
```

## Contributors

- 이채문 (Chaemun Lee) — [CHML-real](https://github.com/CHML-real), author
- Claude (Anthropic) — co-author

## License

MIT
