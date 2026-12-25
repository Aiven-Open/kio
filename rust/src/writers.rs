//! Encode the protocol's primitive types, the counterparts of the readers in
//! `readers.rs`. The `internal_write_*` functions convert a Python value to its wire
//! format and encode it. Each `#[pyfunction]` encodes its value in full before it
//! passes the bytes to the buffer's `write` in one call, so a value that can't be
//! written leaves the buffer untouched.

use pyo3::exceptions::{PyOverflowError, PyTypeError};
use pyo3::intern;
use pyo3::prelude::*;
use pyo3::types::{PyBytes, PyDelta, PyString};

use crate::datetime::{timedelta_milliseconds, timestamp_milliseconds};
use crate::encoder::{
    Boolean, Bounded, CompactBytes, CompactLength, Encoder, Float64, Int8, Int16, Int32, Int64,
    LegacyBytes, LegacyString, SignedVarint, SignedVarlong, UInt8, UInt16, UInt32, UInt64,
    UnsignedVarint, UnsignedVarlong, Uuid, error_out_of_bound, narrow,
};
use crate::py_imports::error_code::error_code_value;
use crate::readers::kio_errors;
use crate::uuid::uuid_class;

#[cold]
fn extract_wide_integer<T: Bounded + TryFrom<i128>>(value: &Bound<'_, PyAny>) -> PyResult<T> {
    match value.extract::<i128>() {
        Ok(integer) => narrow(integer),
        Err(error) if error.is_instance_of::<PyOverflowError>(value.py()) => {
            Err(error_out_of_bound::<T>(value))
        }
        Err(error) => Err(error),
    }
}

pub(crate) fn extract_integer<T: Bounded + TryFrom<i64> + TryFrom<i128>>(
    value: &Bound<'_, PyAny>,
) -> PyResult<T> {
    match value.extract::<i64>() {
        Ok(integer) => narrow(integer),
        Err(error) if error.is_instance_of::<PyOverflowError>(value.py()) => {
            extract_wide_integer(value)
        }
        Err(error) => Err(error),
    }
}

fn error_unexpected_none() -> PyErr {
    PyTypeError::new_err("Unexpectedly received None value")
}

/// Encode a value with `write`, then pass the bytes to `buffer.write` in one call.
pub(crate) fn write_encoded(
    buffer: &Bound<'_, PyAny>,
    write: impl FnOnce(&mut Encoder) -> PyResult<()>,
) -> PyResult<()> {
    let py = buffer.py();
    let mut encoder = Encoder::new();
    write(&mut encoder)?;
    buffer.call_method1(
        intern!(py, "write"),
        (PyBytes::new(py, encoder.as_bytes()),),
    )?;
    Ok(())
}

pub(crate) fn internal_write_boolean(
    encoder: &mut Encoder,
    value: &Bound<'_, PyAny>,
) -> PyResult<()> {
    encoder.write(Boolean(value.is_truthy()?));
    Ok(())
}

#[pyfunction]
pub fn write_boolean(buffer: &Bound<'_, PyAny>, value: &Bound<'_, PyAny>) -> PyResult<()> {
    write_encoded(buffer, |encoder| internal_write_boolean(encoder, value))
}

pub(crate) fn internal_write_int8(encoder: &mut Encoder, value: &Bound<'_, PyAny>) -> PyResult<()> {
    encoder.write(Int8(extract_integer(value)?));
    Ok(())
}

#[pyfunction]
pub fn write_int8(buffer: &Bound<'_, PyAny>, value: &Bound<'_, PyAny>) -> PyResult<()> {
    write_encoded(buffer, |encoder| internal_write_int8(encoder, value))
}

pub(crate) fn internal_write_int16(
    encoder: &mut Encoder,
    value: &Bound<'_, PyAny>,
) -> PyResult<()> {
    encoder.write(Int16(extract_integer(value)?));
    Ok(())
}

#[pyfunction]
pub fn write_int16(buffer: &Bound<'_, PyAny>, value: &Bound<'_, PyAny>) -> PyResult<()> {
    write_encoded(buffer, |encoder| internal_write_int16(encoder, value))
}

pub(crate) fn internal_write_int32(
    encoder: &mut Encoder,
    value: &Bound<'_, PyAny>,
) -> PyResult<()> {
    encoder.write(Int32(extract_integer(value)?));
    Ok(())
}

#[pyfunction]
pub fn write_int32(buffer: &Bound<'_, PyAny>, value: &Bound<'_, PyAny>) -> PyResult<()> {
    write_encoded(buffer, |encoder| internal_write_int32(encoder, value))
}

