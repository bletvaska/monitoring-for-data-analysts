import logging
from datetime import timedelta
from io import BytesIO

import pandas as pd
from airflow.sdk import Asset, Param, dag, get_current_context, task
from airflow.sdk.exceptions import AirflowFailException
from pendulum import datetime, parse

from constants import BUCKET_NAME, SENSORS_BUCKET
from helpers import get_storage

logger = logging.getLogger(__name__)

sensors_clean = Asset("sensors_clean")


def get_hour():
    """
    Returns the hour to process:
    - the hour from the parameter "hour", if it was set (e.g. 2026-12-02T05)
    - otherwise the last finished hour before the run
      (the run at 14:00 processes data from 13:00 to 14:00)
    """
    context = get_current_context()

    hour = context["params"]["hour"]
    if hour is not None:
        return parse(hour, tz="UTC")

    return context["logical_date"].start_of("hour") - timedelta(hours=1)


def read_csv(bucket, key: str) -> pd.DataFrame:
    body = bucket.Object(key).get()["Body"].read()
    return pd.read_csv(BytesIO(body), compression="gzip" if key.endswith(".gz") else None)


def write_csv(bucket, key: str, df: pd.DataFrame):
    buffer = BytesIO()
    df.to_csv(buffer, index=False, compression="gzip", date_format="%Y-%m-%dT%H:%M:%SZ")
    bucket.put_object(Key=key, Body=buffer.getvalue())


@task(task_display_name="Extract Data")
def extract_data() -> str:
    """
    Merges all batches from the previous hour into one file in my bucket
    """
    hour = get_hour()
    prefix = f"raw/ingest_date={hour:%Y-%m-%d}/ingest_hour={hour:%H}/"
    logger.info(f">> Extracting data from {SENSORS_BUCKET}/{prefix}")

    storage = get_storage()
    sensors = storage.Bucket(SENSORS_BUCKET)
    batches = [read_csv(sensors, obj.key) for obj in sensors.objects.filter(Prefix=prefix)]
    if len(batches) == 0:
        raise AirflowFailException(f"No data in {SENSORS_BUCKET}/{prefix}")

    df = pd.concat(batches)
    key = f"staging/{hour:%Y-%m-%d}/{hour:%H}/raw.csv.gz"
    write_csv(storage.Bucket(BUCKET_NAME), key, df)

    logger.info(f">> {len(batches)} batches, {len(df)} rows -> {BUCKET_NAME}/{key}")
    return key


@task(task_display_name="Clean Data")
def clean_data(key: str) -> str:
    """
    Cleans the data the same way as in the notebook sensor.data.ipynb
    """
    bucket = get_storage().Bucket(BUCKET_NAME)
    df = read_csv(bucket, key)
    rows = len(df)

    # time
    df["event_time"] = pd.to_datetime(df["event_time"], format="mixed", errors="coerce")

    # missing values
    df = df.dropna(subset=["event_time", "moteid", "temperature"])

    # invalid sensor id
    df = df.loc[df["moteid"].between(1, 54)]

    # invalid physical values
    df = df.loc[df["temperature"].between(10, 35) & df["humidity"].between(0, 100)]

    df["moteid"] = df["moteid"].astype("int")

    key = key.replace("raw.csv.gz", "clean.csv.gz")
    write_csv(bucket, key, df)

    logger.info(f">> {rows} rows -> {len(df)} rows, removed {rows - len(df)}")
    return key


@task(task_display_name="Publish Data", outlets=[sensors_clean])
def publish_data(key: str):
    """
    Publishes the clean data as the final dataset for the hour
    """
    hour = get_hour()
    target = f"clean/{hour:%Y-%m-%d}/{hour:%H}.csv.gz"

    storage = get_storage()
    storage.Object(BUCKET_NAME, target).copy_from(CopySource=f"{BUCKET_NAME}/{key}")

    logger.info(f">> Published {BUCKET_NAME}/{target}")


@dag(
    "sensor_pipeline",
    dag_display_name="Sensor Pipeline",
    description="Cleans sensor data every hour",
    schedule="0 * * * *",
    start_date=datetime(2026, 12, 1),
    tags=["sensors", "monitoring"],
    catchup=False,
    max_active_runs=1,
    params={
        "hour": Param(
            type=["string", "null"],
            title="Hour",
            description="Hour to process in UTC, e.g. 2026-12-02T05. Empty = the last finished hour.",
            pattern=r"^\d{4}-\d{2}-\d{2}T\d{2}$",
            default=None,
        )
    },
)
def main():
    raw = extract_data()
    clean = clean_data(raw)
    publish_data(clean)


if __name__ == "__main__":
    main().test()
else:
    main()
