import datetime
import io
import struct
import sys
import uuid

from dataclasses import dataclass
from dataclasses import field
from io import BytesIO
from typing import ClassVar
from typing import assert_type
from typing import final
from uuid import UUID

import pytest

from hypothesis import example
from hypothesis import given
from hypothesis.strategies import integers
from typing_extensions import Buffer

from kio.schema.errors import ErrorCode
from kio.serial import entity_reader
from kio.serial.errors import BufferUnderflow
from kio.serial.errors import InvalidUnicode
from kio.serial.errors import OutOfBoundValue
from kio.serial.errors import UnexpectedNull
from kio.serial.readers import Reader
from kio.serial.readers import SizedResult
from kio.serial.readers import compact_array_reader
from kio.serial.readers import legacy_array_reader
from kio.serial.readers import read_boolean
from kio.serial.readers import read_compact_array_length
from kio.serial.readers import read_compact_string
from kio.serial.readers import read_compact_string_as_bytes
from kio.serial.readers import read_compact_string_as_bytes_nullable
from kio.serial.readers import read_compact_string_nullable
from kio.serial.readers import read_datetime_i64
from kio.serial.readers import read_error_code
from kio.serial.readers import read_float64
from kio.serial.readers import read_int8
from kio.serial.readers import read_int16
from kio.serial.readers import read_int32
from kio.serial.readers import read_int64
from kio.serial.readers import read_legacy_array_length
from kio.serial.readers import read_legacy_bytes
from kio.serial.readers import read_legacy_string
from kio.serial.readers import read_nullable_datetime_i64
from kio.serial.readers import read_nullable_legacy_bytes
from kio.serial.readers import read_nullable_legacy_string
from kio.serial.readers import read_signed_varint
from kio.serial.readers import read_signed_varlong
from kio.serial.readers import read_timedelta_i32
from kio.serial.readers import read_timedelta_i64
from kio.serial.readers import read_uint8
from kio.serial.readers import read_uint16
from kio.serial.readers import read_uint32
from kio.serial.readers import read_uint64
from kio.serial.readers import read_unsigned_varint
from kio.serial.readers import read_unsigned_varlong
from kio.serial.readers import read_uuid
from kio.serial.readers import tz_aware_from_i64
from kio.static.constants import EntityType
from kio.static.constants import uuid_zero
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


class BufferUnderflowContract:
    reader: Reader[object]
    valid_serialization: bytes

    @classmethod
    def read(cls, buffer: BytesIO) -> SizedResult[object]:
        return cls.reader(buffer.getvalue(), 0)

    @final
    def test_raises_buffer_underflow_when_not_enough_bytes_for_value(
        self,
        buffer: BytesIO,
    ) -> None:
        buffer.write(self.valid_serialization[:-1])

        with pytest.raises(BufferUnderflow):
            self.read(buffer)


class LengthBufferUnderflowContract(BufferUnderflowContract):
    length_num_bytes: int

    @final
    def test_raises_buffer_underflow_when_not_enough_bytes_for_length(
        self,
        buffer: BytesIO,
    ) -> None:
        buffer.write(self.valid_serialization[: self.length_num_bytes - 1])

        with pytest.raises(BufferUnderflow):
            self.read(buffer)


class IntReaderContract:
    reader: Reader[int]
    byte_size: int
    lower_limit: int
    lower_limit_as_bytes: bytes
    upper_limit: int
    upper_limit_as_bytes: bytes
    zero_as_bytes: bytes

    @classmethod
    def read(cls, buffer: BytesIO, offset: int = 0) -> SizedResult[int]:
        return cls.reader(buffer.getvalue(), offset)

    @final
    def test_can_read_lower_limit(self, buffer: io.BytesIO) -> None:
        buffer.write(self.lower_limit_as_bytes)
        result, size = self.read(buffer)
        assert result == self.lower_limit
        assert size == self.byte_size

    @final
    def test_can_read_upper_limit(self, buffer: io.BytesIO) -> None:
        buffer.write(self.upper_limit_as_bytes)
        result, size = self.read(buffer)
        assert result == self.upper_limit
        assert size == self.byte_size

    @final
    def test_can_read_zero(self, buffer: io.BytesIO) -> None:
        buffer.write(self.zero_as_bytes)
        result, size = self.read(buffer)
        assert result == 0
        assert size == self.byte_size


