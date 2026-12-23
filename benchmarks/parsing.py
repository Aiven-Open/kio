"""
Parse micro-benchmarks for the native extension.

``roundtrip`` uses a large flexible ``MetadataResponse`` (integer-heavy).
``produce_response`` uses ``ProduceResponse`` with the same topic/partition
scale but a ``datetime_i64`` field on every partition (datetime-heavy).
``record_batch`` reads record batches of 1,000 records, each with a key, a
value and two headers.

Reproduce and compare branches (after rebuilding the extension, e.g.
``maturin develop --release``)::

    PYTHONPATH=src python benchmarks/parsing.py --fast -o /tmp/kio-parse-main.json   # on main
    PYTHONPATH=src python benchmarks/parsing.py --fast -o /tmp/kio-parse-branch.json # on your branch
    python -m pyperf compare_to /tmp/kio-parse-main.json /tmp/kio-parse-branch.json

Use ``--rigorous`` instead of ``--fast`` when you need stable numbers; run outside a sandbox
if ``pyperf`` fails collecting load average metadata.
"""

from __future__ import annotations

import datetime
import io
import uuid

from copy import replace

from kio.records.readers import read_batch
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
from kio.serial import entity_reader
from kio.serial import entity_writer
from kio.serial.readers import tz_aware_from_i64
from kio.static.primitive import TZAwareMicros
from kio.static.primitive import i8
from kio.static.primitive import i16
from kio.static.primitive import i32
from kio.static.primitive import i32Timedelta
from kio.static.primitive import i64

write_metadata_response = entity_writer(MetadataResponse)
read_metadata_response = entity_reader(MetadataResponse)

instance = MetadataResponse(
    throttle_time=i32Timedelta.parse(datetime.timedelta(milliseconds=123)),
    brokers=tuple(
        MetadataResponseBroker(
            node_id=BrokerId(n),
            host="foo.bar",
            port=i32(1234),
            rack=None,
        )
        for n in range(20)
    ),
    cluster_id="556",
    controller_id=BrokerId(3),
    topics=tuple(
        MetadataResponseTopic(
            error_code=ErrorCode.kafka_storage_error,
            name=TopicName(f"topic {n}"),
            topic_id=uuid.uuid4(),
            is_internal=False,
            partitions=tuple(
                MetadataResponsePartition(
                    error_code=ErrorCode.delegation_token_expired,
                    partition_index=i32(p),
                    leader_id=BrokerId(2345),
                    leader_epoch=i32(6445678),
                    replica_nodes=(BrokerId(12345), BrokerId(7651)),
                    isr_nodes=(),
                    offline_replicas=(),
                )
                for p in range(12)
            ),
            topic_authorized_operations=i32(765443),
        )
        for n in range(1_000)
    ),
)

with io.BytesIO() as buffer:
    write_metadata_response(buffer, replace(instance, controller_id=BrokerId(1001)))
    write_metadata_response(buffer, replace(instance, controller_id=BrokerId(1002)))
    write_metadata_response(buffer, replace(instance, controller_id=BrokerId(1003)))
    write_metadata_response(buffer, replace(instance, controller_id=BrokerId(1004)))
    write_metadata_response(buffer, replace(instance, controller_id=BrokerId(1005)))
    write_metadata_response(buffer, replace(instance, controller_id=BrokerId(1006)))
    write_metadata_response(buffer, replace(instance, controller_id=BrokerId(1007)))
    write_metadata_response(buffer, replace(instance, controller_id=BrokerId(1008)))
    write_metadata_response(buffer, replace(instance, controller_id=BrokerId(1009)))
    write_metadata_response(buffer, replace(instance, controller_id=BrokerId(1010)))
    buffer = buffer.getvalue()


write_produce_response = entity_writer(ProduceResponse)
read_produce_response = entity_reader(ProduceResponse)

log_append_time = tz_aware_from_i64(i64(1_672_531_200_123))

produce_instance = ProduceResponse(
    throttle_time=i32Timedelta.parse(datetime.timedelta(milliseconds=123)),
    responses=tuple(
        TopicProduceResponse(
            name=TopicName(f"topic {n}"),
            partition_responses=tuple(
                PartitionProduceResponse(
                    index=i32(p),
                    error_code=ErrorCode.none,
                    base_offset=i64(42),
                    log_append_time=log_append_time,
                    record_errors=(),
                )
                for p in range(12)
            ),
        )
        for n in range(1_000)
    ),
)

