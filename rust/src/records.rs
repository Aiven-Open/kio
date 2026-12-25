//! Read record batches in Kafka's v2 message format into the classes of
//! `kio.records.schema`. Like entities, these are built through the C API, such that
//! reading a batch runs no Python code, and with it no garbage collection.
//!
//! <https://kafka.apache.org/documentation/#recordbatch>

use pyo3::exceptions::PyValueError;
use pyo3::prelude::*;
use pyo3::sync::PyOnceLock;
use pyo3::types::{PyBytes, PyModule, PyTuple, PyType};

use crate::cursor::Cursor;
use crate::datetime::datetime_from_timestamp_milliseconds;
use crate::instance::{self, Attribute};
use crate::readers::{
    InputBuffer, SizedResult, error_buffer_exhausted, internal_read_int8, internal_read_int16,
    internal_read_int32, internal_read_int64, internal_read_signed_varint,
    internal_read_signed_varlong, internal_read_uint32, kio_errors,
};

pub(crate) const MAGIC: i8 = 2;
/// The attribute bits that hold the codec the records are compressed with.
pub(crate) const COMPRESSION_CODEC_MASK: i16 = 0b111;

/// Define a struct that holds an [`Attribute`] for each of the listed fields of a
/// record class.
macro_rules! record_fields {
    ($fields:ident { $($field:ident),+ $(,)? }) => {
        pub(crate) struct $fields {
            $(pub(crate) $field: Attribute,)+
        }

        impl $fields {
            fn new(class: &Bound<'_, PyType>) -> PyResult<Self> {
                Ok(Self {
                    $($field: Attribute::new(class, stringify!($field))?,)+
                })
            }
        }
    };
}

record_fields!(HeaderFields { key, value });
record_fields!(RecordFields {
    attributes,
    timestamp,
    offset,
    key,
    value,
    headers,
});
record_fields!(BatchFields {
    base_offset,
    batch_length,
    partition_leader_epoch,
    crc,
    attributes,
    last_offset_delta,
    base_timestamp,
    max_timestamp,
    producer_id,
    producer_epoch,
    base_sequence,
    records,
});
record_fields!(NewBatchFields {
    producer_id,
    producer_epoch,
    partition_leader_epoch,
    base_sequence,
    records,
    attributes,
});

/// The record classes that the readers build, and the fields of every record class,
/// including `NewRecordBatch`, which only the writers read.
pub(crate) struct RecordClasses {
    batch: Py<PyType>,
    record: Py<PyType>,
    header: Py<PyType>,
    pub(crate) batch_fields: BatchFields,
    pub(crate) new_batch_fields: NewBatchFields,
    pub(crate) record_fields: RecordFields,
    pub(crate) header_fields: HeaderFields,
}

static RECORD_CLASSES: PyOnceLock<RecordClasses> = PyOnceLock::new();

pub(crate) fn record_classes(py: Python<'_>) -> PyResult<&RecordClasses> {
    RECORD_CLASSES.get_or_try_init(py, || {
        let module = PyModule::import(py, "kio.records.schema")?;
        let class =
            |name: &str| -> PyResult<_> { Ok(module.getattr(name)?.cast_into::<PyType>()?) };
        let batch = class("RecordBatch")?;
        let record = class("Record")?;
        let header = class("RecordHeader")?;
        Ok(RecordClasses {
            batch_fields: BatchFields::new(&batch)?,
            new_batch_fields: NewBatchFields::new(&class("NewRecordBatch")?)?,
            record_fields: RecordFields::new(&record)?,
            header_fields: HeaderFields::new(&header)?,
            batch: batch.unbind(),
            record: record.unbind(),
            header: header.unbind(),
        })
    })
}

/// Build an instance of `class` with the given fields, without calling the class.
fn instantiate<'py, const N: usize>(
    class: &Bound<'py, PyType>,
    fields: [(&Attribute, Bound<'py, PyAny>); N],
) -> PyResult<Bound<'py, PyAny>> {
    let object = instance::allocate(class)?;
    // The record classes are frozen dataclasses without a __dict__, which nothing but
    // object.__setattr__ can put in a reference cycle.
    instance::untrack(&object);
    for (attribute, value) in fields {
        attribute.set(&object, &value)?;
    }
    Ok(object)
}

fn untracked_tuple<'py>(
    py: Python<'py>,
    items: Vec<Bound<'py, PyAny>>,
) -> PyResult<Bound<'py, PyAny>> {
    let tuple = PyTuple::new(py, items)?.into_any();
    // The items are untracked records or headers.
    instance::untrack(&tuple);
    Ok(tuple)
}

