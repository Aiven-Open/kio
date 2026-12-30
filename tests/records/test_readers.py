import datetime
import gc
import gzip
import tracemalloc

from io import BytesIO
from typing import Final

import pytest

from crc32c import crc32c

from kio.records.readers import read_batch
from kio.records.readers import read_header
from kio.records.readers import read_record
from kio.records.readers import read_signed_compact_string_as_bytes_nullable
from kio.records.schema import Record
from kio.records.schema import RecordBatch
from kio.records.schema import RecordHeader
from kio.records.writers import write_batch
from kio.records.writers import write_record
from kio.serial.errors import BufferUnderflow
from kio.serial.errors import OutOfBoundValue
from kio.serial.writers import write_int8
from kio.serial.writers import write_int16
from kio.serial.writers import write_int32
from kio.serial.writers import write_int64
from kio.serial.writers import write_signed_varint
from kio.serial.writers import write_signed_varlong
from kio.serial.writers import write_uint32
from kio.serial.writers import write_unsigned_varint
from kio.static.primitive import TZAwareMicros
from kio.static.primitive import i8
from kio.static.primitive import i16
from kio.static.primitive import i32
from kio.static.primitive import i64
from kio.static.primitive import u32
from kio.static.primitive import uvarint

from .fixtures import batch_header_size
from .fixtures import codec_ids
from .fixtures import kafka_compressed_batches
from .fixtures import kafka_compressed_records
from .fixtures import record_batch_data_v2


class TestReadSignedCompactStringAsBytesNullable:
    def test_can_read_bytes(self, buffer: BytesIO) -> None:
        write_signed_varint(buffer, 5)
        buffer.write(b"abcde")
        result, size = read_signed_compact_string_as_bytes_nullable(
            buffer.getvalue(),
            0,
        )
        assert result == b"abcde"
        assert size == 6

    def test_returns_none_for_length_minus_one(self, buffer: BytesIO) -> None:
        write_signed_varint(buffer, -1)
        result, size = read_signed_compact_string_as_bytes_nullable(
            buffer.getvalue(),
            0,
        )
        assert result is None
        assert size == 1

    def test_raises_value_error_for_negative_length(self, buffer: BytesIO) -> None:
        write_signed_varint(buffer, -2)
        with pytest.raises(
            ValueError,
            match=r"^Invalid length for signed compact string: -2$",
        ):
            read_signed_compact_string_as_bytes_nullable(buffer.getvalue(), 0)

    def test_does_not_copy_whole_buffer(self, buffer: BytesIO) -> None:
        # Buffers can hold many records, so copying the full buffer per string
        # read makes parsing quadratic.
        write_signed_varint(buffer, 5)
        buffer.write(b"abcde")
        data = buffer.getvalue() + bytes(10_000_000)

        tracemalloc.start()
        try:
            result, _ = read_signed_compact_string_as_bytes_nullable(data, 0)
            _, peak = tracemalloc.get_traced_memory()
        finally:
            tracemalloc.stop()

        assert result == b"abcde"
        assert peak < 1_000_000

    def test_raises_buffer_underflow(
        self,
        buffer: BytesIO,
    ) -> None:
        write_signed_varint(buffer, 5)
        buffer.write(b"abcd")
        with pytest.raises(BufferUnderflow):
            read_signed_compact_string_as_bytes_nullable(buffer.getvalue(), 0)


def test_read_header(buffer: BytesIO) -> None:
    write_signed_varint(buffer, 5)
    buffer.write(b"abcde")
    write_signed_varint(buffer, 5)
    buffer.write(b"bcdef")
    result, size = read_header(buffer.getvalue(), 0)
    assert result == RecordHeader(
        key=b"abcde",
        value=b"bcdef",
    )
    assert size == 12


