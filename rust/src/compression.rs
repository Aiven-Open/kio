//! The codecs that record batches compress their records with, in the framing that
//! Kafka's clients use.
//!
//! <https://kafka.apache.org/documentation/#compression>

use std::fmt;
use std::io::{self, Read, Write};

use flate2::Compression;
use flate2::read::MultiGzDecoder;
use flate2::write::GzEncoder;
use lz4_flex::frame::{BlockMode, BlockSize, FrameDecoder, FrameEncoder, FrameInfo};
use pyo3::exceptions::PyValueError;
use pyo3::prelude::*;

use crate::records::COMPRESSION_CODEC_MASK;
use crate::writers::{narrow, write_int32};

/// The magic that snappy-java's stream format starts with.
const SNAPPY_JAVA_MAGIC: &[u8; 8] = b"\x82SNAPPY\x00";
/// The size of the magic, followed by the format's version and the oldest version that
/// can read it.
const SNAPPY_JAVA_HEADER_SIZE: usize = 16;
/// The size of the blocks that snappy-java's `SnappyOutputStream`, which Kafka writes
/// snappy with, compresses its input in.
const SNAPPY_JAVA_BLOCK_SIZE: usize = 32 * 1024;
/// Kafka's default gzip level, `Deflater.DEFAULT_COMPRESSION`, which zlib takes as 6.
const GZIP_LEVEL: u32 = 6;
/// Kafka's default zstd level.
const ZSTD_LEVEL: i32 = 3;

#[derive(Clone, Copy)]
pub(crate) enum Codec {
    Gzip,
    Snappy,
    Lz4,
    Zstd,
}

impl Codec {
    /// The codec that `attributes` name, or `None` for uncompressed records.
    pub(crate) fn from_attributes(attributes: i16) -> PyResult<Option<Self>> {
        match attributes & COMPRESSION_CODEC_MASK {
            0 => Ok(None),
            1 => Ok(Some(Self::Gzip)),
            2 => Ok(Some(Self::Snappy)),
            3 => Ok(Some(Self::Lz4)),
            4 => Ok(Some(Self::Zstd)),
            id => Err(PyValueError::new_err(format!(
                "Unknown compression codec: {id}"
            ))),
        }
    }
}

impl fmt::Display for Codec {
    fn fmt(&self, formatter: &mut fmt::Formatter<'_>) -> fmt::Result {
        formatter.write_str(match self {
            Self::Gzip => "gzip",
            Self::Snappy => "snappy",
            Self::Lz4 => "lz4",
            Self::Zstd => "zstd",
        })
    }
}

fn error_invalid_data<T>(codec: Codec, error: impl fmt::Display) -> PyResult<T> {
    Err(PyValueError::new_err(format!(
        "Failed to decompress {codec} records: {error}"
    )))
}

fn error_limit_exceeded<T>(limit: usize) -> PyResult<T> {
    Err(PyValueError::new_err(format!(
        "Record batch decompresses to more than {limit} bytes"
    )))
}

/// Read `decoder` to its end, unless it yields more than `limit` bytes.
fn read_to_end_within(codec: Codec, decoder: impl Read, limit: usize) -> PyResult<Vec<u8>> {
    // Reading one byte past the limit tells a stream that ends at the limit from one
    // that goes on.
    let readable = u64::try_from(limit).map_or(u64::MAX, |limit| limit.saturating_add(1));
    let mut output = Vec::new();
    if let Err(error) = decoder.take(readable).read_to_end(&mut output) {
        return error_invalid_data(codec, error);
    }
    if output.len() > limit {
        return error_limit_exceeded(limit);
    }
    Ok(output)
}

/// Append the decompressed `block` to `output`, unless that takes it past `limit`
/// bytes.
fn append_snappy_block(mut output: Vec<u8>, block: &[u8], limit: usize) -> PyResult<Vec<u8>> {
    let start = output.len();
    let length = snap::raw::decompress_len(block)
        .or_else(|error| error_invalid_data(Codec::Snappy, error))?;
    if length > limit.saturating_sub(start) {
        return error_limit_exceeded(limit);
    }
    output.resize(start + length, 0);
    snap::raw::Decoder::new()
        .decompress(block, &mut output[start..])
        .or_else(|error| error_invalid_data(Codec::Snappy, error))?;
    Ok(output)
}

/// The raw snappy blocks of a stream in snappy-java's format, after its header: each
/// block follows its length as a big-endian `i32`, and a concatenated stream repeats
/// the header.
struct SnappyJavaBlocks<'data> {
    remaining: &'data [u8],
}

impl<'data> Iterator for SnappyJavaBlocks<'data> {
    type Item = PyResult<&'data [u8]>;

    fn next(&mut self) -> Option<Self::Item> {
        // Like snappy-java, end the stream at fewer than four remaining bytes, or at a
        // header without the magic.
        while self.remaining.starts_with(&SNAPPY_JAVA_MAGIC[..4]) {
            let Some((header, rest)) = self.remaining.split_at_checked(SNAPPY_JAVA_HEADER_SIZE)
            else {
                return Some(error_invalid_data(Codec::Snappy, "truncated stream header"));
            };
            if !header.starts_with(SNAPPY_JAVA_MAGIC) {
                return None;
            }
            self.remaining = rest;
        }
        let (length, rest) = self.remaining.split_first_chunk()?;
        let length = i32::from_be_bytes(*length);
        let Ok(length) = usize::try_from(length) else {
            return Some(error_invalid_data(
                Codec::Snappy,
                format_args!("invalid block length: {length}"),
            ));
        };
        let Some((block, rest)) = rest.split_at_checked(length) else {
            return Some(error_invalid_data(Codec::Snappy, "truncated block"));
        };
        self.remaining = rest;
        Some(Ok(block))
    }
}

/// Kafka's clients write snappy-java's stream format, and librdkafka writes a single
/// raw block. Like snappy-java, read input without the stream header as a raw block.
fn decompress_snappy(compressed: &[u8], limit: usize) -> PyResult<Vec<u8>> {
    match compressed.split_at_checked(SNAPPY_JAVA_HEADER_SIZE) {
        Some((header, blocks)) if header.starts_with(SNAPPY_JAVA_MAGIC) => {
            SnappyJavaBlocks { remaining: blocks }.try_fold(Vec::new(), |output, block| {
                append_snappy_block(output, block?, limit)
            })
        }
        _ => append_snappy_block(Vec::new(), compressed, limit),
    }
}

/// Decompress the records of a batch, unless they take up more than `limit` bytes.
pub(crate) fn decompress(codec: Codec, compressed: &[u8], limit: usize) -> PyResult<Vec<u8>> {
    match codec {
        // Kafka reads gzip with Java's GZIPInputStream, which reads on past the end of
        // the first member.
        Codec::Gzip => read_to_end_within(codec, MultiGzDecoder::new(compressed), limit),
        Codec::Snappy => decompress_snappy(compressed, limit),
        Codec::Lz4 => read_to_end_within(codec, FrameDecoder::new(compressed), limit),
        Codec::Zstd => match zstd::stream::read::Decoder::with_buffer(compressed) {
            Ok(decoder) => read_to_end_within(codec, decoder, limit),
            Err(error) => error_invalid_data(codec, error),
        },
    }
}

fn compress_gzip(data: &[u8]) -> io::Result<Vec<u8>> {
    let mut encoder = GzEncoder::new(Vec::new(), Compression::new(GZIP_LEVEL));
    encoder.write_all(data)?;
    encoder.finish()
}

fn compress_snappy_java(data: &[u8]) -> PyResult<Vec<u8>> {
    let mut encoder = snap::raw::Encoder::new();
    let mut output = SNAPPY_JAVA_MAGIC.to_vec();
    // The format's version, and the oldest version that can read it.
    write_int32(&mut output, 1);
    write_int32(&mut output, 1);
    for chunk in data.chunks(SNAPPY_JAVA_BLOCK_SIZE) {
        let block = encoder.compress_vec(chunk).map_err(io::Error::from)?;
        write_int32(&mut output, narrow(block.len())?);
        output.extend_from_slice(&block);
    }
    Ok(output)
}

/// Kafka's reader requires independent blocks, and Kafka's writer writes blocks of up
/// to 64 KB, without checksums.
fn compress_lz4(data: &[u8]) -> io::Result<Vec<u8>> {
    let frame_info = FrameInfo::new()
        .block_size(BlockSize::Max64KB)
        .block_mode(BlockMode::Independent);
    let mut encoder = FrameEncoder::with_frame_info(frame_info, Vec::new());
    encoder.write_all(data)?;
    Ok(encoder.finish()?)
}

/// Compress the records of a batch in the framing that Kafka's clients write.
pub(crate) fn compress(codec: Codec, data: &[u8]) -> PyResult<Vec<u8>> {
    match codec {
        Codec::Gzip => Ok(compress_gzip(data)?),
        Codec::Snappy => compress_snappy_java(data),
        Codec::Lz4 => Ok(compress_lz4(data)?),
        Codec::Zstd => Ok(zstd::bulk::compress(data, ZSTD_LEVEL)?),
    }
}
