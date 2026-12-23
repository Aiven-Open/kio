import io

from collections.abc import Sequence
from dataclasses import dataclass
from dataclasses import field
from typing import ClassVar
from typing import Generic
from typing import TypeVar

import pytest

from kio.serial import entity_reader
from kio.serial import entity_writer
from kio.serial.errors import BufferUnderflow
from kio.serial.readers import Reader
from kio.serial.readers import read_compact_string
from kio.serial.readers import read_uint8
from kio.serial.readers import read_unsigned_varint
from kio.serial.writers import Writer
from kio.serial.writers import write_compact_string
from kio.serial.writers import write_tagged_field
from kio.serial.writers import write_uint8
from kio.serial.writers import write_unsigned_varint
from kio.static.constants import EntityType
from kio.static.primitive import i16
from kio.static.primitive import u8
from kio.static.primitive import uvarint


@dataclass(frozen=True, slots=True, kw_only=True)
class Nested:
    __type__: ClassVar = EntityType.data
    __version__: ClassVar[i16] = i16(0)
    __flexible__: ClassVar[bool] = True
    __api_key__: ClassVar[i16] = i16(-1)
    str_field: str = field(metadata={"kafka_type": "string"})
    int_field: u8 = field(metadata={"kafka_type": "uint8"})


@dataclass(frozen=True, slots=True, kw_only=True)
class Person:
    __type__: ClassVar = EntityType.data
    __version__: ClassVar[i16] = i16(0)
    __flexible__: ClassVar[bool] = True
    __api_key__: ClassVar[i16] = i16(-1)
    name: str = field(metadata={"kafka_type": "string"}, default="Almaszout")
    age: u8 = field(metadata={"kafka_type": "uint8", "tag": 0})
    # "Ignorable" tagged field shall result in None-able and default=None.
    country: str | None = field(
        metadata={"kafka_type": "string", "tag": 1},
        default=None,
    )
    tagged_struct: Nested = field(metadata={"tag": 2})


read_person = entity_reader(Person)

T = TypeVar("T")


@dataclass(frozen=True, slots=True, kw_only=True)
class WritableTag(Generic[T]):
    tag: int
    writer: Writer[T]
    value: T


@pytest.mark.parametrize(
    ("tagged_values", "expected"),
    [
        (
            [WritableTag(tag=0, writer=write_uint8, value=u8(123))],
            Person(
                age=u8(123),
                tagged_struct=Nested(str_field="", int_field=u8(0)),
            ),
        ),
        (
            [
                WritableTag(tag=0, writer=write_uint8, value=u8(12)),
                WritableTag(tag=1, writer=write_compact_string, value="Borduria"),
            ],
            Person(
                age=u8(12),
                country="Borduria",
                tagged_struct=Nested(str_field="", int_field=u8(0)),
            ),
        ),
        (
            [WritableTag(tag=1, writer=write_compact_string, value="Borduria")],
            Person(
                age=u8(0),
                country="Borduria",
                tagged_struct=Nested(str_field="", int_field=u8(0)),
            ),
        ),
        (
            [
                WritableTag(
                    tag=2,
                    writer=entity_writer(Nested),
                    value=Nested(str_field="hello", int_field=u8(123)),
                ),
            ],
            Person(
                age=u8(0),
                tagged_struct=Nested(str_field="hello", int_field=u8(123)),
            ),
        ),
        (
            [
                WritableTag(tag=0, writer=write_uint8, value=u8(123)),
                WritableTag(tag=7, writer=write_compact_string, value="Unknown"),
            ],
            Person(
                age=u8(123),
                tagged_struct=Nested(str_field="", int_field=u8(0)),
            ),
        ),
    ],
)
def test_can_parse_tagged_fields(
    buffer: io.BytesIO,
    tagged_values: Sequence[WritableTag],
    expected: Person,
) -> None:
    write_compact_string(buffer, "Almaszout")  # name

    write_unsigned_varint(buffer, uvarint(len(tagged_values)))  # num tagged fields
    for tagged_value in tagged_values:
        write_tagged_field(
            buffer,
            uvarint(tagged_value.tag),
            tagged_value.writer,
            tagged_value.value,
        )

    instance, size = read_person(buffer.getvalue(), 0)
    assert size == buffer.tell()
    assert instance == expected


