import asyncio
import datetime
import io
import secrets

from asyncio import StreamReader
from asyncio import StreamWriter
from contextlib import closing
from typing import Any
from typing import Final
from typing import TypeVar
from typing import assert_type
from unittest import mock

import pytest

from typing_extensions import Buffer

from kio.records.readers import read_batch
from kio.records.schema import NewRecordBatch
from kio.records.schema import Record
from kio.records.schema import RecordBatch
from kio.records.schema import RecordHeader
from kio.records.writers import write_new_batch
from kio.schema.api_versions.v2 import request as api_versions_v2_request
from kio.schema.api_versions.v2 import response as api_versions_v2_response
from kio.schema.api_versions.v3 import request as api_versions_v3_request
from kio.schema.api_versions.v3 import response as api_versions_v3_response
from kio.schema.create_topics.v7 import CreateTopicsRequest
from kio.schema.create_topics.v7 import CreateTopicsResponse
from kio.schema.create_topics.v7.request import CreatableTopic
from kio.schema.create_topics.v7.request import CreatableTopicConfig
from kio.schema.create_topics.v7.response import CreatableTopicResult
from kio.schema.delete_topics.v6 import DeleteTopicsRequest
from kio.schema.delete_topics.v6 import DeleteTopicsResponse
from kio.schema.delete_topics.v6.request import DeleteTopicState
from kio.schema.delete_topics.v6.response import DeletableTopicResult
from kio.schema.errors import ErrorCode
from kio.schema.fetch.v13.request import FetchPartition
from kio.schema.fetch.v13.request import FetchRequest
from kio.schema.fetch.v13.request import FetchTopic
from kio.schema.fetch.v13.response import FetchResponse
from kio.schema.list_offsets.v8 import ListOffsetsRequest
from kio.schema.list_offsets.v8 import ListOffsetsResponse
from kio.schema.list_offsets.v8.request import ListOffsetsPartition
from kio.schema.list_offsets.v8.request import ListOffsetsTopic
from kio.schema.metadata.v5 import request as metadata_v5_request
from kio.schema.metadata.v5 import response as metadata_v5_response
from kio.schema.metadata.v12 import request as metadata_v12_request
from kio.schema.metadata.v12 import response as metadata_v12_response
from kio.schema.produce.v9.request import PartitionProduceData
from kio.schema.produce.v9.request import ProduceRequest
from kio.schema.produce.v9.request import TopicProduceData
from kio.schema.produce.v9.response import ProduceResponse
from kio.schema.types import BrokerId
from kio.schema.types import TopicName
from kio.schema.types import TransactionalId
from kio.serial import entity_reader
from kio.serial import entity_writer
from kio.serial.readers import read_int32
from kio.serial.writers import Writable
from kio.serial.writers import write_int32
from kio.static.constants import uuid_zero
from kio.static.primitive import Records
from kio.static.primitive import TZAwareMicros
from kio.static.primitive import i8
from kio.static.primitive import i16
from kio.static.primitive import i32
from kio.static.primitive import i32Timedelta
from kio.static.primitive import i64
from kio.static.protocol import RequestPayload
from kio.static.protocol import ResponsePayload

from . import fixtures
from .read import read
from .records.fixtures import codec_ids

pytestmark = pytest.mark.integration

timedelta_zero: Final = i32Timedelta.parse(datetime.timedelta())


def write_request_header(
    buffer: Writable,
    payload: RequestPayload,
    correlation_id: i32,
    client_id: str | None,
) -> None:
    header_schema = payload.__header_schema__
    header = header_schema(
        request_api_key=payload.__api_key__,
        request_api_version=payload.__version__,
        correlation_id=correlation_id,
        client_id=client_id,
    )
    entity_writer(header_schema)(buffer, header)


async def send(
    stream: StreamWriter,
    payload: RequestPayload,
    correlation_id: i32,
) -> None:
    write_request = entity_writer(type(payload))

    # Write header and payload to a temporary in-memory buffer, this is necessary
    # because we need to be able to determine the byte size of the full message.
    buffer = io.BytesIO()
    write_request_header(
        buffer=buffer,
        payload=payload,
        correlation_id=correlation_id,
        client_id="test-integration",
    )
    write_request(buffer, payload)

    # Write message size.
    write_int32(stream, i32(buffer.tell()))

    # Write message to connection stream.
    buffer.seek(0)
    stream.write(buffer.getvalue())

    # Draining the stream to make sure full message is sent.
    await stream.drain()