pub(crate) fn internal_write_int64(
    encoder: &mut Encoder,
    value: &Bound<'_, PyAny>,
) -> PyResult<()> {
    encoder.write(Int64(extract_integer(value)?));
    Ok(())
}

#[pyfunction]
pub fn write_int64(buffer: &Bound<'_, PyAny>, value: &Bound<'_, PyAny>) -> PyResult<()> {
    write_encoded(buffer, |encoder| internal_write_int64(encoder, value))
}

pub(crate) fn internal_write_uint8(
    encoder: &mut Encoder,
    value: &Bound<'_, PyAny>,
) -> PyResult<()> {
    encoder.write(UInt8(extract_integer(value)?));
    Ok(())
}

#[pyfunction]
pub fn write_uint8(buffer: &Bound<'_, PyAny>, value: &Bound<'_, PyAny>) -> PyResult<()> {
    write_encoded(buffer, |encoder| internal_write_uint8(encoder, value))
}

pub(crate) fn internal_write_uint16(
    encoder: &mut Encoder,
    value: &Bound<'_, PyAny>,
) -> PyResult<()> {
    encoder.write(UInt16(extract_integer(value)?));
    Ok(())
}

#[pyfunction]
pub fn write_uint16(buffer: &Bound<'_, PyAny>, value: &Bound<'_, PyAny>) -> PyResult<()> {
    write_encoded(buffer, |encoder| internal_write_uint16(encoder, value))
}

pub(crate) fn internal_write_uint32(
    encoder: &mut Encoder,
    value: &Bound<'_, PyAny>,
) -> PyResult<()> {
    encoder.write(UInt32(extract_integer(value)?));
    Ok(())
}

#[pyfunction]
pub fn write_uint32(buffer: &Bound<'_, PyAny>, value: &Bound<'_, PyAny>) -> PyResult<()> {
    write_encoded(buffer, |encoder| internal_write_uint32(encoder, value))
}

pub(crate) fn internal_write_uint64(
    encoder: &mut Encoder,
    value: &Bound<'_, PyAny>,
) -> PyResult<()> {
    encoder.write(UInt64(extract_integer(value)?));
    Ok(())
}

#[pyfunction]
pub fn write_uint64(buffer: &Bound<'_, PyAny>, value: &Bound<'_, PyAny>) -> PyResult<()> {
    write_encoded(buffer, |encoder| internal_write_uint64(encoder, value))
}

fn internal_write_unsigned_varint(encoder: &mut Encoder, value: &Bound<'_, PyAny>) -> PyResult<()> {
    encoder.write(UnsignedVarint(extract_integer(value)?));
    Ok(())
}

#[pyfunction]
pub fn write_unsigned_varint(buffer: &Bound<'_, PyAny>, value: &Bound<'_, PyAny>) -> PyResult<()> {
    write_encoded(buffer, |encoder| {
        internal_write_unsigned_varint(encoder, value)
    })
}

fn internal_write_unsigned_varlong(
    encoder: &mut Encoder,
    value: &Bound<'_, PyAny>,
) -> PyResult<()> {
    encoder.write(UnsignedVarlong(extract_integer(value)?));
    Ok(())
}

#[pyfunction]
pub fn write_unsigned_varlong(buffer: &Bound<'_, PyAny>, value: &Bound<'_, PyAny>) -> PyResult<()> {
    write_encoded(buffer, |encoder| {
        internal_write_unsigned_varlong(encoder, value)
    })
}

fn internal_write_signed_varint(encoder: &mut Encoder, value: &Bound<'_, PyAny>) -> PyResult<()> {
    encoder.write(SignedVarint(extract_integer(value)?));
    Ok(())
}

#[pyfunction]
pub fn write_signed_varint(buffer: &Bound<'_, PyAny>, value: &Bound<'_, PyAny>) -> PyResult<()> {
    write_encoded(buffer, |encoder| {
        internal_write_signed_varint(encoder, value)
    })
}

fn internal_write_signed_varlong(encoder: &mut Encoder, value: &Bound<'_, PyAny>) -> PyResult<()> {
    encoder.write(SignedVarlong(extract_integer(value)?));
    Ok(())
}

#[pyfunction]
pub fn write_signed_varlong(buffer: &Bound<'_, PyAny>, value: &Bound<'_, PyAny>) -> PyResult<()> {
    write_encoded(buffer, |encoder| {
        internal_write_signed_varlong(encoder, value)
    })
}

pub(crate) fn internal_write_float64(
    encoder: &mut Encoder,
    value: &Bound<'_, PyAny>,
) -> PyResult<()> {
    encoder.write(Float64(value.extract()?));
    Ok(())
}

