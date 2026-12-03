"""Reading local Delta tables as PyArrow datasets."""

from pathlib import Path

import pyarrow.dataset as ds
from deltalake import DeltaTable


def is_delta(source: Path) -> bool:
    return (source / "_delta_log").is_dir()


def delta_dataset(source: Path, *, allow_partitioned: bool = False) -> ds.Dataset:
    """Return the Parquet files of the current version of a Delta table.

    ``DeltaTable.to_pyarrow_dataset`` reads through the deltalake filesystem,
    which sometimes aborts the process at exit (status 134) after a correct
    run. The tables of this project are unpartitioned and written by
    ``write_deltalake``, so the active files can be read directly. Callers
    accepting partitioned input may opt in to the native reader for such tables.
    """
    table = DeltaTable(str(source))
    if table.metadata().partition_columns:
        if allow_partitioned:
            return table.to_pyarrow_dataset()
        raise ValueError(f"Partitioned Delta tables are not supported: {source}.")
    files = table.file_uris()
    if not files:
        raise ValueError(f"The Delta table {source} has no data files.")
    return ds.dataset(files, format="parquet")