def test_raises_buffer_underflow_for_unknown_tagged_field_exceeding_buffer(
    buffer: io.BytesIO,
) -> None:
    write_compact_string(buffer, "Almaszout")  # name
    write_unsigned_varint(buffer, uvarint(1))  # num tagged fields
    write_unsigned_varint(buffer, uvarint(7))  # tag
    write_unsigned_varint(buffer, uvarint(3))  # length
    buffer.write(b"\x00\x00")

    with pytest.raises(BufferUnderflow):
        read_person(buffer.getvalue(), 0)


@dataclass(frozen=True, slots=True, kw_only=True)
class ReadableTag(Generic[T]):
    tag: int
    reader: Reader[T]
    value: T


@pytest.mark.parametrize(
    ("instance", "expected_tags"),
    [
        (
            Person(
                age=u8(123),
                tagged_struct=Nested(str_field="", int_field=u8(0)),
            ),
            [ReadableTag(tag=0, reader=read_uint8, value=u8(123))],
        ),
        (
            Person(
                age=u8(12),
                country="Borduria",
                tagged_struct=Nested(str_field="", int_field=u8(0)),
            ),
            [
                ReadableTag(tag=0, reader=read_uint8, value=u8(12)),
                ReadableTag(tag=1, reader=read_compact_string, value="Borduria"),
            ],
        ),
        (
            Person(
                age=u8(1),
                country=None,
                tagged_struct=Nested(str_field="", int_field=u8(0)),
            ),
            [ReadableTag(tag=0, reader=read_uint8, value=u8(1))],
        ),
        (
            Person(age=u8(0), tagged_struct=Nested(str_field="", int_field=u8(0))),
            [],
        ),
        (
            Person(age=u8(0), tagged_struct=Nested(str_field="hello", int_field=u8(0))),
            [
                ReadableTag(
                    tag=2,
                    reader=entity_reader(Nested),
                    value=Nested(str_field="hello", int_field=u8(0)),
                )
            ],
        ),
        (
            Person(age=u8(0), tagged_struct=Nested(str_field="", int_field=u8(1))),
            [
                ReadableTag(
                    tag=2,
                    reader=entity_reader(Nested),
                    value=Nested(str_field="", int_field=u8(1)),
                )
            ],
        ),
    ],
)
def test_can_serialize_tagged_fields(
    instance: Person,
    expected_tags: Sequence[ReadableTag],
) -> None:
    offset = 0
    with io.BytesIO() as stream:
        entity_writer(Person)(stream, instance)
        buffer = stream.getvalue()

    name, size = read_compact_string(buffer, offset)
    offset += size

    assert size == len(name) + 1
    assert name == "Almaszout"  # name

    num_tagged_values, size = read_unsigned_varint(buffer, offset)
    offset += size
    assert num_tagged_values == len(expected_tags)
    for expected_tag in expected_tags:
        tag, size = read_unsigned_varint(buffer, offset)
        offset += size
        assert tag == expected_tag.tag
        _, size = read_unsigned_varint(buffer, offset)  # length
        offset += size
        value, size = expected_tag.reader(buffer, offset)
        offset += size
        assert value == expected_tag.value

    assert offset == len(buffer)


@dataclass(frozen=True, slots=True, kw_only=True)
class TaggedNullableStruct:
    __type__: ClassVar = EntityType.data
    __version__: ClassVar[i16] = i16(0)
    __flexible__: ClassVar[bool] = True
    __api_key__: ClassVar[i16] = i16(-1)
    nested: Nested | None = field(metadata={"tag": 0}, default=None)


def test_writes_marker_for_tagged_nullable_struct() -> None:
    instance = TaggedNullableStruct(nested=Nested(str_field="hello", int_field=u8(1)))
    with io.BytesIO() as stream:
        entity_writer(TaggedNullableStruct)(stream, instance)
        buffer = stream.getvalue()

    # One tagged field, with tag 0 and a length of 9 bytes, which start with the
    # marker of a struct that isn't null.
    assert buffer[:4] == b"\x01\x00\x09\x01"
    assert entity_reader(TaggedNullableStruct)(buffer, 0) == (instance, len(buffer))
