# Databricks notebook source
# MAGIC %md
# MAGIC # Prova d'emmagatzematge amb dades artificials

# COMMAND ----------

import json
import platform
import sys
from pathlib import Path
from uuid import uuid4

import pyarrow as pa
import pyarrow.parquet as pq
from pyspark.sql import SparkSession
from pyspark.sql.types import DateType, StringType, StructField, StructType

candidates = [Path(path).resolve() for path in sys.path if path]
candidates.append(Path.cwd().resolve())
repo_root = None
for candidate in candidates:
    for parent in (candidate, *candidate.parents):
        if (parent / "pyproject.toml").is_file() and (
            parent / "src" / "sentiturbcn" / "storage.py"
        ).is_file():
            repo_root = parent
            break
    if repo_root is not None:
        break
if repo_root is None:
    raise RuntimeError("No s'ha trobat el paquet sentiturbcn a la Git folder.")
sys.path.insert(0, str(repo_root / "src"))

from sentiturbcn.storage import (  # noqa: E402
    SILVER_SCHEMA,
    read_sample,
    synthetic_sample,
    validate_silver,
)

spark = SparkSession.builder.getOrCreate()


def quote_identifier(value: str) -> str:
    return "`" + value.replace("`", "``") + "`"


def qualified_name(*parts: str) -> str:
    return ".".join(quote_identifier(part) for part in parts)


def canonical_rows(frame) -> pa.Table:
    rows = [row.asDict() for row in frame.select(*SILVER_SCHEMA.names).collect()]
    return validate_silver(
        pa.Table.from_pylist(rows, schema=SILVER_SCHEMA), expected_rows=3
    )


# COMMAND ----------
# MAGIC %md
# MAGIC ## Volum i fitxer d'entrada

# COMMAND ----------

namespace = spark.sql(
    "SELECT current_catalog() AS catalog, current_schema() AS schema"
).first()
if namespace is None:
    raise RuntimeError("No s'ha pogut obtenir el catàleg i esquema actuals.")
catalog_name = namespace["catalog"]
schema_name = namespace["schema"]
volume_basename = "sentiturbcn_t7_synthetic"
volume_name = qualified_name(catalog_name, schema_name, volume_basename)
spark.sql(f"CREATE VOLUME IF NOT EXISTS {volume_name}").collect()

run_id = uuid4().hex[:12]
run_root = Path("/Volumes") / catalog_name / schema_name / volume_basename / run_id
run_root.mkdir(parents=True, exist_ok=False)
input_path = run_root / "input.parquet"
export_path = run_root / "export"

sample = validate_silver(synthetic_sample(), expected_rows=3)
pq.write_table(sample, input_path, compression="snappy")
input_sample = read_sample(input_path, expected_rows=3)

# COMMAND ----------
# MAGIC %md
# MAGIC ## Taules Delta bronze i silver

# COMMAND ----------

spark_schema = StructType(
    [
        StructField(
            field.name,
            DateType() if pa.types.is_date32(field.type) else StringType(),
            field.nullable,
        )
        for field in SILVER_SCHEMA
    ]
)
source = spark.read.schema(spark_schema).parquet(str(input_path))
source_view = f"sentiturbcn_t7_source_{run_id}"
bronze_name = qualified_name(
    catalog_name, schema_name, f"sentiturbcn_bronze_test_{run_id}"
)
silver_name = qualified_name(
    catalog_name, schema_name, f"sentiturbcn_silver_test_{run_id}"
)
source.createTempView(source_view)
try:
    spark.sql(
        f"CREATE TABLE {bronze_name} USING DELTA AS "
        f"SELECT * FROM {quote_identifier(source_view)}"
    ).collect()
finally:
    spark.catalog.dropTempView(source_view)

bronze = spark.table(bronze_name)
bronze_sample = canonical_rows(bronze)
projection = ", ".join(quote_identifier(name) for name in SILVER_SCHEMA.names)
spark.sql(
    f"CREATE TABLE {silver_name} USING DELTA AS SELECT {projection} FROM {bronze_name}"
).collect()
silver = spark.table(silver_name)
silver_sample = canonical_rows(silver)

# COMMAND ----------
# MAGIC %md
# MAGIC ## Exportació i lectura Parquet

# COMMAND ----------

if export_path.exists():
    raise FileExistsError("La carpeta d'exportació de la prova ja existeix.")
# La carpeta pertany al directori exclusiu d'aquesta prova.
silver.write.mode("overwrite").parquet(str(export_path))
exported_sample = read_sample(export_path, expected_rows=3)

# COMMAND ----------
# MAGIC %md
# MAGIC ## Resum de comprovacions

# COMMAND ----------

sort_order = [("review_id", "ascending")]
expected = sample.sort_by(sort_order)
bronze_format = spark.sql(f"DESCRIBE DETAIL {bronze_name}").first()["format"]
silver_format = spark.sql(f"DESCRIBE DETAIL {silver_name}").first()["format"]
checks = {
    "input_rows_match": input_sample.sort_by(sort_order).equals(expected),
    "bronze_rows_match": bronze_sample.sort_by(sort_order).equals(expected),
    "silver_rows_match": silver_sample.sort_by(sort_order).equals(expected),
    "parquet_rows_match": exported_sample.sort_by(sort_order).equals(expected),
    "bronze_format_is_delta": bronze_format == "delta",
    "silver_format_is_delta": silver_format == "delta",
}
summary = {
    "data_kind": "synthetic",
    "python_version": platform.python_version(),
    "spark_version": spark.version,
    "pyarrow_version": pa.__version__,
    "catalog": catalog_name,
    "schema": schema_name,
    "volume": volume_name,
    "input_parquet": str(input_path),
    "bronze_table": bronze_name,
    "silver_table": silver_name,
    "export_parquet": str(export_path),
    "expected_rows": 3,
    "bronze_rows": bronze_sample.num_rows,
    "silver_rows": silver_sample.num_rows,
    "parquet_rows": exported_sample.num_rows,
    "checks": checks,
    "status": "passed" if all(checks.values()) else "failed",
}
print(json.dumps(summary, ensure_ascii=False, indent=2))
if not all(checks.values()):
    raise AssertionError("La prova d'emmagatzematge no ha superat les comprovacions.")
