"""Tests for the LLM API endpoints."""

from collections.abc import AsyncIterator


class FakeBreaker:
    @property
    def state(self):
        return "closed"


class FakeLLM:
    """Fake gateway for testing without external API calls."""

    def __init__(self):
        self.providers = {
            "fake": {
                "key": "test-key",
                "model": "fake-model",
                "base_url": "https://example.test",
            }
        }
        self.breakers = {"fake": FakeBreaker()}

    async def generate(self, messages, temperature=0.2, max_tokens=1024):
        return {
            "provider": "fake",
            "choices": [
                {
                    "message": {
                        "role": "assistant",
                        "content": "Hello from FakeLLM",
                    }
                }
            ],
            "usage": {
                "prompt_tokens": 5,
                "completion_tokens": 4,
            },
        }

    async def stream(self, messages, temperature=0.2, max_tokens=1024) -> AsyncIterator[str]:
        yield "Hello "
        yield "from FakeLLM"

    def get_usage(self):
        return {
            "requests": 1,
            "successful_requests": 1,
            "failed_requests": 0,
            "prompt_tokens": 5,
            "completion_tokens": 4,
        }

    async def close(self):
        pass


def test_chat_endpoint(client):
    from homesure.api.deps import get_db_session

    class TestDBSession:
        def __init__(self):
            self.records = []

        def add(self, record):
            self.records.append(record)

        async def commit(self):
            pass

    async def fake_db_session():
        yield TestDBSession()

    client.app.dependency_overrides[get_db_session] = fake_db_session
    client.app.state.llm_gateway = FakeLLM()

    response = client.post(
        "/v1/chat",
        json={"messages": [{"role": "user", "content": "Hello"}]},
    )

    assert response.status_code == 200
    assert response.json()["provider"] == "fake"


def test_usage_endpoint(client):
    from homesure.api.deps import get_db_session

    class FakeResult:
        def mappings(self):
            return self

        def all(self):
            return []

    class TestDBSession:
        async def execute(self, statement):
            return FakeResult()

    async def fake_db_session():
        yield TestDBSession()

    client.app.dependency_overrides[get_db_session] = fake_db_session

    response = client.get("/v1/usage")

    assert response.status_code == 200
    assert response.json()["pricing"] == "free-tier"
    assert response.json()["cost_inr"] == 0


def test_stream_chat_endpoint(client):
    client.app.state.llm_gateway = FakeLLM()

    response = client.post(
        "/v1/chat",
        json={
            "messages": [{"role": "user", "content": "Hello"}],
            "stream": True,
        },
    )

    assert response.status_code == 200
    assert "text/event-stream" in response.headers["content-type"]
    assert "Hello " in response.text
    assert "[DONE]" in response.text


def test_llm_status_endpoint(client):
    client.app.state.llm_gateway = FakeLLM()

    response = client.get("/v1/llm/status")

    assert response.status_code == 200
    data = response.json()
    assert "providers" in data
    assert data["providers"][0]["name"] == "fake"
    assert data["providers"][0]["model"] == "fake-model"
    assert data["providers"][0]["breaker_state"] == "closed"