class TestReadBoolean(BufferUnderflowContract):
    reader = staticmethod(read_boolean)
    valid_serialization = b"\x00"

    def test_reads_false(self, buffer: io.BytesIO) -> None:
        buffer.write(b"\x00")
        result, size = self.read(buffer)
        assert result is False
        assert size == 1

    def test_reads_true(self, buffer: io.BytesIO) -> None:
        buffer.write(b"\x01")
        result, size = self.read(buffer)
        assert result is True
        assert size == 1

    def test_ignores_trailing_bytes(self, buffer: io.BytesIO) -> None:
        buffer.write(b"\x00\xff")
        result, size = self.read(buffer)
        assert result is False
        assert size == 1

    def test_raises_value_error_for_invalid_value(self, buffer: io.BytesIO) -> None:
        buffer.write(b"\x02")
        with pytest.raises(ValueError):
            self.read(buffer)


class TestReadInt8(IntReaderContract, BufferUnderflowContract):
    reader = staticmethod(read_int8)
    byte_size = 1
    lower_limit = -128
    lower_limit_as_bytes = b"\x80"
    upper_limit = 127
    upper_limit_as_bytes = b"\x7f"
    zero_as_bytes = b"\x00"
    valid_serialization = zero_as_bytes


class TestReadInt16(IntReaderContract, BufferUnderflowContract):
    reader = staticmethod(read_int16)
    byte_size = 2
    lower_limit = -(2**15)
    lower_limit_as_bytes = b"\x80\x00"
    upper_limit = 2**15 - 1
    upper_limit_as_bytes = b"\x7f\xff"
    zero_as_bytes = b"\x00\x00"
    valid_serialization = zero_as_bytes


class TestReadInt32(IntReaderContract, BufferUnderflowContract):
    reader = staticmethod(read_int32)
    byte_size = 4
    lower_limit = -(2**31)
    lower_limit_as_bytes = b"\x80\x00\x00\x00"
    upper_limit = 2**31 - 1
    upper_limit_as_bytes = b"\x7f\xff\xff\xff"
    zero_as_bytes = b"\x00\x00\x00\x00"
    valid_serialization = zero_as_bytes


class TestReadInt64(IntReaderContract, BufferUnderflowContract):
    reader = staticmethod(read_int64)
    byte_size = 8
    lower_limit = -(2**63)
    lower_limit_as_bytes = b"\x80\x00\x00\x00\x00\x00\x00\x00"
    upper_limit = 2**63 - 1
    upper_limit_as_bytes = b"\x7f\xff\xff\xff\xff\xff\xff\xff"
    zero_as_bytes = b"\x00\x00\x00\x00\x00\x00\x00\x00"
    valid_serialization = zero_as_bytes


class TestReadUint8(IntReaderContract, BufferUnderflowContract):
    reader = staticmethod(read_uint8)
    byte_size = 1
    lower_limit = 0
    lower_limit_as_bytes = zero_as_bytes = b"\x00"
    upper_limit = 2**8 - 1
    upper_limit_as_bytes = b"\xff"
    valid_serialization = zero_as_bytes


class TestReadUint16(IntReaderContract, BufferUnderflowContract):
    reader = staticmethod(read_uint16)
    byte_size = 2
    lower_limit = 0
    lower_limit_as_bytes = zero_as_bytes = b"\x00\x00"
    upper_limit = 2**16 - 1
    upper_limit_as_bytes = b"\xff\xff"
    lower_limit_error_message = "argument out of range"
    valid_serialization = zero_as_bytes


class TestReadUint32(IntReaderContract, BufferUnderflowContract):
    reader = staticmethod(read_uint32)
    byte_size = 4
    lower_limit = 0
    lower_limit_as_bytes = zero_as_bytes = b"\x00\x00\x00\x00"
    upper_limit = 2**32 - 1
    upper_limit_as_bytes = b"\xff\xff\xff\xff"
    lower_limit_error_message = "argument out of range"
    valid_serialization = zero_as_bytes


class TestReadUint64(IntReaderContract, BufferUnderflowContract):
    reader = staticmethod(read_uint64)
    byte_size = 8
    lower_limit = 0
    lower_limit_as_bytes = zero_as_bytes = b"\x00\x00\x00\x00\x00\x00\x00\x00"
    upper_limit = 2**64 - 1
    upper_limit_as_bytes = b"\xff\xff\xff\xff\xff\xff\xff\xff"
    match_error_message = r"int too large to convert"
    valid_serialization = zero_as_bytes


