from concurrent.futures import ThreadPoolExecutor
from threading import Barrier
from types import SimpleNamespace

import httpx
from google.genai import types

from mars.core import Message
from mars.providers import GeminiProvider, GeminiProviderError
from mars.tools import ToolCall


class FakeModels:
    def __init__(self, response: object) -> None:
        self.response = response
        self.calls: list[dict[str, object]] = []

    def generate_content(self, **kwargs: object) -> object:
        self.calls.append(kwargs)
        return self.response


class FakeClient:
    def __init__(self, response: object) -> None:
        self.models = FakeModels(response)


def test_gemini_provider_sends_system_messages_as_system_instruction() -> None:
    client = FakeClient(SimpleNamespace(text="Hello from Gemini", candidates=[]))
    provider = GeminiProvider(model="test-model", client=client)  # type: ignore[arg-type]

    answer = provider.generate(
        [
            Message(role="system", content="You are MARS."),
            Message(role="user", content="Hello."),
        ]
    )

    call = client.models.calls[0]
    assert answer == "Hello from Gemini"
    assert call["config"].system_instruction == "You are MARS."
    assert [item.role for item in call["contents"]] == ["user"]
    assert call["contents"][0].parts[0].text == "Hello."


def test_gemini_uses_native_function_declarations_and_parses_calls() -> None:
    function_call = types.FunctionCall(
        name="web_search",
        args={"query": "recent AI developments", "max_results": 3},
        id="call-123",
    )
    function_part = types.Part(function_call=function_call)
    model_content = types.Content(role="model", parts=[function_part])
    response = SimpleNamespace(
        text=None,
        candidates=[SimpleNamespace(content=model_content)],
        function_calls=[function_part.function_call],
    )
    client = FakeClient(response)
    provider = GeminiProvider(model="test-model", client=client)  # type: ignore[arg-type]

    turn = provider.generate_turn(
        [Message(role="user", content="Find recent AI news.")],
        [
            {
                "name": "web_search",
                "description": "Search the public web.",
                "permission": "read",
                "input_schema": {
                    "type": "object",
                    "properties": {"query": {"type": "string"}},
                    "required": ["query"],
                },
            }
        ],
    )

    config = client.models.calls[0]["config"]
    assert "MARS was created by Destiny Growrich" in config.system_instruction
    assert "answer it directly in the first sentence" in config.system_instruction
    declaration = config.tools[0].function_declarations[0]
    assert declaration.name == "web_search"
    assert declaration.parameters_json_schema["properties"]["query"]["type"] == "string"
    assert turn.tool_calls == (
        ToolCall(
            name="web_search",
            arguments={"query": "recent AI developments", "max_results": 3},
            call_id="call-123",
        ),
    )
    assert turn.provider_content is model_content


def test_explicit_live_research_forces_web_search_function_call() -> None:
    function_part = types.Part.from_function_call(
        name="web_search",
        args={"query": "three recent AI developments"},
    )
    response = SimpleNamespace(
        text=None,
        candidates=[
            SimpleNamespace(
                content=types.Content(role="model", parts=[function_part])
            )
        ],
        function_calls=[function_part.function_call],
    )
    client = FakeClient(response)
    provider = GeminiProvider(model="test-model", client=client)  # type: ignore[arg-type]

    provider.generate_turn(
        [Message(role="user", content="Find three recent AI developments.")],
        [
            {
                "name": "web_search",
                "description": "Search the public web.",
                "permission": "read",
                "input_schema": {"type": "object", "properties": {"query": {"type": "string"}}},
            },
            {
                "name": "web_fetch",
                "description": "Fetch a public page.",
                "permission": "read",
                "input_schema": {"type": "object", "properties": {"url": {"type": "string"}}},
            },
        ],
    )

    function_config = client.models.calls[0]["config"].tool_config.function_calling_config
    assert function_config.mode == "ANY"
    assert function_config.allowed_function_names == ["web_search"]


def test_tool_result_is_returned_as_native_function_response() -> None:
    provider = GeminiProvider(
        model="test-model",
        client=FakeClient(SimpleNamespace(text="ok", candidates=[])),  # type: ignore[arg-type]
    )
    contents = provider._contents(
        [
            Message(
                role="tool",
                content="Search returned three sources.",
                tool_name="web_search",
                tool_call_id="call-123",
                tool_response={"output": {"result_count": 3}},
            )
        ]
    )

    assert contents[0].role == "user"
    function_response = contents[0].parts[0].function_response
    assert function_response.name == "web_search"
    assert function_response.id == "call-123"
    assert function_response.response == {"output": {"result_count": 3}}


