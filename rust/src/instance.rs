//! Build instances of Python classes without running their Python code, and access
//! their slots directly.

use std::ffi::CString;
use std::ptr;

use pyo3::ffi;
use pyo3::prelude::*;
use pyo3::types::{PyString, PyType};

/// Allocate an instance of `class` without calling it, so that neither `__new__` nor
/// `__init__` runs. Its slots stay empty until [`set_slot`] or [`Attribute::set`]
/// writes them.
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

/// Stop the cycle collector from scanning `object`. The collector would never free a
/// reference cycle through `object`, so `object` must not be able to become part of
/// one.
pub(crate) fn untrack(object: &Bound<'_, PyAny>) {
    let object = object.as_ptr();
    // SAFETY: PyO3 has no API for this. Both calls need the GIL, which holding a
    // Bound proves. PyObject_GC_UnTrack also needs an object whose class supports
    // garbage collection, which PyObject_IS_GC checks, and does nothing for one
    // that's already untracked.
    unsafe {
        if ffi::PyObject_IS_GC(object) != 0 {
            ffi::PyObject_GC_UnTrack(object.cast());
        }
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

/// A slot that `__slots__` adds to the instances of a class, at a fixed offset into
/// each of them.
struct Slot {
    /// The name of the slot, for the `AttributeError` that reading it raises when it's
    /// empty.
    name: CString,
    offset: ffi::Py_ssize_t,
}

impl Slot {
    /// The definition that the slot's member descriptor reads and writes it with.
    fn member(&self) -> ffi::PyMemberDef {
        ffi::PyMemberDef {
            name: self.name.as_ptr(),
            type_code: ffi::Py_T_OBJECT_EX,
            offset: self.offset,
            flags: 0,
            doc: ptr::null(),
        }
    }
}

/// The slot that holds the attribute `name` of the instances of `class`, or `None`
/// when `class` looks up attributes in its own way, or keeps `name` anywhere else
/// than in a slot that `__slots__` added, such as in a property.
fn find_slot(class: &Bound<'_, PyType>, name: &Bound<'_, PyString>) -> PyResult<Option<Slot>> {
    // SAFETY: Reading a field of a type object needs a type object, which class is.
    let getattro = unsafe { (*class.as_type_ptr()).tp_getattro };
    let generic_getattr: ffi::getattrofunc = ffi::PyObject_GenericGetAttr;
    if !getattro.is_some_and(|getattro| ptr::fn_addr_eq(getattro, generic_getattr)) {
        return Ok(None);
    }
    let Some(descriptor) = class.getattr_opt(name)? else {
        return Ok(None);
    };
    if descriptor.get_type_ptr() != &raw mut ffi::PyMemberDescr_Type {
        return Ok(None);
    }
    // SAFETY: CPython lays out an object of type member_descriptor as a
    // PyMemberDescrObject, whose member definition lives as long as the class that
    // defines the member, which the descriptor keeps alive.
    let (owner, member) = unsafe {
        let descriptor = descriptor.as_ptr().cast::<ffi::PyMemberDescrObject>();
        ((*descriptor).d_common.d_type, *(*descriptor).d_member)
    };
    // SAFETY: PyType_IsSubtype needs two type objects, which class and the class
    // that defines a member descriptor are.
    let in_layout = unsafe { ffi::PyType_IsSubtype(class.as_type_ptr(), owner) } != 0;
    // Slot::member reads and writes a writable object reference, which every slot that
    // __slots__ adds is. Any other member, such as a read-only member of `type`, is
    // left to its descriptor.
    if !in_layout || member.type_code != ffi::Py_T_OBJECT_EX || member.flags != 0 {
        return Ok(None);
    }
    Ok(Some(Slot {
        name: CString::new(name.to_str()?)?,
        offset: member.offset,
    }))
}

/// An attribute of the instances of a class. For an instance of exactly the class, the
/// attribute is read and written at the offset of the slot that holds it, as the
/// slot's member descriptor does. The attribute of any other object, such as an
/// instance of a subclass, which can override it, is looked up by name, as is an
/// attribute without a slot.
pub(crate) struct Attribute {
    name: Py<PyString>,
    class: Py<PyType>,
    slot: Option<Slot>,
}

impl Attribute {
    pub(crate) fn new(class: &Bound<'_, PyType>, name: &str) -> PyResult<Self> {
        let name = PyString::intern(class.py(), name);
        let slot = find_slot(class, &name)?;
        Ok(Self {
            name: name.unbind(),
            class: class.clone().unbind(),
            slot,
        })
    }

    /// The slot that holds the attribute of `object`, if `object` is an instance of
    /// exactly the class, whose layout includes the slot.
    fn slot_of(&self, object: &Bound<'_, PyAny>) -> Option<&Slot> {
        let exact = ptr::eq(object.get_type_ptr(), self.class.as_ptr().cast());
        self.slot.as_ref().filter(|_| exact)
    }

    pub(crate) fn get<'py>(&self, object: &Bound<'py, PyAny>) -> PyResult<Bound<'py, PyAny>> {
        let py = object.py();
        let Some(slot) = self.slot_of(object) else {
            return object.getattr(self.name.bind(py));
        };
        let mut member = slot.member();
        // SAFETY: PyMember_GetOne needs the GIL, which holding a Bound proves, and an
        // object whose layout includes the member, which slot_of checks. It returns a
        // new reference, or NULL with an exception set.
        unsafe {
            Bound::from_owned_ptr_or_err(
                py,
                ffi::PyMember_GetOne(object.as_ptr().cast(), &mut member),
            )
        }
    }

    /// Write the attribute of `object` as `object.__setattr__` does, bypassing the
    /// class's own `__setattr__`, which raises for a frozen dataclass.
    pub(crate) fn set(&self, object: &Bound<'_, PyAny>, value: &Bound<'_, PyAny>) -> PyResult<()> {
        let Some(slot) = self.slot_of(object) else {
            return set_slot(object, self.name.bind(object.py()), value);
        };
        let mut member = slot.member();
        // SAFETY: PyMember_SetOne needs the GIL, which holding a Bound proves, an
        // object whose layout includes the member, which slot_of checks, and a value
        // that stays alive during the call, which the borrowed argument does. It
        // returns -1 with an exception set on failure.
        let status =
            unsafe { ffi::PyMember_SetOne(object.as_ptr().cast(), &mut member, value.as_ptr()) };
        if status < 0 {
            return Err(PyErr::fetch(object.py()));
        }
        Ok(())
    }
}

