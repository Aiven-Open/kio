//! Write record batches in Kafka's v2 message format from the classes of
//! `kio.records.schema`, the counterparts of the readers in `records.rs`. Each writer
//! encodes its value in full before it passes the bytes to the buffer's `write` in one
//! call, so a value that can't be written leaves the buffer untouched.
//!
//! <https://kafka.apache.org/documentation/#recordbatch>

use pyo3::exceptions::PyValueError;
use pyo3::prelude::*;
use pyo3::types::PyBytes;

use crate::datetime::timestamp_milliseconds;
use crate::encoder::{
    Bounded, Encode, Encoder, Int8, Int16, Int32, Int64, SignedCompactBytes, SignedVarint,
    SignedVarlong, UInt32, narrow,
};
use crate::instance::Attribute;
use crate::records::{COMPRESSION_CODEC_MASK, MAGIC, RecordClasses, record_classes};
use crate::writers::{extract_integer, write_encoded};

/// The size of the partition leader epoch, magic byte and checksum, which a batch's
/// length counts on top of the data that the checksum covers.
const CHECKSUM_OVERHEAD: usize = 9;

struct Header<'py> {
    key: Option<Bound<'py, PyBytes>>,
    value: Option<Bound<'py, PyBytes>>,
}

struct Record<'py> {
    attributes: Int8,
    timestamp_milliseconds: i64,
    offset: i64,
    key: Option<Bound<'py, PyBytes>>,
    value: Option<Bound<'py, PyBytes>>,
    headers: Vec<Header<'py>>,
}

/// The fields of a batch that precede the part its checksum covers.
struct LeadingFields {
    base_offset: Int64,
    batch_length: Int32,
    partition_leader_epoch: Int32,
    crc: UInt32,
}

impl Encode for LeadingFields {
    #[inline(always)]
    fn encode(&self, encoder: &mut Encoder) {
        encoder.write(&self.base_offset);
        encoder.write(&self.batch_length);
        encoder.write(&self.partition_leader_epoch);
        encoder.write(Int8(MAGIC));
        encoder.write(&self.crc);
    }
}

/// The fields of a batch that its checksum covers, other than its records.
struct ChecksummedFields {
    attributes: Int16,
    last_offset_delta: Int32,
    base_timestamp: Int64,
    max_timestamp: Int64,
    producer_id: Int64,
    producer_epoch: Int16,
    base_sequence: Int32,
}

impl Encode for ChecksummedFields {
    #[inline(always)]
    fn encode(&self, encoder: &mut Encoder) {
        encoder.write(&self.attributes);
        encoder.write(&self.last_offset_delta);
        encoder.write(&self.base_timestamp);
        encoder.write(&self.max_timestamp);
        encoder.write(&self.producer_id);
        encoder.write(&self.producer_epoch);
        encoder.write(&self.base_sequence);
    }
}

fn integer_attribute<T: Bounded + TryFrom<i64> + TryFrom<i128>>(
    object: &Bound<'_, PyAny>,
    attribute: &Attribute,
) -> PyResult<T> {
    extract_integer(&attribute.get(object)?)
}

fn uncompressed_attributes(batch: &Bound<'_, PyAny>, attribute: &Attribute) -> PyResult<i16> {
    let attributes: i16 = integer_attribute(batch, attribute)?;
    if attributes & COMPRESSION_CODEC_MASK != 0 {
        return Err(PyValueError::new_err(
            "Compressed record batches are not supported",
        ));
    }
    Ok(attributes)
}

fn extract_all<'py, T>(
    sequence: &Bound<'py, PyAny>,
    extract: impl Fn(&Bound<'py, PyAny>) -> PyResult<T>,
) -> PyResult<Vec<T>> {
    sequence.try_iter()?.map(|item| extract(&item?)).collect()
}

fn extract_header<'py>(
    classes: &RecordClasses,
    header: &Bound<'py, PyAny>,
) -> PyResult<Header<'py>> {
    let fields = &classes.header_fields;
    Ok(Header {
        key: fields.key.get(header)?.extract()?,
        value: fields.value.get(header)?.extract()?,
    })
}

