from types import SimpleNamespace

from google.genai import types

from mars.core import Message
from mars.providers import GeminiProvider, OpenAICompatibleProvider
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

    assert contents[0].role == "tool"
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
    except InvalidKeyError:
        pass
    else:
        raise AssertionError("Authentication errors must not trigger model fallback.")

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



def test_openai_compatible_provider_serializes_tool_round_trip() -> None:
    provider = OpenAICompatibleProvider(
        api_key="test-key",
        base_url="https://api.groq.com/openai/v1",
        model="openai/gpt-oss-20b",
    )
    messages = [
        Message(role="system", content="You are MARS."),
        Message(role="user", content="Find latest AI news."),
        Message(
            role="assistant",
            content=(
                '{"text":"","tool_calls":[{"name":"web_search",'
                '"arguments":{"query":"AI news"},"id":"call-1"}]}'
            ),
        ),
        Message(
            role="tool",
            content="Found two sources.",
            tool_name="web_search",
            tool_call_id="call-1",
        ),
    ]

    serialized = provider._messages(messages)

    assert serialized[0] == {"role": "system", "content": "You are MARS."}
    assert serialized[2]["tool_calls"][0]["id"] == "call-1"
    assert serialized[2]["tool_calls"][0]["function"]["name"] == "web_search"
    assert serialized[3]["role"] == "tool"
    assert serialized[3]["tool_call_id"] == "call-1"


def test_openai_compatible_provider_forces_live_search_and_parses_tool_calls(
    monkeypatch,
) -> None:
    provider = OpenAICompatibleProvider(
        api_key="test-key",
        base_url="https://api.groq.com/openai/v1",
        model="openai/gpt-oss-20b",
    )
    observed = {}

    def fake_complete(messages, tool_specs=None, tool_choice="auto"):
        observed["tool_choice"] = tool_choice
        observed["tools"] = tool_specs
        return {
            "choices": [{
                "message": {
                    "content": None,
                    "tool_calls": [{
                        "id": "call-live",
                        "function": {
                            "name": "web_search",
                            "arguments": '{"query":"recent AI","max_results":3}',
                        },
                    }],
                },
            }],
        }

    monkeypatch.setattr(provider, "_complete", fake_complete)
    turn = provider.generate_turn(
        [Message(role="user", content="Find the latest AI news.")],
        [{
            "name": "web_search",
            "description": "Search the public web.",
            "input_schema": {
                "type": "object",
                "properties": {"query": {"type": "string"}},
                "required": ["query"],
            },
        }],
    )

    assert observed["tool_choice"] == {
        "type": "function",
        "function": {"name": "web_search"},
    }
    assert turn.tool_calls == (
        ToolCall(
            name="web_search",
            arguments={"query": "recent AI", "max_results": 3},
            call_id="call-live",
        ),
    )

def test_openai_compatible_provider_sends_authenticated_chat_completion(monkeypatch) -> None:
    import io
    import json
    import urllib.request

    provider = OpenAICompatibleProvider(
        api_key="test-key",
        base_url="https://api.groq.com/openai/v1/",
        model="openai/gpt-oss-20b",
    )
    observed: dict[str, object] = {}

    def fake_urlopen(request, timeout):
        observed["url"] = request.full_url
        observed["authorization"] = request.get_header("Authorization")
        observed["payload"] = json.loads(request.data.decode("utf-8"))
        observed["timeout"] = timeout
        return io.BytesIO(
            b'{"choices":[{"message":{"role":"assistant","content":"Hosted reply"}}]}'
        )

    monkeypatch.setattr(urllib.request, "urlopen", fake_urlopen)

    answer = provider.generate([Message(role="user", content="Hello MARS.")])

    assert answer == "Hosted reply"
    assert observed["url"] == "https://api.groq.com/openai/v1/chat/completions"
    assert observed["authorization"] == "Bearer test-key"
    assert observed["payload"]["model"] == "openai/gpt-oss-20b"
    assert observed["payload"]["messages"] == [
        {"role": "user", "content": "Hello MARS."}
    ]
    assert observed["timeout"] == 45