class CorrelationIdMismatch(RuntimeError): ...


async def read_response_bytes(stream: StreamReader) -> memoryview:
    response_length_bytes = memoryview(await stream.readexactly(4))
    response_length, remaining = read(read_int32, response_length_bytes)
    assert bytes(remaining) == b""
    return memoryview(await stream.readexactly(response_length))


R = TypeVar("R", bound=ResponsePayload)


def parse_response(
    buffer: Buffer,
    response_type: type[R],
    correlation_id: i32,
) -> tuple[R, memoryview]:
    header_schema: Any = response_type.__header_schema__
    read_header = entity_reader(header_schema)
    header, remaining = read(read_header, buffer)

    if header.correlation_id != correlation_id:
        raise CorrelationIdMismatch

    read_payload = entity_reader(response_type)
    return read(read_payload, remaining)


async def make_request(
    request: RequestPayload,
    response_type: type[R],
) -> R:
    correlation_id = i32(secrets.randbelow(i32.__high__ + 1))
    stream_reader, stream_writer = await asyncio.open_connection(
        host="127.0.0.1",
        port=9092,
    )

    # We use asynchronous facilities to send the request and read the raw response into
    # a BytesIO buffer.
    with closing(stream_writer):
        async with asyncio.timeout(10):
            await send(stream_writer, request, correlation_id)
            response_bytes = await read_response_bytes(stream_reader)

    # After this point, the connection is closed, and we're synchronously reading the
    # response from the in-memory buffer.
    with response_bytes as open_message_buffer:
        response, remaining = parse_response(
            open_message_buffer,
            response_type,
            correlation_id,
        )
        assert bytes(remaining) == b""

    return response


