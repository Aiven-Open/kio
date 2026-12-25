Serialization and parsing
=========================

Serial
------

.. py:function:: kio.serial.entity_reader(entity_type: type[Entity], nullable: bool = False) -> Reader[Entity | None]
   :module: kio.serial

   :param entity_type: Entity class to deserialize into.
   :type entity_type: type[Entity]
   :param bool nullable: When ``True``, reading a null value returns ``None``
      instead of raising.
   :rtype: Reader[Entity | None]

   ``entity_type`` and the entity classes nested in it must be frozen dataclasses
   without a ``__dict__``, as all of kio's schema classes are. The garbage collector
   doesn't track the entities the reader returns, nor the UUIDs and arrays inside
   them, so it never scans them looking for reference cycles. Nothing but
   :func:`object.__setattr__` can put a frozen entity in a reference cycle, while an
   entity of a mutable class could end up in one that the garbage collector would
   never free.

.. py:function:: kio.serial.entity_writer(entity_type: type[Entity], nullable: bool = False) -> Writer[Entity | None]
   :module: kio.serial

   :param entity_type: Entity class to serialize from.
   :type entity_type: type[Entity]
   :param bool nullable: When ``True``, the writer accepts ``None``, which it writes
      as a null entity.
   :rtype: Writer[Entity | None]

   The writer encodes the whole entity before it passes the bytes to
   ``buffer.write`` in one call, so an entity that can't be written leaves the buffer
   untouched.

Readers
-------

.. note::

   The reader functions below document the public API.  The hot-path entity
   decoder in the native extension calls equivalent internal Rust functions
   directly and never crosses the Python boundary per field.

.. py:currentmodule:: kio.serial.readers

.. py:class:: Reader(*args, **kwargs)

   Bases: :class:`~typing.Protocol` [:class:`T_co`]

.. py:function:: read_boolean(buffer: Buffer, offset: int, /) -> tuple[bool, int]

   :param Buffer buffer:
   :param int offset:
   :rtype: tuple[bool, int]

.. py:function:: read_int8(buffer: Buffer, offset: int, /) -> tuple[i8, int]

   :param Buffer buffer:
   :param int offset:
   :rtype: tuple[i8, int]

.. py:function:: read_int16(buffer: Buffer, offset: int, /) -> tuple[i16, int]

   :param Buffer buffer:
   :param int offset:
   :rtype: tuple[i16, int]

.. py:function:: read_int32(buffer: Buffer, offset: int, /) -> tuple[i32, int]

   :param Buffer buffer:
   :param int offset:
   :rtype: tuple[i32, int]

.. py:function:: read_int64(buffer: Buffer, offset: int, /) -> tuple[i64, int]

   :param Buffer buffer:
   :param int offset:
   :rtype: tuple[i64, int]

.. py:function:: read_uint8(buffer: Buffer, offset: int, /) -> tuple[u8, int]

   :param Buffer buffer:
   :param int offset:
   :rtype: tuple[u8, int]

.. py:function:: read_uint16(buffer: Buffer, offset: int, /) -> tuple[u16, int]

   :param Buffer buffer:
   :param int offset:
   :rtype: tuple[u16, int]

.. py:function:: read_uint32(buffer: Buffer, offset: int, /) -> tuple[u32, int]

   :param Buffer buffer:
   :param int offset:
   :rtype: tuple[u32, int]

.. py:function:: read_uint64(buffer: Buffer, offset: int, /) -> tuple[u64, int]

   :param Buffer buffer:
   :param int offset:
   :rtype: tuple[u64, int]

.. py:function:: read_unsigned_varint(buffer: Buffer, offset: int, /) -> tuple[uvarint, int]

   Deserialize an unsigned integer stored in variable-length encoding (1–5 bytes).

   :param Buffer buffer:
   :param int offset:
   :rtype: tuple[uvarint, int]

.. py:function:: read_signed_varint(buffer: Buffer, offset: int, /) -> tuple[svarint, int]

   :param Buffer buffer:
   :param int offset:
   :rtype: tuple[svarint, int]