fn optional_bytes<'py>(py: Python<'py>, value: Option<&[u8]>) -> Bound<'py, PyAny> {
    match value {
        Some(bytes) => PyBytes::new(py, bytes).into_any(),
        None => py.None().into_bound(py),
    }
}

fn internal_read_signed_compact_string_as_bytes_nullable(
    bytes: &[u8],
) -> SizedResult<Option<&[u8]>> {
    let (length, length_size) = internal_read_signed_varint(bytes)?;
    if length == -1 {
        return Ok((None, length_size));
    }
    let Ok(length) = usize::try_from(length) else {
        return Err(PyValueError::new_err(format!(
            "Invalid length for signed compact string: {length}"
        )));
    };
    let end = length_size + length;
    let Some(value) = bytes.get(length_size..end) else {
        return error_buffer_exhausted();
    };
    Ok((Some(value), end))
}

#[pyfunction]
pub fn read_signed_compact_string_as_bytes_nullable<'py>(
    py: Python<'py>,
    buffer: InputBuffer,
    offset: usize,
) -> SizedResult<Bound<'py, PyAny>> {
    let (value, size) = internal_read_signed_compact_string_as_bytes_nullable(buffer.at(offset)?)?;
    Ok((optional_bytes(py, value), size))
}

fn internal_read_header<'py>(
    py: Python<'py>,
    classes: &RecordClasses,
    bytes: &[u8],
) -> SizedResult<Bound<'py, PyAny>> {
    let mut cursor = Cursor::new(bytes);
    let key = cursor.read(internal_read_signed_compact_string_as_bytes_nullable)?;
    let value = cursor.read(internal_read_signed_compact_string_as_bytes_nullable)?;
    let fields = &classes.header_fields;
    let header = instantiate(
        classes.header.bind(py),
        [
            (&fields.key, optional_bytes(py, key)),
            (&fields.value, optional_bytes(py, value)),
        ],
    )?;
    Ok((header, cursor.position()))
}

#[pyfunction]
pub fn read_header<'py>(
    py: Python<'py>,
    buffer: InputBuffer,
    offset: usize,
) -> SizedResult<Bound<'py, PyAny>> {
    internal_read_header(py, record_classes(py)?, buffer.at(offset)?)
}

fn internal_read_record<'py>(
    py: Python<'py>,
    classes: &RecordClasses,
    bytes: &[u8],
    base_timestamp: i64,
    base_offset: i64,
) -> SizedResult<Bound<'py, PyAny>> {
    let mut cursor = Cursor::new(bytes);
    let record_length = cursor.read(internal_read_signed_varint)?;
    let length_end = cursor.position();
    let attributes = cursor.read(internal_read_int8)?;
    let timestamp_delta = cursor.read(internal_read_signed_varlong)?;
    // A sum past the range of i64 is past the range of datetime too, which
    // datetime_from_timestamp_milliseconds rejects.
    let timestamp_ms = base_timestamp.saturating_add(timestamp_delta);
    if timestamp_ms < 0 {
        return Err(kio_errors::OutOfBoundValue::new_err(
            "Cannot parse negative timestamp",
        ));
    }
    let offset_delta = cursor.read(internal_read_signed_varint)?;
    let Some(offset) = base_offset.checked_add(offset_delta) else {
        return Err(kio_errors::OutOfBoundValue::new_err(
            "Record offset exceeds the range of a 64-bit signed integer",
        ));
    };
    let key = cursor.read(internal_read_signed_compact_string_as_bytes_nullable)?;
    let value = cursor.read(internal_read_signed_compact_string_as_bytes_nullable)?;

    let header_count = cursor.read(internal_read_signed_varint)?;
    let Ok(header_count) = usize::try_from(header_count) else {
        return Err(PyValueError::new_err(format!(
            "Invalid header count: {header_count}"
        )));
    };
    let headers = cursor.read_many(header_count, |remaining| {
        internal_read_header(py, classes, remaining)
    })?;

    if usize::try_from(record_length).ok() != Some(cursor.position() - length_end) {
        return Err(PyValueError::new_err(
            "Record data contains inconsistently sized data that does not match the \
             record length",
        ));
    }

    let fields = &classes.record_fields;
    let record = instantiate(
        classes.record.bind(py),
        [
            (&fields.attributes, attributes.into_pyobject(py)?.into_any()),
            (
                &fields.timestamp,
                datetime_from_timestamp_milliseconds(py, timestamp_ms)?.into_bound(py),
            ),
            (&fields.offset, offset.into_pyobject(py)?.into_any()),
            (&fields.key, optional_bytes(py, key)),
            (&fields.value, optional_bytes(py, value)),
            (&fields.headers, untracked_tuple(py, headers)?),
        ],
    )?;
    Ok((record, cursor.position()))
}