#[pyfunction]
pub fn write_float64(buffer: &Bound<'_, PyAny>, value: &Bound<'_, PyAny>) -> PyResult<()> {
    write_encoded(buffer, |encoder| internal_write_float64(encoder, value))
}

fn extract_string<'value>(value: &'value Bound<'_, PyAny>) -> PyResult<&'value [u8]> {
    Ok(value.cast::<PyString>()?.to_str()?.as_bytes())
}

/// The compact string writers also write `bytes` and `records` fields, so they take
/// `bytes` as well as `str`.
fn extract_compact_string<'value>(value: &'value Bound<'_, PyAny>) -> PyResult<&'value [u8]> {
    match value.cast::<PyBytes>() {
        Ok(bytes) => Ok(bytes.as_bytes()),
        Err(_) => extract_string(value),
    }
}

pub(crate) fn internal_write_nullable_compact_string(
    encoder: &mut Encoder,
    value: &Bound<'_, PyAny>,
) -> PyResult<()> {
    let bytes = if value.is_none() {
        None
    } else {
        Some(extract_compact_string(value)?)
    };
    encoder.write(CompactBytes::new(bytes)?);
    Ok(())
}

#[pyfunction]
pub fn write_nullable_compact_string(
    buffer: &Bound<'_, PyAny>,
    value: &Bound<'_, PyAny>,
) -> PyResult<()> {
    write_encoded(buffer, |encoder| {
        internal_write_nullable_compact_string(encoder, value)
    })
}

pub(crate) fn internal_write_compact_string(
    encoder: &mut Encoder,
    value: &Bound<'_, PyAny>,
) -> PyResult<()> {
    if value.is_none() {
        return Err(error_unexpected_none());
    }
    internal_write_nullable_compact_string(encoder, value)
}

#[pyfunction]
pub fn write_compact_string(buffer: &Bound<'_, PyAny>, value: &Bound<'_, PyAny>) -> PyResult<()> {
    write_encoded(buffer, |encoder| {
        internal_write_compact_string(encoder, value)
    })
}

pub(crate) fn internal_write_nullable_legacy_string(
    encoder: &mut Encoder,
    value: &Bound<'_, PyAny>,
) -> PyResult<()> {
    let bytes = if value.is_none() {
        None
    } else {
        Some(extract_string(value)?)
    };
    encoder.write(LegacyString::new(bytes)?);
    Ok(())
}

#[pyfunction]
pub fn write_nullable_legacy_string(
    buffer: &Bound<'_, PyAny>,
    value: &Bound<'_, PyAny>,
) -> PyResult<()> {
    write_encoded(buffer, |encoder| {
        internal_write_nullable_legacy_string(encoder, value)
    })
}

pub(crate) fn internal_write_nullable_legacy_bytes(
    encoder: &mut Encoder,
    value: &Bound<'_, PyAny>,
) -> PyResult<()> {
    let bytes = if value.is_none() {
        None
    } else {
        Some(value.cast::<PyBytes>()?.as_bytes())
    };
    encoder.write(LegacyBytes::new(bytes)?);
    Ok(())
}

#[pyfunction]
pub fn write_nullable_legacy_bytes(
    buffer: &Bound<'_, PyAny>,
    value: &Bound<'_, PyAny>,
) -> PyResult<()> {
    write_encoded(buffer, |encoder| {
        internal_write_nullable_legacy_bytes(encoder, value)
    })
}

pub(crate) fn internal_write_legacy_string(
    encoder: &mut Encoder,
    value: &Bound<'_, PyAny>,
) -> PyResult<()> {
    if value.is_none() {
        return Err(error_unexpected_none());
    }
    internal_write_nullable_legacy_string(encoder, value)
}

#[pyfunction]
pub fn write_legacy_string(buffer: &Bound<'_, PyAny>, value: &Bound<'_, PyAny>) -> PyResult<()> {
    write_encoded(buffer, |encoder| {
        internal_write_legacy_string(encoder, value)
    })
}

pub(crate) fn internal_write_legacy_bytes(
    encoder: &mut Encoder,
    value: &Bound<'_, PyAny>,
) -> PyResult<()> {
    if value.is_none() {
        return Err(error_unexpected_none());
    }
    internal_write_nullable_legacy_bytes(encoder, value)
}

#[pyfunction]
pub fn write_legacy_bytes(buffer: &Bound<'_, PyAny>, value: &Bound<'_, PyAny>) -> PyResult<()> {
    write_encoded(buffer, |encoder| {
        internal_write_legacy_bytes(encoder, value)
    })
}

