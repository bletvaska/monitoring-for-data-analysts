"""Mapping wall-clock time to dataset time and replaying the dataset in an endless loop.

Terms:
- wall time: the real clock of the machine running the generator
- replay offset: how far into the endless looped stream we are (0 = first row of the dataset)
- event time: the simulated timestamp written to the output; it starts at the moment the replay
  started and runs `speed` times faster than the wall clock
"""
from __future__ import annotations

import json
from dataclasses import dataclass

import numpy as np
import pandas as pd

from .config import EVENT_TIME_COLUMN, ORIGINAL_TIME_COLUMN


@dataclass(frozen=True)
class ReplayState:
    wall_start: pd.Timestamp
    sim_start: pd.Timestamp
    replay_start: pd.Timedelta
    speed: float

    @classmethod
    def fresh(cls, now: pd.Timestamp, speed: float, history: pd.Timedelta = pd.Timedelta(0)) -> "ReplayState":
        """Stream starts at `now` with the dataset row that lies `history` after its first row.

        The rows before it are the history (see history.py); their event times end at `now`.
        """
        return cls(wall_start=now, sim_start=now, replay_start=history, speed=speed)

    def replay_offset(self, wall: pd.Timestamp) -> pd.Timedelta:
        return self.replay_start + (wall - self.wall_start) * self.speed

    def sim_time(self, wall: pd.Timestamp) -> pd.Timestamp:
        return self.sim_start + (wall - self.wall_start) * self.speed

    def reanchored(self, wall: pd.Timestamp, speed: float) -> "ReplayState":
        """Change speed at `wall` so that event time and dataset position continue without a jump."""
        return ReplayState(wall, self.sim_time(wall), self.replay_offset(wall), speed)

    def to_json(self) -> str:
        return json.dumps(
            {
                "wall_start": self.wall_start.isoformat(),
                "sim_start": self.sim_start.isoformat(),
                "replay_start_seconds": self.replay_start.total_seconds(),
                "speed": self.speed,
            },
            indent=2,
        )

    @classmethod
    def from_json(cls, text: str) -> "ReplayState":
        raw = json.loads(text)
        return cls(
            wall_start=pd.Timestamp(raw["wall_start"]),
            sim_start=pd.Timestamp(raw["sim_start"]),
            replay_start=pd.Timedelta(seconds=raw["replay_start_seconds"]),
            speed=float(raw["speed"]),
        )


class Replay:
    """Selects dataset rows for a wall-clock window, looping the dataset with a gap between cycles."""

    def __init__(self, data: pd.DataFrame, loop_gap: pd.Timedelta) -> None:
        start = data[ORIGINAL_TIME_COLUMN].iloc[0]
        offsets = data[ORIGINAL_TIME_COLUMN] - start
        self._data = data.drop(columns=[ORIGINAL_TIME_COLUMN]).reset_index(drop=True)
        self._offsets_ns = offsets.to_numpy(dtype="timedelta64[ns]").astype(np.int64)
        self.span = offsets.iloc[-1]
        self.cycle = self.span + loop_gap

    def rows_between(
        self, state: ReplayState, wall_from: pd.Timestamp, wall_to: pd.Timestamp
    ) -> pd.DataFrame:
        cycle_ns = self.cycle.value
        lo_ns = state.replay_offset(wall_from).value
        hi_ns = state.replay_offset(wall_to).value
        replay_start_ns = state.replay_start.value

        parts = []
        cycle = lo_ns // cycle_ns
        while cycle * cycle_ns < hi_ns:
            base = cycle * cycle_ns
            local_lo = max(lo_ns, base) - base
            local_hi = min(hi_ns, base + cycle_ns) - base
            first, last = np.searchsorted(self._offsets_ns, [local_lo, local_hi], side="left")
            if last > first:
                part = self._data.iloc[first:last].copy()
                replay_ns = self._offsets_ns[first:last] + base - replay_start_ns
                part.insert(0, EVENT_TIME_COLUMN, state.sim_start + pd.to_timedelta(replay_ns, unit="ns"))
                parts.append(part)
            cycle += 1

        if not parts:
            empty = self._data.iloc[0:0].copy()
            empty.insert(0, EVENT_TIME_COLUMN, pd.Series(dtype="datetime64[ns, UTC]"))
            return empty
        return pd.concat(parts, ignore_index=True)
