from typing import IO
from typing import assert_never

from kio._kio_native import write_header
from kio._kio_native import write_new_batch
from kio._kio_native import write_prepared_batch
from kio._kio_native import write_record
from kio._kio_native import write_signed_compact_bytes
from kio.records.schema import NewRecordBatch
from kio.records.schema import RecordBatch

__all__ = (
    "write_batch",
    "write_header",
    "write_new_batch",
    "write_prepared_batch",
    "write_record",
    "write_signed_compact_bytes",
)


def write_batch(buffer: IO[bytes], batch: RecordBatch | NewRecordBatch) -> None:
    if isinstance(batch, RecordBatch):
        write_prepared_batch(buffer, batch)
    elif isinstance(batch, NewRecordBatch):
        write_new_batch(buffer, batch)
    else:
        assert_never(batch)
