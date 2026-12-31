use pyo3::Python;
use pyo3::buffer::PyBuffer;
use pyo3::exceptions::PyValueError;
use pyo3::prelude::*;
use pyo3::types::{PyBytes, PyString};
use std::cmp::Ordering;

use crate::datetime::{datetime_from_timestamp_milliseconds, timedelta_from_milliseconds};
use crate::py_imports;
use crate::uuid::uuid_from_bytes;

pub(crate) mod kio_errors {
    pyo3::import_exception!(kio.serial.errors, UnexpectedNull);
    pyo3::import_exception!(kio.serial.errors, InvalidUnicode);
    pyo3::import_exception!(kio.serial.errors, NegativeByteLength);
    pyo3::import_exception!(kio.serial.errors, OutOfBoundValue);
    pyo3::import_exception!(kio.serial.errors, BufferUnderflow);
}

pub(crate) fn error_buffer_exhausted<T>() -> PyResult<T> {
    Err(kio_errors::BufferUnderflow::new_err("Buffer is exhausted"))
}

/// An input buffer that stays exported for as long as this value lives, which keeps
/// the exporting object alive and stops it from being resized, closed or released.
pub(crate) struct InputBuffer {
    buffer: PyBuffer<u8>,
}

impl FromPyObject<'_, '_> for InputBuffer {
    type Error = PyErr;

    fn extract(buffered: Borrowed<'_, '_, PyAny>) -> PyResult<Self> {
        // https://github.com/PyO3/pyo3/issues/2824
        let buffer = PyBuffer::<u8>::get(&buffered)?;
        // Note: this requires passing read-only buffers from Python, so e.g.
        // BytesIO().getbuffer() will not work. A read-only view can still be backed by
        // memory that other code writes to, such as a bytearray, so this alone doesn't
        // make it safe to release the GIL while parsing.
        if !buffer.readonly() {
            return Err(PyValueError::new_err(
                "Received writable byte buffer where read-only was expected",
            ));
        }
        if !buffer.is_c_contiguous() {
            return Err(PyValueError::new_err(
                "Received non-contiguous byte buffer where contiguous was expected",
            ));
        }
        Ok(Self { buffer })
    }
}

impl InputBuffer {
    /// The contents of the buffer from `offset` on.
    pub(crate) fn at(&self, offset: usize) -> PyResult<&[u8]> {
        let data_pointer = self.buffer.buf_ptr() as *const u8;
        let data_size = self.buffer.item_count();
        // SAFETY: The readers need a &[u8], while PyBuffer only lends its contents as
        // cells, as other code may write to them. The buffer is C-contiguous with
        // data_size one-byte items, and stays exported until self is dropped, which
        // the returned borrow rules out.
        let data = unsafe { std::slice::from_raw_parts(data_pointer, data_size) };
        let Some(data) = data.get(offset..) else {
            return error_buffer_exhausted();
        };
        Ok(data)
    }
}

pub(crate) type SizedResult<T> = PyResult<(T, usize)>;

pub(crate) fn internal_read_boolean(bytes: &[u8]) -> SizedResult<bool> {
    match bytes {
        [0, ..] => Ok((false, 1)),
        [1, ..] => Ok((true, 1)),
        [] => error_buffer_exhausted(),
        _ => Err(PyValueError::new_err("Invalid boolean value")),
    }
}

#[pyfunction]
pub fn read_boolean(buffered: InputBuffer, offset: usize) -> SizedResult<bool> {
    internal_read_boolean(buffered.at(offset)?)
}

pub(crate) fn internal_read_int8(bytes: &[u8]) -> SizedResult<i8> {
    match bytes {
        [a, ..] => Ok((i8::from_be_bytes([*a]), 1)),
        _ => error_buffer_exhausted(),
    }
}

#[pyfunction]
pub fn read_int8(buffered: InputBuffer, offset: usize) -> SizedResult<i8> {
    internal_read_int8(buffered.at(offset)?)
}

pub(crate) fn internal_read_int16(bytes: &[u8]) -> SizedResult<i16> {
    match bytes {
        [a, b, ..] => Ok((i16::from_be_bytes([*a, *b]), 2)),
        _ => error_buffer_exhausted(),
    }
}