async def test_roundtrip_api_versions_v3() -> None:
    response = await make_request(
        request=api_versions_v3_request.ApiVersionsRequest(
            client_software_name="foo123",
            client_software_version="foo123",
        ),
        response_type=api_versions_v3_response.ApiVersionsResponse,
    )
    ApiVersion = api_versions_v3_response.ApiVersion
    assert response == api_versions_v3_response.ApiVersionsResponse(
        error_code=ErrorCode.none,
        throttle_time=timedelta_zero,
        supported_features=(
            api_versions_v3_response.SupportedFeatureKey(
                name="metadata.version",
                min_version=i16(7),
                max_version=i16(33),
            ),
        ),
        finalized_features=(
            api_versions_v3_response.FinalizedFeatureKey(
                name="group.version",
                min_version_level=i16(1),
                max_version_level=i16(1),
            ),
            api_versions_v3_response.FinalizedFeatureKey(
                name="streams.version",
                min_version_level=i16(1),
                max_version_level=i16(1),
            ),
            api_versions_v3_response.FinalizedFeatureKey(
                name="transaction.version",
                min_version_level=i16(2),
                max_version_level=i16(2),
            ),
            api_versions_v3_response.FinalizedFeatureKey(
                name="eligible.leader.replicas.version",
                min_version_level=i16(1),
                max_version_level=i16(1),
            ),
            api_versions_v3_response.FinalizedFeatureKey(
                name="share.version",
                min_version_level=i16(2),
                max_version_level=i16(2),
            ),
            api_versions_v3_response.FinalizedFeatureKey(
                name="metadata.version",
                min_version_level=i16(33),
                max_version_level=i16(33),
            ),
        ),
        finalized_features_epoch=mock.ANY,
        api_keys=(
            ApiVersion(api_key=i16(0), min_version=i16(0), max_version=i16(13)),
            ApiVersion(api_key=i16(1), min_version=i16(4), max_version=i16(18)),
            ApiVersion(api_key=i16(2), min_version=i16(1), max_version=i16(11)),
            ApiVersion(api_key=i16(3), min_version=i16(0), max_version=i16(13)),
            ApiVersion(api_key=i16(8), min_version=i16(2), max_version=i16(10)),
            ApiVersion(api_key=i16(9), min_version=i16(1), max_version=i16(10)),
            ApiVersion(api_key=i16(10), min_version=i16(0), max_version=i16(6)),
            ApiVersion(api_key=i16(11), min_version=i16(0), max_version=i16(9)),
            ApiVersion(api_key=i16(12), min_version=i16(0), max_version=i16(4)),
            ApiVersion(api_key=i16(13), min_version=i16(0), max_version=i16(5)),
            ApiVersion(api_key=i16(14), min_version=i16(0), max_version=i16(5)),
            ApiVersion(api_key=i16(15), min_version=i16(0), max_version=i16(6)),
            ApiVersion(api_key=i16(16), min_version=i16(0), max_version=i16(5)),
            ApiVersion(api_key=i16(17), min_version=i16(0), max_version=i16(1)),
            ApiVersion(api_key=i16(18), min_version=i16(0), max_version=i16(5)),
            ApiVersion(api_key=i16(19), min_version=i16(2), max_version=i16(7)),
            ApiVersion(api_key=i16(20), min_version=i16(1), max_version=i16(6)),
            ApiVersion(api_key=i16(21), min_version=i16(0), max_version=i16(2)),
            ApiVersion(api_key=i16(22), min_version=i16(0), max_version=i16(5)),
            ApiVersion(api_key=i16(23), min_version=i16(2), max_version=i16(4)),
            ApiVersion(api_key=i16(24), min_version=i16(0), max_version=i16(5)),
            ApiVersion(api_key=i16(25), min_version=i16(0), max_version=i16(4)),
            ApiVersion(api_key=i16(26), min_version=i16(0), max_version=i16(5)),
            ApiVersion(api_key=i16(27), min_version=i16(1), max_version=i16(2)),
            ApiVersion(api_key=i16(28), min_version=i16(0), max_version=i16(6)),
            ApiVersion(api_key=i16(29), min_version=i16(1), max_version=i16(3)),
            ApiVersion(api_key=i16(30), min_version=i16(1), max_version=i16(3)),
            ApiVersion(api_key=i16(31), min_version=i16(1), max_version=i16(3)),
            ApiVersion(api_key=i16(32), min_version=i16(1), max_version=i16(4)),
            ApiVersion(api_key=i16(33), min_version=i16(0), max_version=i16(2)),
            ApiVersion(api_key=i16(34), min_version=i16(1), max_version=i16(2)),
            ApiVersion(api_key=i16(35), min_version=i16(1), max_version=i16(5)),
            ApiVersion(api_key=i16(36), min_version=i16(0), max_version=i16(2)),
            ApiVersion(api_key=i16(37), min_version=i16(0), max_version=i16(3)),
            ApiVersion(api_key=i16(38), min_version=i16(1), max_version=i16(3)),
            ApiVersion(api_key=i16(39), min_version=i16(1), max_version=i16(2)),
            ApiVersion(api_key=i16(40), min_version=i16(1), max_version=i16(2)),
            ApiVersion(api_key=i16(41), min_version=i16(1), max_version=i16(3)),
            ApiVersion(api_key=i16(42), min_version=i16(0), max_version=i16(3)),
            ApiVersion(api_key=i16(43), min_version=i16(0), max_version=i16(2)),
            ApiVersion(api_key=i16(44), min_version=i16(0), max_version=i16(1)),
            ApiVersion(api_key=i16(45), min_version=i16(0), max_version=i16(1)),
            ApiVersion(api_key=i16(46), min_version=i16(0), max_version=i16(0)),
            ApiVersion(api_key=i16(47), min_version=i16(0), max_version=i16(0)),
            ApiVersion(api_key=i16(48), min_version=i16(0), max_version=i16(1)),
            ApiVersion(api_key=i16(49), min_version=i16(0), max_version=i16(1)),
            ApiVersion(api_key=i16(50), min_version=i16(0), max_version=i16(0)),
            ApiVersion(api_key=i16(51), min_version=i16(0), max_version=i16(0)),
            ApiVersion(api_key=i16(55), min_version=i16(0), max_version=i16(2)),
            ApiVersion(api_key=i16(57), min_version=i16(0), max_version=i16(2)),
            ApiVersion(api_key=i16(60), min_version=i16(0), max_version=i16(2)),
            ApiVersion(api_key=i16(61), min_version=i16(0), max_version=i16(0)),
            ApiVersion(api_key=i16(64), min_version=i16(0), max_version=i16(0)),
            ApiVersion(api_key=i16(65), min_version=i16(0), max_version=i16(0)),
            ApiVersion(api_key=i16(66), min_version=i16(0), max_version=i16(2)),
            ApiVersion(api_key=i16(68), min_version=i16(0), max_version=i16(1)),
            ApiVersion(api_key=i16(69), min_version=i16(0), max_version=i16(1)),
            ApiVersion(api_key=i16(74), min_version=i16(0), max_version=i16(1)),
            ApiVersion(api_key=i16(75), min_version=i16(0), max_version=i16(0)),
            ApiVersion(api_key=i16(76), min_version=i16(1), max_version=i16(1)),
            ApiVersion(api_key=i16(77), min_version=i16(1), max_version=i16(1)),
            ApiVersion(api_key=i16(78), min_version=i16(1), max_version=i16(2)),
            ApiVersion(api_key=i16(79), min_version=i16(1), max_version=i16(2)),
            ApiVersion(api_key=i16(80), min_version=i16(0), max_version=i16(1)),
            ApiVersion(api_key=i16(81), min_version=i16(0), max_version=i16(0)),
            ApiVersion(api_key=i16(83), min_version=i16(0), max_version=i16(0)),
            ApiVersion(api_key=i16(84), min_version=i16(0), max_version=i16(0)),
            ApiVersion(api_key=i16(85), min_version=i16(0), max_version=i16(1)),
            ApiVersion(api_key=i16(86), min_version=i16(0), max_version=i16(0)),
            ApiVersion(api_key=i16(87), min_version=i16(0), max_version=i16(1)),
            ApiVersion(api_key=i16(88), min_version=i16(0), max_version=i16(1)),
            ApiVersion(api_key=i16(89), min_version=i16(0), max_version=i16(1)),
            ApiVersion(api_key=i16(90), min_version=i16(0), max_version=i16(1)),
            ApiVersion(api_key=i16(91), min_version=i16(0), max_version=i16(0)),
            ApiVersion(api_key=i16(92), min_version=i16(0), max_version=i16(0)),
            ApiVersion(api_key=i16(93), min_version=i16(0), max_version=i16(0)),
            ApiVersion(api_key=i16(94), min_version=i16(0), max_version=i16(0)),
        ),
        zk_migration_ready=False,
    )


