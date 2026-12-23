import asyncio
import datetime
import io
import struct

from collections.abc import Callable
from collections.abc import Sequence
from contextlib import closing
from typing import IO
from typing import Final
from typing import TypeAlias
from typing import TypeVar
from uuid import UUID

from kio.schema.errors import ErrorCode
from kio.static.constants import uuid_zero
from kio.static.primitive import Interval
from kio.static.primitive import i8
from kio.static.primitive import i16
from kio.static.primitive import i32
from kio.static.primitive import i32Timedelta
from kio.static.primitive import i64
from kio.static.primitive import i64Timedelta
from kio.static.primitive import u8
from kio.static.primitive import u16
from kio.static.primitive import u32
from kio.static.primitive import u64
from kio.static.primitive import uvarint

from .errors import OutOfBoundValue

Writable: TypeAlias = asyncio.StreamWriter | IO[bytes]
T = TypeVar("T")
Writer: TypeAlias = Callable[[Writable, T], None]


def _check_range(value: int, bounds: type[Interval]) -> None:
    if not isinstance(value, bounds):
        raise OutOfBoundValue(
            f"Value {value} is outside the range of {bounds.__name__} "
            f"({bounds.__low__} to {bounds.__high__})"
        )


def write_boolean(buffer: Writable, value: bool) -> None:
    buffer.write(struct.pack(">?", value))


def write_int8(buffer: Writable, value: i8) -> None:
    _check_range(value, i8)
    buffer.write(struct.pack(">b", value))


def write_int16(buffer: Writable, value: i16) -> None:
    _check_range(value, i16)
    buffer.write(struct.pack(">h", value))


def write_int32(buffer: Writable, value: i32) -> None:
    _check_range(value, i32)
    buffer.write(struct.pack(">i", value))


def write_int64(buffer: Writable, value: i64) -> None:
    _check_range(value, i64)
    buffer.write(struct.pack(">q", value))


def write_uint8(buffer: Writable, value: u8) -> None:
    _check_range(value, u8)
    buffer.write(struct.pack(">B", value))


def write_uint16(buffer: Writable, value: u16) -> None:
    _check_range(value, u16)
    buffer.write(struct.pack(">H", value))


def write_uint32(buffer: Writable, value: u32) -> None:
    _check_range(value, u32)
    buffer.write(struct.pack(">I", value))


def write_uint64(buffer: Writable, value: u64) -> None:
    _check_range(value, u64)
    buffer.write(struct.pack(">Q", value))


# See description and upstream implementation.
# https://developers.google.com/protocol-buffers/docs/encoding?csw=1#varints
# https://github.com/apache/kafka/blob/ef96ac07f565a73e35c5b0f4c56c8e87cfbaaf59/clients/src/main/java/org/apache/kafka/common/utils/ByteUtils.java#L262
def _write_varint(buffer: Writable, value: int) -> None:
    # Read value by 7-bit chunks, shift.
    seven_bit_chunk = value & 0b01111111
    value >>= 7

    while value:
        # Add 1 as the most significant bit - the indicator that more bits
        # remain.
        buffer.write((0b10000000 | seven_bit_chunk).to_bytes(1, "little"))
        seven_bit_chunk = value & 0b01111111
        value >>= 7

    # Add (implicitly) 0 as the most significant bit - the indicator of the last
    # 7-bit chunk.
    buffer.write(seven_bit_chunk.to_bytes(1, "little"))


def write_unsigned_varint(buffer: Writable, value: uvarint) -> None:
    _check_range(value, u32)
    _write_varint(buffer, value)


def write_unsigned_varlong(buffer: Writable, value: int) -> None:
    _check_range(value, u64)
    _write_varint(buffer, value)


def write_signed_varint(buffer: Writable, value: int) -> None:
    _check_range(value, i32)
    _write_varint(
        buffer=buffer,
        value=(value << 1) ^ (value >> 31),
    )


def write_signed_varlong(buffer: Writable, value: int) -> None:
    _check_range(value, i64)
    _write_varint(
        buffer=buffer,
        value=(value << 1) ^ (value >> 63),
    )


def write_float64(buffer: Writable, value: float) -> None:
    buffer.write(struct.pack(">d", value))


def write_nullable_compact_string(buffer: Writable, value: str | bytes | None) -> None:
    """Write a nullable string with compact length encoding."""
    if value is None:
        write_unsigned_varint(buffer, uvarint(0))
        return
    if isinstance(value, str):
        value = value.encode()
    # The compact string format uses the string length plus 1, so that null can be
    # encoded as an unsigned integer 0.
    write_unsigned_varint(buffer, uvarint(len(value) + 1))
    buffer.write(value)


def write_compact_string(buffer: Writable, value: str | bytes) -> None:
    """Write a non-nullable string with compact length encoding."""
    if value is None:
        raise TypeError("Unexpectedly received None value")
    write_nullable_compact_string(buffer, value)


