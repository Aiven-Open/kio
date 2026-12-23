from dataclasses import Field
from typing import IO
from typing import Literal
from typing import TypeVar
from typing import overload
from uuid import UUID

from typing_extensions import Buffer

from kio.records.schema import NewRecordBatch
from kio.records.schema import Record
from kio.records.schema import RecordBatch
from kio.records.schema import RecordHeader
from kio.schema.errors import ErrorCode
from kio.serial.readers import Reader
from kio.serial.readers import SizedResult
from kio.static.primitive import TZAware
from kio.static.primitive import f64
from kio.static.primitive import i8
from kio.static.primitive import i16
from kio.static.primitive import i32
from kio.static.primitive import i32Timedelta
from kio.static.primitive import i64
from kio.static.primitive import i64Timedelta
from kio.static.primitive import svarint
from kio.static.primitive import svarlong
from kio.static.primitive import u8
from kio.static.primitive import u16
from kio.static.primitive import u32
from kio.static.primitive import u64
from kio.static.primitive import uvarint
from kio.static.primitive import uvarlong
from kio.static.protocol import Entity

_T = TypeVar("_T")
_E = TypeVar("_E", bound=Entity)

def read_boolean(
    buffered: Buffer,
    offset: int,
    /,
) -> SizedResult[bool]: ...
def read_int8(
    buffered: Buffer,
    offset: int,
    /,
) -> SizedResult[i8]: ...
def read_int16(
    buffered: Buffer,
    offset: int,
    /,
) -> SizedResult[i16]: ...
def read_int32(
    buffered: Buffer,
    offset: int,
    /,
) -> SizedResult[i32]: ...
def read_int64(
    buffered: Buffer,
    offset: int,
    /,
) -> SizedResult[i64]: ...
def read_uint8(
    buffered: Buffer,
    offset: int,
    /,
) -> SizedResult[u8]: ...
def read_uint16(
    buffered: Buffer,
    offset: int,
    /,
) -> SizedResult[u16]: ...
def read_uint32(
    buffered: Buffer,
    offset: int,
    /,
) -> SizedResult[u32]: ...
def read_uint64(
    buffered: Buffer,
    offset: int,
    /,
) -> SizedResult[u64]: ...
def read_unsigned_varint(
    buffered: Buffer,
    offset: int,
    /,
) -> SizedResult[uvarint]: ...
def read_unsigned_varlong(
    buffered: Buffer,
    offset: int,
    /,
) -> SizedResult[uvarlong]: ...
def read_float64(
    buffered: Buffer,
    offset: int,
    /,
) -> SizedResult[f64]: ...
def read_compact_string_as_bytes(
    buffered: Buffer,
    offset: int,
    /,
) -> SizedResult[bytes]: ...
def read_compact_string_as_bytes_nullable(
    buffered: Buffer,
    offset: int,
    /,
) -> SizedResult[bytes | None]: ...
def read_compact_string(
    buffered: Buffer,
    offset: int,
    /,
) -> SizedResult[str]: ...
def read_compact_string_nullable(
    buffered: Buffer,
    offset: int,
    /,
) -> SizedResult[str | None]: ...
def read_legacy_bytes(
    buffered: Buffer,
    offset: int,
    /,
) -> SizedResult[bytes]: ...
def read_nullable_legacy_bytes(
    buffered: Buffer,
    offset: int,
    /,
) -> SizedResult[bytes | None]: ...
def read_legacy_string(
    buffered: Buffer,
    offset: int,
    /,
) -> SizedResult[str]: ...
def read_nullable_legacy_string(
    buffered: Buffer,
    offset: int,
    /,
) -> SizedResult[str | None]: ...
def read_legacy_array_length(
    buffered: Buffer,
    offset: int,
    /,
) -> SizedResult[i32]: ...
def read_compact_array_length(
    buffered: Buffer,
    offset: int,
    /,
) -> SizedResult[int | None]: ...
def read_uuid(
    buffered: Buffer,
    offset: int,
    /,
) -> SizedResult[UUID | None]: ...
def read_error_code(
    buffered: Buffer,
    offset: int,
    /,
) -> SizedResult[ErrorCode]: ...
def read_timedelta_i32(
    buffered: Buffer,
    offset: int,
    /,
) -> SizedResult[i32Timedelta]: ...
def read_timedelta_i64(
    buffered: Buffer,
    offset: int,
    /,
) -> SizedResult[i64Timedelta]: ...
def read_datetime_i64(
    buffered: Buffer,
    offset: int,
    /,
) -> SizedResult[TZAware]: ...
def read_nullable_datetime_i64(
    buffered: Buffer,
    offset: int,
    /,
) -> SizedResult[TZAware | None]: ...
def read_signed_varint(
    buffered: Buffer,
    offset: int,
    /,
) -> SizedResult[svarint]: ...
def read_signed_varlong(
    buffered: Buffer,
    offset: int,
    /,
) -> SizedResult[svarlong]: ...
def tz_aware_from_i64(timestamp_ms: i64) -> TZAware: ...
def read_signed_compact_string_as_bytes_nullable(
    buffer: Buffer,
    offset: int,
) -> SizedResult[bytes | None]: ...
def read_header(buffer: Buffer, offset: int) -> SizedResult[RecordHeader]: ...
def read_record(
    buffer: Buffer,
    base_timestamp: i64,
    base_offset: i64,
    offset: int,
) -> SizedResult[Record]: ...
def read_batch(
    buffer: Buffer,
    offset: int,
    *,
    max_decompressed_bytes: int = 100_000_000,
) -> SizedResult[RecordBatch]: ...
def write_signed_compact_bytes(buffer: IO[bytes], value: bytes | None) -> None: ...
def write_header(buffer: IO[bytes], header: RecordHeader) -> None: ...
def write_record(
    buffer: IO[bytes],
    record: Record,
    base_timestamp: i64,
    base_offset: i64,
) -> None: ...
def write_new_batch(buffer: IO[bytes], new_batch: NewRecordBatch) -> None: ...
def write_prepared_batch(buffer: IO[bytes], batch: RecordBatch) -> None: ...
def compact_array_reader(item_reader: Reader[_T]) -> Reader[tuple[_T, ...] | None]: ...
def legacy_array_reader(item_reader: Reader[_T]) -> Reader[tuple[_T, ...] | None]: ...
@overload
def entity_reader(
    entity_type: type[_E],
    nullable: Literal[False] = ...,
) -> Reader[_E]: ...
@overload
def entity_reader(
    entity_type: type[_E],
    nullable: Literal[True],
) -> Reader[_E | None]: ...
def get_field_reader(
    entity_type: type[Entity],
    field: Field[_T],
    is_request_header: bool,
    is_tagged_field: bool,
) -> Reader[_T]: ...
def get_reader(
    kafka_type: str,
    flexible: bool,
    optional: bool,
) -> Reader: ...
