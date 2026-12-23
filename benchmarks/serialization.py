"""
Serialization micro-benchmarks.

``metadata_response`` writes the large flexible ``MetadataResponse`` (integer-heavy)
that the ``roundtrip`` parsing benchmark reads. ``produce_response`` writes the
``ProduceResponse`` with a ``datetime_i64`` field on every partition (datetime-heavy)
that the ``produce_response`` parsing benchmark reads. ``record_batch`` writes record
batches of 1,000 records, each with a key, a value and two headers.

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
import uuid

from collections.abc import Callable
from collections.abc import Sequence
from copy import replace
from typing import IO
from typing import TypeAlias
from typing import TypeVar

from kio.records.schema import NewRecordBatch
from kio.records.schema import Record
from kio.records.schema import RecordHeader
from kio.records.writers import write_new_batch
from kio.schema.errors import ErrorCode
from kio.schema.metadata.v12 import MetadataResponse
from kio.schema.metadata.v12.response import MetadataResponseBroker
from kio.schema.metadata.v12.response import MetadataResponsePartition
from kio.schema.metadata.v12.response import MetadataResponseTopic
from kio.schema.produce.v9 import ProduceResponse
from kio.schema.produce.v9.response import PartitionProduceResponse
from kio.schema.produce.v9.response import TopicProduceResponse
from kio.schema.types import BrokerId
from kio.schema.types import TopicName
from kio.serial import entity_writer
from kio.serial.readers import tz_aware_from_i64
from kio.static.primitive import TZAwareMicros
from kio.static.primitive import i8
from kio.static.primitive import i16
from kio.static.primitive import i32
from kio.static.primitive import i32Timedelta
from kio.static.primitive import i64

T = TypeVar("T")
Write: TypeAlias = Callable[[IO[bytes], T], None]


def written_size(write: Write[T], values: Sequence[T]) -> int:
    with io.BytesIO() as buffer:
        for value in values:
            write(buffer, value)
        return buffer.tell()


def perform_writing(
    loops: int,
    write: Write[T],
    values: Sequence[T],
    size: int,
) -> float:
    accumulated = 0.0

    for _ in range(loops):
        with io.BytesIO() as buffer:
            start = pyperf.perf_counter()
            for value in values:
                write(buffer, value)
            accumulated += pyperf.perf_counter() - start
            assert buffer.tell() == size, "unexpected size written"

    return accumulated


metadata_response = MetadataResponse(
    throttle_time=i32Timedelta.parse(datetime.timedelta(milliseconds=123)),
    brokers=tuple(
        MetadataResponseBroker(
            node_id=BrokerId(broker_index),
            host="foo.bar",
            port=i32(1234),
            rack=None,
        )
        for broker_index in range(20)
    ),
    cluster_id="556",
    controller_id=BrokerId(3),
    topics=tuple(
        MetadataResponseTopic(
            error_code=ErrorCode.kafka_storage_error,
            name=TopicName(f"topic {topic_index}"),
            topic_id=uuid.uuid4(),
            is_internal=False,
            partitions=tuple(
                MetadataResponsePartition(
                    error_code=ErrorCode.delegation_token_expired,
                    partition_index=i32(partition_index),
                    leader_id=BrokerId(2345),
                    leader_epoch=i32(6445678),
                    replica_nodes=(BrokerId(12345), BrokerId(7651)),
                    isr_nodes=(),
                    offline_replicas=(),
                )
                for partition_index in range(12)
            ),
            topic_authorized_operations=i32(765443),
        )
        for topic_index in range(1_000)
    ),
)
metadata_responses = tuple(
    replace(metadata_response, controller_id=BrokerId(1001 + response_index))
    for response_index in range(10)
)
write_metadata_response = entity_writer(MetadataResponse)
metadata_response_size = written_size(write_metadata_response, metadata_responses)

log_append_time = tz_aware_from_i64(i64(1_672_531_200_123))
produce_response = ProduceResponse(
    throttle_time=i32Timedelta.parse(datetime.timedelta(milliseconds=123)),
    responses=tuple(
        TopicProduceResponse(
            name=TopicName(f"topic {topic_index}"),
            partition_responses=tuple(
                PartitionProduceResponse(
                    index=i32(partition_index),
                    error_code=ErrorCode.none,
                    base_offset=i64(42),
                    log_append_time=log_append_time,
                    record_errors=(),
                )
                for partition_index in range(12)
            ),
        )
        for topic_index in range(1_000)
    ),
)
produce_responses = tuple(
    replace(
        produce_response,
        throttle_time=i32Timedelta.parse(
            datetime.timedelta(milliseconds=response_index + 1)
        ),
    )
    for response_index in range(10)
)
write_produce_response = entity_writer(ProduceResponse)
produce_response_size = written_size(write_produce_response, produce_responses)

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
record_batch_size = written_size(write_new_batch, record_batches)


if __name__ == "__main__":
    import pyperf

    runner = pyperf.Runner()
    runner.bench_time_func(
        "metadata_response",
        perform_writing,
        write_metadata_response,
        metadata_responses,
        metadata_response_size,
        inner_loops=len(metadata_responses),
    )
    runner.bench_time_func(
        "produce_response",
        perform_writing,
        write_produce_response,
        produce_responses,
        produce_response_size,
        inner_loops=len(produce_responses),
    )
    runner.bench_time_func(
        "record_batch",
        perform_writing,
        write_new_batch,
        record_batches,
        record_batch_size,
        inner_loops=len(record_batches),
    )
