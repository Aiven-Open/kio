//! Write entities from the schemas that `schema.rs` compiles for reading them, the
//! counterparts of the entity readers in `entity.rs`. Each writer encodes its value in
//! full before it passes the bytes to the buffer's `write` in one call, so a value that
//! can't be written leaves the buffer untouched.

use std::collections::HashMap;
use std::sync::{Arc, LazyLock, Mutex};

use pyo3::exceptions::PyNotImplementedError;
use pyo3::prelude::*;
use pyo3::types::{PySequence, PyType};

use crate::encoder::{
    CompactLength, Encoder, LegacyArrayLength, NullMarker, UnsignedVarint, narrow,
};
use crate::py_imports;
use crate::schema::{
    EntitySchema, FieldSchema, PrimitiveKind, TaggedFieldSchema, build_field_schema,
    get_or_compile_schema,
};
use crate::writers::{
    internal_write_boolean, internal_write_compact_string, internal_write_datetime_i64,
    internal_write_error_code, internal_write_float64, internal_write_int8, internal_write_int16,
    internal_write_int32, internal_write_int64, internal_write_legacy_bytes,
    internal_write_legacy_string, internal_write_nullable_compact_string,
    internal_write_nullable_datetime_i64, internal_write_nullable_legacy_bytes,
    internal_write_nullable_legacy_string, internal_write_timedelta_i32,
    internal_write_timedelta_i64, internal_write_uint8, internal_write_uint16,
    internal_write_uint32, internal_write_uint64, internal_write_uuid, write_encoded,
};

/// Cached `entity_writer(...)` callables (same identity semantics as `functools.cache`).
type WriterCache = Mutex<HashMap<(usize, bool), Py<PyAny>>>;

static ENTITY_WRITER_CACHE: LazyLock<WriterCache> = LazyLock::new(|| Mutex::new(HashMap::new()));

