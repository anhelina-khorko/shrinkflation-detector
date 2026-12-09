import io
import time
from pathlib import Path

from .client import CATALOG, JOB_NAME, SCHEMA, WORKSPACE_ROOT, workspace

PROJECT_ROOT = Path(__file__).resolve().parents[3]
UPLOAD_GLOBS = ["src/shrinkflation/**/*.py", "src/shrinkflation/sql/*.sql", "jobs/*.py"]


def ensure_storage():
    from databricks.sdk.service.catalog import VolumeType

    w = workspace()
    if not any(s.name == SCHEMA for s in w.schemas.list(catalog_name=CATALOG)):
        w.schemas.create(name=SCHEMA, catalog_name=CATALOG)
    if not any(v.name == "landing" for v in w.volumes.list(catalog_name=CATALOG, schema_name=SCHEMA)):
        w.volumes.create(catalog_name=CATALOG, schema_name=SCHEMA, name="landing", volume_type=VolumeType.MANAGED)


def upload_code(log=print):
    from databricks.sdk.service.workspace import ImportFormat

    w = workspace()
    files = sorted({p for pattern in UPLOAD_GLOBS for p in PROJECT_ROOT.glob(pattern) if "__pycache__" not in p.parts})
    for folder in sorted({p.relative_to(PROJECT_ROOT).parent.as_posix() for p in files}):
        w.workspace.mkdirs(f"{WORKSPACE_ROOT}/{folder}")
    for path in files:
        target = f"{WORKSPACE_ROOT}/{path.relative_to(PROJECT_ROOT).as_posix()}"
        w.workspace.upload(target, io.BytesIO(path.read_bytes()), format=ImportFormat.AUTO, overwrite=True)
    log(f"uploaded {len(files)} files to {WORKSPACE_ROOT}")


def job_settings():
    from databricks.sdk.service import compute, jobs

    return {
        "name": JOB_NAME,
        "tasks": [
            jobs.Task(
                task_key="pipeline",
                spark_python_task=jobs.SparkPythonTask(
                    python_file=f"{WORKSPACE_ROOT}/jobs/run_pipeline.py",
                    parameters=["--src", f"{WORKSPACE_ROOT}/src"],
                ),
                environment_key="default",
                timeout_seconds=3600,
            )
        ],
        "environments": [
            jobs.JobEnvironment(environment_key="default", spec=compute.Environment(environment_version="3"))
        ],
        "max_concurrent_runs": 1,
    }


def deploy(log=print):
    from databricks.sdk.service import jobs

    ensure_storage()
    upload_code(log)
    w = workspace()
    existing = next(iter(w.jobs.list(name=JOB_NAME)), None)
    if existing:
        w.jobs.reset(job_id=existing.job_id, new_settings=jobs.JobSettings(**job_settings()))
        return existing.job_id
    return w.jobs.create(**job_settings()).job_id


def run_job(log=print):
    w = workspace()
    job = next(iter(w.jobs.list(name=JOB_NAME)), None)
    if job is None:
        raise RuntimeError(f"Job {JOB_NAME} not found, run deploy first")
    run_id = w.jobs.run_now(job_id=job.job_id).run_id
    log(f"run started: {w.jobs.get_run(run_id).run_page_url}")
    while True:
        run = w.jobs.get_run(run_id)
        if run.state.life_cycle_state.value in ("TERMINATED", "SKIPPED", "INTERNAL_ERROR"):
            break
        time.sleep(20)
    for task in run.tasks or []:
        output = w.jobs.get_run_output(task.run_id)
        log(output.logs[-3000:] if output.logs else "")
        if output.error:
            log(output.error)
            log(output.error_trace or "")
    return run.state.result_state.value if run.state.result_state else run.state.life_cycle_state.value
