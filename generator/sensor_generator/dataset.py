"""Loading the source dataset.

Supports the original Intel Lab file (data.txt or data.txt.gz: whitespace separated, no header)
as well as CSV or Parquet with named columns. Dirty values are kept on purpose: missing
measurements, out-of-range readings and invalid sensor ids are what the pipeline has to clean.
Only rows without a usable timestamp are dropped, because they cannot be replayed.
"""
from __future__ import annotations

import pandas as pd

from .config import MEASUREMENT_COLUMNS, ORIGINAL_TIME_COLUMN, SENSOR_COLUMN

INTEL_RAW_COLUMNS = ["date", "time", "epoch", SENSOR_COLUMN, *MEASUREMENT_COLUMNS]
INTEL_RAW_SUFFIXES = (".txt", ".txt.gz")


def read_source(path: str) -> pd.DataFrame:
    name = path.lower()
    if name.endswith(".parquet"):
        return pd.read_parquet(path)
    if name.endswith(INTEL_RAW_SUFFIXES):
        return pd.read_csv(path, sep=r"\s+", header=None, names=INTEL_RAW_COLUMNS, on_bad_lines="skip")
    return pd.read_csv(path)


def load_dataset(path: str, time_column: str) -> pd.DataFrame:
    """Return the dataset sorted by time with columns original_time, moteid and the measurements."""
    if not path:
        raise ValueError("DATASET_PATH is not set")

    data = read_source(path)

    if time_column not in data.columns and {"date", "time"}.issubset(data.columns):
        data[time_column] = data["date"].astype(str) + " " + data["time"].astype(str)

    required = [time_column, SENSOR_COLUMN, *MEASUREMENT_COLUMNS]
    missing = [column for column in required if column not in data.columns]
    if missing:
        raise ValueError(f"Dataset is missing columns {missing}; found {list(data.columns)}")

    data = data[required].copy()
    data[ORIGINAL_TIME_COLUMN] = pd.to_datetime(
        data[time_column], utc=True, format="mixed", errors="coerce"
    )
    data = data.dropna(subset=[ORIGINAL_TIME_COLUMN])
    if time_column != ORIGINAL_TIME_COLUMN:
        data = data.drop(columns=[time_column])

    # Keep dirty values, but give every column one predictable type
    data[SENSOR_COLUMN] = pd.to_numeric(data[SENSOR_COLUMN].astype("string"), errors="coerce").astype("Int64")
    for column in MEASUREMENT_COLUMNS:
        data[column] = pd.to_numeric(data[column], errors="coerce").astype("float64")

    return data.sort_values(ORIGINAL_TIME_COLUMN, kind="stable").reset_index(drop=True)