fn extract_record<'py>(
    classes: &RecordClasses,
    record: &Bound<'py, PyAny>,
) -> PyResult<Record<'py>> {
    let fields = &classes.record_fields;
    Ok(Record {
        attributes: Int8(integer_attribute(record, &fields.attributes)?),
        timestamp_milliseconds: timestamp_milliseconds(&fields.timestamp.get(record)?)?,
        offset: integer_attribute(record, &fields.offset)?,
        key: fields.key.get(record)?.extract()?,
        value: fields.value.get(record)?.extract()?,
        headers: extract_all(&fields.headers.get(record)?, |header| {
            extract_header(classes, header)
        })?,
    })
}

fn internal_write_signed_compact_bytes(
    encoder: &mut Encoder,
    value: Option<&Bound<'_, PyBytes>>,
) -> PyResult<()> {
    encoder.write(SignedCompactBytes::new(
        value.map(|bytes| bytes.as_bytes()),
    )?);
    Ok(())
}

#[pyfunction]
pub fn write_signed_compact_bytes(
    buffer: &Bound<'_, PyAny>,
    value: Option<Bound<'_, PyBytes>>,
) -> PyResult<()> {
    write_encoded(buffer, |encoder| {
        internal_write_signed_compact_bytes(encoder, value.as_ref())
    })
}

fn internal_write_header(encoder: &mut Encoder, header: &Header<'_>) -> PyResult<()> {
    internal_write_signed_compact_bytes(encoder, header.key.as_ref())?;
    internal_write_signed_compact_bytes(encoder, header.value.as_ref())
}

#[pyfunction]
pub fn write_header(buffer: &Bound<'_, PyAny>, header: &Bound<'_, PyAny>) -> PyResult<()> {
    let header = extract_header(record_classes(header.py())?, header)?;
    write_encoded(buffer, |encoder| internal_write_header(encoder, &header))
}

fn internal_write_record(
    encoder: &mut Encoder,
    record: &Record<'_>,
    base_timestamp: i64,
    base_offset: i64,
) -> PyResult<()> {
    let mut body = Encoder::new();
    body.write(&record.attributes);
    body.write(SignedVarlong(narrow(
        i128::from(record.timestamp_milliseconds) - i128::from(base_timestamp),
    )?));
    body.write(SignedVarint(narrow(
        i128::from(record.offset) - i128::from(base_offset),
    )?));
    internal_write_signed_compact_bytes(&mut body, record.key.as_ref())?;
    internal_write_signed_compact_bytes(&mut body, record.value.as_ref())?;
    body.write(SignedVarint(narrow(record.headers.len())?));
    for header in &record.headers {
        internal_write_header(&mut body, header)?;
    }
    encoder.write(SignedVarint(narrow(body.len())?));
    encoder.append(&body);
    Ok(())
}

#[pyfunction]
pub fn write_record(
    buffer: &Bound<'_, PyAny>,
    record: &Bound<'_, PyAny>,
    base_timestamp: i64,
    base_offset: i64,
) -> PyResult<()> {
    let record = extract_record(record_classes(record.py())?, record)?;
    write_encoded(buffer, |encoder| {
        internal_write_record(encoder, &record, base_timestamp, base_offset)
    })
}

