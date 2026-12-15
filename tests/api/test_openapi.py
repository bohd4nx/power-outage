from typing import Any

import pytest
from fastapi.testclient import TestClient

OPERATIONS = {
    "/v1/regions": {"200", "304", "422", "503"},
    "/v1/notices": {"200", "304", "422", "503"},
    "/v1/sources": {"200", "304", "422", "503"},
    "/v1/schedules": {"200", "304", "404", "422", "503"},
    "/v1/queues": {"200", "404", "422", "503"},
    "/v1/schedules/now": {"200", "404", "422", "503"},
}
OWN_SCHEMAS = [
    "Day",
    "ErrorResponse",
    "Freshness",
    "NoticeKind",
    "NoticeResponse",
    "Power",
    "QueueOutlook",
    "Region",
    "RegionInfo",
    "RegionQueues",
    "RegionScheduleResponse",
    "SourceHealth",
    "SourceSchedule",
    "SourceStatus",
]


@pytest.fixture
def document(client: TestClient) -> dict[str, Any]:
    document: dict[str, Any] = client.get("/openapi.json").json()
    return document


def test_docs_and_the_openapi_document_are_public(client: TestClient) -> None:
    assert client.get("/docs").status_code == 200
    assert client.get("/openapi.json").status_code == 200


def test_the_document_lists_exactly_the_public_read_operations(
    document: dict[str, Any],
) -> None:
    operations = {
        (path, method) for path, item in document["paths"].items() for method in item
    }

    assert operations == {(path, "get") for path in OPERATIONS}


def test_the_application_is_described_and_its_tags_are_documented(
    document: dict[str, Any],
) -> None:
    tags = {tag["name"]: tag["description"] for tag in document["tags"]}

    assert document["info"]["description"]
    assert set(tags) == {"schedules", "regions", "notices", "sources"}
    assert all(tags.values())


@pytest.mark.parametrize("path", list(OPERATIONS))
class TestOperation:
    def test_it_has_a_summary_a_description_and_a_tag(
        self, document: dict[str, Any], path: str
    ) -> None:
        operation = document["paths"][path]["get"]

        assert operation["summary"]
        assert operation["description"]
        assert operation["tags"]

    def test_it_documents_every_response_it_can_give(
        self, document: dict[str, Any], path: str
    ) -> None:
        responses = document["paths"][path]["get"]["responses"]

        assert OPERATIONS[path] <= set(responses)
        assert all(response["description"] for response in responses.values())

    def test_it_documents_retry_after_on_503(
        self, document: dict[str, Any], path: str
    ) -> None:
        response = document["paths"][path]["get"]["responses"]["503"]

        assert "Retry-After" in response["headers"]

    def test_every_query_and_header_parameter_is_described(
        self, document: dict[str, Any], path: str
    ) -> None:
        parameters = document["paths"][path]["get"].get("parameters", [])
        described = [
            bool(parameter.get("description"))
            for parameter in parameters
            if parameter["in"] != "path"
        ]

        assert all(described)


@pytest.mark.parametrize("path", ["/v1/queues", "/v1/schedules/now"])
def test_the_region_parameter_is_described(document: dict[str, Any], path: str) -> None:
    parameters = document["paths"][path]["get"]["parameters"]
    (region,) = [parameter for parameter in parameters if parameter["name"] == "region"]

    assert region["description"]


@pytest.mark.parametrize("name", OWN_SCHEMAS)
def test_every_schema_is_described_down_to_its_fields(
    document: dict[str, Any], name: str
) -> None:
    schema = document["components"]["schemas"][name]
    undescribed = [
        field
        for field, definition in schema.get("properties", {}).items()
        if not definition.get("description")
    ]

    assert schema["description"]
    assert undescribed == []


def test_the_documents_carry_examples(document: dict[str, Any]) -> None:
    schemas = document["components"]["schemas"]
    now_parameters = document["paths"]["/v1/schedules/now"]["get"]["parameters"]
    (queue,) = [
        parameter for parameter in now_parameters if parameter["name"] == "queue"
    ]

    assert schemas["NoticeResponse"]["examples"]
    assert schemas["RegionScheduleResponse"]["properties"]["days"]["examples"]
    assert schemas["ErrorResponse"]["properties"]["detail"]["examples"]
    assert queue["schema"]["examples"] == ["1.1"]


def test_every_successful_v1_response_documents_its_cache_headers(
    document: dict[str, Any],
) -> None:
    for path in OPERATIONS:
        ok = document["paths"][path]["get"]["responses"]["200"]

        assert set(ok["headers"]) == {"ETag", "Cache-Control"}, path