async def test_roundtrip_api_versions_v2() -> None:
    response = await make_request(
        request=api_versions_v2_request.ApiVersionsRequest(),
        response_type=api_versions_v2_response.ApiVersionsResponse,
    )
    ApiVersion = api_versions_v2_response.ApiVersion
    assert response == api_versions_v2_response.ApiVersionsResponse(
        error_code=ErrorCode.none,
        throttle_time=timedelta_zero,
        api_keys=(
            ApiVersion(api_key=i16(0), min_version=i16(0), max_version=i16(13)),
            ApiVersion(api_key=i16(1), min_version=i16(4), max_version=i16(18)),
            ApiVersion(api_key=i16(2), min_version=i16(1), max_version=i16(11)),
            ApiVersion(api_key=i16(3), min_version=i16(0), max_version=i16(13)),
            ApiVersion(api_key=i16(8), min_version=i16(2), max_version=i16(10)),
            ApiVersion(api_key=i16(9), min_version=i16(1), max_version=i16(10)),
            ApiVersion(api_key=i16(10), min_version=i16(0), max_version=i16(6)),
            ApiVersion(api_key=i16(11), min_version=i16(0), max_version=i16(9)),
            ApiVersion(api_key=i16(12), min_version=i16(0), max_version=i16(4)),
            ApiVersion(api_key=i16(13), min_version=i16(0), max_version=i16(5)),
            ApiVersion(api_key=i16(14), min_version=i16(0), max_version=i16(5)),
            ApiVersion(api_key=i16(15), min_version=i16(0), max_version=i16(6)),
            ApiVersion(api_key=i16(16), min_version=i16(0), max_version=i16(5)),
            ApiVersion(api_key=i16(17), min_version=i16(0), max_version=i16(1)),
            ApiVersion(api_key=i16(18), min_version=i16(0), max_version=i16(5)),
            ApiVersion(api_key=i16(19), min_version=i16(2), max_version=i16(7)),
            ApiVersion(api_key=i16(20), min_version=i16(1), max_version=i16(6)),
            ApiVersion(api_key=i16(21), min_version=i16(0), max_version=i16(2)),
            ApiVersion(api_key=i16(22), min_version=i16(0), max_version=i16(5)),
            ApiVersion(api_key=i16(23), min_version=i16(2), max_version=i16(4)),
            ApiVersion(api_key=i16(24), min_version=i16(0), max_version=i16(5)),
            ApiVersion(api_key=i16(25), min_version=i16(0), max_version=i16(4)),
            ApiVersion(api_key=i16(26), min_version=i16(0), max_version=i16(5)),
            ApiVersion(api_key=i16(27), min_version=i16(1), max_version=i16(2)),
            ApiVersion(api_key=i16(28), min_version=i16(0), max_version=i16(6)),
            ApiVersion(api_key=i16(29), min_version=i16(1), max_version=i16(3)),
            ApiVersion(api_key=i16(30), min_version=i16(1), max_version=i16(3)),
            ApiVersion(api_key=i16(31), min_version=i16(1), max_version=i16(3)),
            ApiVersion(api_key=i16(32), min_version=i16(1), max_version=i16(4)),
            ApiVersion(api_key=i16(33), min_version=i16(0), max_version=i16(2)),
            ApiVersion(api_key=i16(34), min_version=i16(1), max_version=i16(2)),
            ApiVersion(api_key=i16(35), min_version=i16(1), max_version=i16(5)),
            ApiVersion(api_key=i16(36), min_version=i16(0), max_version=i16(2)),
            ApiVersion(api_key=i16(37), min_version=i16(0), max_version=i16(3)),
            ApiVersion(api_key=i16(38), min_version=i16(1), max_version=i16(3)),
            ApiVersion(api_key=i16(39), min_version=i16(1), max_version=i16(2)),
            ApiVersion(api_key=i16(40), min_version=i16(1), max_version=i16(2)),
            ApiVersion(api_key=i16(41), min_version=i16(1), max_version=i16(3)),
            ApiVersion(api_key=i16(42), min_version=i16(0), max_version=i16(3)),
            ApiVersion(api_key=i16(43), min_version=i16(0), max_version=i16(2)),
            ApiVersion(api_key=i16(44), min_version=i16(0), max_version=i16(1)),
            ApiVersion(api_key=i16(45), min_version=i16(0), max_version=i16(1)),
            ApiVersion(api_key=i16(46), min_version=i16(0), max_version=i16(0)),
            ApiVersion(api_key=i16(47), min_version=i16(0), max_version=i16(0)),
            ApiVersion(api_key=i16(48), min_version=i16(0), max_version=i16(1)),
            ApiVersion(api_key=i16(49), min_version=i16(0), max_version=i16(1)),
            ApiVersion(api_key=i16(50), min_version=i16(0), max_version=i16(0)),
            ApiVersion(api_key=i16(51), min_version=i16(0), max_version=i16(0)),
            ApiVersion(api_key=i16(55), min_version=i16(0), max_version=i16(2)),
            ApiVersion(api_key=i16(57), min_version=i16(0), max_version=i16(2)),
            ApiVersion(api_key=i16(60), min_version=i16(0), max_version=i16(2)),
            ApiVersion(api_key=i16(61), min_version=i16(0), max_version=i16(0)),
            ApiVersion(api_key=i16(64), min_version=i16(0), max_version=i16(0)),
            ApiVersion(api_key=i16(65), min_version=i16(0), max_version=i16(0)),
            ApiVersion(api_key=i16(66), min_version=i16(0), max_version=i16(2)),
            ApiVersion(api_key=i16(68), min_version=i16(0), max_version=i16(1)),
            ApiVersion(api_key=i16(69), min_version=i16(0), max_version=i16(1)),
            ApiVersion(api_key=i16(74), min_version=i16(0), max_version=i16(1)),
            ApiVersion(api_key=i16(75), min_version=i16(0), max_version=i16(0)),
            ApiVersion(api_key=i16(76), min_version=i16(1), max_version=i16(1)),
            ApiVersion(api_key=i16(77), min_version=i16(1), max_version=i16(1)),
            ApiVersion(api_key=i16(78), min_version=i16(1), max_version=i16(2)),
            ApiVersion(api_key=i16(79), min_version=i16(1), max_version=i16(2)),
            ApiVersion(api_key=i16(80), min_version=i16(0), max_version=i16(1)),
            ApiVersion(api_key=i16(81), min_version=i16(0), max_version=i16(0)),
            ApiVersion(api_key=i16(83), min_version=i16(0), max_version=i16(0)),
            ApiVersion(api_key=i16(84), min_version=i16(0), max_version=i16(0)),
            ApiVersion(api_key=i16(85), min_version=i16(0), max_version=i16(1)),
            ApiVersion(api_key=i16(86), min_version=i16(0), max_version=i16(0)),
            ApiVersion(api_key=i16(87), min_version=i16(0), max_version=i16(1)),
            ApiVersion(api_key=i16(88), min_version=i16(0), max_version=i16(1)),
            ApiVersion(api_key=i16(89), min_version=i16(0), max_version=i16(1)),
            ApiVersion(api_key=i16(90), min_version=i16(0), max_version=i16(1)),
            ApiVersion(api_key=i16(91), min_version=i16(0), max_version=i16(0)),
            ApiVersion(api_key=i16(92), min_version=i16(0), max_version=i16(0)),
            ApiVersion(api_key=i16(93), min_version=i16(0), max_version=i16(0)),
            ApiVersion(api_key=i16(94), min_version=i16(0), max_version=i16(0)),
        ),
    )


