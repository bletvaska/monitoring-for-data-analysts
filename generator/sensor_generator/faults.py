"""Faults that can be switched on while the generator runs.

The control file (control/control.json) holds the current speed override and the faults:

    {
      "speed": 24,
      "faults": {
        "battery": {"enabled": true, "since": "...", "sensors": [7]},
        "partial": {"enabled": false, "fraction": 0.5}
      }
    }

The generator reads it before every batch, so changes take effect within one batch.
"""
from __future__ import annotations

import json

import numpy as np
import pandas as pd

from .config import CONTROL_KEY, SENSOR_COLUMN
from .storage import Storage

DEAD_SENSOR = "dead_sensor"
BATTERY = "battery"
PARTIAL = "partial"
DUPLICATE_BATCH = "duplicate_batch"
SCHEMA_CHANGE = "schema_change"
DELAY = "delay"

FAULTS = {
    DEAD_SENSOR: "selected sensors stop sending readings",
    BATTERY: "low battery: voltage drops, temperature jumps to 100-125 °C",
    PARTIAL: "silent failure: only a fraction of rows is written",
    DUPLICATE_BATCH: "a batch is written twice under a different file name",
    SCHEMA_CHANGE: "columns are renamed (default temperature -> temp)",
    DELAY: "batches are held back and written all at once when switched off",
}

DEFAULT_PARAMS = {
    DEAD_SENSOR: {"sensors": [7]},
    BATTERY: {"sensors": [7]},
    PARTIAL: {"fraction": 0.5},
    DUPLICATE_BATCH: {"count": 1},
    SCHEMA_CHANGE: {"rename": {"temperature": "temp"}},
    DELAY: {},
}

LOW_BATTERY_VOLTAGE = (1.9, 2.2)
LOW_BATTERY_TEMPERATURE = (100.0, 125.0)


def load_control(storage: Storage) -> dict:
    text = storage.get_text(CONTROL_KEY)
    control = json.loads(text) if text else {}
    control.setdefault("speed", None)
    control.setdefault("faults", {})
    return control


def save_control(storage: Storage, control: dict) -> None:
    storage.put_text(CONTROL_KEY, json.dumps(control, indent=2), content_type="application/json")


def active(control: dict, name: str) -> dict | None:
    fault = control["faults"].get(name)
    return fault if fault and fault.get("enabled") else None


def apply_row_faults(batch: pd.DataFrame, control: dict, rng: np.random.Generator) -> pd.DataFrame:
    """Faults that change which rows exist or what values they hold."""
    batch = batch.copy()

    if fault := active(control, DEAD_SENSOR):
        batch = batch[~batch[SENSOR_COLUMN].isin(fault.get("sensors", []))]

    if fault := active(control, BATTERY):
        mask = batch[SENSOR_COLUMN].isin(fault.get("sensors", []))
        count = int(mask.sum())
        # Cast to the column dtype (the dataset may use float32)
        for column, value_range in (("voltage", LOW_BATTERY_VOLTAGE), ("temperature", LOW_BATTERY_TEMPERATURE)):
            values = rng.uniform(*value_range, count).astype(batch[column].dtype)
            batch.loc[mask, column] = values

    if fault := active(control, PARTIAL):
        fraction = float(fault.get("fraction", 0.5))
        batch = batch[rng.random(len(batch)) < fraction]

    return batch.reset_index(drop=True)


def apply_schema_faults(batch: pd.DataFrame, control: dict) -> pd.DataFrame:
    """Faults that change the shape of the output file."""
    if fault := active(control, SCHEMA_CHANGE):
        return batch.rename(columns=fault.get("rename", DEFAULT_PARAMS[SCHEMA_CHANGE]["rename"]))
    return batch
