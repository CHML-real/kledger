"""kledger: a two-store knowledge ledger (conjectures vs verified knowledge)
with provenance, typed relations, contradiction detection, cascading
retraction and rollback.

Contributors
------------
이채문 (Chaemun Lee)  https://github.com/CHML-real   author
Claude (Anthropic)                                  co-author
"""

from .core import Entry, Event, Ledger, LedgerError, Status
from .export import to_networkx, to_sna, to_tbg
from .relations import KINDS, Contradiction, ContradictionDetector, RelationEdge, RelationGraph

__version__ = "0.1.0"
__author__ = "Chaemun Lee"

__all__ = [
    "KINDS",
    "Contradiction",
    "ContradictionDetector",
    "Entry",
    "Event",
    "Ledger",
    "LedgerError",
    "RelationEdge",
    "RelationGraph",
    "Status",
    "to_networkx",
    "to_sna",
    "to_tbg",
]