#[pyfunction]
pub fn read_record<'py>(
    py: Python<'py>,
    buffer: InputBuffer,
    base_timestamp: i64,
    base_offset: i64,
    offset: usize,
) -> SizedResult<Bound<'py, PyAny>> {
    internal_read_record(
        py,
        record_classes(py)?,
        buffer.at(offset)?,
        base_timestamp,
        base_offset,
    )
}

fn internal_read_batch<'py>(py: Python<'py>, bytes: &[u8]) -> SizedResult<Bound<'py, PyAny>> {
    let classes = record_classes(py)?;
    let mut cursor = Cursor::new(bytes);
    let base_offset = cursor.read(internal_read_int64)?;
    let batch_length = cursor.read(internal_read_int32)?;
    let Ok(length) = usize::try_from(batch_length) else {
        return Err(PyValueError::new_err(format!(
            "Invalid record batch length: {batch_length}"
        )));
    };
    let batch_end = cursor.position() + length;
    if bytes.len() < batch_end {
        return error_buffer_exhausted();
    }

    let partition_leader_epoch = cursor.read(internal_read_int32)?;
    if cursor.read(internal_read_int8)? != MAGIC {
        return Err(PyValueError::new_err(
            "Expected record batch magic byte == 2",
        ));
    }
    let crc = cursor.read(internal_read_uint32)?;
    let checksummed = bytes.get(cursor.position()..batch_end).unwrap_or(&[]);
    if crc != crc32c::crc32c(checksummed) {
        return Err(PyValueError::new_err(
            "Checksum mismatch when reading record batch",
        ));
    }

    let attributes = cursor.read(internal_read_int16)?;
    if attributes & COMPRESSION_CODEC_MASK != 0 {
        return Err(PyValueError::new_err(
            "Compressed record batches are not supported",
        ));
    }
    let last_offset_delta = cursor.read(internal_read_int32)?;
    let base_timestamp = cursor.read(internal_read_int64)?;
    let max_timestamp = cursor.read(internal_read_int64)?;
    let producer_id = cursor.read(internal_read_int64)?;
    let producer_epoch = cursor.read(internal_read_int16)?;
    let base_sequence = cursor.read(internal_read_int32)?;

    let record_count = cursor.read(internal_read_int32)?;
    let Ok(record_count) = usize::try_from(record_count) else {
        return Err(PyValueError::new_err(format!(
            "Invalid record count: {record_count}"
        )));
    };
    let records = cursor.read_many(record_count, |remaining| {
        internal_read_record(py, classes, remaining, base_timestamp, base_offset)
    })?;

    if cursor.position() != batch_end {
        return Err(PyValueError::new_err(
            "Record batch data contains inconsistently sized data that does not \
             match the batch length",
        ));
    }

    let fields = &classes.batch_fields;
    let batch = instantiate(
        classes.batch.bind(py),
        [
            (
                &fields.base_offset,
                base_offset.into_pyobject(py)?.into_any(),
            ),
            (
                &fields.batch_length,
                batch_length.into_pyobject(py)?.into_any(),
            ),
            (
                &fields.partition_leader_epoch,
                partition_leader_epoch.into_pyobject(py)?.into_any(),
            ),
            (&fields.crc, crc.into_pyobject(py)?.into_any()),
            (&fields.attributes, attributes.into_pyobject(py)?.into_any()),
            (
                &fields.last_offset_delta,
                last_offset_delta.into_pyobject(py)?.into_any(),
            ),
            (
                &fields.base_timestamp,
                base_timestamp.into_pyobject(py)?.into_any(),
            ),
            (
                &fields.max_timestamp,
                max_timestamp.into_pyobject(py)?.into_any(),
            ),
            (
                &fields.producer_id,
                producer_id.into_pyobject(py)?.into_any(),
            ),
            (
                &fields.producer_epoch,
                producer_epoch.into_pyobject(py)?.into_any(),
            ),
            (
                &fields.base_sequence,
                base_sequence.into_pyobject(py)?.into_any(),
            ),
            (&fields.records, untracked_tuple(py, records)?),
        ],
    )?;
    Ok((batch, cursor.position()))
}

#[pyfunction]
pub fn read_batch<'py>(
    py: Python<'py>,
    buffer: InputBuffer,
    offset: usize,
) -> SizedResult<Bound<'py, PyAny>> {
    internal_read_batch(py, buffer.at(offset)?)
}
