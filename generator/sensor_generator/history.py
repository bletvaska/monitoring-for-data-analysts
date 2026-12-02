"""Uploads the history and prepares the stream that follows it.

The first HISTORY_DAYS of the dataset become history: they are shifted in time so that they end
right now and are written to raw/ as one-minute batches, exactly as the stream writes them,
as if the generator had been running for the past days.
The rest of the dataset is then streamed by the generator in real time, starting now.
So event_time is always in the past and the history can be processed with Airflow catchup.

    python -m sensor_generator.history               # history + new stream (old raw/ must be empty)
    python -m sensor_generator.history --if-missing  # only if no stream has been prepared yet
"""
from __future__ import annotations

import argparse
import logging
from concurrent.futures import ThreadPoolExecutor

import pandas as pd

from .config import BATCH_ID_FORMAT, EVENT_TIME_COLUMN, ORIGINAL_TIME_COLUMN, STATE_KEY, Settings
from .dataset import load_dataset
from .generator import format_batch, raw_key, save_state, utc_now
from .replay import ReplayState
from .storage import Storage, create_storage

log = logging.getLogger("sensor_generator.history")

UPLOAD_WORKERS = 16


def history_rows(data: pd.DataFrame, history: pd.Timedelta, now: pd.Timestamp) -> pd.DataFrame:
    """Rows of the first `history` of the dataset, with event times shifted to end at `now`."""
    split = data[ORIGINAL_TIME_COLUMN].iloc[0] + history
    rows = data[data[ORIGINAL_TIME_COLUMN] < split].copy()
    rows.insert(0, EVENT_TIME_COLUMN, rows[ORIGINAL_TIME_COLUMN] + (now - split))
    return rows.drop(columns=[ORIGINAL_TIME_COLUMN])


def write_history(storage: Storage, rows: pd.DataFrame, now: pd.Timestamp, batch: pd.Timedelta) -> int:
    """Write one batch per batch interval of event time; a batch arrives at the end of its interval."""

    def write(item: tuple[pd.Timestamp, pd.DataFrame]) -> None:
        start, frame = item
        ingested_at = min(start + batch, now)
        batch_id = ingested_at.strftime(BATCH_ID_FORMAT)
        out = format_batch(frame, batch_id, ingested_at)
        storage.put_text(raw_key(ingested_at, batch_id), out.to_csv(index=False), content_type="text/csv")

    # Like the stream: one file for every interval, empty when the sensors sent nothing
    groups = dict(tuple(rows.groupby(rows[EVENT_TIME_COLUMN].dt.floor(batch))))
    empty = rows.iloc[0:0]
    starts = pd.date_range(rows[EVENT_TIME_COLUMN].min().floor(batch), now - batch, freq=batch)
    items = ((start, groups.get(start, empty)) for start in starts)

    written = 0
    with ThreadPoolExecutor(max_workers=UPLOAD_WORKERS) as pool:
        for _ in pool.map(write, items):
            written += 1
            if written % 1440 == 0:
                log.info("  %d batches written (%d days)", written, written // 1440)
    return written


def main(argv: list[str] | None = None) -> None:
    parser = argparse.ArgumentParser(description="Uploads the history and prepares the real-time stream.")
    parser.add_argument("--if-missing", action="store_true", help="do nothing if a stream is already prepared")
    args = parser.parse_args(argv)

    logging.basicConfig(level=logging.INFO, format="%(asctime)s %(levelname)s %(message)s")
    settings = Settings.from_env()
    storage = create_storage(settings)

    if args.if_missing and storage.get_text(STATE_KEY):
        log.info("Stream already prepared, history is not uploaded again")
        return

    data = load_dataset(settings.dataset_path, settings.time_column)
    history = pd.Timedelta(days=settings.history_days)
    now = utc_now().floor(f"{settings.batch_seconds}s")

    rows = history_rows(data, history, now)
    log.info(
        "History: %d rows, event time %s .. %s", len(rows), rows[EVENT_TIME_COLUMN].min(), rows[EVENT_TIME_COLUMN].max()
    )
    batches = write_history(storage, rows, now, pd.Timedelta(seconds=settings.batch_seconds))

    # The stream continues exactly where the history ends
    save_state(storage, ReplayState.fresh(now, settings.speed, history))
    log.info("Wrote %d batches; real-time stream starts at %s", batches, now)


if __name__ == "__main__":
    main()
