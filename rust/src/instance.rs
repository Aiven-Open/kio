//! Build instances of Python classes without running their Python code.

use pyo3::ffi;
use pyo3::prelude::*;
use pyo3::types::{PyString, PyType};

/// Allocate an instance of `class` without calling it, so that neither `__new__` nor
/// `__init__` runs. Its slots stay empty until [`set_slot`] writes them.
pub(crate) fn allocate<'py>(class: &Bound<'py, PyType>) -> PyResult<Bound<'py, PyAny>> {
    // SAFETY: PyO3 has no safe way to create an instance without calling its class.
    // PyType_GenericAlloc needs the GIL, which holding a Bound proves, and a type
    // object, which class is. It returns a new reference, or NULL with an exception
    // set. The slots start out NULL, which reading raises AttributeError for, and
    // which deallocation and garbage collection skip, so the instance is safe to drop
    // before all of them are written.
    unsafe {
        Bound::from_owned_ptr_or_err(class.py(), ffi::PyType_GenericAlloc(class.as_type_ptr(), 0))
    }
}

/// Write the slot `name` of `object` as `object.__setattr__` does, bypassing the
/// class's own `__setattr__`, which raises for a frozen dataclass.
pub(crate) fn set_slot(
    object: &Bound<'_, PyAny>,
    name: &Bound<'_, PyString>,
    value: &Bound<'_, PyAny>,
) -> PyResult<()> {
    // SAFETY: PyO3 has no safe way to set an attribute without calling the class's
    // __setattr__. PyObject_GenericSetAttr needs the GIL, which holding a Bound
    // proves, and three objects that stay alive during the call, which the borrowed
    // arguments do. It returns -1 with an exception set on failure.
    if unsafe { ffi::PyObject_GenericSetAttr(object.as_ptr(), name.as_ptr(), value.as_ptr()) } < 0 {
        return Err(PyErr::fetch(object.py()));
    }
    Ok(())
}
