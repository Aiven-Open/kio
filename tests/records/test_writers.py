import datetime
import io

from collections.abc import Sequence

import pytest

from kio.records.readers import read_batch
from kio.records.schema import NewRecordBatch
from kio.records.schema import Record
from kio.records.schema import RecordBatch
from kio.records.schema import RecordHeader
from kio.records.writers import write_batch
from kio.records.writers import write_record
from kio.serial.errors import OutOfBoundValue
from kio.static.primitive import TZAwareMicros
from kio.static.primitive import i8
from kio.static.primitive import i16
from kio.static.primitive import i32
from kio.static.primitive import i64
from kio.static.primitive import u32

from .fixtures import batch_header_size
from .fixtures import codec_ids
from .fixtures import kafka_compressed_batches
from .fixtures import kafka_compressed_records
from .fixtures import record_batch_data_v2


def test_write_record_batch() -> None:
    expected_result = b"".join(record_batch_data_v2)
    batches = [
        RecordBatch(
            base_offset=i64(0),
            batch_length=i32(59),
            partition_leader_epoch=i32(1),
            crc=u32(51946096),
            attributes=i16(0),
            last_offset_delta=i32(0),
            base_timestamp=i64(1503229838908),
            max_timestamp=i64(1503229838908),
            producer_id=i64(-1),
            producer_epoch=i16(-1),
            base_sequence=i32(-1),
            records=(
                Record(
                    attributes=i8(0),
                    timestamp=TZAwareMicros.parse(
                        datetime.datetime(
                            2017, 8, 20, 11, 50, 38, 908000, tzinfo=datetime.UTC
                        )
                    ),
                    offset=i64(0),
                    key=None,
                    value=b"123",
                    headers=(),
                ),
            ),
        ),
        RecordBatch(
            base_offset=i64(1),
            batch_length=i32(64),
            partition_leader_epoch=i32(2),
            crc=u32(3361520931),
            attributes=i16(0),
            last_offset_delta=i32(1),
            base_timestamp=i64(1503229959532),
            max_timestamp=i64(1503229959700),
            producer_id=i64(-1),
            producer_epoch=i16(-1),
            base_sequence=i32(-1),
            records=(
                Record(
                    attributes=i8(0),
                    timestamp=TZAwareMicros.parse(
                        datetime.datetime(
                            2017, 8, 20, 11, 52, 39, 532000, tzinfo=datetime.UTC
                        )
                    ),
                    offset=i64(1),
                    key=None,
                    value=b"",
                    headers=(),
                ),
                Record(
                    attributes=i8(0),
                    timestamp=TZAwareMicros.parse(
                        datetime.datetime(
                            2017, 8, 20, 11, 52, 39, 700000, tzinfo=datetime.UTC
                        )
                    ),
                    offset=i64(2),
                    key=None,
                    value=b"",
                    headers=(),
                ),
            ),
        ),
        RecordBatch(
            base_offset=i64(3),
            batch_length=i32(59),
            partition_leader_epoch=i32(2),
            crc=u32(772507063),
            attributes=i16(0),
            last_offset_delta=i32(0),
            base_timestamp=i64(1503229962141),
            max_timestamp=i64(1503229962141),
            producer_id=i64(-1),
            producer_epoch=i16(-1),
            base_sequence=i32(-1),
            records=(
                Record(
                    attributes=i8(0),
                    timestamp=TZAwareMicros.parse(
                        datetime.datetime(
                            2017, 8, 20, 11, 52, 42, 141000, tzinfo=datetime.UTC
                        )
                    ),
                    offset=i64(3),
                    key=None,
                    value=b"123",
                    headers=(),
                ),
            ),
        ),
        RecordBatch(
            base_offset=i64(0),
            batch_length=i32(69),
            partition_leader_epoch=i32(0),
            crc=u32(1557720914),
            attributes=i16(0),
            last_offset_delta=i32(0),
            base_timestamp=i64(1535546684353),
            max_timestamp=i64(1535546684353),
            producer_id=i16(-1),
            producer_epoch=i16(-1),
            base_sequence=i32(-1),
            records=(
                Record(
                    attributes=i8(0),
                    timestamp=TZAwareMicros.parse(
                        datetime.datetime(
                            2018, 8, 29, 12, 44, 44, 353000, tzinfo=datetime.UTC
                        )
                    ),
                    offset=i64(0),
                    key=None,
                    value=b"hdr",
                    headers=(
                        RecordHeader(
                            key=b"hkey",
                            value=b"hval",
                        ),
                    ),
                ),
            ),
        ),
    ]

    with io.BytesIO() as buffer:
        for batch in batches:
            write_batch(buffer, batch)

        assert buffer.getvalue() == expected_result