#[pyfunction]
pub fn write_empty_tagged_fields(buffer: &Bound<'_, PyAny>) -> PyResult<()> {
    write_encoded(buffer, |encoder| {
        encoder.write(UnsignedVarint(0));
        Ok(())
    })
}

#[pyfunction]
pub fn write_legacy_array_length(
    buffer: &Bound<'_, PyAny>,
    value: &Bound<'_, PyAny>,
) -> PyResult<()> {
    write_encoded(buffer, |encoder| internal_write_int32(encoder, value))
}

#[pyfunction]
pub fn write_compact_array_length(
    buffer: &Bound<'_, PyAny>,
    value: &Bound<'_, PyAny>,
) -> PyResult<()> {
    write_encoded(buffer, |encoder| {
        let length = if value.is_none() {
            CompactLength::NULL
        } else {
            CompactLength::new(extract_integer::<u32>(value)? as usize)?
        };
        encoder.write(length);
        Ok(())
    })
}

pub(crate) fn internal_write_uuid(encoder: &mut Encoder, value: &Bound<'_, PyAny>) -> PyResult<()> {
    let integer: u128 = if value.is_none() {
        0
    } else {
        uuid_class(value.py())?.int.get(value)?.extract()?
    };
    encoder.write(Uuid(integer));
    Ok(())
}

#[pyfunction]
pub fn write_uuid(buffer: &Bound<'_, PyAny>, value: &Bound<'_, PyAny>) -> PyResult<()> {
    write_encoded(buffer, |encoder| internal_write_uuid(encoder, value))
}

pub(crate) fn internal_write_error_code(
    encoder: &mut Encoder,
    error_code: &Bound<'_, PyAny>,
) -> PyResult<()> {
    encoder.write(Int16(error_code_value(error_code)?));
    Ok(())
}

#[pyfunction]
pub fn write_error_code(buffer: &Bound<'_, PyAny>, error_code: &Bound<'_, PyAny>) -> PyResult<()> {
    write_encoded(buffer, |encoder| {
        internal_write_error_code(encoder, error_code)
    })
}

pub(crate) fn internal_write_timedelta_i32(
    encoder: &mut Encoder,
    value: &Bound<'_, PyAny>,
) -> PyResult<()> {
    encoder.write(Int32(narrow(timedelta_milliseconds(
        value.cast::<PyDelta>()?,
    ))?));
    Ok(())
}

#[pyfunction]
pub fn write_timedelta_i32(buffer: &Bound<'_, PyAny>, value: &Bound<'_, PyAny>) -> PyResult<()> {
    write_encoded(buffer, |encoder| {
        internal_write_timedelta_i32(encoder, value)
    })
}

pub(crate) fn internal_write_timedelta_i64(
    encoder: &mut Encoder,
    value: &Bound<'_, PyAny>,
) -> PyResult<()> {
    encoder.write(Int64(timedelta_milliseconds(value.cast::<PyDelta>()?)));
    Ok(())
}

#[pyfunction]
pub fn write_timedelta_i64(buffer: &Bound<'_, PyAny>, value: &Bound<'_, PyAny>) -> PyResult<()> {
    write_encoded(buffer, |encoder| {
        internal_write_timedelta_i64(encoder, value)
    })
}

pub(crate) fn internal_write_datetime_i64(
    encoder: &mut Encoder,
    value: &Bound<'_, PyAny>,
) -> PyResult<()> {
    let timestamp = timestamp_milliseconds(value)?;
    if timestamp < 0 {
        return Err(kio_errors::OutOfBoundValue::new_err(
            "Cannot write negative timestamp",
        ));
    }
    encoder.write(Int64(timestamp));
    Ok(())
}

#[pyfunction]
pub fn write_datetime_i64(buffer: &Bound<'_, PyAny>, value: &Bound<'_, PyAny>) -> PyResult<()> {
    write_encoded(buffer, |encoder| {
        internal_write_datetime_i64(encoder, value)
    })
}

pub(crate) fn internal_write_nullable_datetime_i64(
    encoder: &mut Encoder,
    value: &Bound<'_, PyAny>,
) -> PyResult<()> {
    if value.is_none() {
        encoder.write(Int64(-1));
        return Ok(());
    }
    internal_write_datetime_i64(encoder, value)
}

#[pyfunction]
pub fn write_nullable_datetime_i64(
    buffer: &Bound<'_, PyAny>,
    value: &Bound<'_, PyAny>,
) -> PyResult<()> {
    write_encoded(buffer, |encoder| {
        internal_write_nullable_datetime_i64(encoder, value)
    })
}