class TestReadUnsignedVarint(BufferUnderflowContract):
    reader = staticmethod(read_unsigned_varint)
    valid_serialization = b"\x00"

    def test_raises_value_error_for_too_long_value(self, buffer: io.BytesIO) -> None:
        buffer.writelines(0b10000001.to_bytes(1, "little") for _ in range(5))
        with pytest.raises(ValueError, match=r"^Varint is too long"):
            self.read(buffer)

    def test_raises_buffer_underflow_for_truncated_sequence(
        self, buffer: io.BytesIO
    ) -> None:
        # A first byte with the continuation bit set but no second byte follows.
        # This is distinct from the completely-empty-buffer case covered by
        # BufferUnderflowContract.
        buffer.write(b"\x80")
        with pytest.raises(BufferUnderflow):
            self.read(buffer)

    @pytest.mark.parametrize(
        "byte_value, expected",
        [
            (b"\x00", 0),
            (b"\x01", 1),
            (b"\x7f", 127),  # largest single-byte value
            (b"\x80\x01", 128),  # smallest two-byte value
            (b"\xff\x7f", 16383),  # largest two-byte value
            (b"\xb9`", 12345),
            (b"\xb1\xa8\x03", 54321),
            (b"\xff\xff\xff\xff\x07", 2**31 - 1),
            (b"\xff\xff\xff\xff\x0f", 2**32 - 1),
        ],
    )
    def test_can_read_known_value(
        self,
        buffer: io.BytesIO,
        byte_value: bytes,
        expected: int,
    ) -> None:
        buffer.write(byte_value)
        result, size = self.read(buffer)
        assert result == expected
        assert size == len(byte_value)

    @pytest.mark.parametrize(
        "byte_value",
        [
            b"\x80\x80\x80\x80\x10",  # 2**32
            b"\xff\xff\xff\xff\x7f",  # 2**35 - 1
        ],
    )
    def test_raises_out_of_bound_value_for_value_exceeding_32_bits(
        self,
        buffer: io.BytesIO,
        byte_value: bytes,
    ) -> None:
        buffer.write(byte_value)
        with pytest.raises(OutOfBoundValue, match=r"^Varint exceeds"):
            self.read(buffer)


class TestReadUnsignedVarlong(BufferUnderflowContract):
    reader = staticmethod(read_unsigned_varlong)
    valid_serialization = b"\x00"

    @pytest.mark.parametrize(
        "byte_value, expected",
        [
            (b"\x00", 0),
            (b"\x7f", 127),
            (b"\xff\xff\xff\xff\x0f", 2**32 - 1),
            (b"\xff\xff\xff\xff\xff\xff\xff\xff\xff\x01", 2**64 - 1),
        ],
    )
    def test_can_read_known_value(
        self,
        buffer: io.BytesIO,
        byte_value: bytes,
        expected: int,
    ) -> None:
        buffer.write(byte_value)
        result, size = self.read(buffer)
        assert result == expected
        assert size == len(byte_value)

    @pytest.mark.parametrize(
        "byte_value",
        [
            b"\x80\x80\x80\x80\x80\x80\x80\x80\x80\x02",  # 2**64
            b"\xff\xff\xff\xff\xff\xff\xff\xff\xff\x7f",  # 2**70 - 1
        ],
    )
    def test_raises_out_of_bound_value_for_value_exceeding_64_bits(
        self,
        buffer: io.BytesIO,
        byte_value: bytes,
    ) -> None:
        buffer.write(byte_value)
        with pytest.raises(OutOfBoundValue, match=r"^Varlong exceeds"):
            self.read(buffer)


class TestReadFloat64(BufferUnderflowContract):
    reader = staticmethod(read_float64)
    valid_serialization = struct.pack(">d", 0)

    @pytest.mark.parametrize(
        "value",
        (
            0,
            0.0,
            1,
            1.0001,
            -2345678.234567,
            sys.float_info.min,
            sys.float_info.max,
        ),
    )
    def test_can_read_value(self, buffer: io.BytesIO, value: float) -> None:
        buffer.write(struct.pack(">d", value))
        result, size = self.read(buffer)
        assert result == value
        assert size == 8


