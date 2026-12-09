import os
from functools import lru_cache
from pathlib import Path

WORKSPACE_ROOT = "/Workspace/Shared/shrinkflation-detector"
JOB_NAME = "shrinkflation-daily"
CATALOG = "workspace"
SCHEMA = "shrinkflation"


def load_env(path=".env"):
    env_file = Path(path)
    if not env_file.exists():
        return
    for line in env_file.read_text(encoding="utf-8").splitlines():
        line = line.strip()
        if not line or line.startswith("#") or "=" not in line:
            continue
        key, value = line.split("=", 1)
        os.environ.setdefault(key.strip(), value.strip().strip('"'))


@lru_cache(maxsize=1)
def workspace():
    from databricks.sdk import WorkspaceClient

    load_env()
    return WorkspaceClient()


def volume_path(*parts):
    return "/".join([f"/Volumes/{CATALOG}/{SCHEMA}/landing", *parts])


def warehouse_id():
    load_env()
    if os.environ.get("DATABRICKS_WAREHOUSE_ID"):
        return os.environ["DATABRICKS_WAREHOUSE_ID"]
    warehouses = list(workspace().warehouses.list())
    if not warehouses:
        raise RuntimeError("No SQL warehouse found")
    return warehouses[0].id