class TestReadRecord:
    def test_raises_value_error_for_inconsistent_record_length(
        self,
        buffer: BytesIO,
    ) -> None:
        # record length, one byte more than the fields that follow
        write_signed_varint(buffer, 7)
        # attributes
        write_int8(buffer, i8(0))
        # timestamp delta
        write_signed_varlong(buffer, 0)
        # offset delta
        write_signed_varint(buffer, 0)
        # key
        write_signed_varint(buffer, -1)
        # value
        write_signed_varint(buffer, -1)
        # header count
        write_signed_varint(buffer, 0)

        with pytest.raises(
            ValueError,
            match=(
                r"^Record data contains inconsistently sized data that does not "
                r"match the record length$"
            ),
        ):
            read_record(buffer.getvalue(), i64(0), i64(0), 0)

    @pytest.mark.parametrize(
        ("base_timestamp", "timestamp_delta"),
        ((-1, 0), (0, -1), (5, -6)),
    )
    def test_raises_out_of_bound_value_for_negative_timestamp(
        self,
        buffer: BytesIO,
        base_timestamp: int,
        timestamp_delta: int,
    ) -> None:
        # record length
        write_signed_varint(buffer, 6)
        # attributes
        write_int8(buffer, i8(0))
        # timestamp delta
        write_signed_varlong(buffer, timestamp_delta)
        # offset delta
        write_signed_varint(buffer, 0)
        # key
        write_signed_varint(buffer, -1)
        # value
        write_signed_varint(buffer, -1)
        # header count
        write_signed_varint(buffer, 0)

        with pytest.raises(
            OutOfBoundValue,
            match=r"^Cannot parse negative timestamp$",
        ):
            read_record(buffer.getvalue(), i64(base_timestamp), i64(0), 0)

    def test_raises_value_error_for_negative_header_count(
        self,
        buffer: BytesIO,
    ) -> None:
        # record length
        write_signed_varint(buffer, 6)
        # attributes
        write_int8(buffer, i8(0))
        # timestamp delta
        write_signed_varlong(buffer, 0)
        # offset delta
        write_signed_varint(buffer, 0)
        # key
        write_signed_varint(buffer, -1)
        # value
        write_signed_varint(buffer, -1)
        # header count
        write_signed_varint(buffer, -1)

        with pytest.raises(
            ValueError,
            match=r"^Invalid header count: -1$",
        ):
            read_record(buffer.getvalue(), i64(0), i64(0), 0)

    def test_raises_out_of_bound_value_for_offset_past_i64(
        self,
        buffer: BytesIO,
    ) -> None:
        # record length
        write_signed_varint(buffer, 6)
        # attributes
        write_int8(buffer, i8(0))
        # timestamp delta
        write_signed_varlong(buffer, 0)
        # offset delta
        write_signed_varint(buffer, 1)
        # key
        write_signed_varint(buffer, -1)
        # value
        write_signed_varint(buffer, -1)
        # header count
        write_signed_varint(buffer, 0)

        with pytest.raises(
            OutOfBoundValue,
            match=r"^Record offset exceeds the range of a 64-bit signed integer$",
        ):
            read_record(buffer.getvalue(), i64(0), i64(i64.__high__), 0)


def write_raw_batch(
    buffer: BytesIO,
    record_count: int,
    records_data: bytes,
    attributes: i16 = i16(0),
) -> None:
    with BytesIO() as checksummed:
        write_int16(checksummed, attributes)
        # last offset delta
        write_int32(checksummed, i32(0))
        # base timestamp
        write_int64(checksummed, i64(0))
        # max timestamp
        write_int64(checksummed, i64(0))
        # producer id
        write_int64(checksummed, i64(-1))
        # producer epoch
        write_int16(checksummed, i16(-1))
        # base sequence
        write_int32(checksummed, i32(-1))
        write_int32(checksummed, i32(record_count))
        checksummed.write(records_data)
        checksummed_data = checksummed.getvalue()

    # base offset
    write_int64(buffer, i64(0))
    # batch length, covering partition leader epoch, magic byte, crc, and the
    # checksummed data
    write_int32(buffer, i32(9 + len(checksummed_data)))
    # partition leader epoch
    write_int32(buffer, i32(0))
    # magic byte value
    write_int8(buffer, RecordBatch.magic)
    # crc
    write_uint32(buffer, u32(crc32c(checksummed_data)))
    buffer.write(checksummed_data)