class TestReadCompactStringAsBytes(LengthBufferUnderflowContract):
    reader = staticmethod(read_compact_string_as_bytes)
    length_num_bytes = 1
    valid_serialization = b"\x06hello"

    def test_raises_unexpected_null_for_negative_length(
        self,
        buffer: io.BytesIO,
    ) -> None:
        buffer.write(0b00000000.to_bytes(1, "little"))
        with pytest.raises(UnexpectedNull):
            self.read(buffer)

    def test_can_read_empty(self, buffer: io.BytesIO) -> None:
        # Encoded 1 → actual byte count = 1 - 1 = 0: empty but not null.
        buffer.write(b"\x01")
        result, size = self.read(buffer)
        assert result == b""
        assert size == 1

    def test_can_read_bytes(
        self,
        buffer: io.BytesIO,
    ) -> None:
        value = b"k\x9bC\x94\xbe\x1fV\xd6"
        byte_length = len(value) + 1  # string length is offset by one
        buffer.write(byte_length.to_bytes(1, "little"))
        buffer.write(value)
        result, size = self.read(buffer)
        assert result == value
        assert size == 9


class TestReadCompactStringAsBytesNullable(LengthBufferUnderflowContract):
    reader = staticmethod(read_compact_string_as_bytes_nullable)
    length_num_bytes = 1
    valid_serialization = b"\x06hello"

    def test_returns_null_for_negative_length(
        self,
        buffer: io.BytesIO,
    ) -> None:
        buffer.write(0b00000000.to_bytes(1, "little"))
        result, size = self.read(buffer)
        assert result is None
        assert size == 1

    def test_can_read_empty(self, buffer: io.BytesIO) -> None:
        # Encoded 1 → Some([]): empty bytes, not null.
        buffer.write(b"\x01")
        result, size = self.read(buffer)
        assert result == b""
        assert size == 1

    def test_can_read_bytes(
        self,
        buffer: io.BytesIO,
    ) -> None:
        value = b"k\x9bC\x94\xbe\x1fV\xd6"
        byte_length = len(value) + 1  # string length is offset by one
        buffer.write(byte_length.to_bytes(1, "little"))
        buffer.write(value)
        result, size = self.read(buffer)
        assert result == value
        assert size == 9


class TestReadCompactString(LengthBufferUnderflowContract):
    reader = staticmethod(read_compact_string)
    length_num_bytes = 1
    valid_serialization = b"\x06hello"

    def test_raises_unexpected_null_for_negative_length(
        self,
        buffer: io.BytesIO,
    ) -> None:
        buffer.write((0).to_bytes(1, "little"))
        with pytest.raises(UnexpectedNull):
            self.read(buffer)

    def test_raises_invalid_unicode_for_non_utf8_bytes(
        self, buffer: io.BytesIO
    ) -> None:
        # 0xff 0xfe are never valid UTF-8 start bytes.
        buffer.write(b"\x03\xff\xfe")
        with pytest.raises(InvalidUnicode):
            self.read(buffer)

    def test_can_read_string(
        self,
        buffer: io.BytesIO,
    ) -> None:
        value = "The quick brown 🦊 jumps over the lazy dog 🧖"
        byte_value = value.encode()
        byte_length = len(byte_value) + 1  # string length is offset by one
        buffer.write(byte_length.to_bytes(1, "little"))
        buffer.write(byte_value)
        result, size = self.read(buffer)
        assert result == value
        assert size == 50


class TestReadCompactStringNullable(LengthBufferUnderflowContract):
    reader = staticmethod(read_compact_string_nullable)
    length_num_bytes = 1
    valid_serialization = b"\x06hello"

    def test_returns_null_for_negative_length(
        self,
        buffer: io.BytesIO,
    ) -> None:
        buffer.write((0).to_bytes(1, "little"))
        result, size = self.read(buffer)
        assert result is None
        assert size == 1

    def test_can_read_string(
        self,
        buffer: io.BytesIO,
    ) -> None:
        value = "The quick brown 🦊 jumps over the lazy dog 🧖"
        byte_value = value.encode()
        byte_length = len(byte_value) + 1  # string length is offset by one
        buffer.write(byte_length.to_bytes(1, "little"))
        buffer.write(byte_value)
        result, size = self.read(buffer)
        assert result == value
        assert size == 50