#[pyfunction]
pub fn read_int16(buffered: InputBuffer, offset: usize) -> SizedResult<i16> {
    internal_read_int16(buffered.at(offset)?)
}

pub(crate) fn internal_read_int32(bytes: &[u8]) -> SizedResult<i32> {
    match bytes {
        [a, b, c, d, ..] => Ok((i32::from_be_bytes([*a, *b, *c, *d]), 4)),
        _ => error_buffer_exhausted(),
    }
}

#[pyfunction]
pub fn read_int32(buffered: InputBuffer, offset: usize) -> SizedResult<i32> {
    internal_read_int32(buffered.at(offset)?)
}

pub(crate) fn internal_read_int64(bytes: &[u8]) -> SizedResult<i64> {
    match bytes {
        [a, b, c, d, e, f, g, h, ..] => {
            Ok((i64::from_be_bytes([*a, *b, *c, *d, *e, *f, *g, *h]), 8))
        }
        _ => error_buffer_exhausted(),
    }
}

#[pyfunction]
pub fn read_int64(buffered: InputBuffer, offset: usize) -> SizedResult<i64> {
    internal_read_int64(buffered.at(offset)?)
}

pub(crate) fn internal_read_uint8(bytes: &[u8]) -> SizedResult<u8> {
    match bytes {
        [a, ..] => Ok((u8::from_be_bytes([*a]), 1)),
        _ => error_buffer_exhausted(),
    }
}

#[pyfunction]
pub fn read_uint8(buffered: InputBuffer, offset: usize) -> SizedResult<u8> {
    internal_read_uint8(buffered.at(offset)?)
}

pub(crate) fn internal_read_uint16(bytes: &[u8]) -> SizedResult<u16> {
    match bytes {
        [a, b, ..] => Ok((u16::from_be_bytes([*a, *b]), 2)),
        _ => error_buffer_exhausted(),
    }
}

#[pyfunction]
pub fn read_uint16(buffered: InputBuffer, offset: usize) -> SizedResult<u16> {
    internal_read_uint16(buffered.at(offset)?)
}

pub(crate) fn internal_read_uint32(bytes: &[u8]) -> SizedResult<u32> {
    match bytes {
        [a, b, c, d, ..] => Ok((u32::from_be_bytes([*a, *b, *c, *d]), 4)),
        _ => error_buffer_exhausted(),
    }
}

#[pyfunction]
pub fn read_uint32(buffered: InputBuffer, offset: usize) -> SizedResult<u32> {
    internal_read_uint32(buffered.at(offset)?)
}

pub(crate) fn internal_read_uint64(bytes: &[u8]) -> SizedResult<u64> {
    match bytes {
        [a, b, c, d, e, f, g, h, ..] => {
            Ok((u64::from_be_bytes([*a, *b, *c, *d, *e, *f, *g, *h]), 8))
        }
        _ => error_buffer_exhausted(),
    }
}

#[pyfunction]
pub fn read_uint64(buffered: InputBuffer, offset: usize) -> SizedResult<u64> {
    internal_read_uint64(buffered.at(offset)?)
}

// See description and Kafka implementation.
// https://developers.google.com/protocol-buffers/docs/encoding?csw=1#varints
// https://github.com/apache/kafka/blob/ef96ac07f565a73e35c5b0f4c56c8e87cfbaaf59/clients/src/main/java/org/apache/kafka/common/utils/ByteUtils.java#L262
pub(crate) fn internal_read_unsigned_varint(bytes: &[u8]) -> SizedResult<u32> {
    let mut result: u64 = 0;
    let mut byte_count = 0;
    let mut shift: u8 = 0;

    loop {
        if byte_count == 5 {
            return Err(PyValueError::new_err(
                "Varint is too long, the most significant bit in the 5th byte is set",
            ));
        }
        // Read value by a byte at a time.
        if let Some(byte) = bytes.get(byte_count) {
            byte_count += 1;
            // Add 7 least significant bits to the result.
            let seven_bit_chunk = byte & 0b01111111;
            result |= u64::from(seven_bit_chunk) << shift;
            // Increase shift by 7 on each iteration.
            shift += 7;
            // If the most significant bit is 1, continue. Otherwise, stop.
            if byte & 0b10000000 == 0 {
                break;
            }
        } else {
            return error_buffer_exhausted();
        }
    }

    match u32::try_from(result) {
        Ok(value) => Ok((value, byte_count)),
        Err(_) => Err(kio_errors::OutOfBoundValue::new_err(
            "Varint exceeds the range of a 32-bit unsigned integer",
        )),
    }
}