# This was extracted by running the test_read_write_serde_v2 test from the
# kafka-python suite, with no compression.
# https://github.com/dpkp/kafka-python/blob/0864817de97549ad71e7bc2432c53108c5806cf1/test/record/test_default_records.py#L18
expected_bytes = (
    # baseOffset: int64
    b"\x00\x00\x00\x00\x00\x00\x00\x00"
    # batchLength: int32
    b"\x00\x00\x01\xc1"
    # partitionLeaderEpoch: int32
    b"\x00\x00\x00\x00"
    # magic: int8 (current magic value is 2)
    b"\x02"
    # crc: uint32
    b"\xd4D\x83L"
    # attributes: int16
    b"\x00\x10"
    # lastOffsetDelta: int32
    b"\x00\x00\x00\t"
    # baseTimestamp: int64
    b"\x00\x00\x00\x00\x00\x98\x96\x7f"
    # maxTimestamp: int64
    b"\x00\x00\x00\x00\x00\x98\x96\x7f"
    # producerId: int64
    b"\x00\x00\x00\x00\x00\x01\xe2@"
    # producerEpoch: int16
    b"\x00{"
    # baseSequence: int32
    b"\x00\x00'\x0f"
    # records
    b"\x00\x00\x00\n"
    b"N\x00\x00\x00\x08test\nSuper\x04\x0eheader1\x06aaa\x0eheader2\x06bbb"
    b"N\x00\x00\x02\x08test\nSuper\x04\x0eheader1\x06aaa\x0eheader2\x06bbb"
    b"N\x00\x00\x04\x08test\nSuper\x04\x0eheader1\x06aaa\x0eheader2\x06bbb"
    b"N\x00\x00\x06\x08test\nSuper\x04\x0eheader1\x06aaa\x0eheader2\x06bbb"
    b"N\x00\x00\x08\x08test\nSuper\x04\x0eheader1\x06aaa\x0eheader2\x06bbb"
    b"N\x00\x00\n\x08test\nSuper\x04\x0eheader1\x06aaa\x0eheader2\x06bbb"
    b"N\x00\x00\x0c\x08test\nSuper\x04\x0eheader1\x06aaa\x0eheader2\x06bbb"
    b"N\x00\x00\x0e\x08test\nSuper\x04\x0eheader1\x06aaa\x0eheader2\x06bbb"
    b"N\x00\x00\x10\x08test\nSuper\x04\x0eheader1\x06aaa\x0eheader2\x06bbb"
    b"N\x00\x00\x12\x08test\nSuper\x04\x0eheader1\x06aaa\x0eheader2\x06bbb"
)


def test_can_write_new_batch_like_kafka_python() -> None:
    batch = NewRecordBatch(
        producer_id=i64(123_456),
        producer_epoch=i16(123),
        base_sequence=i32(9_999),
        # 0b10000 because transactional=true
        attributes=i16(0b10000),
        records=tuple(
            Record(
                attributes=i8(0),
                timestamp=TZAwareMicros.parse(
                    datetime.datetime.fromtimestamp(9_999_999 / 1000, tz=datetime.UTC)
                ),
                offset=i64(offset),
                key=b"test",
                value=b"Super",
                headers=(
                    RecordHeader(key=b"header1", value=b"aaa"),
                    RecordHeader(key=b"header2", value=b"bbb"),
                ),
            )
            for offset in range(10)
        ),
    )

    with io.BytesIO() as buffer:
        write_batch(buffer, batch)
        assert buffer.getvalue() == expected_bytes


def test_write_new_batch_raises_value_error_for_empty_batch() -> None:
    batch = NewRecordBatch(
        producer_id=i64(123_456),
        producer_epoch=i16(123),
        base_sequence=i32(9_999),
        attributes=i16(0),
        records=(),
    )

    with (
        io.BytesIO() as buffer,
        pytest.raises(
            ValueError,
            match=r"^Need at least one record to construct batch$",
        ),
    ):
        write_batch(buffer, batch)


def _new_batch_at(
    offsets: Sequence[int], timestamp: datetime.datetime
) -> NewRecordBatch:
    return NewRecordBatch(
        producer_id=i64(-1),
        producer_epoch=i16(-1),
        base_sequence=i32(-1),
        attributes=i16(0),
        records=tuple(
            Record(
                attributes=i8(0),
                timestamp=TZAwareMicros.parse(timestamp),
                offset=i64(offset),
                key=None,
                value=b"123",
                headers=(),
            )
            for offset in offsets
        ),
    )


def test_write_new_batch_writes_timestamps_as_utc_milliseconds() -> None:
    utc_plus_two = datetime.timezone(datetime.timedelta(hours=2))
    utc_timestamp = datetime.datetime(
        2017, 8, 20, 9, 50, 38, 908_000, tzinfo=datetime.UTC
    )
    local_timestamp = datetime.datetime(
        2017, 8, 20, 11, 50, 38, 908_999, tzinfo=utc_plus_two
    )

    with io.BytesIO() as utc_buffer, io.BytesIO() as local_buffer:
        write_batch(utc_buffer, _new_batch_at([0], utc_timestamp))
        write_batch(local_buffer, _new_batch_at([0], local_timestamp))
        assert local_buffer.getvalue() == utc_buffer.getvalue()


def test_write_new_batch_raises_out_of_bound_value_for_last_offset_delta() -> None:
    batch = _new_batch_at(
        [0, i32.__high__ + 1],
        datetime.datetime(2017, 8, 20, tzinfo=datetime.UTC),
    )

    with io.BytesIO() as buffer:
        with pytest.raises(OutOfBoundValue):
            write_batch(buffer, batch)
        assert buffer.getvalue() == b""