class TestReadBatch:
    def test_can_read_record_batches(self) -> None:
        buffer = b"".join(record_batch_data_v2)
        batch, size = read_batch(buffer, 0)
        assert size == 71
        assert batch.base_offset == 0
        assert batch.batch_length == 59
        assert batch.partition_leader_epoch == 1
        assert batch.crc == 51946096
        assert batch.attributes == 0
        assert batch.last_offset_delta == 0
        assert batch.base_timestamp == 1503229838908
        assert batch.max_timestamp == 1503229838908
        assert batch.producer_id == -1
        assert batch.producer_epoch == -1
        assert batch.base_sequence == -1
        (record,) = batch.records
        assert record.attributes == 0
        assert record.timestamp == datetime.datetime(
            2017, 8, 20, 11, 50, 38, 908000, tzinfo=datetime.UTC
        )
        assert record.offset == 0
        assert record.key is None
        assert record.value == b"123"
        assert record.headers == ()

        batch, size = read_batch(buffer, 71)
        assert size == 76
        assert batch.base_offset == 1
        assert batch.batch_length == 64
        assert batch.partition_leader_epoch == 2
        assert batch.crc == 3361520931
        assert batch.attributes == 0
        assert batch.last_offset_delta == 1
        assert batch.base_timestamp == 1503229959532
        assert batch.max_timestamp == 1503229959700
        assert batch.producer_id == -1
        assert batch.producer_epoch == -1
        assert batch.base_sequence == -1
        first_record, second_record = batch.records
        assert first_record.attributes == 0
        assert first_record.timestamp == datetime.datetime(
            2017, 8, 20, 11, 52, 39, 532000, tzinfo=datetime.UTC
        )
        assert first_record.offset == 1
        assert first_record.key is None
        assert first_record.value == b""
        assert first_record.headers == ()
        assert second_record.attributes == 0
        assert second_record.timestamp == datetime.datetime(
            2017, 8, 20, 11, 52, 39, 700000, tzinfo=datetime.UTC
        )
        assert second_record.offset == 2
        assert second_record.key is None
        assert second_record.value == b""
        assert second_record.headers == ()

        batch, size = read_batch(buffer, 71 + 76)
        assert size == 71
        assert batch.base_offset == 3
        assert batch.batch_length == 59
        assert batch.partition_leader_epoch == 2
        assert batch.crc == 772507063
        assert batch.attributes == 0
        assert batch.last_offset_delta == 0
        assert batch.base_timestamp == 1503229962141
        assert batch.max_timestamp == 1503229962141
        assert batch.producer_id == -1
        assert batch.producer_epoch == -1
        assert batch.base_sequence == -1
        (record,) = batch.records
        assert record.attributes == 0
        assert record.timestamp == datetime.datetime(
            2017, 8, 20, 11, 52, 42, 141000, tzinfo=datetime.UTC
        )
        assert record.offset == 3
        assert record.key is None
        assert record.value == b"123"
        assert record.headers == ()

        batch, size = read_batch(buffer, 71 + 76 + 71)
        assert size == 81
        assert batch.base_offset == 0
        assert batch.batch_length == 69
        assert batch.partition_leader_epoch == 0
        assert batch.crc == 1557720914
        assert batch.attributes == 0
        assert batch.last_offset_delta == 0
        assert batch.base_timestamp == 1535546684353
        assert batch.max_timestamp == 1535546684353
        assert batch.producer_id == -1
        assert batch.producer_epoch == -1
        assert batch.base_sequence == -1
        (record,) = batch.records
        assert record.attributes == 0
        assert record.timestamp == datetime.datetime(
            2018, 8, 29, 12, 44, 44, 353000, tzinfo=datetime.UTC
        )
        assert record.offset == 0
        assert record.key is None
        assert record.value == b"hdr"
        (header,) = record.headers
        assert header.key == b"hkey"
        assert header.value == b"hval"

    def test_leaves_batch_untracked(self) -> None:
        batch, _ = read_batch(b"".join(record_batch_data_v2), 71 + 76 + 71)

        (record,) = batch.records
        (header,) = record.headers
        assert not gc.is_tracked(batch)
        assert not gc.is_tracked(batch.records)
        assert not gc.is_tracked(record)
        assert not gc.is_tracked(record.headers)
        assert not gc.is_tracked(header)

    def test_raises_value_error_for_unrecognized_magic_byte(
        self,
        buffer: BytesIO,
    ) -> None:
        # base offset
        write_int64(buffer, i64(0))
        # batch length
        write_int32(buffer, i32(5))
        # partition leader epoch
        write_int32(buffer, i32(0))
        # magic byte value
        write_int8(buffer, i8(RecordBatch.magic - 1))

        with pytest.raises(
            ValueError,
            match=r"^Expected record batch magic byte == 2$",
        ):
            read_batch(buffer.getvalue(), 0)

    def test_raises_value_error_for_checksum_mismatch(self, buffer: BytesIO) -> None:
        # base offset
        write_int64(buffer, i64(0))
        # batch length
        write_int32(buffer, i32(15))
        # partition leader epoch
        write_int32(buffer, i32(0))
        # magic byte value
        write_int8(buffer, RecordBatch.magic)
        # crc
        write_uint32(buffer, u32(0))
        # attributes
        write_int16(buffer, i16(0))
        # last offset delta
        write_int32(buffer, i32(0))

        with pytest.raises(
            ValueError,
            match=r"^Checksum mismatch when reading record batch$",
        ):
            read_batch(buffer.getvalue(), 0)

    def test_can_read_log_append_time_batch_with_record_past_max_timestamp(
        self,
        buffer: BytesIO,
    ) -> None:
        write_batch(
            buffer,
            RecordBatch(
                base_offset=i64(0),
                batch_length=i32(59),
                partition_leader_epoch=i32(0),
                crc=u32(3920525647),
                # The timestamp type bit, set for log-append time.
                attributes=i16(0b1000),
                last_offset_delta=i32(0),
                base_timestamp=i64(0),
                max_timestamp=i64(0),
                producer_id=i64(0),
                producer_epoch=i16(0),
                base_sequence=i32(0),
                records=(
                    Record(
                        attributes=i8(0),
                        timestamp=TZAwareMicros.parse(
                            datetime.datetime(1970, 1, 1, 1, tzinfo=datetime.UTC)
                        ),
                        offset=i64(0),
                        key=None,
                        value=None,
                        headers=(),
                    ),
                ),
            ),
        )

        batch, size = read_batch(buffer.getvalue(), 0)

        assert size == len(buffer.getvalue())
        assert batch.attributes == 0b1000
        assert batch.max_timestamp == 0
        (record,) = batch.records
        assert record.timestamp == datetime.datetime(1970, 1, 1, 1, tzinfo=datetime.UTC)

    @pytest.mark.parametrize("codec", range(5, 8))
    def test_raises_value_error_for_unknown_codec(
        self,
        buffer: BytesIO,
        codec: int,
    ) -> None:
        write_raw_batch(
            buffer,
            record_count=0,
            records_data=b"",
            attributes=i16(codec),
        )

        with pytest.raises(
            ValueError,
            match=rf"^Unknown compression codec: {codec}$",
        ):
            read_batch(buffer.getvalue(), 0)

    def test_raises_value_error_for_inconsistent_batch_length(
        self,
        buffer: BytesIO,
    ) -> None:
        # A trailing byte not accounted for by any record.
        write_raw_batch(buffer, record_count=0, records_data=b"\x00")

        with pytest.raises(
            ValueError,
            match=(
                r"^Record batch data contains inconsistently sized data that does "
                r"not match the batch length$"
            ),
        ):
            read_batch(buffer.getvalue(), 0)

    def test_raises_value_error_for_negative_record_count(
        self,
        buffer: BytesIO,
    ) -> None:
        write_raw_batch(buffer, record_count=-1, records_data=b"")

        with pytest.raises(
            ValueError,
            match=r"^Invalid record count: -1$",
        ):
            read_batch(buffer.getvalue(), 0)

    def test_raises_value_error_for_negative_batch_length(
        self,
        buffer: BytesIO,
    ) -> None:
        # base offset
        write_int64(buffer, i64(0))
        # batch length
        write_int32(buffer, i32(-1))

        with pytest.raises(
            ValueError,
            match=r"^Invalid record batch length: -1$",
        ):
            read_batch(buffer.getvalue(), 0)

    def test_raises_buffer_underflow_for_truncated_batch(
        self,
        buffer: BytesIO,
    ) -> None:
        write_raw_batch(buffer, record_count=0, records_data=b"")

        with pytest.raises(BufferUnderflow, match=r"^Buffer is exhausted$"):
            read_batch(buffer.getvalue()[:-1], 0)