#[pyfunction]
pub fn read_unsigned_varint(buffered: InputBuffer, offset: usize) -> SizedResult<u32> {
    internal_read_unsigned_varint(buffered.at(offset)?)
}

// See description and Kafka implementation.
// https://developers.google.com/protocol-buffers/docs/encoding?csw=1#varints
// https://github.com/apache/kafka/blob/ef96ac07f565a73e35c5b0f4c56c8e87cfbaaf59/clients/src/main/java/org/apache/kafka/common/utils/ByteUtils.java#L262
pub(crate) fn internal_read_unsigned_varlong(bytes: &[u8]) -> SizedResult<u64> {
    let mut result: u128 = 0;
    let mut byte_count = 0;
    let mut shift: u8 = 0;

    loop {
        if byte_count == 10 {
            return Err(PyValueError::new_err(
                "Varlong is too long, the most significant bit in the 10th byte is set",
            ));
        }
        // Read value by a byte at a time.
        if let Some(byte) = bytes.get(byte_count) {
            byte_count += 1;
            // Add 7 least significant bits to the result.
            let seven_bit_chunk = byte & 0b01111111;
            result |= u128::from(seven_bit_chunk) << shift;
            // Increase shift by 7 on each iteration.
            shift += 7;
            // If the most significant bit is 1, continue. Otherwise, stop.
            if byte & 0b10000000 == 0 {
                break;
            }
        } else {
            return error_buffer_exhausted();
        }
    }

    match u64::try_from(result) {
        Ok(value) => Ok((value, byte_count)),
        Err(_) => Err(kio_errors::OutOfBoundValue::new_err(
            "Varlong exceeds the range of a 64-bit unsigned integer",
        )),
    }
}

#[pyfunction]
pub fn read_unsigned_varlong(buffered: InputBuffer, offset: usize) -> SizedResult<u64> {
    internal_read_unsigned_varlong(buffered.at(offset)?)
}

pub(crate) fn zigzag_decode(encoded: u64) -> i64 {
    ((encoded >> 1) as i64) ^ (-((encoded & 1) as i64))
}

pub(crate) fn internal_read_signed_varint(bytes: &[u8]) -> SizedResult<i64> {
    let (encoded, size) = internal_read_unsigned_varint(bytes)?;
    Ok((zigzag_decode(u64::from(encoded)), size))
}

#[pyfunction]
pub fn read_signed_varint(buffered: InputBuffer, offset: usize) -> SizedResult<i64> {
    internal_read_signed_varint(buffered.at(offset)?)
}

pub(crate) fn internal_read_signed_varlong(bytes: &[u8]) -> SizedResult<i64> {
    let (encoded, size) = internal_read_unsigned_varlong(bytes)?;
    Ok((zigzag_decode(encoded), size))
}

#[pyfunction]
pub fn read_signed_varlong(buffered: InputBuffer, offset: usize) -> SizedResult<i64> {
    internal_read_signed_varlong(buffered.at(offset)?)
}

pub(crate) fn internal_read_float64(bytes: &[u8]) -> SizedResult<f64> {
    match bytes {
        [a, b, c, d, e, f, g, h, ..] => {
            Ok((f64::from_be_bytes([*a, *b, *c, *d, *e, *f, *g, *h]), 8))
        }
        _ => error_buffer_exhausted(),
    }
}

#[pyfunction]
pub fn read_float64(buffered: InputBuffer, offset: usize) -> SizedResult<f64> {
    internal_read_float64(buffered.at(offset)?)
}

pub(crate) fn internal_read_compact_string_as_bytes(bytes: &[u8]) -> SizedResult<&[u8]> {
    match internal_read_unsigned_varint(bytes) {
        Ok((0, _)) => Err(kio_errors::UnexpectedNull::new_err(
            "Unexpectedly read null where compact string/bytes was expected",
        )),
        Ok((length, byte_offset)) => {
            // String length is encoded with an offset of 1, to allow encoding null as 0.
            let byte_end = byte_offset + length as usize - 1;
            if bytes.len() < byte_end {
                return error_buffer_exhausted();
            }
            let sliced = &bytes[byte_offset..byte_end];
            Ok((sliced, byte_end))
        }
        Err(error) => Err(error),
    }
}

