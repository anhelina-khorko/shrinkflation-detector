import argparse
import sys
from pathlib import Path


def cmd_ingest_deltas(args):
    from .ingest.deltas import ingest_deltas

    skip = set()
    if args.skip_uploaded:
        from .databricks.volume import list_landing

        skip = set(list_landing("delta"))
    written = ingest_deltas(Path(args.raw) / "delta", args.landing, skip=skip, keep_raw=args.keep_raw)
    print(f"New landing files: {len(written)}")


def cmd_ingest_snapshots(args):
    from .ingest.deltas import delta_window, list_delta_files
    from .ingest.snapshot import ingest_snapshot, monthly_revisions

    if args.revision:
        from .ingest.snapshot import snapshot_commits

        revisions = [(c, r) for c, r in snapshot_commits() if r.startswith(args.revision)]
    else:
        before = delta_window(list_delta_files()[0])[0]
        revisions = monthly_revisions(before, args.months)
    for created, commit_id in revisions:
        ingest_snapshot(created, commit_id, args.landing, Path(args.raw) / "snapshot", keep_download=args.keep_raw)


def cmd_upload(args):
    from .databricks.volume import upload_landing

    uploaded = upload_landing(args.landing)
    print(f"Uploaded files: {len(uploaded)}")


def cmd_deploy(args):
    from .databricks.deploy import deploy

    job_id = deploy()
    print(f"Job id: {job_id}")


def cmd_run(args):
    from .databricks.deploy import run_job

    state = run_job()
    print(state)
    if state != "SUCCESS":
        sys.exit(1)


def cmd_classify(args):
    from .ai.classify import classify

    classify(days=args.days, rebuild=args.rebuild, output=args.output, upload=not args.no_upload)


def cmd_digest(args):
    from .digest import build_digest

    path = build_digest(Path(args.output), week=args.week)
    print(f"Digest written: {path}")


def cmd_export(args):
    from .databricks.sql import export_tables

    for path in export_tables(Path(args.output), args.tables):
        print(f"Exported: {path}")


def main(argv=None):
    parser = argparse.ArgumentParser(prog="shrinkflation", description="Shrinkflation and recipe change detector")
    sub = parser.add_subparsers(dest="command", required=True)

    p = sub.add_parser("ingest-deltas", help="Download daily delta files, keep products in scope, write Parquet")
    p.add_argument("--raw", default="data/raw")
    p.add_argument("--landing", default="data/landing")
    p.add_argument("--keep-raw", action="store_true")
    p.add_argument("--skip-uploaded", action="store_true", help="Skip files that are already in the Databricks Volume")
    p.set_defaults(func=cmd_ingest_deltas)

    p = sub.add_parser("ingest-snapshots", help="Load monthly snapshots from the Hugging Face dataset history")
    p.add_argument("--raw", default="data/raw")
    p.add_argument("--landing", default="data/landing")
    p.add_argument("--months", type=int, default=None)
    p.add_argument("--revision", default=None)
    p.add_argument("--keep-raw", action="store_true")
    p.set_defaults(func=cmd_ingest_snapshots)

    p = sub.add_parser("upload", help="Upload new landing files to the Databricks Volume")
    p.add_argument("--landing", default="data/landing")
    p.set_defaults(func=cmd_upload)

    p = sub.add_parser("deploy", help="Upload the package to the workspace and create or update the job")
    p.set_defaults(func=cmd_deploy)

    p = sub.add_parser("run", help="Run the Databricks job and wait for the result")
    p.set_defaults(func=cmd_run)

    p = sub.add_parser("classify", help="Label new change events with rules and the AI model")
    p.add_argument("--days", type=int, default=30, help="The model labels events from the last N days, 0 for all; rules label every event")
    p.add_argument("--rebuild", action="store_true")
    p.add_argument("--output", default="data/labels")
    p.add_argument("--no-upload", action="store_true")
    p.set_defaults(func=cmd_classify)

    p = sub.add_parser("digest", help="Write the weekly digest page")
    p.add_argument("--output", default="docs")
    p.add_argument("--week", default=None, help="Monday of the week, YYYY-MM-DD; default is the last full week")
    p.set_defaults(func=cmd_digest)

    p = sub.add_parser("export", help="Export gold tables to Parquet")
    p.add_argument("--output", default="data/exports")
    p.add_argument("--tables", nargs="*", default=None)
    p.set_defaults(func=cmd_export)

    args = parser.parse_args(argv)
    args.func(args)


if __name__ == "__main__":
    main()
