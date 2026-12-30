import asyncio
import io

from collections.abc import Callable
from collections.abc import Sequence
from contextlib import closing
from typing import IO
from typing import TypeAlias
from typing import TypeVar

from kio._kio_native import write_boolean
from kio._kio_native import write_compact_array_length
from kio._kio_native import write_compact_string
from kio._kio_native import write_datetime_i64
from kio._kio_native import write_empty_tagged_fields
from kio._kio_native import write_error_code
from kio._kio_native import write_float64
from kio._kio_native import write_int8
from kio._kio_native import write_int16
from kio._kio_native import write_int32
from kio._kio_native import write_int64
from kio._kio_native import write_legacy_array_length
from kio._kio_native import write_legacy_bytes
from kio._kio_native import write_legacy_string
from kio._kio_native import write_nullable_compact_string
from kio._kio_native import write_nullable_datetime_i64
from kio._kio_native import write_nullable_legacy_bytes
from kio._kio_native import write_nullable_legacy_string
from kio._kio_native import write_signed_varint
from kio._kio_native import write_signed_varlong
from kio._kio_native import write_timedelta_i32
from kio._kio_native import write_timedelta_i64
from kio._kio_native import write_uint8
from kio._kio_native import write_uint16
from kio._kio_native import write_uint32
from kio._kio_native import write_uint64
from kio._kio_native import write_unsigned_varint
from kio._kio_native import write_unsigned_varlong
from kio._kio_native import write_uuid
from kio.static.primitive import i32
from kio.static.primitive import uvarint

from .errors import OutOfBoundValue

Writable: TypeAlias = asyncio.StreamWriter | IO[bytes]
T = TypeVar("T")
Writer: TypeAlias = Callable[[Writable, T], None]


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


__all__ = (
    "Writable",
    "Writer",
    "compact_array_writer",
    "legacy_array_writer",
    "write_boolean",
    "write_compact_array_length",
    "write_compact_string",
    "write_datetime_i64",
    "write_empty_tagged_fields",
    "write_error_code",
    "write_float64",
    "write_int8",
    "write_int16",
    "write_int32",
    "write_int64",
    "write_legacy_array_length",
    "write_legacy_bytes",
    "write_legacy_string",
    "write_nullable_compact_string",
    "write_nullable_datetime_i64",
    "write_nullable_legacy_bytes",
    "write_nullable_legacy_string",
    "write_signed_varint",
    "write_signed_varlong",
    "write_tagged_field",
    "write_timedelta_i32",
    "write_timedelta_i64",
    "write_uint8",
    "write_uint16",
    "write_uint32",
    "write_uint64",
    "write_unsigned_varint",
    "write_unsigned_varlong",
    "write_uuid",
)