#[pyfunction]
pub fn read_compact_string_as_bytes<'py>(
    py: Python<'py>,
    buffered: InputBuffer,
    offset: usize,
) -> SizedResult<Bound<'py, PyBytes>> {
    let (value, size) = internal_read_compact_string_as_bytes(buffered.at(offset)?)?;
    Ok((PyBytes::new(py, value), size))
}

pub(crate) fn internal_read_compact_string_as_bytes_nullable(
    bytes: &[u8],
) -> SizedResult<Option<&[u8]>> {
    match internal_read_unsigned_varint(bytes) {
        Ok((0, offset)) => Ok((None, offset)),
        Ok((length, byte_offset)) => {
            // String length is encoded with an offset of 1, to allow encoding null as 0.
            let byte_end = byte_offset + length as usize - 1;
            if bytes.len() < byte_end {
                return error_buffer_exhausted();
            }
            let sliced = &bytes[byte_offset..byte_end];
            Ok((Some(sliced), byte_end))
        }
        Err(error) => Err(error),
    }
}

#[pyfunction]
pub fn read_compact_string_as_bytes_nullable<'py>(
    py: Python<'py>,
    buffered: InputBuffer,
    offset: usize,
) -> SizedResult<Option<Bound<'py, PyBytes>>> {
    let (value, size) = internal_read_compact_string_as_bytes_nullable(buffered.at(offset)?)?;
    Ok((value.map(|bytes| PyBytes::new(py, bytes)), size))
}

pub(crate) fn internal_slice_as_string(
    bytes: &[u8],
    offset: usize,
    length: usize,
) -> SizedResult<&str> {
    // String length is encoded with an offset of 1, to allow encoding null as 0.
    let byte_end = offset + length - 1;
    if bytes.len() < byte_end {
        return error_buffer_exhausted();
    }
    let sliced = &bytes[offset..byte_end];
    match std::str::from_utf8(sliced) {
        Ok(string) => Ok((string, byte_end)),
        Err(_) => Err(kio_errors::InvalidUnicode::new_err(
            "Failed interpreting bytes as UTF-8",
        )),
    }
}

pub(crate) fn internal_read_compact_string(bytes: &[u8]) -> SizedResult<&str> {
    match internal_read_unsigned_varint(bytes) {
        Ok((0, _)) => Err(kio_errors::UnexpectedNull::new_err(
            "Unexpectedly read null where compact string/bytes was expected",
        )),
        Ok((length, byte_offset)) => internal_slice_as_string(bytes, byte_offset, length as usize),
        Err(error) => Err(error),
    }
}

#[pyfunction]
pub fn read_compact_string<'py>(
    py: Python<'py>,
    buffered: InputBuffer,
    offset: usize,
) -> SizedResult<Bound<'py, PyString>> {
    let (value, size) = internal_read_compact_string(buffered.at(offset)?)?;
    Ok((PyString::new(py, value), size))
}

pub(crate) fn internal_read_compact_string_nullable(bytes: &[u8]) -> SizedResult<Option<&str>> {
    match internal_read_unsigned_varint(bytes) {
        Ok((0, offset)) => Ok((None, offset)),
        Ok((length, byte_offset)) => {
            let (decoded, end_offset) =
                internal_slice_as_string(bytes, byte_offset, length as usize)?;
            Ok((Some(decoded), end_offset))
        }
        Err(error) => Err(error),
    }
}

#[pyfunction]
pub fn read_compact_string_nullable<'py>(
    py: Python<'py>,
    buffered: InputBuffer,
    offset: usize,
) -> SizedResult<Option<Bound<'py, PyString>>> {
    let (value, size) = internal_read_compact_string_nullable(buffered.at(offset)?)?;
    Ok((value.map(|string| PyString::new(py, string)), size))
}

