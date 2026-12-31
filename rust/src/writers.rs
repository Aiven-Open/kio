//! Encode the protocol's primitive types, the counterparts of the readers in
//! `readers.rs`.

use std::fmt::Display;

use pyo3::prelude::*;

use crate::readers::kio_errors;

/// Narrow `value` to the integer type of the field it's written to, raising
/// `OutOfBoundValue` for a value outside that type's range, as the Python writers do.
pub(crate) fn narrow<T: TryFrom<V>, V: Copy + Display>(value: V) -> PyResult<T> {
    T::try_from(value).map_err(|_| {
        kio_errors::OutOfBoundValue::new_err(format!(
            "Value {value} is outside the range of {}",
            std::any::type_name::<T>()
        ))
    })
}

pub(crate) fn extract_integer<T: TryFrom<i128>>(value: &Bound<'_, PyAny>) -> PyResult<T> {
    narrow(value.extract::<i128>()?)
}

pub(crate) fn write_int8(output: &mut Vec<u8>, value: i8) {
    output.extend_from_slice(&value.to_be_bytes());
}

pub(crate) fn write_int16(output: &mut Vec<u8>, value: i16) {
    output.extend_from_slice(&value.to_be_bytes());
}

pub(crate) fn write_int32(output: &mut Vec<u8>, value: i32) {
    output.extend_from_slice(&value.to_be_bytes());
}

pub(crate) fn write_int64(output: &mut Vec<u8>, value: i64) {
    output.extend_from_slice(&value.to_be_bytes());
}

pub(crate) fn write_uint32(output: &mut Vec<u8>, value: u32) {
    output.extend_from_slice(&value.to_be_bytes());
}

fn write_unsigned_varlong(output: &mut Vec<u8>, value: u64) {
    let mut remaining = value;
    while remaining >= 0x80 {
        output.push(remaining as u8 | 0x80);
        remaining >>= 7;
    }
    output.push(remaining as u8);
}

pub(crate) fn write_signed_varint(output: &mut Vec<u8>, value: i32) {
    write_unsigned_varlong(output, u64::from(((value << 1) ^ (value >> 31)) as u32));
}

pub(crate) fn write_signed_varlong(output: &mut Vec<u8>, value: i64) {
    write_unsigned_varlong(output, ((value << 1) ^ (value >> 63)) as u64);
}
