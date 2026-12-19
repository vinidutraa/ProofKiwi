"""GhostPremise dependency graph. Edges point from a goal to its requirements."""

from __future__ import annotations

from collections import deque
from dataclasses import dataclass
from graphlib import CycleError, TopologicalSorter


@dataclass(frozen=True)
class Graph:
    dependencies: dict[str, tuple[str, ...]]
    order: tuple[str, ...]

    @classmethod
    def build(cls, edges: dict[str, tuple[str, ...]]) -> Graph:
        for node, needs in edges.items():
            missing = set(needs).difference(edges)
            if missing:
                raise ValueError(f"{node}: missing requirements {sorted(missing)}")
        try:
            order = tuple(TopologicalSorter(edges).static_order())
        except CycleError as exc:
            raise ValueError("dependency cycle: " + " -> ".join(exc.args[1])) from exc
        return cls(edges, order)

    def paths(self, node: str, *, reverse: bool = False) -> dict[str, list[str]]:
        """Return one shortest path to each reachable node, including the start."""
        if node not in self.dependencies:
            raise ValueError(f"unknown node: {node}")
        edges = self.dependencies
        if reverse:
            outgoing = {name: [] for name in edges}
            for goal, needs in edges.items():
                for requirement in needs:
                    outgoing[requirement].append(goal)
            edges = {name: tuple(sorted(targets)) for name, targets in outgoing.items()}
        paths = {node: [node]}
        queue = deque([node])
        while queue:
            current = queue.popleft()
            for target in edges[current]:
                if target not in paths:
                    paths[target] = [*paths[current], target]
                    queue.append(target)
        return paths
