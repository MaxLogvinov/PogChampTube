"""One-shot, idempotent initialisation of the Garage object storage (ADR-0012).

Uses the Garage Admin API v2 (internal network only) to:
  1. assign a layout role to the single node and apply it;
  2. create the `raw` and `media` buckets;
  3. import the `api` and `worker` S3 keys from the environment;
  4. grant least-privilege bucket permissions;
  5. set the lifecycle rule on `raw` with a temporary owner key, then delete that key.

Run: `python scripts/storage_init.py` (compose service `storage-init`).
"""

from __future__ import annotations

import json
import logging
import os
import sys
import time
import urllib.error
import urllib.parse
import urllib.request
from typing import Any

import boto3
from botocore.config import Config

log = logging.getLogger("storage-init")

ADMIN_URL = os.environ.get("GARAGE_ADMIN_URL", "http://garage:3903")
S3_URL = os.environ.get("S3_ENDPOINT_URL", "http://garage:3900")
ADMIN_TOKEN = os.environ["GARAGE_ADMIN_TOKEN"]
CAPACITY_BYTES = 100 * 1024**3  # relative weight only: there is a single node
TMP_OWNER_KEY_NAME = "storage-init-tmp-owner"
RAW_EXPIRATION_DAYS = 2

KEYS = {
    "api": (os.environ["S3_API_KEY_ID"], os.environ["S3_API_SECRET"]),
    "worker": (os.environ["S3_WORKER_KEY_ID"], os.environ["S3_WORKER_SECRET"]),
}
# bucket -> key name -> (read, write); nobody gets `owner`.
GRANTS = {
    "raw": {"api": (True, True), "worker": (True, True)},
    "media": {"api": (True, False), "worker": (True, True)},
}


def admin(method: str, path: str, body: dict[str, Any] | None = None) -> Any:
    req = urllib.request.Request(  # noqa: S310  # fixed internal http URL
        ADMIN_URL + path,
        method=method,
        data=json.dumps(body).encode() if body is not None else None,
        headers={"Authorization": f"Bearer {ADMIN_TOKEN}", "Content-Type": "application/json"},
    )
    with urllib.request.urlopen(req, timeout=10) as resp:  # noqa: S310
        raw = resp.read()
    return json.loads(raw) if raw else None


def admin_or_none(method: str, path: str) -> Any:
    """Like admin(), but returns None when the object does not exist (404)."""
    try:
        return admin(method, path)
    except urllib.error.HTTPError as e:
        if e.code == 404:
            return None
        raise


def wait_for_admin_api() -> None:
    for _ in range(60):
        try:
            admin("GET", "/v2/GetClusterStatus")
            return
        except urllib.error.HTTPError:
            raise  # reachable but refused (e.g. wrong admin token): fail fast
        except (urllib.error.URLError, ConnectionError, TimeoutError):
            time.sleep(1)
    sys.exit("storage-init: Garage admin API is not reachable")


def ensure_layout() -> None:
    status = admin("GET", "/v2/GetClusterStatus")
    node = status["nodes"][0]
    if node.get("role"):
        log.info("layout: node already has a role")
        return
    layout = admin("GET", "/v2/GetClusterLayout")
    admin(
        "POST",
        "/v2/UpdateClusterLayout",
        {"roles": [{"id": node["id"], "zone": "dc1", "capacity": CAPACITY_BYTES, "tags": []}]},
    )
    admin("POST", "/v2/ApplyClusterLayout", {"version": layout["version"] + 1})
    log.info("layout: applied version %s", layout["version"] + 1)


def ensure_bucket(alias: str) -> str:
    q = urllib.parse.urlencode({"globalAlias": alias})
    info = admin_or_none("GET", f"/v2/GetBucketInfo?{q}")
    if info is None:
        info = admin("POST", "/v2/CreateBucket", {"globalAlias": alias})
        log.info("bucket %s: created", alias)
    return str(info["id"])


