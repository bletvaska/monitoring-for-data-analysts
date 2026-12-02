"""Uploads the history and prepares the stream that follows it.

The first HISTORY_DAYS of the dataset become history: they are shifted in time so that they end
right now and are written to raw/ as hourly batches, as if they had arrived one hour after another.
The rest of the dataset is then streamed by the generator in real time, starting now.
So event_time is always in the past and the history can be processed with Airflow catchup.

    python -m sensor_generator.history               # history + new stream (old raw/ must be empty)
    python -m sensor_generator.history --if-missing  # only if no stream has been prepared yet
"""
from __future__ import annotations

import argparse
import logging

import pandas as pd

from .config import BATCH_ID_FORMAT, EVENT_TIME_COLUMN, ORIGINAL_TIME_COLUMN, STATE_KEY, Settings
from .dataset import load_dataset
from .generator import format_batch, raw_key, save_state, utc_now
from .replay import ReplayState
from .storage import Storage, create_storage

log = logging.getLogger("sensor_generator.history")

HISTORY_BATCH = pd.Timedelta(hours=1)


def history_rows(data: pd.DataFrame, history: pd.Timedelta, now: pd.Timestamp) -> pd.DataFrame:
    """Rows of the first `history` of the dataset, with event times shifted to end at `now`."""
    split = data[ORIGINAL_TIME_COLUMN].iloc[0] + history
    rows = data[data[ORIGINAL_TIME_COLUMN] < split].copy()
    rows.insert(0, EVENT_TIME_COLUMN, rows[ORIGINAL_TIME_COLUMN] + (now - split))
    return rows.drop(columns=[ORIGINAL_TIME_COLUMN])


def write_history(storage: Storage, rows: pd.DataFrame, now: pd.Timestamp) -> int:
    """Write one batch per hour of event time; a batch arrives at the end of its hour."""
    batches = 0
    for hour, batch in rows.groupby(rows[EVENT_TIME_COLUMN].dt.floor(HISTORY_BATCH)):
        ingested_at = min(hour + HISTORY_BATCH, now)
        batch_id = ingested_at.strftime(BATCH_ID_FORMAT)
        out = format_batch(batch, batch_id, ingested_at)
        storage.put_text(raw_key(ingested_at, batch_id), out.to_csv(index=False), content_type="text/csv")
        batches += 1
        if batches % 48 == 0:
            log.info("  %d hourly batches written (up to %s)", batches, ingested_at)
    return batches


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
    batches = write_history(storage, rows, now)

    # The stream continues exactly where the history ends
    save_state(storage, ReplayState.fresh(now, settings.speed, history))
    log.info("Wrote %d hourly batches; real-time stream starts at %s", batches, now)


if __name__ == "__main__":
    main()