#[cfg(test)]
mod tests {
    use super::*;
    use pyo3::types::PyDict;
    use std::ffi::CStr;

    const CLASSES: &CStr = cr#"
class Slotted:
    __slots__ = ("value",)

class Overriding(Slotted):
    __slots__ = ()

    @property
    def value(self):
        return "property"

class CustomLookup:
    __slots__ = ("value",)

    def __getattribute__(self, name):
        return "custom"

class WithProperty:
    @property
    def value(self):
        return "property"
"#;

    fn with_python<F>(f: F)
    where
        F: for<'py> FnOnce(Python<'py>),
    {
        Python::initialize();
        Python::attach(f);
    }

    fn class<'py>(py: Python<'py>, name: &str) -> Bound<'py, PyType> {
        let classes = PyDict::new(py);
        py.run(CLASSES, None, Some(&classes))
            .expect("test classes should define");
        classes
            .get_item(name)
            .expect("locals lookup")
            .expect("test class should be defined")
            .cast_into::<PyType>()
            .expect("test class should be a class")
    }

    #[test]
    fn attribute_reads_and_writes_the_slot_of_an_instance_of_its_class() {
        with_python(|py| {
            let slotted = class(py, "Slotted");
            let attribute = Attribute::new(&slotted, "value").expect("lookup");
            assert!(attribute.slot.is_some());
            let instance = allocate(&slotted).expect("allocation");
            let value = PyString::new(py, "written");
            attribute
                .set(&instance, &value)
                .expect("slot should be written");
            assert!(instance.getattr("value").expect("slot read").is(&value));
            assert!(attribute.get(&instance).expect("slot read").is(&value));
        });
    }

    #[test]
    fn attribute_raises_attribute_error_for_an_empty_slot() {
        with_python(|py| {
            let slotted = class(py, "Slotted");
            let attribute = Attribute::new(&slotted, "value").expect("lookup");
            let instance = allocate(&slotted).expect("allocation");
            let error = attribute
                .get(&instance)
                .expect_err("an empty slot should raise");
            assert_eq!(
                error.to_string(),
                "AttributeError: 'Slotted' object has no attribute 'value'",
            );
        });
    }

    #[test]
    fn attribute_looks_up_the_attribute_of_a_subclass_by_name() {
        with_python(|py| {
            let slotted = class(py, "Slotted");
            let attribute = Attribute::new(&slotted, "value").expect("lookup");
            let instance = class(py, "Overriding").call0().expect("instantiation");
            let value = attribute.get(&instance).expect("property read");
            assert_eq!(value.extract::<String>().expect("str"), "property");
        });
    }

    #[test]
    fn attribute_finds_no_slot_behind_custom_lookup_or_a_property() {
        with_python(|py| {
            let classes = [("CustomLookup", "custom"), ("WithProperty", "property")];
            for (name, expected) in classes {
                let class = class(py, name);
                let attribute = Attribute::new(&class, "value").expect("lookup");
                assert!(attribute.slot.is_none(), "{name}");
                let instance = class.call0().expect("instantiation");
                let value = attribute.get(&instance).expect("attribute read");
                assert_eq!(value.extract::<String>().expect("str"), expected, "{name}");
            }
        });
    }
}