async def delete_topic(topic_name: TopicName) -> DeleteTopicsResponse:
    timeout: i32Timedelta = datetime.timedelta(seconds=1)  # type: ignore[assignment]
    return await make_request(
        request=DeleteTopicsRequest(
            topics=(DeleteTopicState(name=topic_name, topic_id=uuid_zero),),
            timeout=timeout,
        ),
        response_type=DeleteTopicsResponse,
    )


async def create_topic(
    topic_name: TopicName,
    configs: tuple[CreatableTopicConfig, ...] = (),
) -> CreateTopicsResponse:
    timeout: i32Timedelta = datetime.timedelta(seconds=1)  # type: ignore[assignment]
    return await make_request(
        request=CreateTopicsRequest(
            topics=(
                CreatableTopic(
                    name=topic_name,
                    num_partitions=i32(3),
                    replication_factor=i16(1),
                    assignments=(),
                    configs=configs,
                ),
            ),
            timeout=timeout,
        ),
        response_type=CreateTopicsResponse,
    )


async def wait_for_partition_leaders(topic: CreatableTopicResult) -> None:
    # The broker applies created topics asynchronously, and takes leadership of their
    # partitions only after it has started including them in metadata responses, so
    # requests made right after creating a topic can fail with not_leader_or_follower.
    request = ListOffsetsRequest(
        replica_id=BrokerId(-1),
        isolation_level=i8(0),
        topics=(
            ListOffsetsTopic(
                name=topic.name,
                partitions=tuple(
                    ListOffsetsPartition(
                        partition_index=i32(partition_index),
                        timestamp=i64(-1),
                    )
                    for partition_index in range(topic.num_partitions)
                ),
            ),
        ),
    )
    async with asyncio.timeout(10):
        while True:
            response = await make_request(request, ListOffsetsResponse)
            (topic_response,) = response.topics
            if all(
                partition.error_code is ErrorCode.none
                for partition in topic_response.partitions
            ):
                return
            await asyncio.sleep(0.1)