class SequenceModels:
    def __init__(self, outcomes: list[object]) -> None:
        self.outcomes = outcomes
        self.calls: list[dict[str, object]] = []

    def generate_content(self, **kwargs: object) -> object:
        self.calls.append(kwargs)
        outcome = self.outcomes.pop(0)
        if isinstance(outcome, Exception):
            raise outcome
        return SimpleNamespace(text=str(outcome), candidates=[])


class SequenceClient:
    def __init__(self, outcomes: list[object]) -> None:
        self.models = SequenceModels(outcomes)


def test_gemini_provider_falls_back_after_temporary_service_unavailable() -> None:
    class TemporaryProviderError(Exception):
        code = 503

    client = SequenceClient(
        [TemporaryProviderError("primary model overloaded"), "Fallback answer"]
    )
    provider = GeminiProvider(
        model="primary-model",
        fallback_model="fallback-model",
        client=client,  # type: ignore[arg-type]
    )

    answer = provider.generate([Message(role="user", content="Hello.")])

    assert answer == "Fallback answer"
    assert [call["model"] for call in client.models.calls] == [
        "primary-model",
        "fallback-model",
    ]


def test_gemini_provider_does_not_fallback_for_non_transient_errors() -> None:
    class InvalidKeyError(Exception):
        code = 401

    client = SequenceClient([InvalidKeyError("invalid API key")])
    provider = GeminiProvider(
        model="primary-model",
        fallback_model="fallback-model",
        client=client,  # type: ignore[arg-type]
    )

    try:
        provider.generate([Message(role="user", content="Hello.")])
    except GeminiProviderError as exc:
        assert isinstance(exc.__cause__, InvalidKeyError)
    else:
        raise AssertionError("Gemini provider failures must be surfaced consistently.")

    assert [call["model"] for call in client.models.calls] == ["primary-model"]


def test_gemini_schema_removes_unsupported_additional_properties() -> None:
    schema = GeminiProvider._gemini_schema(
        {
            "type": "object",
            "additionalProperties": False,
            "properties": {
                "nested": {
                    "type": "object",
                    "additionalProperties": False,
                    "properties": {"value": {"type": "string"}},
                }
            },
        }
    )

    assert "additionalProperties" not in schema
    assert "additionalProperties" not in schema["properties"]["nested"]



def test_gemini_client_uses_fifteen_second_http_timeout(monkeypatch) -> None:
    import mars.providers as providers

    captured: dict[str, object] = {}

    def fake_client(**kwargs: object) -> object:
        captured.update(kwargs)
        return FakeClient(SimpleNamespace(text="ok", candidates=[]))

    monkeypatch.setattr(providers.genai, "Client", fake_client)
    GeminiProvider(api_key="test-key", model="test-model")

    assert captured["api_key"] == "test-key"
    assert captured["http_options"].timeout == 15_000
    assert captured["http_options"].retry_options.attempts == 1



def test_gemini_provider_falls_back_after_primary_timeout() -> None:
    client = SequenceClient(
        [httpx.ReadTimeout("primary model request timed out"), "Fallback answer"]
    )
    provider = GeminiProvider(
        model="primary-model",
        fallback_model="fallback-model",
        client=client,  # type: ignore[arg-type]
    )

    answer = provider.generate([Message(role="user", content="Hello.")])

    assert answer == "Fallback answer"
    assert [call["model"] for call in client.models.calls] == [
        "primary-model",
        "fallback-model",
    ]

def test_gemini_primary_timeout_is_at_least_ten_seconds_and_sdk_retries_are_disabled() -> None:
    client = FakeClient(SimpleNamespace(text="Primary answer", candidates=[]))
    provider = GeminiProvider(model="primary-model", client=client)  # type: ignore[arg-type]

    assert provider.generate([Message(role="user", content="Hello.")]) == "Primary answer"

    options = client.models.calls[0]["config"].http_options
    assert options.timeout == 10_000
    assert options.timeout >= 10_000
    assert options.retry_options.attempts == 1