with io.BytesIO() as produce_buffer:
    write_produce_response(
        produce_buffer,
        replace(
            produce_instance,
            throttle_time=i32Timedelta.parse(datetime.timedelta(milliseconds=1)),
        ),
    )
    write_produce_response(
        produce_buffer,
        replace(
            produce_instance,
            throttle_time=i32Timedelta.parse(datetime.timedelta(milliseconds=2)),
        ),
    )
    write_produce_response(
        produce_buffer,
        replace(
            produce_instance,
            throttle_time=i32Timedelta.parse(datetime.timedelta(milliseconds=3)),
        ),
    )
    write_produce_response(
        produce_buffer,
        replace(
            produce_instance,
            throttle_time=i32Timedelta.parse(datetime.timedelta(milliseconds=4)),
        ),
    )
    write_produce_response(
        produce_buffer,
        replace(
            produce_instance,
            throttle_time=i32Timedelta.parse(datetime.timedelta(milliseconds=5)),
        ),
    )
    write_produce_response(
        produce_buffer,
        replace(
            produce_instance,
            throttle_time=i32Timedelta.parse(datetime.timedelta(milliseconds=6)),
        ),
    )
    write_produce_response(
        produce_buffer,
        replace(
            produce_instance,
            throttle_time=i32Timedelta.parse(datetime.timedelta(milliseconds=7)),
        ),
    )
    write_produce_response(
        produce_buffer,
        replace(
            produce_instance,
            throttle_time=i32Timedelta.parse(datetime.timedelta(milliseconds=8)),
        ),
    )
    write_produce_response(
        produce_buffer,
        replace(
            produce_instance,
            throttle_time=i32Timedelta.parse(datetime.timedelta(milliseconds=9)),
        ),
    )
    write_produce_response(
        produce_buffer,
        replace(
            produce_instance,
            throttle_time=i32Timedelta.parse(datetime.timedelta(milliseconds=10)),
        ),
    )
    produce_buffer = produce_buffer.getvalue()


record_batch_count = 10
first_record_timestamp = datetime.datetime(
    2026, 1, 1, 12, 0, 0, 123000, tzinfo=datetime.UTC
)

with io.BytesIO() as record_batch_buffer:
    for batch_index in range(record_batch_count):
        write_new_batch(
            record_batch_buffer,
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
            ),
        )
    record_batch_buffer = record_batch_buffer.getvalue()


def perform_parsing(
    loops: int,
) -> float:
    loop_range = range(loops)
    accumulated = 0.0

    for _ in loop_range:
        offset = 0
        t0 = pyperf.perf_counter()
        _, size = read_metadata_response(buffer, offset)
        offset += size
        _, size = read_metadata_response(buffer, offset)
        offset += size
        _, size = read_metadata_response(buffer, offset)
        offset += size
        _, size = read_metadata_response(buffer, offset)
        offset += size
        _, size = read_metadata_response(buffer, offset)
        offset += size
        _, size = read_metadata_response(buffer, offset)
        offset += size
        _, size = read_metadata_response(buffer, offset)
        offset += size
        _, size = read_metadata_response(buffer, offset)
        offset += size
        _, size = read_metadata_response(buffer, offset)
        offset += size
        _, size = read_metadata_response(buffer, offset)
        offset += size
        accumulated += pyperf.perf_counter() - t0
        assert offset == len(buffer), "buffer not exhausted after read"

    return accumulated


def perform_produce_response_parsing(loops: int) -> float:
    loop_range = range(loops)
    accumulated = 0.0

    for _ in loop_range:
        offset = 0
        t0 = pyperf.perf_counter()
        _, size = read_produce_response(produce_buffer, offset)
        offset += size
        _, size = read_produce_response(produce_buffer, offset)
        offset += size
        _, size = read_produce_response(produce_buffer, offset)
        offset += size
        _, size = read_produce_response(produce_buffer, offset)
        offset += size
        _, size = read_produce_response(produce_buffer, offset)
        offset += size
        _, size = read_produce_response(produce_buffer, offset)
        offset += size
        _, size = read_produce_response(produce_buffer, offset)
        offset += size
        _, size = read_produce_response(produce_buffer, offset)
        offset += size
        _, size = read_produce_response(produce_buffer, offset)
        offset += size
        _, size = read_produce_response(produce_buffer, offset)
        offset += size
        accumulated += pyperf.perf_counter() - t0
        assert offset == len(produce_buffer), "buffer not exhausted after read"

    return accumulated


def perform_record_batch_parsing(loops: int) -> float:
    accumulated = 0.0

    for _ in range(loops):
        offset = 0
        t0 = pyperf.perf_counter()
        for _ in range(record_batch_count):
            _, size = read_batch(record_batch_buffer, offset)
            offset += size
        accumulated += pyperf.perf_counter() - t0
        assert offset == len(record_batch_buffer), "buffer not exhausted after read"

    return accumulated


if __name__ == "__main__":
    import pyperf

    runner = pyperf.Runner()
    runner.bench_time_func("roundtrip", perform_parsing, inner_loops=10000)
    runner.bench_time_func(
        "produce_response",
        perform_produce_response_parsing,
        inner_loops=10000,
    )
    runner.bench_time_func(
        "record_batch",
        perform_record_batch_parsing,
        inner_loops=record_batch_count,
    )