type PrimitiveWriter = fn(&mut Encoder, &Bound<'_, PyAny>) -> PyResult<()>;

fn primitive_writer(kind: PrimitiveKind) -> PrimitiveWriter {
    match kind {
        PrimitiveKind::Int8 => internal_write_int8,
        PrimitiveKind::Int16 => internal_write_int16,
        PrimitiveKind::Int32 => internal_write_int32,
        PrimitiveKind::Int64 => internal_write_int64,
        PrimitiveKind::UInt8 => internal_write_uint8,
        PrimitiveKind::UInt16 => internal_write_uint16,
        PrimitiveKind::UInt32 => internal_write_uint32,
        PrimitiveKind::UInt64 => internal_write_uint64,
        PrimitiveKind::Float64 => internal_write_float64,
        PrimitiveKind::Bool => internal_write_boolean,
        PrimitiveKind::CompactString => internal_write_compact_string,
        PrimitiveKind::CompactStringNull => internal_write_nullable_compact_string,
        PrimitiveKind::CompactBytes => internal_write_compact_string,
        PrimitiveKind::CompactBytesNull => internal_write_nullable_compact_string,
        PrimitiveKind::LegacyString => internal_write_legacy_string,
        PrimitiveKind::NullableLegacyString => internal_write_nullable_legacy_string,
        PrimitiveKind::LegacyBytes => internal_write_legacy_bytes,
        PrimitiveKind::NullableLegacyBytes => internal_write_nullable_legacy_bytes,
        PrimitiveKind::Uuid => internal_write_uuid,
        PrimitiveKind::ErrorCode => internal_write_error_code,
        PrimitiveKind::TimedeltaI32 => internal_write_timedelta_i32,
        PrimitiveKind::TimedeltaI64 => internal_write_timedelta_i64,
        PrimitiveKind::DatetimeI64 => internal_write_datetime_i64,
        PrimitiveKind::DatetimeI64Null => internal_write_nullable_datetime_i64,
    }
}

/// Write the first `length` items of `items` by index, such that as many items follow
/// an array's length as it states, even when `items` changes length meanwhile.
fn write_items(
    encoder: &mut Encoder,
    item_schema: &FieldSchema,
    items: &Bound<'_, PySequence>,
    length: usize,
) -> PyResult<()> {
    (0..length).try_for_each(|index| write_field(encoder, item_schema, &items.get_item(index)?))
}

/// Write the field described by `schema`.
fn write_field(
    encoder: &mut Encoder,
    schema: &FieldSchema,
    value: &Bound<'_, PyAny>,
) -> PyResult<()> {
    match schema {
        FieldSchema::Primitive(kind) => primitive_writer(*kind)(encoder, value),
        FieldSchema::Entity { schema } => write_entity(encoder, schema, value),
        FieldSchema::CompactArray(item_schema) => {
            if value.is_none() {
                encoder.write(CompactLength::NULL);
                return Ok(());
            }
            let items = value.cast::<PySequence>()?;
            let length = items.len()?;
            encoder.write(CompactLength::new(length)?);
            write_items(encoder, item_schema, items, length)
        }
        FieldSchema::LegacyArray(item_schema) => {
            if value.is_none() {
                encoder.write(LegacyArrayLength::NULL);
                return Ok(());
            }
            let items = value.cast::<PySequence>()?;
            let length = items.len()?;
            encoder.write(LegacyArrayLength::new(length)?);
            write_items(encoder, item_schema, items, length)
        }
    }
}

/// A tagged field of `entity`, encoded with its tag and length, or `None` when it
/// holds its default value, which Kafka leaves out.
fn encoded_tagged_field(
    field: &TaggedFieldSchema,
    entity: &Bound<'_, PyAny>,
) -> PyResult<Option<Encoder>> {
    let py = entity.py();
    let value = entity.getattr(field.name.bind(py))?;
    if value.eq(field.default.bind(py))? {
        return Ok(None);
    }
    let mut data = Encoder::new();
    write_field(&mut data, &field.schema, &value)?;
    let mut encoder = Encoder::new();
    encoder.write(UnsignedVarint(field.tag));
    encoder.write(UnsignedVarint(narrow(data.len())?));
    encoder.append(&data);
    Ok(Some(encoder))
}

/// Write one entity, preceded by a `NullMarker` if it's nullable.
fn write_entity(
    encoder: &mut Encoder,
    schema: &EntitySchema,
    entity: &Bound<'_, PyAny>,
) -> PyResult<()> {
    let py = entity.py();
    if schema.nullable {
        if entity.is_none() {
            encoder.write(NullMarker::Null);
            return Ok(());
        }
        encoder.write(NullMarker::Present);
    }

    for (name, field_schema) in &schema.field_schemas {
        write_field(encoder, field_schema, &entity.getattr(name.bind(py))?)?;
    }

    if !schema.flexible {
        return Ok(());
    }

    let tagged_fields = schema
        .tagged_fields
        .iter()
        .map(|field| encoded_tagged_field(field, entity))
        .filter_map(Result::transpose)
        .collect::<PyResult<Vec<_>>>()?;
    encoder.write(UnsignedVarint(narrow(tagged_fields.len())?));
    for tagged_field in &tagged_fields {
        encoder.append(tagged_field);
    }
    Ok(())
}

#[pyclass(name = "EntityWriter", frozen)]
struct EntityWriter {
    schema: Arc<EntitySchema>,
}

#[pymethods]
impl EntityWriter {
    #[pyo3(signature = (buffer, entity))]
    fn __call__(&self, buffer: &Bound<'_, PyAny>, entity: &Bound<'_, PyAny>) -> PyResult<()> {
        write_encoded(buffer, |encoder| {
            write_entity(encoder, &self.schema, entity)
        })
    }
}

#[pyclass(name = "FieldWriter", frozen)]
struct FieldWriter {
    schema: Arc<FieldSchema>,
}

#[pymethods]
impl FieldWriter {
    #[pyo3(signature = (buffer, value))]
    fn __call__(&self, buffer: &Bound<'_, PyAny>, value: &Bound<'_, PyAny>) -> PyResult<()> {
        write_encoded(buffer, |encoder| write_field(encoder, &self.schema, value))
    }
}

#[pyfunction]
#[pyo3(signature = (entity_type, nullable=false))]
pub fn entity_writer(
    py: Python<'_>,
    entity_type: &Bound<'_, PyType>,
    nullable: bool,
) -> PyResult<Py<PyAny>> {
    let key = (entity_type.as_ptr() as usize, nullable);
    {
        let guard = ENTITY_WRITER_CACHE
            .lock()
            .expect("entity writer cache poisoned");
        if let Some(cached) = guard.get(&key) {
            return Ok(cached.clone_ref(py));
        }
    }
    let schema = get_or_compile_schema(py, entity_type, nullable)?;
    let writer = Py::new(py, EntityWriter { schema })?.into_any();
    ENTITY_WRITER_CACHE
        .lock()
        .expect("entity writer cache poisoned")
        .insert(key, writer.clone_ref(py));
    Ok(writer)
}

#[pyfunction]
pub fn get_field_writer(
    py: Python<'_>,
    field: &Bound<'_, PyAny>,
    flexible: bool,
    is_request_header: bool,
    is_tag: bool,
) -> PyResult<Py<PyAny>> {
    let introspect = py_imports::introspect::introspect(py)?;
    let schema = build_field_schema(
        py,
        field,
        is_request_header,
        is_tag,
        introspect.classify_field.bind(py),
        introspect.get_schema_field_type.bind(py),
        introspect.is_optional.bind(py),
        introspect.PrimitiveField.bind(py),
        introspect.PrimitiveTupleField.bind(py),
        introspect.EntityField.bind(py),
        introspect.EntityTupleField.bind(py),
        flexible,
    )?;
    Ok(Py::new(py, FieldWriter { schema })?.into_any())
}

#[pyfunction]
pub fn get_writer(
    py: Python<'_>,
    kafka_type: &str,
    flexible: bool,
    optional: bool,
) -> PyResult<Py<PyAny>> {
    let writer_name = match (kafka_type, flexible, optional) {
        ("int8", _, false) => "write_int8",
        ("int16", _, false) => "write_int16",
        ("int32", _, false) => "write_int32",
        ("int64", _, false) => "write_int64",
        ("uint8", _, false) => "write_uint8",
        ("uint16", _, false) => "write_uint16",
        ("uint32", _, false) => "write_uint32",
        ("uint64", _, false) => "write_uint64",
        ("float64", _, false) => "write_float64",
        ("string", true, false) => "write_compact_string",
        ("string", true, true) => "write_nullable_compact_string",
        ("string", false, false) => "write_legacy_string",
        ("string", false, true) => "write_nullable_legacy_string",
        ("bytes" | "records", true, false) => "write_compact_string",
        ("bytes" | "records", true, true) => "write_nullable_compact_string",
        ("bytes" | "records", false, false) => "write_legacy_bytes",
        ("bytes" | "records", false, true) => "write_nullable_legacy_bytes",
        ("uuid", _, _) => "write_uuid",
        ("bool", _, false) => "write_boolean",
        ("error_code", _, false) => "write_error_code",
        ("timedelta_i32", _, false) => "write_timedelta_i32",
        ("timedelta_i64", _, false) => "write_timedelta_i64",
        ("datetime_i64", _, false) => "write_datetime_i64",
        ("datetime_i64", _, true) => "write_nullable_datetime_i64",
        _ => {
            return Err(PyNotImplementedError::new_err(format!(
                "Failed identifying writer for {kafka_type} field flexible={flexible} \
                 optional={optional}",
            )));
        }
    };
    Ok(py_imports::kio_native::module(py)?
        .bind(py)
        .getattr(writer_name)?
        .unbind())
}