async def metadata_v12(topic: TopicName) -> metadata_v12_response.MetadataResponse:
    return await make_request(
        request=metadata_v12_request.MetadataRequest(
            topics=(
                metadata_v12_request.MetadataRequestTopic(
                    topic_id=uuid_zero,
                    name=topic,
                ),
            ),
            allow_auto_topic_creation=True,
            include_topic_authorized_operations=False,
        ),
        response_type=metadata_v12_response.MetadataResponse,
    )


async def metadata_v5() -> metadata_v5_response.MetadataResponse:
    return await make_request(
        request=metadata_v5_request.MetadataRequest(
            topics=(
                metadata_v5_request.MetadataRequestTopic(
                    name=TopicName("le-topic"),
                ),
            ),
        ),
        response_type=metadata_v5_response.MetadataResponse,
    )


async def test_topic_and_metadata_operations() -> None:
    topic_name = TopicName("le-topic")

    # Test delete topic which might or might not exist.
    delete_topics_response = await delete_topic(topic_name)
    assert delete_topics_response == DeleteTopicsResponse(
        throttle_time=timedelta_zero,
        responses=(
            DeletableTopicResult(
                name=topic_name,
                topic_id=mock.ANY,
                error_code=mock.ANY,
                error_message=mock.ANY,
            ),
        ),
    )

    # The previous deletion call should guarantee this call succeeds.
    create_topics_response = await create_topic(topic_name)
    assert create_topics_response == CreateTopicsResponse(
        throttle_time=timedelta_zero,
        topics=(
            CreatableTopicResult(
                name=topic_name,
                topic_id=mock.ANY,
                error_code=ErrorCode.none,
                error_message=None,
                num_partitions=i32(3),
                replication_factor=i16(1),
                configs=mock.ANY,
            ),
        ),
    )
    (created_topic,) = create_topics_response.topics

    await wait_for_partition_leaders(created_topic)
    response_v12 = await metadata_v12(created_topic.name)
    assert response_v12 == metadata_v12_response.MetadataResponse(
        throttle_time=timedelta_zero,
        brokers=(
            metadata_v12_response.MetadataResponseBroker(
                node_id=BrokerId(1),
                host="broker",
                port=i32(9092),
            ),
        ),
        cluster_id=mock.ANY,
        controller_id=BrokerId(1),
        topics=(
            metadata_v12_response.MetadataResponseTopic(
                error_code=ErrorCode.none,
                name=created_topic.name,
                topic_id=created_topic.topic_id,
                partitions=mock.ANY,
            ),
        ),
    )

    # Test also with a legacy format API version, i.e. non-flexible.
    response_v5 = await metadata_v5()
    assert response_v5 == metadata_v5_response.MetadataResponse(
        throttle_time=timedelta_zero,
        brokers=(
            metadata_v5_response.MetadataResponseBroker(
                node_id=BrokerId(1),
                host="broker",
                port=i32(9092),
            ),
        ),
        topics=(
            metadata_v5_response.MetadataResponseTopic(
                error_code=ErrorCode.none,
                name=created_topic.name,
                partitions=mock.ANY,
            ),
        ),
        controller_id=BrokerId(1),
        cluster_id=mock.ANY,
    )


