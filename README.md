# kledger

[![PyPI](https://img.shields.io/pypi/v/kledger)](https://pypi.org/project/kledger/) [![Python](https://img.shields.io/pypi/pyversions/kledger)](https://pypi.org/project/kledger/) [![CI](https://github.com/CHML-real/kledger/actions/workflows/ci.yml/badge.svg)](https://github.com/CHML-real/kledger/actions/workflows/ci.yml) [![License: CHML Restricted](https://img.shields.io/badge/license-CHML%20Restricted-red.svg)](LICENSE)

A two-store knowledge ledger for generative systems: conjectures and verified knowledge are kept apart,
each entry records its source and parent claims, and every change is an event in an append-only log.

- **Admission needs a named verifier**, and a claim can be verified only when all claims it was derived
  from are verified. Nothing unverified enters the verified store.
- **Cascading retraction**: retracting a claim demotes every verified claim derived from it back to a
  conjecture.
- **Rollback with undo payloads**: an admission can carry the update it caused (for example a model-weight
  change). `retract` and `rollback` return the affected updates in reverse admission order.
- **Typed relations** (`supports`, `contradicts`, `refines`, `derives`, `precedes`) and a
  **contradiction detector** (one query with several verified answers, or an explicit `contradicts` edge).
- **Replayable**: the event log reproduces entry statuses, and JSON snapshots preserve relations
  and active undo data.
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

## Relations and snapshots

Use `ledger.relations.relate(parent.key, child.key, "derives")` to add a dependency while the
child is a conjecture. This has the same effect on admission and cascading retraction as adding
the parent in `propose(..., parents=[parent.key])`. All relation views for the same ledger share
the same edges. The detector and exporters use those edges by default.

`entries` provides read-only access to live entry objects, and `log` returns an immutable
sequence of events. Use the ledger methods to change entry status.

Use `json.dumps(ledger.to_dict())` and `Ledger.from_dict(json.loads(data))` to save and reload.
Snapshots support JSON scalars and containers, tuples, frozensets, bytes and NumPy arrays
with plain non-object dtypes. NumPy is required to load a snapshot containing arrays. You
can use arbitrary in-memory undo objects. Snapshot creation raises `TypeError` for values
outside the supported types.

Apply returned undo payloads in order. The caller supplies and applies the inverses to its
external state. If an update overlaps a later change that will remain active, the caller
must account for that change when applying the inverse.

Version 0.1.0 snapshots created before versioned snapshots omit undo data. They can still be
loaded. When such a claim would be withdrawn, the default operation raises `LedgerError`
before making any changes. Pass `allow_missing_updates=True` to proceed when any missing
external updates can be handled separately.

## Related packages

| Package | Role |
| --- | --- |
| [epistemic-space](https://pypi.org/project/epistemic-space/) | shared types: predictive simplex, partition lattice, prompt lattice, five-axis outcome, cost ledger |
| **kledger** (this package) | two-store knowledge ledger with an append-only event log |
| [epistemic-gate](https://pypi.org/project/epistemic-gate/) | validity gate, efficiency frontier and ontology gate on a MAPIE backend |
| [duens](https://pypi.org/project/duens/) | dual ensembles, error-correlation estimates and minority hypotheses |
| [leapsim](https://pypi.org/project/leapsim/) | simulation testbed built on the four packages above |
| [leapsim-bench](https://github.com/CHML-real/leapsim-bench) | benchmark runs; results also on [Hugging Face](https://huggingface.co/datasets/CHML-real/leapsim-bench) |

## Contributors

- 이채문 (Chaemun Lee) — [CHML-real](https://github.com/CHML-real), author
- Claude (Anthropic) — co-author

## License

CHML Restricted License (Korea Exclusion) v1.0 — see [LICENSE](LICENSE).
Use by nationals and legal entities of the Republic of Korea is not permitted, except for the author, Chaemun Lee (이채문).
Versions released before 2026-12-17 remain under the MIT License.