class TestReadNullableLegacyBytes(LengthBufferUnderflowContract):
    reader = staticmethod(read_nullable_legacy_bytes)
    length_num_bytes = 4
    valid_serialization = b"\x00\x00\x00\x05hello"

    def test_returns_none_for_negative_length(
        self,
        buffer: io.BytesIO,
    ) -> None:
        buffer.write(struct.pack(">i", -1))
        result, size = self.read(buffer)
        assert result is None
        assert size == 4

    def test_can_read_bytes(
        self,
        buffer: io.BytesIO,
    ) -> None:
        value = b"k\x9bC\x94\xbe\x1fV\xd6"
        byte_length = len(value)
        buffer.write(struct.pack(">i", byte_length))
        buffer.write(value)
        result, size = self.read(buffer)
        assert result == value
        assert size == 12


class TestReadLegacyString(LengthBufferUnderflowContract):
    reader = staticmethod(read_legacy_string)
    length_num_bytes = 2
    valid_serialization = b"\x00\x05hello"

    def test_raises_unexpected_null_for_negative_length(
        self,
        buffer: io.BytesIO,
    ) -> None:
        buffer.write(struct.pack(">h", -1))
        with pytest.raises(UnexpectedNull):
            self.read(buffer)

    def test_can_read_string(
        self,
        buffer: io.BytesIO,
    ) -> None:
        value = "The quick brown 🦊 jumps over the lazy dog 🧖"
        byte_value = value.encode()
        byte_length = len(byte_value)
        buffer.write(struct.pack(">h", byte_length))
        buffer.write(byte_value)
        result, size = self.read(buffer)
        assert result == value
        assert size == 51


class TestReadNullableLegacyString(LengthBufferUnderflowContract):
    reader = staticmethod(read_nullable_legacy_string)
    length_num_bytes = 2
    valid_serialization = b"\x00\x05hello"

    def test_returns_null_for_negative_length(
        self,
        buffer: io.BytesIO,
    ) -> None:
        buffer.write(struct.pack(">h", -1))
        result, size = self.read(buffer)
        assert result is None
        assert size == 2

    def test_can_read_string(
        self,
        buffer: io.BytesIO,
    ) -> None:
        value = "The quick brown 🦊 jumps over the lazy dog 🧖"
        byte_value = value.encode()
        byte_length = len(byte_value)
        buffer.write(struct.pack(">h", byte_length))
        buffer.write(byte_value)
        result, size = self.read(buffer)
        assert result == value
        assert size == 51


class TestReadLegacyBytes(LengthBufferUnderflowContract):
    reader = staticmethod(read_legacy_bytes)
    length_num_bytes = 4
    valid_serialization = b"\x00\x00\x00\x05hello"

    def test_raises_unexpected_null_for_negative_length(
        self,
        buffer: io.BytesIO,
    ) -> None:
        buffer.write(struct.pack(">i", -1))
        with pytest.raises(UnexpectedNull):
            self.read(buffer)

    def test_can_read_bytes(
        self,
        buffer: io.BytesIO,
    ) -> None:
        value = "The quick brown 🦊 jumps over the lazy dog 🧖"
        byte_value = value.encode()
        byte_length = len(byte_value)
        buffer.write(struct.pack(">i", byte_length))
        buffer.write(byte_value)
        result, size = self.read(buffer)
        assert result == byte_value
        assert size == 53


class TestReadCompactArrayLength:
    def test_reads_zero_as_none(self) -> None:
        assert read_compact_array_length(b"\x00", 0) == (None, 1)

    def test_returns_value_offset_by_one(self) -> None:
        assert read_compact_array_length(b"\x01", 0) == (0, 1)

    def test_raises_out_of_bound_value_for_length_exceeding_32_bits(self) -> None:
        with pytest.raises(OutOfBoundValue):
            read_compact_array_length(b"\x80\x80\x80\x80\x10", 0)


class TestReadUUID(BufferUnderflowContract):
    reader = staticmethod(read_uuid)
    valid_serialization = uuid_zero.bytes

    def test_reads_zero_as_none(self, buffer: io.BytesIO) -> None:
        buffer.write(uuid_zero.bytes)
        result, size = self.read(buffer)
        assert result is None
        assert size == 16

    def test_can_read_uuid4(self, buffer: io.BytesIO) -> None:
        value = uuid.uuid4()
        buffer.write(value.bytes)
        result, size = self.read(buffer)
        assert result == value
        assert size == 16