async def test_produce_consume() -> None:
    topic_name = TopicName("le-topic-2")

    # Test delete topic which might or might not exist.
    delete_topics_response = await delete_topic(topic_name)
    assert delete_topics_response == DeleteTopicsResponse(
        throttle_time=timedelta_zero,
        responses=(
            DeletableTopicResult(
                name=topic_name,
                topic_id=mock.ANY,
                error_code=mock.ANY,
                error_message=mock.ANY,
            ),
        ),
    )

    # The previous deletion call should guarantee this call succeeds.
    create_topics_response = await create_topic(topic_name)
    assert create_topics_response == CreateTopicsResponse(
        throttle_time=timedelta_zero,
        topics=(
            CreatableTopicResult(
                name=topic_name,
                topic_id=mock.ANY,
                error_code=ErrorCode.none,
                error_message=None,
                num_partitions=i32(3),
                replication_factor=i16(1),
                configs=mock.ANY,
            ),
        ),
    )
    (created_topic,) = create_topics_response.topics

    await wait_for_partition_leaders(created_topic)
    metadata = await metadata_v12(topic_name)
    (topic,) = metadata.topics
    partition, _, _ = topic.partitions

    produce_request = ProduceRequest(
        transactional_id=TransactionalId("foo"),
        # Note that passing 0 here results in server sending no response at all.
        acks=i16(1),
        timeout=i32Timedelta.parse(datetime.timedelta(seconds=1)),
        topic_data=(
            TopicProduceData(
                name=topic_name,
                partition_data=(
                    PartitionProduceData(
                        index=partition.partition_index,
                        records=fixtures.record_batch_data_v2[0],
                    ),
                ),
            ),
        ),
    )
    produce_response = await make_request(produce_request, ProduceResponse)

    (topic_response,) = produce_response.responses
    assert topic_response.name == topic_name
    (partition_response,) = topic_response.partition_responses
    assert partition_response.error_code is ErrorCode.none

    fetch_request = FetchRequest(
        max_wait=i32Timedelta.parse(datetime.timedelta(seconds=10)),
        min_bytes=i32(0),
        isolation_level=i8(1),
        topics=(
            FetchTopic(
                topic_id=topic.topic_id,
                partitions=(
                    FetchPartition(
                        partition=partition.partition_index,
                        fetch_offset=i64(0),
                        partition_max_bytes=i32(104_857_600),
                    ),
                ),
            ),
        ),
        forgotten_topics_data=(),
    )

    fetch_response = await make_request(fetch_request, FetchResponse)

    assert_type(fetch_response, FetchResponse)
    assert fetch_response.error_code is ErrorCode.none
    (fetch_topic_response,) = fetch_response.responses
    assert fetch_topic_response.topic_id == topic.topic_id
    (fetch_partition,) = fetch_topic_response.partitions
    assert fetch_partition.partition_index == partition.partition_index
    assert fetch_partition.error_code is ErrorCode.none
    # Compare record batch excluding baseOffset, batchLength, and partitionLeaderEpoch.
    assert fetch_partition.records is not None
    assert fetch_partition.records[16:] == fixtures.record_batch_data_v2[0][16:]


