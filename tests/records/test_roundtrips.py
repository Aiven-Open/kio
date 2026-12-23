import datetime
import io

from typing import Final

from hypothesis import given
from hypothesis.strategies import builds
from hypothesis.strategies import from_type
from hypothesis.strategies import integers
from hypothesis.strategies import lists

from kio.records.readers import read_batch
from kio.records.schema import NewRecordBatch
from kio.records.schema import Record
from kio.records.schema import RecordBatch
from kio.records.writers import write_new_batch
from kio.static.primitive import TZAwareMicros
from kio.static.primitive import i8
from kio.static.primitive import i16
from kio.static.primitive import i32
from kio.static.primitive import i64

epoch: Final = datetime.datetime.fromtimestamp(0, datetime.UTC)
max_timestamp_ms: Final = (
    datetime.datetime.max.replace(tzinfo=datetime.UTC) - epoch
) // datetime.timedelta(milliseconds=1)


def timestamp_from_milliseconds(timestamp_ms: int) -> TZAwareMicros:
    return TZAwareMicros.parse(epoch + datetime.timedelta(milliseconds=timestamp_ms))


@given(
    builds(
        NewRecordBatch,
        records=lists(
            builds(
                Record,
                # The offsets field is an i64 field, but logically all values in the i64
                # space cannot be supported as it breaks RecordBatch.last_offset_delta.
                # Alternatively we could do something more fancy here to limit the
                # actual delta between lowest and highest generated.
                offset=integers(min_value=0, max_value=i32.__high__),
                timestamp=integers(0, max_timestamp_ms).map(
                    timestamp_from_milliseconds
                ),
            ),
            min_size=1,
        ).map(tuple),
        attributes=builds(
            lambda attributes, codec: i16(
                attributes & ~RecordBatch.compression_codec_mask | codec
            ),
            from_type(i16),
            integers(min_value=0, max_value=4),
        ),
    )
)
def test_roundtrip_new_record_batch(new_record_batch: NewRecordBatch) -> None:
    with io.BytesIO() as buffer:
        write_new_batch(buffer, new_record_batch)
        batch_bytes = buffer.getvalue()

    result, _ = read_batch(batch_bytes, 0)

    assert result.producer_id == new_record_batch.producer_id
    assert result.producer_epoch == new_record_batch.producer_epoch
    assert result.partition_leader_epoch == new_record_batch.partition_leader_epoch
    assert result.base_sequence == new_record_batch.base_sequence
    assert result.records == new_record_batch.records
    assert result.attributes == new_record_batch.attributes


def test_roundtrip_keeps_timestamp_milliseconds() -> None:
    new_batch = NewRecordBatch(
        producer_id=i64(-1),
        producer_epoch=i16(-1),
        base_sequence=i32(-1),
        attributes=i16(0),
        records=(
            Record(
                attributes=i8(0),
                # Converting this timestamp through a float yields one millisecond
                # less.
                timestamp=timestamp_from_milliseconds(1_073_852_443_199),
                offset=i64(0),
                key=None,
                value=b"",
                headers=(),
            ),
        ),
    )

    with io.BytesIO() as buffer:
        write_new_batch(buffer, new_batch)
        result, _ = read_batch(buffer.getvalue(), 0)

    assert result.base_timestamp == 1_073_852_443_199
    assert result.max_timestamp == 1_073_852_443_199
    (record,) = result.records
    assert record.timestamp == datetime.datetime(
        2004, 1, 11, 20, 20, 43, 199000, tzinfo=datetime.UTC
    )
