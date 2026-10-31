# Databricks notebook source
# MAGIC %md
# MAGIC # Prova inicial de lectura i escriptura Delta
# MAGIC
# MAGIC Executa aquest notebook amb el còmput gestionat de Databricks Free Edition.
# MAGIC Utilitza tres ressenyes artificials i crea una taula amb un nom nou a cada
# MAGIC execució. La taula es conserva per poder consultar-la després.
# MAGIC
# MAGIC Cal tenir permís per crear taules al catàleg i esquema actuals.

# COMMAND ----------

import json
import platform
from datetime import UTC, date, datetime
from uuid import uuid4

from pyspark.sql import SparkSession
from pyspark.sql.types import DateType, StringType, StructField, StructType

spark = SparkSession.builder.getOrCreate()

namespace = spark.sql(
    "SELECT current_catalog() AS catalog, current_schema() AS schema"
).first()
if namespace is None:
    raise RuntimeError("No s'ha pogut obtenir el catàleg i esquema actuals.")

catalog_name = namespace["catalog"]
schema_name = namespace["schema"]
table_basename = f"sentiturbcn_smoke_delta_{uuid4().hex[:12]}"


def quote_identifier(identifier: str) -> str:
    """Protegeix un identificador SQL, inclosos els accents greus interns."""
    return "`" + identifier.replace("`", "``") + "`"


table_name = ".".join(
    quote_identifier(part) for part in (catalog_name, schema_name, table_basename)
)
print(f"Python: {platform.python_version()}")
print(f"Spark: {spark.version}")
print(f"Taula de prova: {table_name}")

# COMMAND ----------
# MAGIC %md
# MAGIC ## Registres artificials
# MAGIC
# MAGIC Els noms de columna segueixen el contracte silver. Els identificadors
# MAGIC d'aquesta prova són ficticis i les metadades desconegudes es deixen buides.

# COMMAND ----------

sample_rows = [
    {
        "review_id": "synthetic-001",
        "listing_id": "synthetic-listing-001",
        "review_date": date(2026, 10, 1),
        "text_clean": "Synthetic test review: the room was comfortable.",
        "language": "en",
        "district": None,
        "neighbourhood": None,
        "room_type": "Private room",
    },
    {
        "review_id": "synthetic-002",
        "listing_id": "synthetic-listing-002",
        "review_date": date(2026, 10, 2),
        "text_clean": "Synthetic test review: the apartment was quiet.",
        "language": "en",
        "district": None,
        "neighbourhood": None,
        "room_type": "Entire home/apt",
    },
    {
        "review_id": "synthetic-003",
        "listing_id": "synthetic-listing-003",
        "review_date": date(2026, 10, 3),
        "text_clean": "Synthetic test review: the shared room was noisy.",
        "language": "en",
        "district": None,
        "neighbourhood": None,
        "room_type": "Shared room",
    },
]

sample_schema = StructType(
    [
        StructField("review_id", StringType()),
        StructField("listing_id", StringType()),
        StructField("review_date", DateType()),
        StructField("text_clean", StringType()),
        StructField("language", StringType()),
        StructField("district", StringType()),
        StructField("neighbourhood", StringType()),
        StructField("room_type", StringType()),
    ]
)
sample = spark.createDataFrame(sample_rows, schema=sample_schema)

# COMMAND ----------
# MAGIC %md
# MAGIC ## Escriptura i lectura de la taula
# MAGIC
# MAGIC La taula es crea amb `CREATE TABLE ... USING DELTA AS SELECT`. Si el nom
# MAGIC ja existeix, la creació falla i conserva la taula existent. La lectura
# MAGIC posterior utilitza la taula registrada al catàleg.

# COMMAND ----------

source_view_name = f"{table_basename}_source"
sample.createTempView(source_view_name)
try:
    spark.sql(
        f"CREATE TABLE {table_name} USING DELTA AS "
        f"SELECT * FROM {quote_identifier(source_view_name)}"
    ).collect()
finally:
    spark.catalog.dropTempView(source_view_name)

restored = spark.table(table_name)
restored.printSchema()
restored.orderBy("review_id").show(truncate=False)

# COMMAND ----------
# MAGIC %md
# MAGIC ## Comprovacions i evidència
# MAGIC
# MAGIC El resultat només serà `passed` si coincideixen els registres, el recompte
# MAGIC i les columnes, els identificadors són únics i el format de la taula és Delta.
# MAGIC Desa el resum JSON a la fitxa d'execució de `docs/databricks.md`.

# COMMAND ----------

expected_count = len(sample_rows)
actual_count = restored.count()
actual_rows = [row.asDict() for row in restored.orderBy("review_id").collect()]
expected_rows = sorted(sample_rows, key=lambda row: row["review_id"])
table_format = (
    spark.sql(f"DESCRIBE DETAIL {table_name}").select("format").first()["format"]
)

checks = {
    "row_count_matches": actual_count == expected_count,
    "review_ids_are_unique": (
        restored.select("review_id").distinct().count() == actual_count
    ),
    "columns_match": restored.columns == sample_schema.fieldNames(),
    "rows_match": actual_rows == expected_rows,
    "format_is_delta": table_format == "delta",
}
evidence = {
    "executed_at_utc": datetime.now(UTC).isoformat(),
    "python_version": platform.python_version(),
    "spark_version": spark.version,
    "catalog": catalog_name,
    "schema": schema_name,
    "table_name": table_name,
    "expected_rows": expected_count,
    "actual_rows": actual_count,
    "table_format": table_format,
    "checks": checks,
    "status": "passed" if all(checks.values()) else "failed",
}
print(json.dumps(evidence, ensure_ascii=False, indent=2))
if not all(checks.values()):
    raise AssertionError("La prova Delta ha fallat. Revisa el resum de comprovacions.")

# COMMAND ----------
# MAGIC %md
# MAGIC La taula queda disponible al catàleg amb el nom indicat al resum.
# MAGIC Conserva aquest nom per comprovar-ne la lectura en una altra sessió.
# MAGIC Cada execució completa crea una taula de prova diferent.
