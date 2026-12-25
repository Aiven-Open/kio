use std::collections::HashMap;
use std::hash::{BuildHasherDefault, Hasher};

use pyo3::exceptions::{PyTypeError, PyValueError};
use pyo3::prelude::*;
use pyo3::sync::PyOnceLock;
use pyo3::types::PyIterator;

use super::import_attr;

static ERROR_CODE_CLASS_CACHE: PyOnceLock<Py<PyAny>> = PyOnceLock::new();
static ERROR_CODES_CACHE: PyOnceLock<ErrorCodes> = PyOnceLock::new();

/// Hashes an integer by multiplying it with an odd constant, then folding the high bits
/// of the product into the low bits, which pick its bucket. The keys here are error
/// codes and the addresses of their members, which no attacker chooses, so they don't
/// need the resistance to crafted collisions that the default SipHash pays for.
#[derive(Default)]
struct IntegerHasher(u64);

impl Hasher for IntegerHasher {
    fn write(&mut self, bytes: &[u8]) {
        for byte in bytes {
            self.write_u64(u64::from(*byte));
        }
    }

    fn write_u64(&mut self, value: u64) {
        self.0 = (self.0 ^ value).wrapping_mul(0x9e37_79b9_7f4a_7c15);
    }

    fn write_i16(&mut self, value: i16) {
        self.write_u64(value as u64);
    }

    fn write_usize(&mut self, value: usize) {
        self.write_u64(value as u64);
    }

    fn finish(&self) -> u64 {
        self.0 ^ (self.0 >> 32)
    }
}

type IntegerMap<Key, Value> = HashMap<Key, Value, BuildHasherDefault<IntegerHasher>>;

/// The members of `ErrorCode` by value, and their values by the address of each
/// member, which stays valid since `members` holds a reference to it.
struct ErrorCodes {
    members: IntegerMap<i16, Py<PyAny>>,
    values: IntegerMap<usize, i16>,
}

fn error_code_class(py: Python<'_>) -> PyResult<Py<PyAny>> {
    Ok(ERROR_CODE_CLASS_CACHE
        .get_or_try_init(py, || import_attr(py, "kio.schema.errors", "ErrorCode"))?
        .clone_ref(py))
}

fn build_error_codes(py: Python<'_>) -> PyResult<ErrorCodes> {
    let cls = error_code_class(py)?;
    let cls = cls.bind(py);
    let mut members = IntegerMap::default();
    let mut values = IntegerMap::default();
    for member in PyIterator::from_object(cls)? {
        let member = member?;
        let value: i16 = member.getattr("value")?.extract()?;
        values.insert(member.as_ptr() as usize, value);
        members.insert(value, member.unbind());
    }
    Ok(ErrorCodes { members, values })
}

fn error_codes(py: Python<'_>) -> PyResult<&'static ErrorCodes> {
    ERROR_CODES_CACHE.get_or_try_init(py, || build_error_codes(py))
}

pub(crate) fn error_code_member(py: Python<'_>, value: i16) -> PyResult<Py<PyAny>> {
    error_codes(py)?
        .members
        .get(&value)
        .map(|member| member.clone_ref(py))
        .ok_or_else(|| PyValueError::new_err(format!("{value} is not a valid ErrorCode")))
}

#[cold]
fn error_not_an_error_code(value: &Bound<'_, PyAny>) -> PyErr {
    PyTypeError::new_err(format!("{value:?} is not an ErrorCode"))
}

pub(crate) fn error_code_value(error_code: &Bound<'_, PyAny>) -> PyResult<i16> {
    error_codes(error_code.py())?
        .values
        .get(&(error_code.as_ptr() as usize))
        .copied()
        .ok_or_else(|| error_not_an_error_code(error_code))
}