async def recreate_topic(
    topic_name: TopicName,
    configs: tuple[CreatableTopicConfig, ...],
) -> CreatableTopicResult:
    await delete_topic(topic_name)
    create_topics_response = await create_topic(topic_name, configs)
    (created_topic,) = create_topics_response.topics
    assert created_topic.error_code is ErrorCode.none
    await wait_for_partition_leaders(created_topic)
    return created_topic


async def produce(topic: CreatableTopicResult, records: Records) -> None:
    produce_response = await make_request(
        ProduceRequest(
            transactional_id=None,
            acks=i16(1),
            timeout=i32Timedelta.parse(datetime.timedelta(seconds=1)),
            topic_data=(
                TopicProduceData(
                    name=topic.name,
                    partition_data=(
                        PartitionProduceData(index=i32(0), records=records),
                    ),
                ),
            ),
        ),
        ProduceResponse,
    )
    (topic_response,) = produce_response.responses
    (partition_response,) = topic_response.partition_responses
    assert partition_response.error_code is ErrorCode.none


async def fetch(topic: CreatableTopicResult) -> Records:
    fetch_response = await make_request(
        FetchRequest(
            max_wait=i32Timedelta.parse(datetime.timedelta(seconds=10)),
            min_bytes=i32(0),
            isolation_level=i8(1),
            topics=(
                FetchTopic(
                    topic_id=topic.topic_id,
                    partitions=(
                        FetchPartition(
                            partition=i32(0),
                            fetch_offset=i64(0),
                            partition_max_bytes=i32(104_857_600),
                        ),
                    ),
                ),
            ),
            forgotten_topics_data=(),
        ),
        FetchResponse,
    )
    (topic_response,) = fetch_response.responses
    (partition_response,) = topic_response.partitions
    assert partition_response.error_code is ErrorCode.none
    assert partition_response.records is not None
    return partition_response.records


# The values are long enough for Kafka to split them across several snappy and LZ4
# blocks.
compressible_records: Final = tuple(
    Record(
        attributes=i8(0),
        timestamp=TZAwareMicros.parse(
            datetime.datetime(2026, 12, 23, offset, tzinfo=datetime.UTC)
        ),
        offset=i64(offset),
        key=f"key-{offset}".encode(),
        value=bytes(range(256)) * 400,
        headers=(RecordHeader(key=b"offset", value=str(offset).encode()),),
    )
    for offset in range(3)
)


def encode_new_batch(records: tuple[Record, ...], attributes: i16) -> Records:
    with io.BytesIO() as buffer:
        write_new_batch(
            buffer,
            NewRecordBatch(
                producer_id=i64(-1),
                producer_epoch=i16(-1),
                base_sequence=i32(-1),
                attributes=attributes,
                records=records,
            ),
        )
        return Records.parse(buffer.getvalue())


@pytest.mark.parametrize(("codec_name", "codec_id"), codec_ids.items())
async def test_reads_batches_that_kafka_compresses(
    codec_name: str,
    codec_id: int,
) -> None:
    topic = await recreate_topic(
        TopicName(f"le-topic-kafka-compressed-{codec_name}"),
        (CreatableTopicConfig(name="compression.type", value=codec_name),),
    )
    await produce(topic, encode_new_batch(compressible_records, i16(0)))

    records = await fetch(topic)
    batch, size = read_batch(records, 0)

    assert size == len(records)
    assert batch.attributes & RecordBatch.compression_codec_mask == codec_id
    assert batch.records == compressible_records


@pytest.mark.parametrize(("codec_name", "codec_id"), codec_ids.items())
async def test_kafka_accepts_batches_that_kio_compresses(
    codec_name: str,
    codec_id: int,
) -> None:
    topic = await recreate_topic(TopicName(f"le-topic-kio-compressed-{codec_name}"), ())
    produced = encode_new_batch(compressible_records, i16(codec_id))
    produced_batch, _ = read_batch(produced, 0)
    await produce(topic, produced)

    records = await fetch(topic)
    batch, size = read_batch(records, 0)

    assert size == len(records)
    # Kafka stores the batch as kio compressed it, under the same checksum.
    assert batch.crc == produced_batch.crc
    assert batch.attributes == codec_id
    assert batch.records == compressible_records