def write_nullable_legacy_string(buffer: Writable, value: str | None) -> None:
    """Write a nullable string with legacy int16 length encoding."""
    if value is None:
        write_int16(buffer, i16(-1))
        return

    value_b = value.encode()

    try:
        length = i16(len(value_b))
    except TypeError as exception:
        raise OutOfBoundValue(
            f"String is too long for legacy string format ({len(value_b)} > "
            f"{i16.__high__})"
        ) from exception

    write_int16(buffer, length)
    buffer.write(value_b)


def write_nullable_legacy_bytes(buffer: Writable, value: bytes | None) -> None:
    """Write a nullable bytes with legacy int32 length encoding."""
    if value is None:
        write_int32(buffer, i32(-1))
        return

    try:
        length = i32(len(value))
    except TypeError as exception:
        raise OutOfBoundValue(
            f"Bytes is too long for legacy string format ({len(value)} > "
            f"{i32.__high__})"
        ) from exception

    write_int32(buffer, length)
    buffer.write(value)


def write_legacy_string(buffer: Writable, value: str) -> None:
    """Write a non-nullable string with legacy int16 length encoding."""
    if value is None:
        raise TypeError("Unexpectedly received None value")
    write_nullable_legacy_string(buffer, value)


def write_legacy_bytes(buffer: Writable, value: bytes) -> None:
    """Write a non-nullable bytes with legacy int32 length encoding."""
    if value is None:
        raise TypeError("Unexpectedly received None value")
    write_nullable_legacy_bytes(buffer, value)


def write_empty_tagged_fields(buffer: Writable) -> None:
    write_unsigned_varint(buffer, uvarint(0))


def write_legacy_array_length(buffer: Writable, value: i32) -> None:
    write_int32(buffer, value)


def write_compact_array_length(buffer: Writable, value: int | None) -> None:
    if value is None:
        write_unsigned_varint(buffer, uvarint(0))
    else:
        # Apache Kafka® uses the array size plus 1 to ensure that `None` can be
        # distinguished from empty.
        write_unsigned_varint(buffer, uvarint(value + 1))


def write_uuid(buffer: Writable, value: UUID | None) -> None:
    if value is None:
        buffer.write(uuid_zero.bytes)
    else:
        buffer.write(value.bytes)


def compact_array_writer(item_writer: Writer[T]) -> Writer[Sequence[T] | None]:
    def write_compact_array(buffer: Writable, items: Sequence[T] | None) -> None:
        if items is None:
            write_compact_array_length(buffer, None)
        else:
            write_compact_array_length(buffer, len(items))
            for item in items:
                item_writer(buffer, item)

    return write_compact_array


def legacy_array_writer(item_writer: Writer[T]) -> Writer[Sequence[T] | None]:
    def write_legacy_array(buffer: Writable, items: Sequence[T] | None) -> None:
        if items is None:
            write_legacy_array_length(buffer, i32(-1))
            return
        try:
            length = i32(len(items))
        except TypeError as exception:
            raise OutOfBoundValue(
                f"Sequence is too long for legacy array format ({len(items)} > "
                f"{i32.__high__})"
            ) from exception
        write_legacy_array_length(buffer, length)
        for item in items:
            item_writer(buffer, item)

    return write_legacy_array


def write_tagged_field(
    buffer: Writable,
    tag: uvarint,
    writer: Writer[T],
    value: T,
) -> None:
    # See KIP-482 for details.
    # https://cwiki.apache.org/confluence/display/KAFKA/KIP-482%3A+The+Kafka+Protocol+should+Support+Optional+Tagged+Fields#KIP482:TheKafkaProtocolshouldSupportOptionalTaggedFields-SpecifyingTaggedFields

    # Write encoded value to a temporary buffer.
    with closing(io.BytesIO()) as value_buffer:
        writer(value_buffer, value)
        encoded = value_buffer.getvalue()

    write_unsigned_varint(buffer, tag)  # tag
    write_unsigned_varint(buffer, uvarint(len(encoded)))  # length
    buffer.write(encoded)  # data


def write_error_code(buffer: Writable, error_code: ErrorCode) -> None:
    write_int16(buffer, error_code.value)


_epoch: Final = datetime.datetime(1970, 1, 1, tzinfo=datetime.UTC)
_millisecond: Final = datetime.timedelta(milliseconds=1)


def write_timedelta_i32(buffer: Writable, value: i32Timedelta) -> None:
    write_int32(buffer, value // _millisecond)  # type: ignore[arg-type]


def write_timedelta_i64(buffer: Writable, value: i64Timedelta) -> None:
    write_int64(buffer, value // _millisecond)  # type: ignore[arg-type]


def write_datetime_i64(buffer: Writable, value: datetime.datetime) -> None:
    timestamp = (value - _epoch) // _millisecond
    if timestamp < 0:
        raise OutOfBoundValue("Cannot write negative timestamp")
    write_int64(buffer, timestamp)  # type: ignore[arg-type]


def write_nullable_datetime_i64(
    buffer: Writable,
    value: datetime.datetime | None,
) -> None:
    if value is None:
        write_int64(buffer, -1)  # type: ignore[arg-type]
    else:
        write_datetime_i64(buffer, value)
