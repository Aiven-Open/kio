//! Encode values in the protocol's wire formats, the counterpart of `Cursor`. Each
//! format is a type that implements `Encode`, since the Rust type of a value doesn't
//! settle its format: an `i32` may be written as an `Int32` or as a `SignedVarint`. An
//! `Encoder` only takes values through `Encode`, so each of its bytes belongs to a
//! value of a named format.

use std::fmt::Display;

use pyo3::prelude::*;

use crate::readers::kio_errors;

/// An integer type whose range `OutOfBoundValue` reports.
pub(crate) trait Bounded: Display {
    const MIN: Self;
    const MAX: Self;
}

macro_rules! impl_bounded {
    ($($integer:ty),*) => {
        $(impl Bounded for $integer {
            const MIN: Self = <$integer>::MIN;
            const MAX: Self = <$integer>::MAX;
        })*
    };
}

impl_bounded!(i8, i16, i32, i64, u8, u16, u32, u64);

#[cold]
pub(crate) fn error_out_of_bound<T: Bounded>(value: impl Display) -> PyErr {
    kio_errors::OutOfBoundValue::new_err(format!(
        "Value {value} is outside the range of {} ({} to {})",
        std::any::type_name::<T>(),
        T::MIN,
        T::MAX,
    ))
}

/// Narrow `value` to the integer type of the field it's written to, raising
/// `OutOfBoundValue` for a value outside that type's range.
pub(crate) fn narrow<T: Bounded + TryFrom<V>, V: Copy + Display>(value: V) -> PyResult<T> {
    T::try_from(value).map_err(|_| error_out_of_bound::<T>(value))
}

/// Appends values to a byte sequence, in the formats that their types name.
pub(crate) struct Encoder {
    bytes: Vec<u8>,
}

impl Encoder {
    pub(crate) fn new() -> Self {
        Self { bytes: Vec::new() }
    }

    /// The number of bytes encoded so far.
    pub(crate) fn len(&self) -> usize {
        self.bytes.len()
    }

    pub(crate) fn as_bytes(&self) -> &[u8] {
        &self.bytes
    }

    #[inline(always)]
    pub(crate) fn write(&mut self, value: impl Encode) {
        value.encode(self);
    }

    /// Append the bytes of `other`, such as a value that its length must precede.
    pub(crate) fn append(&mut self, other: &Encoder) {
        self.bytes.extend_from_slice(&other.bytes);
    }
}

/// Implementations are marked `#[inline(always)]`, as is `Encoder::write`, since LLVM
/// otherwise leaves some of the nested calls between them out of line.
pub(crate) trait Encode {
    fn encode(&self, encoder: &mut Encoder);
}

impl<Value: Encode> Encode for &Value {
    #[inline(always)]
    fn encode(&self, encoder: &mut Encoder) {
        Value::encode(self, encoder);
    }
}

macro_rules! fixed_width {
    ($($format:ident($value:ty)),* $(,)?) => {
        $(
            pub(crate) struct $format(pub(crate) $value);

            impl Encode for $format {
                #[inline(always)]
                fn encode(&self, encoder: &mut Encoder) {
                    encoder.bytes.extend_from_slice(&self.0.to_be_bytes());
                }
            }
        )*
    };
}

fixed_width!(
    Int8(i8),
    Int16(i16),
    Int32(i32),
    Int64(i64),
    UInt8(u8),
    UInt16(u16),
    UInt32(u32),
    UInt64(u64),
    Float64(f64),
    Uuid(u128),
);

pub(crate) struct Boolean(pub(crate) bool);

impl Encode for Boolean {
    #[inline(always)]
    fn encode(&self, encoder: &mut Encoder) {
        encoder.bytes.push(u8::from(self.0));
    }
}

pub(crate) struct UnsignedVarlong(pub(crate) u64);

impl Encode for UnsignedVarlong {
    #[inline(always)]
    fn encode(&self, encoder: &mut Encoder) {
        let mut remaining = self.0;
        while remaining >= 0x80 {
            encoder.bytes.push(remaining as u8 | 0x80);
            remaining >>= 7;
        }
        encoder.bytes.push(remaining as u8);
    }
}

pub(crate) struct UnsignedVarint(pub(crate) u32);

impl Encode for UnsignedVarint {
    #[inline(always)]
    fn encode(&self, encoder: &mut Encoder) {
        encoder.write(UnsignedVarlong(u64::from(self.0)));
    }
}

pub(crate) struct SignedVarint(pub(crate) i32);

impl Encode for SignedVarint {
    #[inline(always)]
    fn encode(&self, encoder: &mut Encoder) {
        let value = self.0;
        encoder.write(UnsignedVarint(((value << 1) ^ (value >> 31)) as u32));
    }
}

pub(crate) struct SignedVarlong(pub(crate) i64);