class TestCompactArrayReader:
    def test_can_read_none(self) -> None:
        reader = compact_array_reader(read_int8)
        result, size = reader(b"\x00", 0)
        assert result is None
        assert size == 1

    def test_can_read_empty_array(self) -> None:
        reader = compact_array_reader(read_int8)
        result, size = reader(b"\x01", 0)
        assert result == ()
        assert size == 1

    def test_can_read_primitive_array(self) -> None:
        reader = compact_array_reader(read_int8)
        result, size = reader(b"\x02\x20", 0)
        assert result == (32,)
        assert size == 2

    def test_raises_buffer_underflow_for_length_exceeding_buffer(self) -> None:
        reader = compact_array_reader(read_int8)
        with pytest.raises(BufferUnderflow, match=r"^Array length 2 exceeds"):
            reader(b"\x03\x20", 0)

    def test_holds_buffer_export_while_reading_items(self) -> None:
        view = memoryview(b"\x02\x20")

        def read_item(buffer: Buffer, offset: int) -> SizedResult[i8]:
            with pytest.raises(BufferError):
                view.release()
            return read_int8(buffer, offset)

        result, size = compact_array_reader(read_item)(view, 0)
        assert result == (32,)
        assert size == 2

    def test_can_read_entity_array(self) -> None:
        @dataclass
        class A:
            __type__: ClassVar = EntityType.nested
            __version__: ClassVar = i16(0)
            __flexible__: ClassVar = True
            p: i8 = field(metadata={"kafka_type": "int8"})
            q: str = field(metadata={"kafka_type": "string"})

        reader = compact_array_reader(entity_reader(A))
        buffer = (
            b"\x02"  # array length
            b"\x17"  # A.p
            b"\x08foo bar"  # A.q
            b"\00"  # no tagged fields
        )
        result, size = reader(buffer, 0)
        assert result is not None
        [entity] = result
        assert isinstance(entity, A)
        assert entity.p == 23
        assert entity.q == "foo bar"
        assert size == len(buffer)


class TestLegacyArrayReader:
    def test_can_read_none(self) -> None:
        reader = legacy_array_reader(read_int8)
        result, size = reader(b"\xff\xff\xff\xff", 0)
        assert result is None
        assert size == 4

    def test_can_read_empty_array(self) -> None:
        reader = legacy_array_reader(read_int8)
        result, size = reader(b"\x00\x00\x00\x00", 0)
        assert result == ()
        assert size == 4

    def test_can_read_primitive_array(self) -> None:
        reader = legacy_array_reader(read_int8)
        result, size = reader(b"\x00\x00\x00\x01\x20", 0)
        assert result == (32,)
        assert size == 5

    def test_raises_buffer_underflow_for_length_exceeding_buffer(self) -> None:
        reader = legacy_array_reader(read_int8)
        with pytest.raises(BufferUnderflow, match=r"^Array length 2 exceeds"):
            reader(b"\x00\x00\x00\x02\x20", 0)

    def test_holds_buffer_export_while_reading_items(self) -> None:
        view = memoryview(b"\x00\x00\x00\x01\x20")

        def read_item(buffer: Buffer, offset: int) -> SizedResult[i8]:
            with pytest.raises(BufferError):
                view.release()
            return read_int8(buffer, offset)

        result, size = legacy_array_reader(read_item)(view, 0)
        assert result == (32,)
        assert size == 5

    def test_can_read_entity_array(self) -> None:
        @dataclass
        class A:
            __type__: ClassVar = EntityType.nested
            __version__: ClassVar = i16(0)
            __flexible__: ClassVar = False
            p: i8 = field(metadata={"kafka_type": "int8"})
            q: str = field(metadata={"kafka_type": "string"})

        reader = legacy_array_reader(entity_reader(A))
        buffer = (
            b"\x00\x00\x00\x01"  # array length
            b"\x17"  # A.p
            b"\x00\x07foo bar"  # A.q
        )
        result, size = reader(buffer, 0)
        assert result is not None
        [entity] = result
        assert isinstance(entity, A)
        assert entity.p == 23
        assert entity.q == "foo bar"
        assert size == len(buffer)