pub(crate) fn internal_read_int16_as_usize(bytes: &[u8]) -> SizedResult<Option<usize>> {
    const NULL_VALUE: i16 = -1;
    match internal_read_int16(bytes) {
        Ok((NULL_VALUE, offset)) => Ok((None, offset)),
        Ok((length, offset)) => match usize::try_from(length) {
            Ok(length) => Ok((Some(length), offset)),
            Err(_) => Err(kio_errors::NegativeByteLength::new_err(
                "Found negative byte length",
            )),
        },
        Err(error) => Err(error),
    }
}

pub(crate) fn internal_read_int32_as_usize(bytes: &[u8]) -> SizedResult<Option<usize>> {
    const NULL_VALUE: i32 = -1;
    match internal_read_int32(bytes) {
        Ok((NULL_VALUE, offset)) => Ok((None, offset)),
        Ok((length, offset)) => match usize::try_from(length) {
            Ok(length) => Ok((Some(length), offset)),
            Err(_) => Err(kio_errors::NegativeByteLength::new_err(
                "Found negative byte length",
            )),
        },
        Err(error) => Err(error),
    }
}

pub(crate) fn slice_legacy_bytes(bytes: &[u8], offset: usize, length: usize) -> SizedResult<&[u8]> {
    let byte_end = offset + length;
    if bytes.len() < byte_end {
        return error_buffer_exhausted();
    }
    Ok((&bytes[offset..byte_end], byte_end))
}

pub(crate) fn internal_read_legacy_bytes(bytes: &[u8]) -> SizedResult<&[u8]> {
    match internal_read_int32_as_usize(bytes) {
        Ok((Some(length), offset)) => slice_legacy_bytes(bytes, offset, length),
        Ok((None, _)) => Err(kio_errors::UnexpectedNull::new_err(
            "Unexpectedly read null where compact string/bytes was expected",
        )),
        Err(error) => Err(error),
    }
}

#[pyfunction]
pub fn read_legacy_bytes<'py>(
    py: Python<'py>,
    buffered: InputBuffer,
    offset: usize,
) -> SizedResult<Bound<'py, PyBytes>> {
    let (value, size) = internal_read_legacy_bytes(buffered.at(offset)?)?;
    Ok((PyBytes::new(py, value), size))
}

pub(crate) fn internal_read_nullable_legacy_bytes(bytes: &[u8]) -> SizedResult<Option<&[u8]>> {
    match internal_read_int32_as_usize(bytes) {
        Ok((None, offset)) => Ok((None, offset)),
        Ok((Some(length), offset)) => {
            let (sliced_bytes, offset) = slice_legacy_bytes(bytes, offset, length)?;
            Ok((Some(sliced_bytes), offset))
        }
        Err(error) => Err(error),
    }
}

#[pyfunction]
pub fn read_nullable_legacy_bytes<'py>(
    py: Python<'py>,
    buffered: InputBuffer,
    offset: usize,
) -> SizedResult<Option<Bound<'py, PyBytes>>> {
    let (value, size) = internal_read_nullable_legacy_bytes(buffered.at(offset)?)?;
    Ok((value.map(|bytes| PyBytes::new(py, bytes)), size))
}

pub(crate) fn internal_read_legacy_string(bytes: &[u8]) -> SizedResult<&str> {
    match internal_read_int16_as_usize(bytes) {
        Ok((Some(length), offset)) => internal_slice_as_string(bytes, offset, length + 1),
        Ok((None, _)) => Err(kio_errors::UnexpectedNull::new_err(
            "Unexpectedly read null where legacy string was expected",
        )),
        Err(error) => Err(error),
    }
}

#[pyfunction]
pub fn read_legacy_string<'py>(
    py: Python<'py>,
    buffered: InputBuffer,
    offset: usize,
) -> SizedResult<Bound<'py, PyString>> {
    let (value, size) = internal_read_legacy_string(buffered.at(offset)?)?;
    Ok((PyString::new(py, value), size))
}

pub(crate) fn internal_nullable_read_legacy_string(bytes: &[u8]) -> SizedResult<Option<&str>> {
    match internal_read_int16_as_usize(bytes) {
        Ok((Some(length), offset)) => {
            let (string, offset) = internal_slice_as_string(bytes, offset, length + 1)?;
            Ok((Some(string), offset))
        }
        Ok((None, offset)) => Ok((None, offset)),
        Err(error) => Err(error),
    }
}