.. py:function:: read_unsigned_varlong(buffer: Buffer, offset: int, /) -> tuple[uvarlong, int]

   :param Buffer buffer:
   :param int offset:
   :rtype: tuple[uvarlong, int]

.. py:function:: read_signed_varlong(buffer: Buffer, offset: int, /) -> tuple[svarlong, int]

   :param Buffer buffer:
   :param int offset:
   :rtype: tuple[svarlong, int]

.. py:function:: read_float64(buffer: Buffer, offset: int, /) -> tuple[f64, int]

   :param Buffer buffer:
   :param int offset:
   :rtype: tuple[f64, int]

.. py:function:: read_compact_string_as_bytes(buffer: Buffer, offset: int, /) -> tuple[bytes, int]

   :param Buffer buffer:
   :param int offset:
   :rtype: tuple[bytes, int]

.. py:function:: read_compact_string_as_bytes_nullable(buffer: Buffer, offset: int, /) -> tuple[bytes | None, int]

   :param Buffer buffer:
   :param int offset:
   :rtype: tuple[bytes | None, int]

.. py:function:: read_compact_string(buffer: Buffer, offset: int, /) -> tuple[str, int]

   :param Buffer buffer:
   :param int offset:
   :rtype: tuple[str, int]

.. py:function:: read_compact_string_nullable(buffer: Buffer, offset: int, /) -> tuple[str | None, int]

   :param Buffer buffer:
   :param int offset:
   :rtype: tuple[str | None, int]

.. py:function:: read_legacy_bytes(buffer: Buffer, offset: int, /) -> tuple[bytes, int]

   :param Buffer buffer:
   :param int offset:
   :rtype: tuple[bytes, int]

.. py:function:: read_nullable_legacy_bytes(buffer: Buffer, offset: int, /) -> tuple[bytes | None, int]

   :param Buffer buffer:
   :param int offset:
   :rtype: tuple[bytes | None, int]

.. py:function:: read_legacy_string(buffer: Buffer, offset: int, /) -> tuple[str, int]

   :param Buffer buffer:
   :param int offset:
   :rtype: tuple[str, int]

.. py:function:: read_nullable_legacy_string(buffer: Buffer, offset: int, /) -> tuple[str | None, int]

   :param Buffer buffer:
   :param int offset:
   :rtype: tuple[str | None, int]

.. py:function:: read_legacy_array_length(buffer: Buffer, offset: int, /) -> tuple[i32, int]

   :param Buffer buffer:
   :param int offset:
   :rtype: tuple[i32, int]

.. py:function:: read_compact_array_length(buffer: Buffer, offset: int, /) -> tuple[int | None, int]

   :param Buffer buffer:
   :param int offset:
   :rtype: tuple[int | None, int]

.. py:function:: read_uuid(buffer: Buffer, offset: int, /) -> tuple[UUID | None, int]

   :param Buffer buffer:
   :param int offset:
   :rtype: tuple[UUID | None, int]

.. py:function:: compact_array_reader(item_reader: Reader[T]) -> Reader[tuple[T, ...] | None]

   :param item_reader: Reader for each array element.
   :type item_reader: Reader[T]
   :rtype: Reader[tuple[T, ...] | None]

.. py:function:: legacy_array_reader(item_reader: Reader[T]) -> Reader[tuple[T, ...] | None]

   :param item_reader: Reader for each array element.
   :type item_reader: Reader[T]
   :rtype: Reader[tuple[T, ...] | None]

.. py:function:: read_error_code(buffer: Buffer, offset: int, /) -> tuple[ErrorCode, int]

   :param Buffer buffer:
   :param int offset:
   :rtype: tuple[ErrorCode, int]

.. py:function:: read_timedelta_i32(buffer: Buffer, offset: int, /) -> tuple[i32Timedelta, int]

   :param Buffer buffer:
   :param int offset:
   :rtype: tuple[i32Timedelta, int]