class TestReadErrorCode:
    def test_raises_buffer_underflow(self, buffer: io.BytesIO) -> None:
        buffer.write(b"\x00")
        with pytest.raises(BufferUnderflow):
            read_error_code(buffer.getvalue(), 0)

    def test_raises_value_error_for_unknown_error_code(
        self,
        buffer: io.BytesIO,
    ) -> None:
        buffer.write(b"\xff\xfe")
        with pytest.raises(ValueError, match=r"^-2 is not a valid ErrorCode$"):
            read_error_code(buffer.getvalue(), 0)

    @pytest.mark.parametrize(
        ("buffer_bytes", "expected_code"),
        (
            (b"\x00\x00", ErrorCode.none),
            (b"\x00\x01", ErrorCode.offset_out_of_range),
            (b"\xff\xff", ErrorCode.unknown_server_error),
        ),
    )
    def test_can_read_valid_error_code(
        self,
        buffer: io.BytesIO,
        buffer_bytes: bytes,
        expected_code: ErrorCode,
    ) -> None:
        buffer.write(buffer_bytes)
        result, size = read_error_code(buffer.getvalue(), 0)
        assert result == expected_code
        assert size == 2


class TestReadTimedeltaI32:
    def test_raises_buffer_underflow(self) -> None:
        with pytest.raises(BufferUnderflow):
            read_timedelta_i32(b"\x00", 0)

    @pytest.mark.parametrize(
        ("buffer_bytes", "expected"),
        (
            (b"\x00\x00\x00\x00", datetime.timedelta()),
            (b"\x00\x00\x00\x01", datetime.timedelta(milliseconds=1)),
        ),
    )
    def test_can_read_valid_timedelta(
        self,
        buffer_bytes: bytes,
        expected: datetime.timedelta,
    ) -> None:
        result, size = read_timedelta_i32(buffer_bytes, 0)
        assert result == expected
        assert size == 4


class TestReadTimedeltaI64:
    def test_raises_buffer_underflow(self) -> None:
        with pytest.raises(BufferUnderflow):
            read_timedelta_i64(b"\x00\x00\x00\x00", 0)

    @pytest.mark.parametrize(
        ("buffer_bytes", "expected"),
        (
            (b"\x00\x00\x00\x00\x00\x00\x00\x00", datetime.timedelta()),
            (b"\x00\x00\x00\x00\x00\x00\x00\x01", datetime.timedelta(milliseconds=1)),
        ),
    )
    def test_can_read_valid_timedelta(
        self,
        buffer_bytes: bytes,
        expected: datetime.timedelta,
    ) -> None:
        result, size = read_timedelta_i64(buffer_bytes, 0)
        assert result == expected
        assert size == 8


class TestReadDatetimeI64:
    lower_limit = datetime.datetime.fromtimestamp(0, tz=datetime.UTC)
    lower_limit_as_bytes = struct.pack(">q", 0)
    upper_limit = datetime.datetime.fromtimestamp(253402300799, datetime.UTC)
    upper_limit_as_bytes = struct.pack(">q", int(upper_limit.timestamp() * 1000))

    def test_can_read_lower_limit(self) -> None:
        result, size = read_datetime_i64(self.lower_limit_as_bytes, 0)
        assert result == self.lower_limit
        assert size == 8

    def test_can_read_upper_limit(self) -> None:
        result, size = read_datetime_i64(self.upper_limit_as_bytes, 0)
        assert result == self.upper_limit
        assert size == 8

    @given(integers(0, 253_402_300_799_999))
    # Past 2^33 seconds, a float of seconds misses some milliseconds.
    @example(8_796_093_022_207)
    @example(253_402_300_799_999)
    def test_reads_milliseconds_exactly(self, timestamp_ms: int) -> None:
        result, _ = read_datetime_i64(struct.pack(">q", timestamp_ms), 0)
        assert result == self.lower_limit + datetime.timedelta(
            milliseconds=timestamp_ms
        )

    # As -1 is special null marker, also test with -2.
    @pytest.mark.parametrize("value", (-1, -2))
    def test_raises_out_of_bound_value_for_negative_values(
        self,
        value: int,
    ) -> None:
        buffer_bytes = struct.pack(">q", value)
        with pytest.raises(OutOfBoundValue):
            read_datetime_i64(buffer_bytes, 0)