#[pyfunction]
pub fn read_nullable_legacy_string<'py>(
    py: Python<'py>,
    buffered: InputBuffer,
    offset: usize,
) -> SizedResult<Option<Bound<'py, PyString>>> {
    let (value, size) = internal_nullable_read_legacy_string(buffered.at(offset)?)?;
    Ok((value.map(|string| PyString::new(py, string)), size))
}

#[pyfunction]
pub fn read_legacy_array_length(buffered: InputBuffer, offset: usize) -> SizedResult<i32> {
    internal_read_int32(buffered.at(offset)?)
}

pub(crate) fn internal_read_compact_array_length(bytes: &[u8]) -> SizedResult<Option<usize>> {
    match internal_read_unsigned_varint(bytes) {
        Ok((0, offset)) => Ok((None, offset)),
        // Kafka uses the array size plus 1.
        Ok((value, offset)) => Ok((Some(value as usize - 1), offset)),
        Err(error) => Err(error),
    }
}

#[pyfunction]
pub fn read_compact_array_length(
    buffered: InputBuffer,
    offset: usize,
) -> SizedResult<Option<usize>> {
    internal_read_compact_array_length(buffered.at(offset)?)
}

/// Reject array lengths that exceed the remaining bytes, as Kafka does. Array readers
/// size their allocation by the length before reading any elements, so this bounds it
/// by the size of the input.
pub(crate) fn bound_array_length(length: usize, remaining: &[u8]) -> PyResult<usize> {
    if length > remaining.len() {
        return Err(kio_errors::BufferUnderflow::new_err(format!(
            "Array length {length} exceeds the {} remaining bytes",
            remaining.len(),
        )));
    }
    Ok(length)
}

const UUID_BYTE_SIZE: usize = 16;

pub(crate) fn internal_read_uuid(bytes: &[u8]) -> PyResult<Option<&[u8]>> {
    const NULL_VALUE: u32 = 0;
    if bytes.len() < UUID_BYTE_SIZE {
        return error_buffer_exhausted();
    }
    let sliced = &bytes[..UUID_BYTE_SIZE];
    let byte_sum: u32 = sliced.iter().map(|&b| b as u32).sum();
    match byte_sum.cmp(&NULL_VALUE) {
        Ordering::Equal | Ordering::Less => Ok(None),
        Ordering::Greater => Ok(Some(sliced)),
    }
}

pub(crate) fn instantiate_uuid<'a>(
    py: Python<'a>,
    bytes: Option<&[u8]>,
) -> SizedResult<Option<Py<PyAny>>> {
    match bytes {
        Some(bytes) => {
            let wire_bytes: &[u8; UUID_BYTE_SIZE] = bytes
                .try_into()
                .map_err(|_| PyValueError::new_err("UUID wire value must be 16 bytes"))?;
            let uuid_value = uuid_from_bytes(py, wire_bytes)?;
            Ok((Some(uuid_value), UUID_BYTE_SIZE))
        }
        None => Ok((None, UUID_BYTE_SIZE)),
    }
}

#[pyfunction]
pub fn read_uuid(
    py: Python,
    buffered: InputBuffer,
    offset: usize,
) -> SizedResult<Option<Py<PyAny>>> {
    instantiate_uuid(py, internal_read_uuid(buffered.at(offset)?)?)
}

pub(crate) fn internal_read_error_code(bytes: &[u8]) -> SizedResult<i16> {
    internal_read_int16(bytes)
}

pub(crate) fn wrap_error_code_value(py: Python<'_>, int_value: i16) -> PyResult<Py<PyAny>> {
    py_imports::error_code::error_code_member(py, int_value)
}

#[pyfunction]
pub fn read_error_code(py: Python, buffered: InputBuffer, offset: usize) -> SizedResult<Py<PyAny>> {
    let (int_value, end_offset) = internal_read_error_code(buffered.at(offset)?)?;
    let error_code = wrap_error_code_value(py, int_value)?;
    Ok((error_code, end_offset))
}

pub(crate) fn instantiate_timedelta(py: Python<'_>, milliseconds: i64) -> PyResult<Py<PyAny>> {
    timedelta_from_milliseconds(py, milliseconds)
}

pub(crate) fn internal_read_timedelta_i32(bytes: &[u8]) -> SizedResult<i32> {
    internal_read_int32(bytes)
}