.. py:function:: read_timedelta_i64(buffer: Buffer, offset: int, /) -> tuple[i64Timedelta, int]

   :param Buffer buffer:
   :param int offset:
   :rtype: tuple[i64Timedelta, int]

.. py:function:: tz_aware_from_i64(timestamp_ms: i64) -> TZAware

   Convert a millisecond timestamp to :class:`~kio.static.primitive.TZAware`.

   :param i64 timestamp_ms:
   :rtype: TZAware

.. py:function:: read_datetime_i64(buffer: Buffer, offset: int, /) -> tuple[TZAware, int]

   :param Buffer buffer:
   :param int offset:
   :rtype: tuple[TZAware, int]

.. py:function:: read_nullable_datetime_i64(buffer: Buffer, offset: int, /) -> tuple[TZAware | None, int]

   :param Buffer buffer:
   :param int offset:
   :rtype: tuple[TZAware | None, int]

Writers
-------

Each primitive writer encodes its value in full before it passes the bytes to
``buffer.write`` in one call, so a value that can't be written leaves the buffer
untouched.

.. py:currentmodule:: kio.serial.writers

.. py:data:: Writable
   :value: asyncio.StreamWriter | IO[bytes]

.. py:data:: Writer
   :value: Callable[[Writable, T], None]

.. py:function:: write_boolean(buffer: Writable, value: bool) -> None
.. py:function:: write_int8(buffer: Writable, value: i8) -> None
.. py:function:: write_int16(buffer: Writable, value: i16) -> None
.. py:function:: write_int32(buffer: Writable, value: i32) -> None
.. py:function:: write_int64(buffer: Writable, value: i64) -> None
.. py:function:: write_uint8(buffer: Writable, value: u8) -> None
.. py:function:: write_uint16(buffer: Writable, value: u16) -> None
.. py:function:: write_uint32(buffer: Writable, value: u32) -> None
.. py:function:: write_uint64(buffer: Writable, value: u64) -> None
.. py:function:: write_unsigned_varint(buffer: Writable, value: uvarint) -> None
.. py:function:: write_unsigned_varlong(buffer: Writable, value: int) -> None
.. py:function:: write_signed_varint(buffer: Writable, value: int) -> None
.. py:function:: write_signed_varlong(buffer: Writable, value: int) -> None
.. py:function:: write_float64(buffer: Writable, value: float) -> None
.. py:function:: write_nullable_compact_string(buffer: Writable, value: str | bytes | None) -> None
.. py:function:: write_compact_string(buffer: Writable, value: str | bytes) -> None
.. py:function:: write_nullable_legacy_bytes(buffer: Writable, value: bytes | None) -> None
.. py:function:: write_legacy_bytes(buffer: Writable, value: bytes) -> None
.. py:function:: write_nullable_legacy_string(buffer: Writable, value: str | None) -> None
.. py:function:: write_legacy_string(buffer: Writable, value: str) -> None
.. py:function:: write_empty_tagged_fields(buffer: Writable) -> None
.. py:function:: write_legacy_array_length(buffer: Writable, value: i32) -> None
.. py:function:: write_compact_array_length(buffer: Writable, value: int | None) -> None
.. py:function:: write_uuid(buffer: Writable, value: UUID | None) -> None
.. py:function:: write_error_code(buffer: Writable, error_code: ErrorCode) -> None
.. py:function:: write_timedelta_i32(buffer: Writable, value: i32Timedelta) -> None
.. py:function:: write_timedelta_i64(buffer: Writable, value: i64Timedelta) -> None
.. py:function:: write_datetime_i64(buffer: Writable, value: datetime) -> None
.. py:function:: write_nullable_datetime_i64(buffer: Writable, value: datetime | None) -> None

.. autofunction:: compact_array_writer
.. autofunction:: legacy_array_writer
.. autofunction:: write_tagged_field

Errors
------

.. automodule:: kio.serial.errors
    :members:
    :undoc-members:
    :show-inheritance:
