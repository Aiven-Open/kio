use pyo3::prelude::*;

mod cursor;
mod datetime;
mod encoder;
mod entity;
mod entity_writers;
mod instance;
mod parse;
mod py_imports;
mod readers;
mod record_writers;
mod records;
mod schema;
mod uuid;
mod writers;

#[pymodule]
mod _kio_native {
    #[pymodule_export]
    use crate::entity::compact_array_reader;
    #[pymodule_export]
    use crate::entity::entity_reader;
    #[pymodule_export]
    use crate::entity::get_field_reader;
    #[pymodule_export]
    use crate::entity::legacy_array_reader;
    #[pymodule_export]
    use crate::entity_writers::entity_writer;
    #[pymodule_export]
    use crate::entity_writers::get_field_writer;
    #[pymodule_export]
    use crate::entity_writers::get_writer;
    #[pymodule_export]
    use crate::parse::get_reader;
    #[pymodule_export]
    use crate::readers::read_boolean;
    #[pymodule_export]
    use crate::readers::read_compact_array_length;
    #[pymodule_export]
    use crate::readers::read_compact_string;
    #[pymodule_export]
    use crate::readers::read_compact_string_as_bytes;
    #[pymodule_export]
    use crate::readers::read_compact_string_as_bytes_nullable;
    #[pymodule_export]
    use crate::readers::read_compact_string_nullable;
    #[pymodule_export]
    use crate::readers::read_datetime_i64;
    #[pymodule_export]
    use crate::readers::read_error_code;
    #[pymodule_export]
    use crate::readers::read_float64;
    #[pymodule_export]
    use crate::readers::read_int8;
    #[pymodule_export]
    use crate::readers::read_int16;
    #[pymodule_export]
    use crate::readers::read_int32;
    #[pymodule_export]
    use crate::readers::read_int64;
    #[pymodule_export]
    use crate::readers::read_legacy_array_length;
    #[pymodule_export]
    use crate::readers::read_legacy_bytes;
    #[pymodule_export]
    use crate::readers::read_legacy_string;
    #[pymodule_export]
    use crate::readers::read_nullable_datetime_i64;
    #[pymodule_export]
    use crate::readers::read_nullable_legacy_bytes;
    #[pymodule_export]
    use crate::readers::read_nullable_legacy_string;
    #[pymodule_export]
    use crate::readers::read_signed_varint;
    #[pymodule_export]
    use crate::readers::read_signed_varlong;
    #[pymodule_export]
    use crate::readers::read_timedelta_i32;
    #[pymodule_export]
    use crate::readers::read_timedelta_i64;
    #[pymodule_export]
    use crate::readers::read_uint8;
    #[pymodule_export]
    use crate::readers::read_uint16;
    #[pymodule_export]
    use crate::readers::read_uint32;
    #[pymodule_export]
    use crate::readers::read_uint64;
    #[pymodule_export]
    use crate::readers::read_unsigned_varint;
    #[pymodule_export]
    use crate::readers::read_unsigned_varlong;
    #[pymodule_export]
    use crate::readers::read_uuid;
    #[pymodule_export]
    use crate::readers::tz_aware_from_i64;
    #[pymodule_export]
    use crate::record_writers::write_header;
    #[pymodule_export]
    use crate::record_writers::write_new_batch;
    #[pymodule_export]
    use crate::record_writers::write_prepared_batch;
    #[pymodule_export]
    use crate::record_writers::write_record;
    #[pymodule_export]
    use crate::record_writers::write_signed_compact_bytes;
    #[pymodule_export]
    use crate::records::read_batch;
    #[pymodule_export]
    use crate::records::read_header;
    #[pymodule_export]
    use crate::records::read_record;
    #[pymodule_export]
    use crate::records::read_signed_compact_string_as_bytes_nullable;
    #[pymodule_export]
    use crate::writers::write_boolean;
    #[pymodule_export]
    use crate::writers::write_compact_array_length;
    #[pymodule_export]
    use crate::writers::write_compact_string;
    #[pymodule_export]
    use crate::writers::write_datetime_i64;
    #[pymodule_export]
    use crate::writers::write_empty_tagged_fields;
    #[pymodule_export]
    use crate::writers::write_error_code;
    #[pymodule_export]
    use crate::writers::write_float64;
    #[pymodule_export]
    use crate::writers::write_int8;
    #[pymodule_export]
    use crate::writers::write_int16;
    #[pymodule_export]
    use crate::writers::write_int32;
    #[pymodule_export]
    use crate::writers::write_int64;
    #[pymodule_export]
    use crate::writers::write_legacy_array_length;
    #[pymodule_export]
    use crate::writers::write_legacy_bytes;
    #[pymodule_export]
    use crate::writers::write_legacy_string;
    #[pymodule_export]
    use crate::writers::write_nullable_compact_string;
    #[pymodule_export]
    use crate::writers::write_nullable_datetime_i64;
    #[pymodule_export]
    use crate::writers::write_nullable_legacy_bytes;
    #[pymodule_export]
    use crate::writers::write_nullable_legacy_string;
    #[pymodule_export]
    use crate::writers::write_signed_varint;
    #[pymodule_export]
    use crate::writers::write_signed_varlong;
    #[pymodule_export]
    use crate::writers::write_timedelta_i32;
    #[pymodule_export]
    use crate::writers::write_timedelta_i64;
    #[pymodule_export]
    use crate::writers::write_uint8;
    #[pymodule_export]
    use crate::writers::write_uint16;
    #[pymodule_export]
    use crate::writers::write_uint32;
    #[pymodule_export]
    use crate::writers::write_uint64;
    #[pymodule_export]
    use crate::writers::write_unsigned_varint;
    #[pymodule_export]
    use crate::writers::write_unsigned_varlong;
    #[pymodule_export]
    use crate::writers::write_uuid;
}
