import json
import logging

import pytest
from fastapi.testclient import TestClient

from gateway.config import Settings
from gateway.main import create_app
from gateway.observe import FORM_BYTES

ORIGIN = "http://web.test"


@pytest.fixture
def client() -> TestClient:
    return TestClient(create_app(Settings(cors_origins=ORIGIN, max_audio_bytes=10)))


def test_logs_each_request_without_personal_details(
    client: TestClient, caplog: pytest.LogCaptureFixture
) -> None:
    with caplog.at_level(logging.INFO, logger="gateway.access"):
        response = client.post("/speak", json={"text": "രഹസ്യം"})
        client.get("/health")
    lines = [record.message for record in caplog.records if record.name == "gateway.access"]
    assert len(lines) == 1
    entry = json.loads(lines[0])
    assert entry.pop("ms") >= 0
    request_id = response.headers["X-Request-ID"]
    expected = {"request_id": request_id, "method": "POST", "route": "/speak", "status": 503}
    assert entry == expected


def test_metrics_group_unknown_addresses(client: TestClient) -> None:
    client.get("/health")
    client.get("/secret-1")
    client.get("/secret-2")
    text = client.get("/metrics").text
    health = 'gateway_request_seconds_count{method="GET",route="/health",status="200"} 1.0'
    other = 'gateway_request_seconds_count{method="other",route="other",status="404"} 2.0'
    assert health in text
    assert other in text
    assert "secret" not in text


def test_refuses_a_large_upload_before_reading_it(client: TestClient) -> None:
    headers = {"Content-Length": str(10 + FORM_BYTES + 1), "Origin": ORIGIN}
    response = client.post("/transcribe", content=b"x", headers=headers)
    assert response.status_code == 413
    # The page can read the message only with this header.
    assert response.headers["access-control-allow-origin"] == ORIGIN


def test_refuses_an_upload_of_unknown_length(client: TestClient) -> None:
    assert client.post("/transcribe", content=iter([b"x"])).status_code == 411