class TestReadNullableDatetimeI64:
    null_as_bytes = struct.pack(">q", -1)
    lower_limit = datetime.datetime.fromtimestamp(0, tz=datetime.UTC)
    lower_limit_as_bytes = struct.pack(">q", 0)
    upper_limit = datetime.datetime.fromtimestamp(253402300799, datetime.UTC)
    upper_limit_as_bytes = struct.pack(">q", int(upper_limit.timestamp() * 1000))

    def test_can_read_null(self) -> None:
        result, size = read_nullable_datetime_i64(self.null_as_bytes, 0)
        assert result is None
        assert size == 8

    def test_can_read_lower_limit(self) -> None:
        result, size = read_nullable_datetime_i64(self.lower_limit_as_bytes, 0)
        assert result == self.lower_limit
        assert size == 8

    def test_can_read_upper_limit(self) -> None:
        result, size = read_nullable_datetime_i64(self.upper_limit_as_bytes, 0)
        assert result == self.upper_limit
        assert size == 8

    def test_raises_out_of_bound_value_for_negative_values(self) -> None:
        with pytest.raises(OutOfBoundValue):
            read_nullable_datetime_i64(struct.pack(">q", -2), 0)


class TestInputBuffer:
    @pytest.mark.parametrize(
        "buffer",
        [
            pytest.param(memoryview(bytes(range(8)))[::-1], id="reversed"),
            pytest.param(memoryview(bytes(range(16)))[::2], id="strided"),
        ],
    )
    def test_raises_value_error_for_non_contiguous_buffer(
        self,
        buffer: memoryview,
    ) -> None:
        with pytest.raises(ValueError, match=r"^Received non-contiguous byte buffer"):
            read_uint64(buffer, 0)


def _typecheck_reader_return_types(
    buffer: Buffer,
    offset: int,
    timestamp: i64,
    item_reader: Reader[i32],
) -> None:
    assert_type(read_boolean(buffer, offset), SizedResult[bool])
    assert_type(read_int8(buffer, offset), SizedResult[i8])
    assert_type(read_int16(buffer, offset), SizedResult[i16])
    assert_type(read_int32(buffer, offset), SizedResult[i32])
    assert_type(read_int64(buffer, offset), SizedResult[i64])
    assert_type(read_uint8(buffer, offset), SizedResult[u8])
    assert_type(read_uint16(buffer, offset), SizedResult[u16])
    assert_type(read_uint32(buffer, offset), SizedResult[u32])
    assert_type(read_uint64(buffer, offset), SizedResult[u64])
    assert_type(read_unsigned_varint(buffer, offset), SizedResult[uvarint])
    assert_type(read_unsigned_varlong(buffer, offset), SizedResult[uvarlong])
    assert_type(read_signed_varint(buffer, offset), SizedResult[svarint])
    assert_type(read_signed_varlong(buffer, offset), SizedResult[svarlong])
    assert_type(read_float64(buffer, offset), SizedResult[f64])
    assert_type(read_compact_string_as_bytes(buffer, offset), SizedResult[bytes])
    assert_type(
        read_compact_string_as_bytes_nullable(buffer, offset),
        SizedResult[bytes | None],
    )
    assert_type(read_compact_string(buffer, offset), SizedResult[str])
    assert_type(read_compact_string_nullable(buffer, offset), SizedResult[str | None])
    assert_type(read_legacy_bytes(buffer, offset), SizedResult[bytes])
    assert_type(read_nullable_legacy_bytes(buffer, offset), SizedResult[bytes | None])
    assert_type(read_legacy_string(buffer, offset), SizedResult[str])
    assert_type(read_nullable_legacy_string(buffer, offset), SizedResult[str | None])
    assert_type(read_legacy_array_length(buffer, offset), SizedResult[i32])
    assert_type(read_compact_array_length(buffer, offset), SizedResult[int | None])
    assert_type(read_uuid(buffer, offset), SizedResult[UUID | None])
    assert_type(read_error_code(buffer, offset), SizedResult[ErrorCode])
    assert_type(read_timedelta_i32(buffer, offset), SizedResult[i32Timedelta])
    assert_type(read_timedelta_i64(buffer, offset), SizedResult[i64Timedelta])
    assert_type(read_datetime_i64(buffer, offset), SizedResult[TZAware])
    assert_type(read_nullable_datetime_i64(buffer, offset), SizedResult[TZAware | None])
    assert_type(tz_aware_from_i64(timestamp), TZAware)
    assert_type(compact_array_reader(item_reader), Reader[tuple[i32, ...] | None])
    assert_type(legacy_array_reader(item_reader), Reader[tuple[i32, ...] | None])