def test_write_record_raises_out_of_bound_value_for_offset_delta() -> None:
    (record,) = _new_batch_at(
        [i32.__high__ + 1],
        datetime.datetime(2017, 8, 20, tzinfo=datetime.UTC),
    ).records

    with io.BytesIO() as buffer:
        with pytest.raises(OutOfBoundValue):
            write_record(buffer, record, base_timestamp=i64(0), base_offset=i64(0))
        assert buffer.getvalue() == b""


def write_kafka_compressed_records(attributes: i16) -> bytes:
    with io.BytesIO() as buffer:
        write_batch(
            buffer,
            NewRecordBatch(
                producer_id=i64(-1),
                producer_epoch=i16(-1),
                base_sequence=i32(-1),
                attributes=attributes,
                records=kafka_compressed_records,
            ),
        )
        return buffer.getvalue()


@pytest.mark.parametrize("codec_id", codec_ids.values())
def test_write_new_batch_compresses_records(codec_id: int) -> None:
    data = write_kafka_compressed_records(i16(codec_id))

    batch, size = read_batch(data, 0)

    assert size == len(data)
    assert batch.attributes == codec_id
    assert batch.records == kafka_compressed_records


@pytest.mark.parametrize(
    ("codec_name", "framing"),
    (
        # A gzip header without flags or a modification time, for an unknown
        # operating system.
        ("gzip", b"\x1f\x8b\x08\x00\x00\x00\x00\x00\x00\xff"),
        # snappy-java's magic, its format's version, and the oldest version that can
        # read it.
        ("snappy", b"\x82SNAPPY\x00\x00\x00\x00\x01\x00\x00\x00\x01"),
        # An LZ4 frame's magic, followed by flags for independent blocks of up to
        # 64 KB without checksums, and the flags' checksum.
        ("lz4", b"\x04\x22\x4d\x18\x60\x40\x82"),
        # A zstd frame's magic.
        ("zstd", b"\x28\xb5\x2f\xfd"),
    ),
)
def test_write_new_batch_frames_records_as_kafka_does(
    codec_name: str,
    framing: bytes,
) -> None:
    data = write_kafka_compressed_records(i16(codec_ids[codec_name]))

    assert kafka_compressed_batches[codec_name][batch_header_size:].startswith(framing)
    assert data[batch_header_size:].startswith(framing)


@pytest.mark.parametrize("codec", range(5, 8))
def test_write_new_batch_raises_value_error_for_unknown_codec(codec: int) -> None:
    batch = NewRecordBatch(
        producer_id=i64(-1),
        producer_epoch=i16(-1),
        base_sequence=i32(-1),
        attributes=i16(codec),
        records=kafka_compressed_records,
    )

    with io.BytesIO() as buffer:
        with pytest.raises(
            ValueError,
            match=rf"^Unknown compression codec: {codec}$",
        ):
            write_batch(buffer, batch)
        assert buffer.getvalue() == b""


@pytest.mark.parametrize("codec", range(1, 5))
def test_write_prepared_batch_raises_value_error_for_compression_codec(
    codec: int,
) -> None:
    batch = RecordBatch(
        base_offset=i64(0),
        batch_length=i32(59),
        partition_leader_epoch=i32(1),
        crc=u32(0),
        attributes=i16(codec),
        last_offset_delta=i32(0),
        base_timestamp=i64(1503229838908),
        max_timestamp=i64(1503229838908),
        producer_id=i64(-1),
        producer_epoch=i16(-1),
        base_sequence=i32(-1),
        records=(),
    )

    with io.BytesIO() as buffer:
        with pytest.raises(
            ValueError,
            match=r"^Writing compressed prepared record batches is not supported$",
        ):
            write_batch(buffer, batch)
        assert buffer.getvalue() == b""


def test_can_write_existing_batch_like_kafka_python() -> None:
    batch = RecordBatch(
        base_offset=i64(0),
        batch_length=i32(449),
        partition_leader_epoch=i32(0),
        crc=u32(3_561_259_852),
        # 0b10000 because transactional=true
        attributes=i16(0b10000),
        last_offset_delta=i32(9),
        base_timestamp=i64(9_999_999),
        max_timestamp=i64(9_999_999),
        producer_id=i64(123_456),
        producer_epoch=i16(123),
        base_sequence=i32(9_999),
        records=tuple(
            Record(
                attributes=i8(0),
                timestamp=TZAwareMicros.parse(
                    datetime.datetime.fromtimestamp(9_999_999 / 1000, tz=datetime.UTC)
                ),
                offset=i64(offset),
                key=b"test",
                value=b"Super",
                headers=(
                    RecordHeader(key=b"header1", value=b"aaa"),
                    RecordHeader(key=b"header2", value=b"bbb"),
                ),
            )
            for offset in range(10)
        ),
    )

    with io.BytesIO() as buffer:
        write_batch(buffer, batch)
        assert buffer.getvalue() == expected_bytes