def test_gemini_fallback_timeout_is_twelve_seconds_and_sdk_retries_are_disabled() -> None:
    client = SequenceClient([
        httpx.ReadTimeout("primary timed out"),
        "Fallback answer",
    ])
    provider = GeminiProvider(
        model="primary-model",
        fallback_model="fallback-model",
        client=client,  # type: ignore[arg-type]
    )

    assert provider.generate([Message(role="user", content="Hello.")]) == "Fallback answer"

    fallback_options = client.models.calls[1]["config"].http_options
    assert fallback_options.timeout == 12_000
    assert fallback_options.retry_options.attempts == 1


def test_gemini_provider_error_wraps_failure_after_fallback() -> None:
    class TemporaryProviderError(Exception):
        code = 503

    client = SequenceClient([
        TemporaryProviderError("primary unavailable"),
        httpx.ReadTimeout("fallback timed out"),
    ])
    provider = GeminiProvider(
        model="primary-model",
        fallback_model="fallback-model",
        client=client,  # type: ignore[arg-type]
    )

    try:
        provider.generate([Message(role="user", content="Hello.")])
    except GeminiProviderError as exc:
        assert isinstance(exc.__cause__, httpx.ReadTimeout)
    else:
        raise AssertionError("Failure of both Gemini models must raise GeminiProviderError.")

    assert [call["model"] for call in client.models.calls] == [
        "primary-model",
        "fallback-model",
    ]


def test_gemini_provider_applies_per_attempt_timeout_and_request_id(caplog) -> None:
    client = FakeClient(SimpleNamespace(text="Bounded answer", candidates=[]))
    provider = GeminiProvider(model="primary-model", client=client)  # type: ignore[arg-type]
    caplog.set_level("WARNING", logger="mars.providers")

    answer = provider.generate(
        [Message(role="user", content="Hello.")],
        timeout_seconds=4.5,
        request_id="trace123",
        allow_fallback=False,
    )

    assert answer == "Bounded answer"
    assert client.models.calls[0]["config"].http_options.timeout == 10_000
    assert client.models.calls[0]["config"].http_options.timeout >= 10_000
    assert client.models.calls[0]["config"].http_options.retry_options.attempts == 1
    assert "Gemini primary attempt request_id=trace123" in caplog.text


def test_gemini_skips_fallback_when_less_than_ten_seconds_remain() -> None:
    client = SequenceClient([
        httpx.ReadTimeout("primary model request timed out"),
        "Must not be used",
    ])
    provider = GeminiProvider(
        model="primary-model",
        fallback_model="fallback-model",
        client=client,  # type: ignore[arg-type]
    )

    try:
        provider.generate_turn(
            [Message(role="user", content="Hello.")],
            [],
            timeout_seconds=2.0,
            deadline=__import__("time").perf_counter() + 2.0,
            request_id="trace123",
        )
    except GeminiProviderError as exc:
        assert isinstance(exc.__cause__, httpx.ReadTimeout)
    else:
        raise AssertionError("Fallback must be skipped with less than 10 seconds left.")

    assert [call["model"] for call in client.models.calls] == ["primary-model"]
    assert client.models.calls[0]["config"].http_options.timeout >= 10_000


def test_gemini_fallback_timeout_is_bounded_by_remaining_budget(caplog) -> None:
    client = SequenceClient([
        httpx.ReadTimeout("primary model request timed out"),
        "Fallback answer",
    ])
    provider = GeminiProvider(
        model="primary-model",
        fallback_model="fallback-model",
        client=client,  # type: ignore[arg-type]
    )
    caplog.set_level("WARNING", logger="mars.providers")

    answer = provider.generate(
        [Message(role="user", content="Hello.")],
        timeout_seconds=30.0,
        request_id="trace123",
    )

    assert answer == "Fallback answer"
    assert "Gemini fallback attempt request_id=trace123 key_slot=1 duration_ms=" in caplog.text
    assert [call["model"] for call in client.models.calls] == [
        "primary-model",
        "fallback-model",
    ]
    assert client.models.calls[0]["config"].http_options.timeout == 10_000
    assert client.models.calls[1]["config"].http_options.timeout == 12_000
    assert all(
        call["config"].http_options.timeout >= 10_000
        for call in client.models.calls
    )



