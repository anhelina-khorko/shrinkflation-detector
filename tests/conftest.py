import os
import shutil
import sys
import uuid

import pytest


def spark_available():
    if "DATABRICKS_RUNTIME_VERSION" in os.environ:
        return True
    try:
        import delta
        import pyspark
    except ImportError:
        return False
    if sys.platform == "win32":
        home = os.environ.get("HADOOP_HOME", "")
        return os.path.exists(os.path.join(home, "bin", "winutils.exe"))
    return shutil.which("java") is not None or bool(os.environ.get("JAVA_HOME"))


@pytest.fixture(scope="session")
def spark(tmp_path_factory):
    if not spark_available():
        pytest.skip("Spark with Delta Lake is not available")
    from shrinkflation.pipeline.spark import get_spark

    session = get_spark("shrinkflation-tests", warehouse_dir=tmp_path_factory.mktemp("warehouse"))
    session.conf.set("spark.sql.session.timeZone", "UTC")
    yield session


@pytest.fixture
def tables(spark, tmp_path):
    from shrinkflation.config import Tables
    from shrinkflation.pipeline.spark import on_databricks
    from shrinkflation.pipeline.tables import ensure_objects

    catalog = "workspace" if on_databricks() else ""
    schema = f"shrinkflation_test_{uuid.uuid4().hex[:8]}"
    t = Tables(catalog=catalog, schema=schema, landing_path=str(tmp_path))
    ensure_objects(spark, t, create_volume=False)
    yield t
    spark.sql(f"DROP SCHEMA IF EXISTS {t.prefix} CASCADE")
