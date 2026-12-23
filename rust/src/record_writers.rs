//! Write record batches in Kafka's v2 message format from the classes of
//! `kio.records.schema`, the counterparts of the readers in `records.rs`. Each writer
//! encodes its value in full before it passes the bytes to the buffer's `write` in one
//! call, so a value that can't be written leaves the buffer untouched.
//!
//! <https://kafka.apache.org/documentation/#recordbatch>

use pyo3::exceptions::PyValueError;
use pyo3::intern;
use pyo3::prelude::*;
use pyo3::types::{PyBytes, PyString};

use crate::compression::{Codec, compress};
use crate::datetime::timestamp_milliseconds;
use crate::records::{COMPRESSION_CODEC_MASK, MAGIC};
use crate::writers::{
    extract_integer, narrow, write_int8, write_int16, write_int32, write_int64,
    write_signed_varint, write_signed_varlong, write_uint32,
};

/// The size of the partition leader epoch, magic byte and checksum, which a batch's
/// length counts on top of the data that the checksum covers.
const CHECKSUM_OVERHEAD: usize = 9;

struct Header<'py> {
    key: Option<Bound<'py, PyBytes>>,
    value: Option<Bound<'py, PyBytes>>,
}

struct Record<'py> {
    attributes: i8,
    timestamp_milliseconds: i64,
    offset: i64,
    key: Option<Bound<'py, PyBytes>>,
    value: Option<Bound<'py, PyBytes>>,
    headers: Vec<Header<'py>>,
}

/// The fields of a batch that its checksum covers, other than its records.
struct ChecksummedFields {
    attributes: i16,
    last_offset_delta: i32,
    base_timestamp: i64,
    max_timestamp: i64,
    producer_id: i64,
    producer_epoch: i16,
    base_sequence: i32,
}

fn integer_attribute<T: TryFrom<i128>>(
    object: &Bound<'_, PyAny>,
    name: &Bound<'_, PyString>,
) -> PyResult<T> {
    extract_integer(&object.getattr(name)?)
}

fn uncompressed_attributes(batch: &Bound<'_, PyAny>) -> PyResult<i16> {
    let attributes: i16 = integer_attribute(batch, intern!(batch.py(), "attributes"))?;
    if attributes & COMPRESSION_CODEC_MASK != 0 {
        return Err(PyValueError::new_err(
            "Writing compressed prepared record batches is not supported",
        ));
    }
    Ok(attributes)
}

fn extract_all<'py, T>(
    sequence: &Bound<'py, PyAny>,
    extract: fn(&Bound<'py, PyAny>) -> PyResult<T>,
) -> PyResult<Vec<T>> {
    sequence.try_iter()?.map(|item| extract(&item?)).collect()
}

fn extract_header<'py>(header: &Bound<'py, PyAny>) -> PyResult<Header<'py>> {
    let py = header.py();
    Ok(Header {
        key: header.getattr(intern!(py, "key"))?.extract()?,
        value: header.getattr(intern!(py, "value"))?.extract()?,
    })
}

fn extract_record<'py>(record: &Bound<'py, PyAny>) -> PyResult<Record<'py>> {
    let py = record.py();
    Ok(Record {
        attributes: integer_attribute(record, intern!(py, "attributes"))?,
        timestamp_milliseconds: timestamp_milliseconds(&record.getattr(intern!(py, "timestamp"))?)?,
        offset: integer_attribute(record, intern!(py, "offset"))?,
        key: record.getattr(intern!(py, "key"))?.extract()?,
        value: record.getattr(intern!(py, "value"))?.extract()?,
        headers: extract_all(&record.getattr(intern!(py, "headers"))?, extract_header)?,
    })
}

