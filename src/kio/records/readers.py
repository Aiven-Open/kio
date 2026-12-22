# https://cwiki.apache.org/confluence/display/KAFKA/KIP-98+-+Exactly+Once+Delivery+and+Transactional+Messaging#KIP98ExactlyOnceDeliveryandTransactionalMessaging-MessageFormat
# https://kafka.apache.org/documentation/#messageformat
import datetime

from typing import Final
from typing import TypeVar

from crc32c import crc32c
from typing_extensions import Buffer

from kio.serial.errors import BufferUnderflow
from kio.serial.errors import OutOfBoundValue
from kio.serial.readers import Reader
from kio.serial.readers import SizedResult
from kio.serial.readers import read_int8
from kio.serial.readers import read_int16
from kio.serial.readers import read_int32
from kio.serial.readers import read_int64
from kio.serial.readers import read_signed_varint
from kio.serial.readers import read_signed_varlong
from kio.serial.readers import read_uint32
from kio.static.primitive import TZAwareMicros
from kio.static.primitive import i64

from .schema import Record
from .schema import RecordBatch
from .schema import RecordHeader

_epoch: Final = datetime.datetime.fromtimestamp(0, datetime.UTC)


def read_signed_compact_string_as_bytes_nullable(
    buffer: Buffer,
    offset: int,
) -> SizedResult[bytes | None]:
    string_length, length_size = read_signed_varint(buffer, offset)
    if string_length == -1:
        return None, length_size
    elif string_length < 0:
        raise ValueError(f"Invalid length for signed compact string: {string_length}")
    string_start_offset = offset + length_size
    string_end_offset = string_start_offset + string_length
    buffer_slice = memoryview(buffer)[string_start_offset:string_end_offset]
    if len(buffer_slice) < string_length:
        raise BufferUnderflow("Buffer is exhausted")
    return (
        bytes(buffer_slice),
        length_size + string_length,
    )


T = TypeVar("T")


def _read_add_size(
    buffer: Buffer,
    offset: int,
    reader: Reader[T],
) -> tuple[T, int]:
    value, size = reader(buffer, offset)
    return value, offset + size


def read_header(buffer: Buffer, offset: int) -> SizedResult[RecordHeader]:
    key, key_size = read_signed_compact_string_as_bytes_nullable(buffer, offset)
    value, value_size = read_signed_compact_string_as_bytes_nullable(
        buffer,
        offset + key_size,
    )
    return RecordHeader(key=key, value=value), key_size + value_size


def read_record(
    buffer: Buffer,
    base_timestamp: i64,
    base_offset: i64,
    offset: int,
) -> SizedResult[Record]:
    start_offset = offset
    record_length, offset = _read_add_size(buffer, offset, read_signed_varint)
    length_start_offset = offset
    attributes, offset = _read_add_size(buffer, offset, read_int8)
    timestamp_delta, offset = _read_add_size(buffer, offset, read_signed_varlong)
    timestamp_ms = base_timestamp + timestamp_delta
    if timestamp_ms < 0:
        raise OutOfBoundValue("Cannot parse negative timestamp")
    offset_value, offset = _read_add_size(buffer, offset, read_signed_varint)
    key, offset = _read_add_size(
        buffer,
        offset,
        read_signed_compact_string_as_bytes_nullable,
    )
    value, offset = _read_add_size(
        buffer,
        offset,
        read_signed_compact_string_as_bytes_nullable,
    )
    header_count, offset = _read_add_size(buffer, offset, read_signed_varint)
    if header_count < 0:
        raise ValueError(f"Invalid header count: {header_count}")
    headers = []
    for _ in range(header_count):
        header, offset = _read_add_size(buffer, offset, read_header)
        headers.append(header)

    if offset != length_start_offset + record_length:
        raise ValueError(
            "Record data contains inconsistently sized data that does not match the "
            "record length"
        )

    return (
        Record(
            attributes=attributes,
            timestamp=TZAwareMicros.parse(
                _epoch + datetime.timedelta(milliseconds=timestamp_ms)
            ),
            offset=i64(base_offset + offset_value),
            key=key,
            value=value,
            headers=tuple(headers),
        ),
        offset - start_offset,
    )


def read_batch(buffer: Buffer, offset: int) -> SizedResult[RecordBatch]:
    start_offset = offset
    base_offset, offset = _read_add_size(buffer, offset, read_int64)
    batch_length, offset = _read_add_size(buffer, offset, read_int32)
    if batch_length < 0:
        raise ValueError(f"Invalid record batch length: {batch_length}")
    batch_end_offset = offset + batch_length
    if memoryview(buffer).nbytes < batch_end_offset:
        raise BufferUnderflow("Buffer is exhausted")

    partition_leader_epoch, offset = _read_add_size(buffer, offset, read_int32)
    # Read and validate magic byte.
    magic_byte, offset = _read_add_size(buffer, offset, read_int8)
    if magic_byte != RecordBatch.magic:
        raise ValueError("Expected record batch magic byte == 2")

    # Read checksum, then calculate checksum of rest of batch and verify it against
    # the read value.
    crc, offset = _read_add_size(buffer, offset, read_uint32)
    if crc != crc32c(memoryview(buffer)[offset:batch_end_offset]):
        raise ValueError("Checksum mismatch when reading record batch")

    attributes, offset = _read_add_size(buffer, offset, read_int16)
    if attributes & RecordBatch.compression_codec_mask:
        raise ValueError("Compressed record batches are not supported")
    last_offset_delta, offset = _read_add_size(buffer, offset, read_int32)
    base_timestamp, offset = _read_add_size(buffer, offset, read_int64)
    max_timestamp, offset = _read_add_size(buffer, offset, read_int64)
    producer_id, offset = _read_add_size(buffer, offset, read_int64)
    producer_epoch, offset = _read_add_size(buffer, offset, read_int16)
    base_sequence, offset = _read_add_size(buffer, offset, read_int32)

    record_count, offset = _read_add_size(buffer, offset, read_int32)
    if record_count < 0:
        raise ValueError(f"Invalid record count: {record_count}")
    records = []
    for _ in range(record_count):
        record, size = read_record(buffer, base_timestamp, base_offset, offset)
        offset += size
        records.append(record)

    if offset != batch_end_offset:
        raise ValueError(
            "Record batch data contains inconsistently sized data that does not match "
            "the batch length"
        )

    return RecordBatch(
        base_offset=base_offset,
        batch_length=batch_length,
        partition_leader_epoch=partition_leader_epoch,
        crc=crc,
        attributes=attributes,
        last_offset_delta=last_offset_delta,
        base_timestamp=base_timestamp,
        max_timestamp=max_timestamp,
        producer_id=producer_id,
        producer_epoch=producer_epoch,
        base_sequence=base_sequence,
        records=tuple(records),
    ), offset - start_offset
