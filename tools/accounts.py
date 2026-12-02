"""Creates the generator and participant accounts in RustFS and the participant account in Grafana.

Safe to run repeatedly: users and policies are created or updated, passwords are synced with .env.
Runs inside the generator container (it has boto3), started by `just accounts`.
"""
from __future__ import annotations

import base64
import json
import os
import sys
import time
import urllib.error
import urllib.request
from urllib.parse import urlencode

from botocore.auth import S3SigV4Auth
from botocore.awsrequest import AWSRequest
from botocore.credentials import Credentials

RUSTFS_URL = "http://rustfs:9000"
RUSTFS_ADMIN_PATH = "/rustfs/admin/v3"
GRAFANA_URL = "http://grafana:3000"
REGION = "us-east-1"
PARTICIPANT_BUCKET_PREFIX = "u-"
GRAFANA_PARTICIPANT_ROLE = "Editor"


def env(name: str) -> str:
    value = os.environ.get(name)
    if not value:
        sys.exit(f"Chýba premenná {name} (je v .env?)")
    return value


# --- Policies ---------------------------------------------------------------

def generator_policy(bucket: str) -> dict:
    """Read and write the data bucket. ListBucket lets missing keys return 404 instead of 403."""
    return {
        "Version": "2012-10-17",
        "Statement": [
            {"Effect": "Allow", "Action": ["s3:ListBucket"], "Resource": [f"arn:aws:s3:::{bucket}"]},
            {
                "Effect": "Allow",
                "Action": ["s3:GetObject", "s3:PutObject"],
                "Resource": [f"arn:aws:s3:::{bucket}/raw/*", f"arn:aws:s3:::{bucket}/control/*"],
            },
        ],
    }


def participant_policy(bucket: str) -> dict:
    """Read-only raw/, no access to control/, full access to buckets named u-*.

    Listing the data bucket is allowed without a prefix condition, so the RustFS console
    can open it. Names in control/ are visible, their content is not (explicit Deny).
    """
    own = f"arn:aws:s3:::{PARTICIPANT_BUCKET_PREFIX}*"
    return {
        "Version": "2012-10-17",
        "Statement": [
            {"Effect": "Allow", "Action": ["s3:ListAllMyBuckets"], "Resource": ["arn:aws:s3:::*"]},
            {"Effect": "Allow", "Action": ["s3:ListBucket"], "Resource": [f"arn:aws:s3:::{bucket}"]},
            {"Effect": "Allow", "Action": ["s3:GetObject"], "Resource": [f"arn:aws:s3:::{bucket}/raw/*"]},
            {"Effect": "Deny", "Action": ["s3:*"], "Resource": [f"arn:aws:s3:::{bucket}/control/*"]},
            {"Effect": "Allow", "Action": ["s3:*"], "Resource": [own, f"{own}/*"]},
        ],
    }


# --- RustFS admin API ---------------------------------------------------------

def rustfs_admin(method: str, endpoint: str, params: dict, body: dict | None = None) -> None:
    url = f"{RUSTFS_URL}{RUSTFS_ADMIN_PATH}/{endpoint}?{urlencode(params)}"
    data = json.dumps(body).encode() if body is not None else b""
    request = AWSRequest(method=method, url=url, data=data, headers={"Content-Type": "application/json"})
    credentials = Credentials(env("RUSTFS_ACCESS_KEY"), env("RUSTFS_SECRET_KEY"))
    S3SigV4Auth(credentials, "s3", REGION).add_auth(request)
    send(urllib.request.Request(url, data=data, method=method, headers=dict(request.headers.items())))


def rustfs_account(user: str, secret: str, policy_name: str, policy: dict) -> None:
    rustfs_admin("PUT", "add-user", {"accessKey": user}, {"secretKey": secret, "status": "enabled"})
    rustfs_admin("PUT", "add-canned-policy", {"name": policy_name}, policy)
    rustfs_admin(
        "PUT",
        "set-user-or-group-policy",
        {"policyName": policy_name, "userOrGroup": user, "isGroup": "false"},
    )
    print(f"RustFS: {user} (politika {policy_name})")


# --- Grafana API --------------------------------------------------------------

def grafana(method: str, path: str, body: dict | None = None, user: str | None = None, password: str | None = None) -> dict:
    user = user or env("GRAFANA_ADMIN_USER")
    password = password or env("GRAFANA_ADMIN_PASSWORD")
    token = base64.b64encode(f"{user}:{password}".encode()).decode()
    data = json.dumps(body).encode() if body is not None else None
    request = urllib.request.Request(
        f"{GRAFANA_URL}{path}",
        data=data,
        method=method,
        headers={"Authorization": f"Basic {token}", "Content-Type": "application/json"},
    )
    return json.loads(send(request) or b"{}")


def grafana_can_login(login: str, password: str) -> bool:
    try:
        grafana("GET", "/api/user", user=login, password=password)
        return True
    except urllib.error.HTTPError as error:
        if error.code in (401, 403):
            return False
        raise


def grafana_participant(login: str, password: str) -> None:
    try:
        user_id = grafana("GET", f"/api/users/lookup?{urlencode({'loginOrEmail': login})}")["id"]
    except urllib.error.HTTPError as error:
        if error.code != 404:
            raise
        user_id = grafana("POST", "/api/admin/users", {"name": "Účastník", "login": login, "password": password})["id"]
    else:
        # Grafana refuses to "change" a password to the one already set, so only change it when it differs
        if not grafana_can_login(login, password):
            grafana("PUT", f"/api/admin/users/{user_id}/password", {"password": password})
    grafana("PATCH", f"/api/org/users/{user_id}", {"role": GRAFANA_PARTICIPANT_ROLE})
    print(f"Grafana: {login} ({GRAFANA_PARTICIPANT_ROLE})")


# --- Helpers ------------------------------------------------------------------

def send(request: urllib.request.Request) -> bytes:
    try:
        with urllib.request.urlopen(request, timeout=30) as response:
            return response.read()
    except urllib.error.HTTPError as error:
        if error.code in (401, 404):  # callers treat these as normal answers
            raise
        detail = error.read().decode(errors="replace")
        print(f"{request.get_method()} {request.full_url} -> {error.code}: {detail}", file=sys.stderr)
        raise


def wait_for(url: str, attempts: int = 30) -> None:
    for _ in range(attempts):
        try:
            urllib.request.urlopen(url, timeout=5)
            return
        except (urllib.error.URLError, ConnectionError):
            time.sleep(2)
    sys.exit(f"Služba {url} neodpovedá")


def main() -> None:
    wait_for(f"{GRAFANA_URL}/api/health")
    bucket = env("BUCKET")
    participant = env("PARTICIPANT_USER")
    participant_password = env("PARTICIPANT_PASSWORD")

    rustfs_account(env("GENERATOR_S3_USER"), env("GENERATOR_S3_SECRET"), "generator", generator_policy(bucket))
    rustfs_account(participant, participant_password, "ucastnik", participant_policy(bucket))
    grafana_participant(participant, participant_password)


if __name__ == "__main__":
    main()