fn write_checksummed_section(
    encoder: &mut Encoder,
    fields: &ChecksummedFields,
    base_offset: i64,
    records: &[Record<'_>],
) -> PyResult<()> {
    let record_count = Int32(narrow(records.len())?);
    encoder.write(fields);
    encoder.write(record_count);
    for record in records {
        internal_write_record(encoder, record, fields.base_timestamp.0, base_offset)?;
    }
    Ok(())
}

fn internal_write_new_batch(encoder: &mut Encoder, new_batch: &Bound<'_, PyAny>) -> PyResult<()> {
    let classes = record_classes(new_batch.py())?;
    let batch_fields = &classes.new_batch_fields;
    let attributes = uncompressed_attributes(new_batch, &batch_fields.attributes)?;
    let records = extract_all(&batch_fields.records.get(new_batch)?, |record| {
        extract_record(classes, record)
    })?;
    let (Some(first_record), Some(last_record)) = (records.first(), records.last()) else {
        return Err(PyValueError::new_err(
            "Need at least one record to construct batch",
        ));
    };
    let base_offset = first_record.offset;
    let fields = ChecksummedFields {
        attributes: Int16(attributes),
        last_offset_delta: Int32(narrow(
            i128::from(last_record.offset) - i128::from(base_offset),
        )?),
        base_timestamp: Int64(first_record.timestamp_milliseconds),
        max_timestamp: Int64(
            records
                .iter()
                .map(|record| record.timestamp_milliseconds)
                .fold(first_record.timestamp_milliseconds, i64::max),
        ),
        producer_id: Int64(integer_attribute(new_batch, &batch_fields.producer_id)?),
        producer_epoch: Int16(integer_attribute(new_batch, &batch_fields.producer_epoch)?),
        base_sequence: Int32(integer_attribute(new_batch, &batch_fields.base_sequence)?),
    };
    let mut checksummed = Encoder::new();
    write_checksummed_section(&mut checksummed, &fields, base_offset, &records)?;
    let leading_fields = LeadingFields {
        base_offset: Int64(base_offset),
        batch_length: Int32(narrow(CHECKSUM_OVERHEAD + checksummed.len())?),
        partition_leader_epoch: Int32(integer_attribute(
            new_batch,
            &batch_fields.partition_leader_epoch,
        )?),
        crc: UInt32(crc32c::crc32c(checksummed.as_bytes())),
    };
    encoder.write(leading_fields);
    encoder.append(&checksummed);
    Ok(())
}

#[pyfunction]
pub fn write_new_batch(buffer: &Bound<'_, PyAny>, new_batch: &Bound<'_, PyAny>) -> PyResult<()> {
    write_encoded(buffer, |encoder| {
        internal_write_new_batch(encoder, new_batch)
    })
}

fn internal_write_prepared_batch(encoder: &mut Encoder, batch: &Bound<'_, PyAny>) -> PyResult<()> {
    let classes = record_classes(batch.py())?;
    let batch_fields = &classes.batch_fields;
    let fields = ChecksummedFields {
        attributes: Int16(uncompressed_attributes(batch, &batch_fields.attributes)?),
        last_offset_delta: Int32(integer_attribute(batch, &batch_fields.last_offset_delta)?),
        base_timestamp: Int64(integer_attribute(batch, &batch_fields.base_timestamp)?),
        max_timestamp: Int64(integer_attribute(batch, &batch_fields.max_timestamp)?),
        producer_id: Int64(integer_attribute(batch, &batch_fields.producer_id)?),
        producer_epoch: Int16(integer_attribute(batch, &batch_fields.producer_epoch)?),
        base_sequence: Int32(integer_attribute(batch, &batch_fields.base_sequence)?),
    };
    let base_offset: i64 = integer_attribute(batch, &batch_fields.base_offset)?;
    let records = extract_all(&batch_fields.records.get(batch)?, |record| {
        extract_record(classes, record)
    })?;
    let leading_fields = LeadingFields {
        base_offset: Int64(base_offset),
        batch_length: Int32(integer_attribute(batch, &batch_fields.batch_length)?),
        partition_leader_epoch: Int32(integer_attribute(
            batch,
            &batch_fields.partition_leader_epoch,
        )?),
        crc: UInt32(integer_attribute(batch, &batch_fields.crc)?),
    };
    encoder.write(leading_fields);
    write_checksummed_section(encoder, &fields, base_offset, &records)
}

#[pyfunction]
pub fn write_prepared_batch(buffer: &Bound<'_, PyAny>, batch: &Bound<'_, PyAny>) -> PyResult<()> {
    write_encoded(buffer, |encoder| {
        internal_write_prepared_batch(encoder, batch)
    })
}