def ensure_key(name: str, key_id: str, secret: str) -> None:
    q = urllib.parse.urlencode({"id": key_id, "showSecretKey": "true"})
    existing = admin_or_none("GET", f"/v2/GetKeyInfo?{q}")
    if existing is not None:
        if existing.get("secretAccessKey") != secret:
            sys.exit(
                f"storage-init: key {name} exists with a different secret. "
                "The .env does not match the storage volume (was .env regenerated?)."
            )
        return
    admin(
        "POST",
        "/v2/ImportKey",
        {"accessKeyId": key_id, "secretAccessKey": secret, "name": name},
    )
    log.info("key %s: imported", name)


def set_permissions(bucket_id: str, key_id: str, read: bool, write: bool) -> None:
    # Allow what is needed, explicitly deny the rest (makes re-runs converge).
    allow = {"read": read, "write": write, "owner": False}
    deny = {perm: not value for perm, value in allow.items()}
    deny["owner"] = True
    admin("POST", "/v2/AllowBucketKey", _grant(bucket_id, key_id, allow))
    admin("POST", "/v2/DenyBucketKey", _grant(bucket_id, key_id, deny))


def _grant(bucket_id: str, key_id: str, perms: dict[str, bool]) -> dict[str, Any]:
    return {"bucketId": bucket_id, "accessKeyId": key_id, "permissions": perms}


def delete_leftover_tmp_keys() -> None:
    """Remove temporary owner keys left by an interrupted previous run."""
    for key in admin("GET", "/v2/ListKeys"):
        if key.get("name") == TMP_OWNER_KEY_NAME:
            admin("POST", f"/v2/DeleteKey?{urllib.parse.urlencode({'id': key['id']})}")
            log.info("removed leftover temporary key %s", key["id"])


def set_raw_lifecycle(raw_bucket_id: str) -> None:
    tmp = admin("POST", "/v2/CreateKey", {"name": TMP_OWNER_KEY_NAME})
    key_id, secret = tmp["accessKeyId"], tmp["secretAccessKey"]
    try:
        admin(
            "POST",
            "/v2/AllowBucketKey",
            _grant(raw_bucket_id, key_id, {"read": False, "write": False, "owner": True}),
        )
        s3 = boto3.client(
            "s3",
            endpoint_url=S3_URL,
            region_name="garage",
            aws_access_key_id=key_id,
            aws_secret_access_key=secret,
            config=Config(signature_version="s3v4", s3={"addressing_style": "path"}),
        )
        s3.put_bucket_lifecycle_configuration(
            Bucket="raw",
            LifecycleConfiguration={
                "Rules": [
                    {
                        "ID": "expire-abandoned-uploads",
                        "Status": "Enabled",
                        "Filter": {"Prefix": ""},
                        "Expiration": {"Days": RAW_EXPIRATION_DAYS},
                        "AbortIncompleteMultipartUpload": {"DaysAfterInitiation": 1},
                    }
                ]
            },
        )
        log.info("bucket raw: lifecycle set (%s days)", RAW_EXPIRATION_DAYS)
    finally:
        admin("POST", f"/v2/DeleteKey?{urllib.parse.urlencode({'id': key_id})}")


def main() -> None:
    logging.basicConfig(level=logging.INFO, format="%(levelname)s %(name)s %(message)s")
    wait_for_admin_api()
    ensure_layout()  # key and bucket APIs answer 500 until a layout is applied
    delete_leftover_tmp_keys()
    bucket_ids = {alias: ensure_bucket(alias) for alias in GRANTS}
    for name, (key_id, secret) in KEYS.items():
        ensure_key(name, key_id, secret)
    for alias, grants in GRANTS.items():
        for name, (read, write) in grants.items():
            set_permissions(bucket_ids[alias], KEYS[name][0], read, write)
    set_raw_lifecycle(bucket_ids["raw"])
    log.info("storage-init: done")


if __name__ == "__main__":
    main()
