"""Shared shapes for RBD importers.

Every format module (``blocksim``, ``openpsa``, ``galileo``) exposes::

    sniff(data: bytes, filename: str) -> bool
    parse(data: bytes, filename: str) -> list[ImportedDiagram]

``parse`` returns one :class:`ImportedDiagram` per diagram in the file. Its
``graph`` is a *compact* graph — the shape :func:`backend.services.rbd_graph.normalize_graph`
accepts (the same one the assistant and the MCP server write): nodes with ids
``"input"`` and ``"output"`` plus ``component`` / ``knode`` / ``standby`` /
``series`` / ``parallel`` nodes, inline ``{distribution_id, params}`` models,
and optional ``repairable`` and ``ccf_groups``. Anything the source file holds
that Reliafy can't represent goes in ``warnings`` (imported approximately) or
makes the importer raise :class:`RbdImportError` (can't be imported honestly).
"""

from __future__ import annotations

from dataclasses import dataclass, field
from typing import Callable, Optional

# Uploads are untrusted: cap the raw file and anything we decompress from it.
MAX_UPLOAD_BYTES = 50 * 1024 * 1024
MAX_DECOMPRESSED_BYTES = 200 * 1024 * 1024


class RbdImportError(ValueError):
    """A file that can't be imported (user-facing text)."""


@dataclass
class ImportedDiagram:
    name: str
    graph: dict
    warnings: list[str] = field(default_factory=list)
    source_format: str = ""
    #: Those of ``warnings`` that hold only while the diagram is non-repairable: the builder takes
    #: them down once it's switched to Repairable.
    non_repairable_notes: list[str] = field(default_factory=list)
    #: ``links(saved_model, saved_rbd, named)`` restores links to the importing
    #: user's saved models / diagrams (see :func:`.link_references`); None
    #: for formats that carry none.
    links: Optional[Callable] = field(default=None, repr=False, compare=False)
    #: Fault-tree formats (Open-PSA, Galileo): ``(gate tree, {event: fixed
    #: probability}, the file's own notes)`` before conversion, so the file can land as a fault
    #: tree instead (:func:`backend.services.fault_trees.from_imported`).
    fault_tree: Optional[tuple] = field(default=None, repr=False, compare=False)