#[pyfunction]
pub fn read_timedelta_i32(
    py: Python,
    buffered: InputBuffer,
    offset: usize,
) -> SizedResult<Py<PyAny>> {
    let (int_value, end_offset) = internal_read_timedelta_i32(buffered.at(offset)?)?;
    let timedelta = instantiate_timedelta(py, i64::from(int_value))?;
    Ok((timedelta, end_offset))
}

pub(crate) fn internal_read_timedelta_i64(bytes: &[u8]) -> SizedResult<i64> {
    internal_read_int64(bytes)
}

#[pyfunction]
pub fn read_timedelta_i64(
    py: Python,
    buffered: InputBuffer,
    offset: usize,
) -> SizedResult<Py<PyAny>> {
    let (int_value, end_offset) = internal_read_timedelta_i64(buffered.at(offset)?)?;
    let timedelta = instantiate_timedelta(py, int_value)?;
    Ok((timedelta, end_offset))
}

/// Millisecond timestamp to a UTC [`datetime.datetime`] compatible with [`kio.static.primitive.TZAware`].
#[pyfunction]
pub fn tz_aware_from_i64(py: Python<'_>, timestamp_ms: i64) -> PyResult<Py<PyAny>> {
    datetime_from_timestamp_milliseconds(py, timestamp_ms)
}

const DATETIME_I64_NULL: &i64 = &-1;

pub(crate) fn internal_read_datetime_i64(bytes: &[u8]) -> SizedResult<i64> {
    let (timestamp_ms, offset) = internal_read_int64(bytes)?;
    match timestamp_ms.gt(DATETIME_I64_NULL) {
        true => Ok((timestamp_ms, offset)),
        false => Err(kio_errors::OutOfBoundValue::new_err(
            "Cannot parse negative timestamp",
        )),
    }
}

#[pyfunction]
pub fn read_datetime_i64(
    py: Python,
    buffered: InputBuffer,
    offset: usize,
) -> SizedResult<Py<PyAny>> {
    let (timestamp_ms, end_offset) = internal_read_datetime_i64(buffered.at(offset)?)?;
    let datetime = tz_aware_from_i64(py, timestamp_ms)?;
    Ok((datetime, end_offset))
}

pub(crate) fn internal_read_nullable_datetime_i64(bytes: &[u8]) -> SizedResult<Option<i64>> {
    let (timestamp_ms, offset) = internal_read_int64(bytes)?;
    match timestamp_ms.cmp(DATETIME_I64_NULL) {
        Ordering::Greater => Ok((Some(timestamp_ms), offset)),
        Ordering::Equal => Ok((None, offset)),
        Ordering::Less => Err(kio_errors::OutOfBoundValue::new_err(
            "Cannot parse negative timestamp",
        )),
    }
}

#[pyfunction]
pub fn read_nullable_datetime_i64(
    py: Python,
    buffered: InputBuffer,
    offset: usize,
) -> SizedResult<Option<Py<PyAny>>> {
    match internal_read_nullable_datetime_i64(buffered.at(offset)?)? {
        (Some(timestamp_ms), end_offset) => {
            Ok((Some(tz_aware_from_i64(py, timestamp_ms)?), end_offset))
        }
        (None, end_offset) => Ok((None, end_offset)),
    }
}

#[cfg(test)]
mod tests {
    use super::*;

    // ---------------------------------------------------------------------------
    // `zigzag_decode` is an internal function not exposed to Python, so it cannot
    // be tested from the Python suite.  All other reader behaviour is tested in
    // tests/serial/test_readers.py; do not add duplicate coverage here.
    // ---------------------------------------------------------------------------

    #[test]
    fn zigzag_decode_known_values() {
        // Zigzag maps non-negative integers to even encoded values and negative
        // integers to odd encoded values: 0→0, -1→1, 1→2, -2→3, 2→4.
        assert_eq!(zigzag_decode(0), 0);
        assert_eq!(zigzag_decode(1), -1);
        assert_eq!(zigzag_decode(2), 1);
        assert_eq!(zigzag_decode(3), -2);
        assert_eq!(zigzag_decode(4), 2);
        assert_eq!(zigzag_decode(u64::MAX), i64::MIN);
    }
}