/// Encode a value with `write`, then pass the bytes to `buffer.write` in one call.
fn write_encoded(
    buffer: &Bound<'_, PyAny>,
    write: impl FnOnce(&mut Vec<u8>) -> PyResult<()>,
) -> PyResult<()> {
    let py = buffer.py();
    let mut output = Vec::new();
    write(&mut output)?;
    buffer.call_method1(intern!(py, "write"), (PyBytes::new(py, &output),))?;
    Ok(())
}

fn internal_write_signed_compact_bytes(
    output: &mut Vec<u8>,
    value: Option<&Bound<'_, PyBytes>>,
) -> PyResult<()> {
    match value {
        None => write_signed_varint(output, -1),
        Some(value) => {
            let bytes = value.as_bytes();
            write_signed_varint(output, narrow(bytes.len())?);
            output.extend_from_slice(bytes);
        }
    }
    Ok(())
}

#[pyfunction]
pub fn write_signed_compact_bytes(
    buffer: &Bound<'_, PyAny>,
    value: Option<Bound<'_, PyBytes>>,
) -> PyResult<()> {
    write_encoded(buffer, |output| {
        internal_write_signed_compact_bytes(output, value.as_ref())
    })
}

fn internal_write_header(output: &mut Vec<u8>, header: &Header<'_>) -> PyResult<()> {
    internal_write_signed_compact_bytes(output, header.key.as_ref())?;
    internal_write_signed_compact_bytes(output, header.value.as_ref())
}

#[pyfunction]
pub fn write_header(buffer: &Bound<'_, PyAny>, header: &Bound<'_, PyAny>) -> PyResult<()> {
    let header = extract_header(header)?;
    write_encoded(buffer, |output| internal_write_header(output, &header))
}

fn internal_write_record(
    output: &mut Vec<u8>,
    record: &Record<'_>,
    base_timestamp: i64,
    base_offset: i64,
) -> PyResult<()> {
    let mut body = Vec::new();
    write_int8(&mut body, record.attributes);
    write_signed_varlong(
        &mut body,
        narrow(i128::from(record.timestamp_milliseconds) - i128::from(base_timestamp))?,
    );
    write_signed_varint(
        &mut body,
        narrow(i128::from(record.offset) - i128::from(base_offset))?,
    );
    internal_write_signed_compact_bytes(&mut body, record.key.as_ref())?;
    internal_write_signed_compact_bytes(&mut body, record.value.as_ref())?;
    write_signed_varint(&mut body, narrow(record.headers.len())?);
    for header in &record.headers {
        internal_write_header(&mut body, header)?;
    }
    write_signed_varint(output, narrow(body.len())?);
    output.extend_from_slice(&body);
    Ok(())
}

#[pyfunction]
pub fn write_record(
    buffer: &Bound<'_, PyAny>,
    record: &Bound<'_, PyAny>,
    base_timestamp: i64,
    base_offset: i64,
) -> PyResult<()> {
    let record = extract_record(record)?;
    write_encoded(buffer, |output| {
        internal_write_record(output, &record, base_timestamp, base_offset)
    })
}

