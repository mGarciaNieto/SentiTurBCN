import pyarrow as pa
import pytest
from deltalake import write_deltalake

from sentiturbcn.delta_io import delta_dataset, is_delta


def test_only_the_current_version_is_read(tmp_path):
    write_deltalake(str(tmp_path), pa.table({"value": [1, 2]}))
    write_deltalake(str(tmp_path), pa.table({"value": [3]}), mode="append")
    assert sorted(delta_dataset(tmp_path).to_table()["value"].to_pylist()) == [1, 2, 3]
    write_deltalake(str(tmp_path), pa.table({"value": [4]}), mode="overwrite")
    assert delta_dataset(tmp_path).to_table()["value"].to_pylist() == [4]


def test_parquet_files_are_not_taken_for_delta(tmp_path):
    assert not is_delta(tmp_path)
    write_deltalake(str(tmp_path), pa.table({"value": [1]}))
    assert is_delta(tmp_path)


def test_partitioned_tables_are_rejected(tmp_path):
    table = pa.table({"value": [1, 2], "part": ["a", "b"]})
    write_deltalake(str(tmp_path), table, partition_by=["part"])
    with pytest.raises(ValueError, match="Partitioned"):
        delta_dataset(tmp_path)


def test_partitioned_tables_can_use_the_native_reader(tmp_path):
    table = pa.table({"value": [1, 2], "part": ["a", "b"]})
    write_deltalake(str(tmp_path), table, partition_by=["part"])
    restored = delta_dataset(tmp_path, allow_partitioned=True).to_table()
    assert restored.select(table.column_names).sort_by("value").equals(table)
