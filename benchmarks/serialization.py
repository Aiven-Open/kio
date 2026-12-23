"""
Serialization micro-benchmarks.

``record_batch`` writes record batches of 1,000 records, each with a key, a
value and two headers.

Reproduce and compare branches (after rebuilding the extension, e.g.
``maturin develop --release``)::

    PYTHONPATH=src python benchmarks/serialization.py --fast -o /tmp/kio-write-base.json
    PYTHONPATH=src python benchmarks/serialization.py --fast -o /tmp/kio-write-head.json
    python -m pyperf compare_to /tmp/kio-write-base.json /tmp/kio-write-head.json

Use ``--rigorous`` instead of ``--fast`` when you need stable numbers; run outside a
sandbox if ``pyperf`` fails collecting load average metadata.
"""

from __future__ import annotations

import datetime
import io

from kio.records.schema import NewRecordBatch
from kio.records.schema import Record
from kio.records.schema import RecordHeader
from kio.records.writers import write_new_batch
from kio.static.primitive import TZAwareMicros
from kio.static.primitive import i8
from kio.static.primitive import i16
from kio.static.primitive import i32
from kio.static.primitive import i64

first_record_timestamp = datetime.datetime(
    2026, 1, 1, 12, 0, 0, 123000, tzinfo=datetime.UTC
)

record_batches = tuple(
    NewRecordBatch(
        producer_id=i64(-1),
        producer_epoch=i16(-1),
        base_sequence=i32(-1),
        attributes=i16(0),
        records=tuple(
            Record(
                attributes=i8(0),
                timestamp=TZAwareMicros.parse(
                    first_record_timestamp
                    + datetime.timedelta(milliseconds=record_index)
                ),
                offset=i64(batch_index * 1_000 + record_index),
                key=f"key-{record_index}".encode(),
                value=bytes(100),
                headers=(
                    RecordHeader(key=b"trace-id", value=bytes(16)),
                    RecordHeader(key=b"content-type", value=b"json"),
                ),
            )
            for record_index in range(1_000)
        ),
    )
    for batch_index in range(10)
)

with io.BytesIO() as record_batch_buffer:
    for batch in record_batches:
        write_new_batch(record_batch_buffer, batch)
    record_batch_size = record_batch_buffer.tell()


def perform_record_batch_writing(loops: int) -> float:
    accumulated = 0.0

    for _ in range(loops):
        with io.BytesIO() as buffer:
            t0 = pyperf.perf_counter()
            for batch in record_batches:
                write_new_batch(buffer, batch)
            accumulated += pyperf.perf_counter() - t0
            assert buffer.tell() == record_batch_size, "unexpected size written"

    return accumulated


if __name__ == "__main__":
    import pyperf

    runner = pyperf.Runner()
    runner.bench_time_func(
        "record_batch",
        perform_record_batch_writing,
        inner_loops=len(record_batches),
    )