def test_gemini_calls_on_same_provider_run_concurrently() -> None:
    barrier = Barrier(2)

    class ConcurrentModels:
        def __init__(self) -> None:
            self.calls: list[dict[str, object]] = []

        def generate_content(self, **kwargs: object) -> object:
            self.calls.append(kwargs)
            barrier.wait(timeout=3)
            return SimpleNamespace(text="Concurrent answer", candidates=[])

    client = SimpleNamespace(models=ConcurrentModels())
    provider = GeminiProvider(
        model="primary-model",
        client=client,  # type: ignore[arg-type]
    )

    with ThreadPoolExecutor(max_workers=2) as executor:
        first = executor.submit(
            provider.generate,
            [Message(role="user", content="First request.")],
            timeout_seconds=2.0,
            allow_fallback=False,
        )
        second = executor.submit(
            provider.generate,
            [Message(role="user", content="Second request.")],
            timeout_seconds=4.0,
            allow_fallback=False,
        )
        assert first.result(timeout=5) == "Concurrent answer"
        assert second.result(timeout=5) == "Concurrent answer"

    calls = client.models.calls
    assert len(calls) == 2
    assert sorted(call["config"].http_options.timeout for call in calls) == [
        10_000,
        10_000,
    ]
    assert all(call["config"].http_options.timeout >= 10_000 for call in calls)



def test_gemini_provider_rotates_to_next_key_after_quota_failure(monkeypatch) -> None:
    import mars.providers as providers

    class QuotaError(Exception):
        code = 429

    outcomes = {
        "key-one": [QuotaError("quota exhausted")],
        "key-two": ["Answer from second key"],
    }
    calls: list[tuple[str, str]] = []

    class KeyedModels:
        def __init__(self, key: str) -> None:
            self.key = key

        def generate_content(self, **kwargs: object) -> object:
            calls.append((self.key, str(kwargs["model"])))
            outcome = outcomes[self.key].pop(0)
            if isinstance(outcome, Exception):
                raise outcome
            return SimpleNamespace(text=outcome, candidates=[])

    class KeyedClient:
        def __init__(self, *, api_key: str, http_options: object) -> None:
            self.models = KeyedModels(api_key)

    monkeypatch.setattr(
        providers,
        "settings",
        SimpleNamespace(
            gemini_api_keys=("key-one", "key-two"),
            gemini_api_key=None,
            gemini_model="primary-model",
            gemini_fallback_model="fallback-model",
        ),
    )
    monkeypatch.setattr(providers.genai, "Client", KeyedClient)

    provider = GeminiProvider(model="primary-model", fallback_model="fallback-model")
    answer = provider.generate([Message(role="user", content="Hello.")])

    assert answer == "Answer from second key"
    assert calls == [
        ("key-one", "primary-model"),
        ("key-two", "primary-model"),
    ]


def test_gemini_provider_skips_rejected_key_without_trying_its_fallback_model(
    monkeypatch,
) -> None:
    import mars.providers as providers

    class InvalidKeyError(Exception):
        code = 401

    outcomes = {
        "key-one": [InvalidKeyError("API key not valid")],
        "key-two": ["Answer from second key"],
    }
    calls: list[tuple[str, str]] = []

    class KeyedModels:
        def __init__(self, key: str) -> None:
            self.key = key

        def generate_content(self, **kwargs: object) -> object:
            calls.append((self.key, str(kwargs["model"])))
            outcome = outcomes[self.key].pop(0)
            if isinstance(outcome, Exception):
                raise outcome
            return SimpleNamespace(text=outcome, candidates=[])

    class KeyedClient:
        def __init__(self, *, api_key: str, http_options: object) -> None:
            self.models = KeyedModels(api_key)

    monkeypatch.setattr(
        providers,
        "settings",
        SimpleNamespace(
            gemini_api_keys=("key-one", "key-two"),
            gemini_api_key=None,
            gemini_model="primary-model",
            gemini_fallback_model="fallback-model",
        ),
    )
    monkeypatch.setattr(providers.genai, "Client", KeyedClient)

    provider = GeminiProvider(model="primary-model", fallback_model="fallback-model")
    answer = provider.generate([Message(role="user", content="Hello.")])

    assert answer == "Answer from second key"
    assert calls == [
        ("key-one", "primary-model"),
        ("key-two", "primary-model"),
    ]
