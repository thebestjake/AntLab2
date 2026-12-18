"""Per-ant and per-rule statistics.

Backs the stats panel: how many moves each ant performs of
each rule, and which states are appearing how often.
"""

from __future__ import annotations

from collections import Counter
from dataclasses import dataclass, field

from model.rules import Rule


@dataclass
class AntStats:
    """One ant's move tally, keyed by rule symbol."""

    moves_by_symbol: Counter[str] = field(default_factory=Counter)
    total_moves: int = 0

    def record(self, rule: Rule) -> None:
        self.moves_by_symbol[rule.symbol] += 1
        self.total_moves += 1

    def reset(self) -> None:
        self.moves_by_symbol.clear()
        self.total_moves = 0


@dataclass
class SimStats:
    """Aggregate stats for one simulation run.

    Cell-level counts (states, visits) live on World, which owns the cells;
    this class holds only what World cannot know, which is per-ant activity.
    Splitting it that way means there is no second copy of cell counts to
    keep in sync.
    """

    per_ant: dict[int, AntStats] = field(default_factory=dict)
    moves_by_symbol: Counter[str] = field(default_factory=Counter)
    step: int = 0

    def ensure_ant(self, ant_id: int) -> AntStats:
        stats = self.per_ant.get(ant_id)
        if stats is None:
            stats = AntStats()
            self.per_ant[ant_id] = stats
        return stats

    def record(self, ant_id: int, rule: Rule) -> None:
        self.ensure_ant(ant_id).record(rule)
        self.moves_by_symbol[rule.symbol] += 1

    def advance_step(self) -> None:
        self.step += 1

    def reset(self) -> None:
        """Clear all counters. Called when the world resets."""
        self.per_ant.clear()
        self.moves_by_symbol.clear()
        self.step = 0

    def drop_ant(self, ant_id: int) -> None:
        self.per_ant.pop(ant_id, None)

    # ---- views for the stats panel --------------------------------------
    def ant_rows(self) -> list[tuple[int, int, dict[str, int]]]:
        """(ant_id, total_moves, {symbol: count}) sorted by ant id."""
        return [
            (ant_id, stats.total_moves, dict(stats.moves_by_symbol))
            for ant_id, stats in sorted(self.per_ant.items())
        ]

    @property
    def total_moves(self) -> int:
        return sum(self.moves_by_symbol.values())