impl Encode for SignedVarlong {
    #[inline(always)]
    fn encode(&self, encoder: &mut Encoder) {
        let value = self.0;
        encoder.write(UnsignedVarlong(((value << 1) ^ (value >> 63)) as u64));
    }
}

/// The marker that precedes a nullable entity, as KIP-893 specifies.
pub(crate) enum NullMarker {
    Null,
    Present,
}

impl Encode for NullMarker {
    #[inline(always)]
    fn encode(&self, encoder: &mut Encoder) {
        let marker = match self {
            Self::Null => -1,
            Self::Present => 1,
        };
        encoder.write(Int8(marker));
    }
}

/// The length of a compact array, string or bytes value, or null. Kafka encodes the
/// length plus 1, such that null can be encoded as 0.
pub(crate) struct CompactLength(UnsignedVarint);

impl CompactLength {
    pub(crate) const NULL: Self = Self(UnsignedVarint(0));

    pub(crate) fn new(length: usize) -> PyResult<Self> {
        Ok(Self(UnsignedVarint(narrow(length + 1)?)))
    }
}

impl Encode for CompactLength {
    #[inline(always)]
    fn encode(&self, encoder: &mut Encoder) {
        encoder.write(&self.0);
    }
}

/// The length of a legacy array, or -1 for null.
pub(crate) struct LegacyArrayLength(Int32);

impl LegacyArrayLength {
    pub(crate) const NULL: Self = Self(Int32(-1));

    pub(crate) fn new(length: usize) -> PyResult<Self> {
        let encoded = i32::try_from(length).map_err(|_| {
            kio_errors::OutOfBoundValue::new_err(format!(
                "Sequence is too long for legacy array format ({length} > {})",
                i32::MAX,
            ))
        })?;
        Ok(Self(Int32(encoded)))
    }
}

impl Encode for LegacyArrayLength {
    #[inline(always)]
    fn encode(&self, encoder: &mut Encoder) {
        encoder.write(&self.0);
    }
}

/// A string or bytes value preceded by its length, which `Length` encodes, or a null
/// value, which only has a length.
pub(crate) struct LengthPrefixed<'bytes, Length> {
    length: Length,
    bytes: &'bytes [u8],
}

impl<Length: Encode> Encode for LengthPrefixed<'_, Length> {
    #[inline(always)]
    fn encode(&self, encoder: &mut Encoder) {
        encoder.write(&self.length);
        encoder.bytes.extend_from_slice(self.bytes);
    }
}

/// Compact bytes, and compact strings, which share their format.
pub(crate) type CompactBytes<'bytes> = LengthPrefixed<'bytes, CompactLength>;

impl<'bytes> CompactBytes<'bytes> {
    pub(crate) fn new(bytes: Option<&'bytes [u8]>) -> PyResult<Self> {
        let length = match bytes {
            None => CompactLength::NULL,
            Some(bytes) => CompactLength::new(bytes.len())?,
        };
        Ok(Self {
            length,
            bytes: bytes.unwrap_or_default(),
        })
    }
}

pub(crate) type LegacyString<'bytes> = LengthPrefixed<'bytes, Int16>;

impl<'bytes> LegacyString<'bytes> {
    pub(crate) fn new(bytes: Option<&'bytes [u8]>) -> PyResult<Self> {
        let length = match bytes {
            None => -1,
            Some(bytes) => i16::try_from(bytes.len()).map_err(|_| {
                kio_errors::OutOfBoundValue::new_err(format!(
                    "String is too long for legacy string format ({} > {})",
                    bytes.len(),
                    i16::MAX,
                ))
            })?,
        };
        Ok(Self {
            length: Int16(length),
            bytes: bytes.unwrap_or_default(),
        })
    }
}

pub(crate) type LegacyBytes<'bytes> = LengthPrefixed<'bytes, Int32>;

impl<'bytes> LegacyBytes<'bytes> {
    pub(crate) fn new(bytes: Option<&'bytes [u8]>) -> PyResult<Self> {
        let length = match bytes {
            None => -1,
            Some(bytes) => i32::try_from(bytes.len()).map_err(|_| {
                kio_errors::OutOfBoundValue::new_err(format!(
                    "Bytes are too long for legacy bytes format ({} > {})",
                    bytes.len(),
                    i32::MAX,
                ))
            })?,
        };
        Ok(Self {
            length: Int32(length),
            bytes: bytes.unwrap_or_default(),
        })
    }
}

/// The format of the keys and values of records and their headers.
pub(crate) type SignedCompactBytes<'bytes> = LengthPrefixed<'bytes, SignedVarint>;

impl<'bytes> SignedCompactBytes<'bytes> {
    pub(crate) fn new(bytes: Option<&'bytes [u8]>) -> PyResult<Self> {
        let length = match bytes {
            None => -1,
            Some(bytes) => narrow(bytes.len())?,
        };
        Ok(Self {
            length: SignedVarint(length),
            bytes: bytes.unwrap_or_default(),
        })
    }
}
