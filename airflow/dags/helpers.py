import boto3
from airflow.sdk import BaseHook

from constants import RUSTFS_CONN_ID


def get_storage():
    """
    Returns connection to S3 (RustFS)
    """
    conn = BaseHook.get_connection(RUSTFS_CONN_ID)
    return boto3.resource(
        "s3",
        endpoint_url=f"{conn.schema}://{conn.host}:{conn.port}",
        aws_access_key_id=conn.login,
        aws_secret_access_key=conn.password,
    )
