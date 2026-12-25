"""How many times each kind of node and edge has been written, so a list worked out from the graph
can be kept from one change to the next until something it was made from is written.

Everything a ``Maintenance`` works out is forgotten at every event. Raising thousands of jobs in one
run writes thousands of events, none of which touch a package or a product's design, and working both
lists out again for each job made the run slower with every asset: ``Maintenance._until_written``
keeps them while these counts stand still."""


class Marks:
    """A store's counts, by the name of a node's label or an edge's type. A store counts what it
    writes, and everything at once when the graph may have changed in a way it didn't see (a rebuild,
    a rollback, another process's events)."""

    def __init__(self) -> None:
        self._counts: dict[str, int] = {}
        self._everything = 0
        self._applied: int | None = None

    def wrote(self, name: str) -> None:
        self._counts[name] = self._counts.get(name, 0) + 1

    def wrote_everything(self) -> None:
        self._everything += 1

    def applied(self, seq: int, own: bool = False) -> None:
        """The graph is applied up to ``seq``; ``own``: this store just applied it. Found anywhere
        else than where this store left it, another process wrote to the same graph."""
        if not own and seq != self._applied:
            self.wrote_everything()
        self._applied = seq

    def of(self, names: tuple[str, ...]) -> tuple[int, ...]:
        """The counts of these names: the same twice means none of them was written in between.
        Read before the graph is, so a write while reading shows as a change."""
        return self._everything, *(self._counts.get(name, 0) for name in names)