fn write_records(
    output: &mut Vec<u8>,
    records: &[Record<'_>],
    base_timestamp: i64,
    base_offset: i64,
) -> PyResult<()> {
    for record in records {
        internal_write_record(output, record, base_timestamp, base_offset)?;
    }
    Ok(())
}

fn write_checksummed_section(
    output: &mut Vec<u8>,
    fields: &ChecksummedFields,
    base_offset: i64,
    records: &[Record<'_>],
) -> PyResult<()> {
    write_int16(output, fields.attributes);
    write_int32(output, fields.last_offset_delta);
    write_int64(output, fields.base_timestamp);
    write_int64(output, fields.max_timestamp);
    write_int64(output, fields.producer_id);
    write_int16(output, fields.producer_epoch);
    write_int32(output, fields.base_sequence);
    write_int32(output, narrow(records.len())?);
    match Codec::from_attributes(fields.attributes)? {
        None => write_records(output, records, fields.base_timestamp, base_offset),
        Some(codec) => {
            let mut uncompressed = Vec::new();
            write_records(
                &mut uncompressed,
                records,
                fields.base_timestamp,
                base_offset,
            )?;
            output.extend_from_slice(&compress(codec, &uncompressed)?);
            Ok(())
        }
    }
}

fn internal_write_new_batch(output: &mut Vec<u8>, new_batch: &Bound<'_, PyAny>) -> PyResult<()> {
    let py = new_batch.py();
    let attributes = integer_attribute(new_batch, intern!(py, "attributes"))?;
    let records = extract_all(&new_batch.getattr(intern!(py, "records"))?, extract_record)?;
    let (Some(first_record), Some(last_record)) = (records.first(), records.last()) else {
        return Err(PyValueError::new_err(
            "Need at least one record to construct batch",
        ));
    };
    let base_offset = first_record.offset;
    let fields = ChecksummedFields {
        attributes,
        last_offset_delta: narrow(i128::from(last_record.offset) - i128::from(base_offset))?,
        base_timestamp: first_record.timestamp_milliseconds,
        max_timestamp: records
            .iter()
            .map(|record| record.timestamp_milliseconds)
            .fold(first_record.timestamp_milliseconds, i64::max),
        producer_id: integer_attribute(new_batch, intern!(py, "producer_id"))?,
        producer_epoch: integer_attribute(new_batch, intern!(py, "producer_epoch"))?,
        base_sequence: integer_attribute(new_batch, intern!(py, "base_sequence"))?,
    };
    let mut checksummed = Vec::new();
    write_checksummed_section(&mut checksummed, &fields, base_offset, &records)?;
    write_int64(output, base_offset);
    write_int32(output, narrow(CHECKSUM_OVERHEAD + checksummed.len())?);
    write_int32(
        output,
        integer_attribute(new_batch, intern!(py, "partition_leader_epoch"))?,
    );
    write_int8(output, MAGIC);
    write_uint32(output, crc32c::crc32c(&checksummed));
    output.extend_from_slice(&checksummed);
    Ok(())
}

#[pyfunction]
pub fn write_new_batch(buffer: &Bound<'_, PyAny>, new_batch: &Bound<'_, PyAny>) -> PyResult<()> {
    write_encoded(buffer, |output| internal_write_new_batch(output, new_batch))
}

fn internal_write_prepared_batch(output: &mut Vec<u8>, batch: &Bound<'_, PyAny>) -> PyResult<()> {
    let py = batch.py();
    let fields = ChecksummedFields {
        attributes: uncompressed_attributes(batch)?,
        last_offset_delta: integer_attribute(batch, intern!(py, "last_offset_delta"))?,
        base_timestamp: integer_attribute(batch, intern!(py, "base_timestamp"))?,
        max_timestamp: integer_attribute(batch, intern!(py, "max_timestamp"))?,
        producer_id: integer_attribute(batch, intern!(py, "producer_id"))?,
        producer_epoch: integer_attribute(batch, intern!(py, "producer_epoch"))?,
        base_sequence: integer_attribute(batch, intern!(py, "base_sequence"))?,
    };
    let base_offset = integer_attribute(batch, intern!(py, "base_offset"))?;
    let records = extract_all(&batch.getattr(intern!(py, "records"))?, extract_record)?;
    write_int64(output, base_offset);
    write_int32(
        output,
        integer_attribute(batch, intern!(py, "batch_length"))?,
    );
    write_int32(
        output,
        integer_attribute(batch, intern!(py, "partition_leader_epoch"))?,
    );
    write_int8(output, MAGIC);
    write_uint32(output, integer_attribute(batch, intern!(py, "crc"))?);
    write_checksummed_section(output, &fields, base_offset, &records)
}

#[pyfunction]
pub fn write_prepared_batch(buffer: &Bound<'_, PyAny>, batch: &Bound<'_, PyAny>) -> PyResult<()> {
    write_encoded(buffer, |output| {
        internal_write_prepared_batch(output, batch)
    })
}
