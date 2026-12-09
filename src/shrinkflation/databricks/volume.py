from pathlib import Path

from .client import volume_path, workspace

FOLDERS = ("snapshot", "delta")


def list_landing(folder):
    from databricks.sdk.errors import NotFound

    w = workspace()
    try:
        return [Path(e.path).name for e in w.files.list_directory_contents(volume_path(folder)) if not e.is_directory]
    except NotFound:
        return []


def upload_file(local, folder):
    w = workspace()
    target = volume_path(folder, Path(local).name)
    with open(local, "rb") as f:
        w.files.upload(target, f, overwrite=True)
    return target


def upload_landing(landing_folder, folders=FOLDERS, log=print):
    uploaded = []
    for folder in folders:
        local_dir = Path(landing_folder) / folder
        if not local_dir.is_dir():
            continue
        existing = set(list_landing(folder))
        for path in sorted(local_dir.glob("*.parquet")):
            if path.name in existing:
                continue
            uploaded.append(upload_file(path, folder))
            log(f"uploaded {folder}/{path.name}")
    return uploaded
