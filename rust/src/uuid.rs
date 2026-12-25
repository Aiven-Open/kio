//! Construct `uuid.UUID` from 16-byte wire values without running Python code.

use pyo3::prelude::*;
use pyo3::sync::PyOnceLock;
use pyo3::types::{PyModule, PyType};

use crate::instance::{self, Attribute};

pub(crate) struct UuidClass {
    class: Py<PyType>,
    pub(crate) int: Attribute,
    is_safe: Attribute,
    /// `SafeUUID.unknown`, which `uuid.UUID` assigns to `is_safe` by default.
    unknown_safety: Py<PyAny>,
}

static UUID_CLASS: PyOnceLock<UuidClass> = PyOnceLock::new();

pub(crate) fn uuid_class(py: Python<'_>) -> PyResult<&UuidClass> {
    UUID_CLASS.get_or_try_init(py, || {
        let module = PyModule::import(py, "uuid")?;
        let class = module.getattr("UUID")?.cast_into::<PyType>()?;
        let safety = module.getattr("SafeUUID")?;
        Ok(UuidClass {
            int: Attribute::new(&class, "int")?,
            is_safe: Attribute::new(&class, "is_safe")?,
            class: class.unbind(),
            unknown_safety: safety.getattr("unknown")?.unbind(),
        })
    })
}

/// Build a UUID as `UUID._from_int` does. Calling `uuid.UUID` would run Python code,
/// and with it any pending garbage collection, in the middle of parsing a message.
pub(crate) fn uuid_from_bytes(py: Python<'_>, bytes: &[u8; 16]) -> PyResult<Py<PyAny>> {
    let uuid_class = uuid_class(py)?;
    let uuid = instance::allocate(uuid_class.class.bind(py))?;
    // Like a frozen dataclass without a __dict__, a UUID raises on attribute writes.
    instance::untrack(&uuid);
    let int = u128::from_be_bytes(*bytes).into_pyobject(py)?;
    uuid_class.int.set(&uuid, int.as_any())?;
    uuid_class
        .is_safe
        .set(&uuid, uuid_class.unknown_safety.bind(py))?;
    Ok(uuid.unbind())
}

#[cfg(test)]
mod tests {
    use super::*;
    use pyo3::types::{PyBytes, PyDict};
    use std::ffi::CString;

    fn with_python<F>(f: F)
    where
        F: for<'py> FnOnce(Python<'py>),
    {
        Python::initialize();
        Python::attach(f);
    }

    fn assert_eq_uuid_from_bytes(py: Python<'_>, parsed: &Bound<'_, PyAny>, bytes: [u8; 16]) {
        let code = CString::new(
            "import gc, uuid\n\
             expected = uuid.UUID(bytes=wire_bytes)\n\
             assert type(parsed) is uuid.UUID\n\
             assert parsed == expected\n\
             assert parsed.is_safe is expected.is_safe\n\
             assert not gc.is_tracked(parsed)\n",
        )
        .expect("test code should not contain nul bytes");
        let locals = PyDict::new(py);
        locals.set_item("parsed", parsed).expect("locals setup");
        locals
            .set_item("wire_bytes", PyBytes::new(py, &bytes))
            .expect("locals setup");
        py.run(code.as_c_str(), None, Some(&locals))
            .expect("uuid should match Python UUID(bytes=...) constructor");
    }

    #[test]
    fn uuid_from_bytes_matches_python() {
        with_python(|py| {
            for bytes in [
                [0u8; 16],
                *b"\x12\x34\x56\x78\x12\x34\x56\x78\x12\x34\x56\x78\x12\x34\x56\x78",
                *b"\xff\xee\xdd\xcc\xbb\xaa\x99\x88\x77\x66\x55\x44\x33\x22\x11\x00",
            ] {
                let parsed = uuid_from_bytes(py, &bytes).expect("uuid construction should succeed");
                let parsed = parsed.bind(py);
                assert_eq_uuid_from_bytes(py, &parsed, bytes);
            }
        });
    }
}
