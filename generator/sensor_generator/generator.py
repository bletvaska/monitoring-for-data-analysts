"""Replays the sensor dataset as small CSV batches written to raw/ once per batch interval."""
from __future__ import annotations

import argparse
import logging
import time

import numpy as np
import pandas as pd

from .config import (
    BATCH_ID_COLUMN,
    BATCH_ID_FORMAT,
    EVENT_TIME_COLUMN,
    INGESTED_AT_COLUMN,
    OUTPUT_COLUMNS,
    RAW_PREFIX,
    STATE_KEY,
    TIME_FORMAT,
    Settings,
)
from .dataset import load_dataset
from .faults import (
    DELAY,
    DUPLICATE_BATCH,
    active,
    apply_row_faults,
    apply_schema_faults,
    load_control,
    save_control,
)
from .replay import Replay, ReplayState
from .storage import Storage, create_storage

log = logging.getLogger("sensor_generator")

RESEND_SUFFIX = "_resend"


def utc_now() -> pd.Timestamp:
    return pd.Timestamp.now(tz="UTC")


def raw_key(ingested_at: pd.Timestamp, batch_id: str, suffix: str = "") -> str:
    return (
        f"{RAW_PREFIX}/ingest_date={ingested_at:%Y-%m-%d}/ingest_hour={ingested_at:%H}/"
        f"batch_{batch_id}{suffix}.csv"
    )


def format_batch(batch: pd.DataFrame, batch_id: str, ingested_at: pd.Timestamp) -> pd.DataFrame:
    """Add batch_id and ingested_at and put the columns in the output order."""
    out = batch.copy()
    out.insert(0, BATCH_ID_COLUMN, batch_id)
    out[INGESTED_AT_COLUMN] = ingested_at.strftime(TIME_FORMAT)
    out[EVENT_TIME_COLUMN] = pd.to_datetime(out[EVENT_TIME_COLUMN], utc=True).dt.strftime(TIME_FORMAT)
    return out[list(OUTPUT_COLUMNS)]


def save_state(storage: Storage, state: ReplayState) -> None:
    storage.put_text(STATE_KEY, state.to_json(), content_type="application/json")


def load_or_create_state(storage: Storage, settings: Settings, now: pd.Timestamp, reset: bool) -> ReplayState:
    text = None if reset else storage.get_text(STATE_KEY)
    if text:
        state = ReplayState.from_json(text)
        log.info("Continuing replay started at %s (speed %sx)", state.wall_start, state.speed)
        return state
    state = ReplayState.fresh(now, settings.speed, pd.Timedelta(days=settings.history_days))
    save_state(storage, state)
    log.info("Starting a new stream at %s (speed %sx, after %s days of history)", now, settings.speed, settings.history_days)
    return state


class Generator:
    def __init__(self, settings: Settings, storage: Storage, replay: Replay, state: ReplayState) -> None:
        self._settings = settings
        self._storage = storage
        self._replay = replay
        self._state = state
        self._rng = np.random.default_rng()
        self._held: list[tuple[str, pd.DataFrame]] = []

    def run(self, max_batches: int | None = None) -> None:
        interval = pd.Timedelta(seconds=self._settings.batch_seconds)
        window_start = utc_now().floor(interval)
        produced = 0
        while max_batches is None or produced < max_batches:
            window_end = window_start + interval
            wait = (window_end - utc_now()).total_seconds()
            if wait > 0:
                time.sleep(wait)
            self.process_window(window_start, window_end)
            window_start = window_end
            produced += 1

    def process_window(self, start: pd.Timestamp, end: pd.Timestamp) -> None:
        control = load_control(self._storage)
        self._apply_speed(control, start)

        batch_id = end.strftime(BATCH_ID_FORMAT)
        batch = self._replay.rows_between(self._state, start, end)
        batch = apply_row_faults(batch, control, self._rng)

        if active(control, DELAY):
            self._held.append((batch_id, batch))
            log.warning("Delay fault: holding batch %s (%d batches held)", batch_id, len(self._held))
            return

        for held_id, held_batch in self._held:
            self._write(held_id, held_batch, control)
        self._held.clear()

        self._write(batch_id, batch, control)
        self._maybe_duplicate(batch_id, batch, control)

    def _apply_speed(self, control: dict, wall: pd.Timestamp) -> None:
        speed = control.get("speed")
        if speed and float(speed) != self._state.speed:
            self._state = self._state.reanchored(wall, float(speed))
            save_state(self._storage, self._state)
            log.info("Speed changed to %sx", self._state.speed)

    def _write(self, batch_id: str, batch: pd.DataFrame, control: dict, suffix: str = "") -> None:
        ingested_at = utc_now()
        out = apply_schema_faults(format_batch(batch, batch_id, ingested_at), control)

        key = raw_key(ingested_at, batch_id, suffix)
        self._storage.put_text(key, out.to_csv(index=False), content_type="text/csv")
        log.info("Wrote %s (%d rows)", key, len(out))

    def _maybe_duplicate(self, batch_id: str, batch: pd.DataFrame, control: dict) -> None:
        fault = active(control, DUPLICATE_BATCH)
        if not fault:
            return
        self._write(batch_id, batch, control, suffix=RESEND_SUFFIX)
        remaining = int(fault.get("count", 1)) - 1
        fault["count"] = remaining
        if remaining <= 0:
            fault["enabled"] = False
        save_control(self._storage, control)


def main(argv: list[str] | None = None) -> None:
    parser = argparse.ArgumentParser(description="Replays the Intel Lab dataset as CSV batches.")
    parser.add_argument("--max-batches", type=int, help="stop after this many batches (for testing)")
    parser.add_argument("--reset", action="store_true", help="start a new stream now (history is not written, see history.py)")
    args = parser.parse_args(argv)

    logging.basicConfig(level=logging.INFO, format="%(asctime)s %(levelname)s %(message)s")
    settings = Settings.from_env()
    storage = create_storage(settings)

    data = load_dataset(settings.dataset_path, settings.time_column)
    replay = Replay(data, pd.Timedelta(hours=settings.loop_gap_hours))
    rows_per_batch = len(data) / replay.cycle.total_seconds() * settings.speed * settings.batch_seconds
    log.info(
        "Dataset: %d rows over %s; one loop lasts %s of wall time; about %.0f rows per batch",
        len(data), replay.span, replay.cycle / settings.speed, rows_per_batch,
    )

    state = load_or_create_state(storage, settings, utc_now().floor(f"{settings.batch_seconds}s"), args.reset)
    Generator(settings, storage, replay, state).run(args.max_batches)


if __name__ == "__main__":
    main()