snappy_java_header: Final = b"\x82SNAPPY\x00" + (1).to_bytes(4, "big") * 2


def write_records(
    records: tuple[Record, ...],
    base_timestamp: i64,
    base_offset: i64,
) -> bytes:
    with BytesIO() as buffer:
        for record in records:
            write_record(buffer, record, base_timestamp, base_offset)
        return buffer.getvalue()


def raw_snappy_block(data: bytes) -> bytes:
    with BytesIO() as buffer:
        write_unsigned_varint(buffer, uvarint(len(data)))
        # A single literal, whose tag of 61 puts its length minus one in the two bytes
        # that follow.
        buffer.write(bytes([61 << 2]))
        buffer.write((len(data) - 1).to_bytes(2, "little"))
        buffer.write(data)
        return buffer.getvalue()


def snappy_java_block(data: bytes) -> bytes:
    block = raw_snappy_block(data)
    return len(block).to_bytes(4, "big") + block


# The records of the Kafka fixtures, encoded against the base timestamp and offset of
# zero that write_raw_batch writes.
uncompressed_records: Final = write_records(
    kafka_compressed_records,
    base_timestamp=i64(0),
    base_offset=i64(0),
)


class TestReadCompressedBatch:
    @pytest.mark.parametrize("codec_name", codec_ids)
    def test_can_read_batch_that_kafka_compressed(self, codec_name: str) -> None:
        data = kafka_compressed_batches[codec_name]

        batch, size = read_batch(data, 0)

        assert size == len(data)
        assert batch.attributes == codec_ids[codec_name]
        assert batch.records == kafka_compressed_records

    @pytest.mark.parametrize("codec_name", codec_ids)
    def test_limits_decompressed_size(self, codec_name: str) -> None:
        data = kafka_compressed_batches[codec_name]
        batch, _ = read_batch(data, 0)
        decompressed_size = len(
            write_records(batch.records, batch.base_timestamp, batch.base_offset)
        )

        assert read_batch(data, 0, max_decompressed_bytes=decompressed_size) == (
            batch,
            len(data),
        )
        with pytest.raises(
            ValueError,
            match=(
                rf"^Record batch decompresses to more than {decompressed_size - 1} "
                rf"bytes$"
            ),
        ):
            read_batch(data, 0, max_decompressed_bytes=decompressed_size - 1)

    @pytest.mark.parametrize("codec_name", codec_ids)
    def test_raises_value_error_for_truncated_records(
        self,
        buffer: BytesIO,
        codec_name: str,
    ) -> None:
        compressed = kafka_compressed_batches[codec_name][batch_header_size:]
        write_raw_batch(
            buffer,
            record_count=len(kafka_compressed_records),
            records_data=compressed[: len(compressed) // 2],
            attributes=i16(codec_ids[codec_name]),
        )

        with pytest.raises(
            ValueError,
            match=rf"^Failed to decompress {codec_name} records: ",
        ):
            read_batch(buffer.getvalue(), 0)

    @pytest.mark.parametrize("codec_id", codec_ids.values())
    def test_can_read_compressed_batch_without_records(
        self,
        buffer: BytesIO,
        codec_id: int,
    ) -> None:
        write_raw_batch(
            buffer,
            record_count=0,
            records_data=b"",
            attributes=i16(codec_id),
        )

        batch, _ = read_batch(buffer.getvalue(), 0)

        assert batch.records == ()

    def test_can_read_concatenated_gzip_members(self, buffer: BytesIO) -> None:
        write_raw_batch(
            buffer,
            record_count=len(kafka_compressed_records),
            records_data=(
                gzip.compress(uncompressed_records[:50])
                + gzip.compress(uncompressed_records[50:])
            ),
            attributes=i16(codec_ids["gzip"]),
        )

        batch, _ = read_batch(buffer.getvalue(), 0)

        assert batch.records == kafka_compressed_records

    @pytest.mark.parametrize(
        "compressed",
        (
            pytest.param(raw_snappy_block(uncompressed_records), id="raw block"),
            pytest.param(
                snappy_java_header
                + snappy_java_block(uncompressed_records[:50])
                + snappy_java_block(uncompressed_records[50:]),
                id="two blocks",
            ),
            pytest.param(
                snappy_java_header
                + snappy_java_block(uncompressed_records[:50])
                + snappy_java_header
                + snappy_java_block(uncompressed_records[50:]),
                id="concatenated streams",
            ),
            # snappy-java ends a stream at fewer than four remaining bytes.
            pytest.param(
                snappy_java_header
                + snappy_java_block(uncompressed_records)
                + b"\x00\x00\x00",
                id="trailing bytes",
            ),
            # snappy-java ends a stream at a header whose first four bytes are the
            # magic's, but whose remaining bytes aren't.
            pytest.param(
                snappy_java_header
                + snappy_java_block(uncompressed_records)
                + b"\x82SNAPPY\x01"
                + bytes(8)
                + b"ignored",
                id="trailing header without magic",
            ),
        ),
    )
    def test_can_read_snappy_framings(
        self,
        buffer: BytesIO,
        compressed: bytes,
    ) -> None:
        write_raw_batch(
            buffer,
            record_count=len(kafka_compressed_records),
            records_data=compressed,
            attributes=i16(codec_ids["snappy"]),
        )

        batch, _ = read_batch(buffer.getvalue(), 0)

        assert batch.records == kafka_compressed_records

    @pytest.mark.parametrize(
        ("compressed", "error"),
        (
            (snappy_java_header + b"\xff\xff\xff\xff", "invalid block length: -1"),
            (
                snappy_java_header + snappy_java_block(uncompressed_records)[:-1],
                "truncated block",
            ),
            (
                snappy_java_header
                + snappy_java_block(uncompressed_records)
                + snappy_java_header[:-1],
                "truncated stream header",
            ),
        ),
    )
    def test_raises_value_error_for_invalid_snappy_java_stream(
        self,
        buffer: BytesIO,
        compressed: bytes,
        error: str,
    ) -> None:
        write_raw_batch(
            buffer,
            record_count=len(kafka_compressed_records),
            records_data=compressed,
            attributes=i16(codec_ids["snappy"]),
        )

        with pytest.raises(
            ValueError,
            match=rf"^Failed to decompress snappy records: {error}$",
        ):
            read_batch(buffer.getvalue(), 0)

    def test_limits_decompressed_size_across_snappy_blocks(
        self,
        buffer: BytesIO,
    ) -> None:
        write_raw_batch(
            buffer,
            record_count=len(kafka_compressed_records),
            records_data=(
                snappy_java_header
                + snappy_java_block(uncompressed_records[:50])
                + snappy_java_block(uncompressed_records[50:])
            ),
            attributes=i16(codec_ids["snappy"]),
        )
        limit = len(uncompressed_records) - 1

        with pytest.raises(
            ValueError,
            match=rf"^Record batch decompresses to more than {limit} bytes$",
        ):
            read_batch(buffer.getvalue(), 0, max_decompressed_bytes=limit)

    def test_raises_value_error_for_data_past_last_record(
        self,
        buffer: BytesIO,
    ) -> None:
        write_raw_batch(
            buffer,
            record_count=len(kafka_compressed_records),
            records_data=raw_snappy_block(uncompressed_records + b"\x00"),
            attributes=i16(codec_ids["snappy"]),
        )

        with pytest.raises(
            ValueError,
            match=r"^Decompressed record batch contains data past its last record$",
        ):
            read_batch(buffer.getvalue(), 0)
