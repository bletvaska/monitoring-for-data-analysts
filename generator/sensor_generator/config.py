"""Settings and shared constants for the sensor data generator."""
from __future__ import annotations

import os
from dataclasses import dataclass

# Object keys and prefixes in the bucket
RAW_PREFIX = "raw"
CONTROL_KEY = "control/control.json"
STATE_KEY = "control/generator_state.json"

# Formats
TIME_FORMAT = "%Y-%m-%dT%H:%M:%SZ"
BATCH_ID_FORMAT = "%Y%m%dT%H%M%SZ"

# Columns
ORIGINAL_TIME_COLUMN = "original_time"
EVENT_TIME_COLUMN = "event_time"
INGESTED_AT_COLUMN = "ingested_at"
BATCH_ID_COLUMN = "batch_id"
SENSOR_COLUMN = "moteid"
MEASUREMENT_COLUMNS = ("temperature", "humidity", "light", "voltage")
OUTPUT_COLUMNS = (
    BATCH_ID_COLUMN,
    EVENT_TIME_COLUMN,
    INGESTED_AT_COLUMN,
    SENSOR_COLUMN,
    *MEASUREMENT_COLUMNS,
)

# Defaults
DEFAULT_SPEED = 1.0  # real time; 24 = 1 hour of wall time is 1 day of data
DEFAULT_HISTORY_DAYS = 14.0  # first days of the dataset, uploaded up front as history
DEFAULT_BATCH_SECONDS = 60
DEFAULT_LOOP_GAP_HOURS = 1.0
DEFAULT_TIME_COLUMN = "timestamp"
DEFAULT_BUCKET = "sensors"
DEFAULT_LOCAL_ROOT = "./output"

STORAGE_S3 = "s3"
STORAGE_LOCAL = "local"


@dataclass(frozen=True)
class Settings:
    dataset_path: str
    time_column: str
    speed: float
    batch_seconds: int
    loop_gap_hours: float
    history_days: float
    storage: str
    bucket: str
    local_root: str
    s3_endpoint_url: str | None

    @classmethod
    def from_env(cls) -> "Settings":
        return cls(
            dataset_path=os.environ.get("DATASET_PATH", ""),
            time_column=os.environ.get("TIME_COLUMN", DEFAULT_TIME_COLUMN),
            speed=float(os.environ.get("SPEED", DEFAULT_SPEED)),
            batch_seconds=int(os.environ.get("BATCH_SECONDS", DEFAULT_BATCH_SECONDS)),
            loop_gap_hours=float(os.environ.get("LOOP_GAP_HOURS", DEFAULT_LOOP_GAP_HOURS)),
            history_days=float(os.environ.get("HISTORY_DAYS", DEFAULT_HISTORY_DAYS)),
            storage=os.environ.get("STORAGE", STORAGE_S3),
            bucket=os.environ.get("BUCKET", DEFAULT_BUCKET),
            local_root=os.environ.get("LOCAL_ROOT", DEFAULT_LOCAL_ROOT),
            s3_endpoint_url=os.environ.get("S3_ENDPOINT_URL") or None,
        )
