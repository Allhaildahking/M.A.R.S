import socket

import mars.tools.research as research
from mars.tools import ToolPermission, ToolRegistry, ToolResult
from mars.tools.research import (
    WebFetchTool,
    WebResearchTool,
    WebSearchTool,
    _PinnedHTTPConnection,
    _PinnedHTTPSConnection,
    _ReadableHTML,
    _validate_public_url,
    register_web_research_tools,
)


def test_search_returns_source_urls_and_snippets() -> None:
    tool = WebSearchTool(
        searcher=lambda query, limit: [
            {"title": "Official page", "href": "https://example.com/docs", "body": "Useful details"}
        ]
    )

    result = tool.execute({"query": "example docs", "max_results": 3})

    assert result.success
    assert result.output == {
        "query": "example docs",
        "result_count": 1,
        "results": [
            {
                "source_id": "S1",
                "title": "Official page",
                "url": "https://example.com/docs",
                "domain": "example.com",
                "snippet": "Useful details",
            }
        ],
    }


def test_search_rejects_invalid_query_and_result_count() -> None:
    tool = WebSearchTool(searcher=lambda query, limit: [])

    assert not tool.execute({"query": " "}).success
    assert not tool.execute({"query": "ok", "max_results": 99}).success


def test_search_errors_redact_raw_and_encoded_queries_from_tracebacks(caplog) -> None:
    private_query = "private query with spaces"
    encoded_forms = {
        private_query,
        research.urllib.parse.quote(private_query),
        research.urllib.parse.quote_plus(private_query),
    }

    def fail(query: str, limit: int) -> list[dict[str, str]]:
        raise TimeoutError(
            "provider timed out for "
            f"https://search.example.test/?q={research.urllib.parse.quote_plus(query)}"
        )

    result = WebSearchTool(searcher=fail).execute({"query": private_query})

    assert not result.success
    assert "Web search failed" in (result.error or "")
    assert "TimeoutError" in caplog.text
    assert "provider timed out for https://search.example.test/?[REDACTED]" in caplog.text
    assert "Traceback (most recent call last)" in caplog.text
    assert all(variant not in caplog.text for variant in encoded_forms)
    assert all(variant not in (result.error or "") for variant in encoded_forms)


def test_search_error_redacts_query_from_chained_exception_context(
    caplog, monkeypatch
) -> None:
    private_query = "private query with spaces"
    monkeypatch.setattr(
        research, "_SEARCH_CIRCUIT_BREAKER", research._SearchCircuitBreaker()
    )

    def fail(query: str, limit: int) -> list[dict[str, str]]:
        wrapped = RuntimeError("provider wrapper failed")
        wrapped.__context__ = ValueError(f"provider context included {query}")
        raise wrapped

    result = WebSearchTool(searcher=fail).execute({"query": private_query})

    assert not result.success
    assert "RuntimeError" in caplog.text
    assert "provider wrapper failed" in caplog.text
    assert "provider context included" not in caplog.text
    assert private_query not in caplog.text

def test_fetch_tool_returns_page_content() -> None:
    expected = {
        "title": "Example",
        "url": "https://example.com",
        "content": "Readable page text",
    }
    tool = WebFetchTool(fetcher=lambda url: expected)

    result = tool.execute({"url": "https://example.com"})

    assert result == ToolResult(success=True, output=expected)


def test_fetch_tool_handles_fetch_failure() -> None:
    def fail(url: str) -> dict[str, str]:
        raise ValueError("blocked")

    result = WebFetchTool(fetcher=fail).execute({"url": "https://example.com"})

    assert not result.success
    assert "Web page fetch failed" in (result.error or "")


def test_private_and_non_http_urls_are_rejected() -> None:
    for url in (
        "http://127.0.0.1/admin",
        "http://192.168.1.10/",
        "file:///etc/passwd",
        "http://localhost/",
    ):
        try:
            _validate_public_url(url)
        except ValueError:
            pass
        else:
            raise AssertionError(f"Expected URL to be rejected: {url}")


def test_html_extraction_omits_scripts_and_styles() -> None:
    parser = _ReadableHTML()
    parser.feed(
        "<html><head><title>Good title</title><style>hidden style</style></head>"
        "<body><p>Useful text</p><script>ignore this</script></body></html>"
    )

    assert "Good title" in " ".join(parser.title_parts)
    text = " ".join(parser.text_parts)
    assert "Useful text" in text
    assert "ignore this" not in text
    assert "hidden style" not in text


def test_web_research_tools_register_as_read_only() -> None:
    registry = ToolRegistry()
    register_web_research_tools(registry)

    specs = {spec.name: spec for spec in registry.list_specs()}
    assert set(specs) == {"web_search", "web_fetch", "web_research"}
    assert specs["web_search"].permission == ToolPermission.READ
    assert specs["web_fetch"].permission == ToolPermission.READ
    assert specs["web_research"].permission == ToolPermission.READ
    assert "Required for current events" in specs["web_research"].description
    assert "use web_research" in specs["web_search"].description


def test_web_search_requires_read_permission_through_registry() -> None:
    registry = ToolRegistry()
    registry.register(WebSearchTool(searcher=lambda query, limit: []))

    result = registry.execute("web_search", {"query": "testing"})
    assert not result.success
    assert "Permission denied" in (result.error or "")

def test_search_normalizes_and_deduplicates_tracking_variants() -> None:
    tool = WebSearchTool(
        searcher=lambda query, limit: [
            {
                "title": "First result",
                "href": "https://EXAMPLE.com/story?utm_source=feed&id=4#top",
                "body": "First",
            },
            {
                "title": "Duplicate",
                "href": "https://example.com/story?id=4&utm_campaign=mail",
                "body": "Duplicate",
            },
            {
                "title": "Second source",
                "href": "https://news.example.org/report?b=2&a=1",
                "body": "Second",
            },
            {"title": "Unsafe", "href": "javascript:alert(1)", "body": "Ignore"},
        ]
    )
    result = tool.execute({"query": "research", "max_results": 5})
    assert result.success
    assert result.output["result_count"] == 2
    assert result.output["results"][0] == {
        "source_id": "S1",
        "title": "First result",
        "url": "https://example.com/story?id=4",
        "domain": "example.com",
        "snippet": "First",
    }
    assert result.output["results"][1]["source_id"] == "S2"
    assert result.output["results"][1]["url"] == "https://news.example.org/report?a=1&b=2"


def test_search_skips_urls_with_credentials_or_nonstandard_ports() -> None:
    tool = WebSearchTool(
        searcher=lambda query, limit: [
            {"title": "Credentials", "href": "https://user:pass@example.com/"},
            {"title": "Port", "href": "https://example.com:8443/"},
            {"title": "Valid", "href": "https://example.com/valid"},
        ]
    )
    result = tool.execute({"query": "valid source"})
    assert result.success
    assert result.output["result_count"] == 1
    assert result.output["results"][0]["title"] == "Valid"


def test_combined_research_returns_labeled_fetched_evidence() -> None:
    tool = WebResearchTool(
        searcher=lambda query, limit: [
            {
                "title": "Official report",
                "href": "https://example.com/report?utm_source=search",
                "body": "A useful snippet.",
            },
            {
                "title": "Second source",
                "href": "https://news.example.org/story",
                "body": "Another snippet.",
            },
        ],
        fetcher=lambda url: {
            "title": "Fetched " + url.split("/")[2],
            "url": url,
            "content": "Full readable evidence from the page.",
        },
    )
    result = tool.execute({"query": "research this subject", "max_sources": 2})
    assert result.success
    assert result.output["source_count"] == 2
    assert result.output["fetched_count"] == 2
    assert [item["source_id"] for item in result.output["sources"]] == ["S1", "S2"]
    assert result.output["sources"][0]["content"] == "Full readable evidence from the page."
    assert result.output["sources"][0]["title"] == "Fetched example.com"


def test_combined_research_respects_read_permission() -> None:
    registry = ToolRegistry()
    registry.register(
        WebResearchTool(
            searcher=lambda query, limit: [],
            fetcher=lambda url: {},
        )
    )
    result = registry.execute("web_research", {"query": "permission test"})
    assert not result.success
    assert "Permission denied" in (result.error or "")


def test_http_fetch_connection_uses_the_resolved_public_ip(monkeypatch) -> None:
    resolved = ("93.184.216.34", 80)
    connected: list[tuple[str, int]] = []

    def fake_getaddrinfo(host: str, port: int, **kwargs):
        assert host == "example.com"
        return [(socket.AF_INET, socket.SOCK_STREAM, 6, "", (resolved[0], port))]

    class FakeSocket:
        pass

    def fake_create_connection(address, timeout, source_address):
        connected.append(address)
        return FakeSocket()

    monkeypatch.setattr(socket, "getaddrinfo", fake_getaddrinfo)
    monkeypatch.setattr(socket, "create_connection", fake_create_connection)

    connection = _PinnedHTTPConnection("example.com", timeout=1)
    connection.connect()

    assert connected == [resolved]


def test_connection_time_dns_resolution_rejects_private_addresses(monkeypatch) -> None:
    def mixed_getaddrinfo(host: str, port: int, **kwargs):
        return [
            (socket.AF_INET, socket.SOCK_STREAM, 6, "", ("93.184.216.34", port)),
            (socket.AF_INET, socket.SOCK_STREAM, 6, "", ("127.0.0.1", port)),
        ]

    monkeypatch.setattr(socket, "getaddrinfo", mixed_getaddrinfo)

    try:
        _PinnedHTTPConnection("example.com", timeout=1)
    except ValueError as error:
        assert "Private or non-public" in str(error)
    else:
        raise AssertionError("Expected a mixed public/private DNS response to be rejected")



def test_https_connection_pins_ip_and_preserves_original_tls_hostname(monkeypatch) -> None:
    resolved = ("93.184.216.34", 443)
    connected: list[tuple[str, int]] = []
    server_names: list[str] = []

    def fake_getaddrinfo(host: str, port: int, **kwargs):
        assert host == "example.com"
        return [(socket.AF_INET, socket.SOCK_STREAM, 6, "", (resolved[0], port))]

    class FakeSocket:
        pass

    class FakeTLSContext:
        def wrap_socket(self, raw_socket, *, server_hostname: str):
            server_names.append(server_hostname)
            return raw_socket

    def fake_create_connection(address, timeout, source_address):
        connected.append(address)
        return FakeSocket()

    monkeypatch.setattr(socket, "getaddrinfo", fake_getaddrinfo)
    monkeypatch.setattr(socket, "create_connection", fake_create_connection)

    connection = _PinnedHTTPSConnection(
        "example.com",
        timeout=1,
        context=FakeTLSContext(),
    )
    connection.connect()

    assert connected == [resolved]
    assert server_names == ["example.com"]



def test_http_connection_falls_back_to_next_validated_public_address(monkeypatch) -> None:
    addresses = ("93.184.216.34", "2606:4700:4700::1111")
    connected: list[tuple[str, int]] = []

    def fake_getaddrinfo(host: str, port: int, **kwargs):
        assert host == "example.com"
        return [
            (socket.AF_INET, socket.SOCK_STREAM, 6, "", (addresses[0], port)),
            (socket.AF_INET6, socket.SOCK_STREAM, 6, "", (addresses[1], port, 0, 0)),
        ]

    class FakeSocket:
        pass

    def fake_create_connection(address, timeout, source_address):
        connected.append(address)
        if address[0] == addresses[0]:
            raise OSError("first address is unreachable")
        return FakeSocket()

    monkeypatch.setattr(socket, "getaddrinfo", fake_getaddrinfo)
    monkeypatch.setattr(socket, "create_connection", fake_create_connection)

    connection = _PinnedHTTPConnection("example.com", timeout=1)
    connection.connect()

    assert connected == [(addresses[0], 80), (addresses[1], 80)]
    assert connection.sock is not None


def test_https_connection_falls_back_and_preserves_tls_hostname(monkeypatch) -> None:
    addresses = ("93.184.216.34", "2606:4700:4700::1111")
    connected: list[tuple[str, int]] = []
    server_names: list[str] = []

    def fake_getaddrinfo(host: str, port: int, **kwargs):
        assert host == "example.com"
        return [
            (socket.AF_INET, socket.SOCK_STREAM, 6, "", (addresses[0], port)),
            (socket.AF_INET6, socket.SOCK_STREAM, 6, "", (addresses[1], port, 0, 0)),
        ]

    class FakeSocket:
        def close(self):
            pass

    class FakeTLSContext:
        def wrap_socket(self, raw_socket, *, server_hostname: str):
            server_names.append(server_hostname)
            return raw_socket

    def fake_create_connection(address, timeout, source_address):
        connected.append(address)
        if address[0] == addresses[0]:
            raise OSError("first address is unreachable")
        return FakeSocket()

    monkeypatch.setattr(socket, "getaddrinfo", fake_getaddrinfo)
    monkeypatch.setattr(socket, "create_connection", fake_create_connection)

    connection = _PinnedHTTPSConnection(
        "example.com",
        timeout=1,
        context=FakeTLSContext(),
    )
    connection.connect()

    assert connected == [(addresses[0], 443), (addresses[1], 443)]
    assert server_names == ["example.com"]
    assert connection.sock is not None



def test_search_enforces_eight_second_hard_deadline(monkeypatch) -> None:
    import mars.tools.research as research

    class FakeFuture:
        def result(self, timeout: float):
            assert timeout == 8.0
            raise research.concurrent.futures.TimeoutError()

        def cancel(self) -> bool:
            return True

    class FakeExecutor:
        def __init__(self, max_workers: int):
            assert max_workers == 1

        def submit(self, function, *args):
            return FakeFuture()

        def shutdown(self, *, wait: bool, cancel_futures: bool) -> None:
            assert wait is False
            assert cancel_futures is True

    monkeypatch.setattr(
        research.concurrent.futures,
        "ThreadPoolExecutor",
        FakeExecutor,
    )
    result = WebSearchTool(searcher=lambda query, limit: []).execute(
        {"query": "deadline test"}
    )

    assert not result.success
    assert "Web search failed" in (result.error or "")



def test_search_circuit_breaker_opens_after_two_failures_and_skips_calls(monkeypatch) -> None:
    clock = [100.0]
    monkeypatch.setattr(research.time, "monotonic", lambda: clock[0])
    breaker = research._SearchCircuitBreaker()
    calls: list[str] = []
    tool = WebSearchTool(searcher=lambda query, limit: calls.append(query) or [])

    monkeypatch.setattr(research, "_SEARCH_CIRCUIT_BREAKER", breaker)
    def fail_search(query: str, limit: int) -> list[dict[str, str]]:
        raise OSError("offline")

    monkeypatch.setattr(tool, "_searcher", fail_search)
    assert not tool.execute({"query": "first failure"}).success
    assert not tool.execute({"query": "second failure"}).success

    skipped = tool.execute({"query": "must be skipped"})
    assert not skipped.success
    assert "Live web search is temporarily unavailable" in (skipped.error or "")
    assert calls == []


def test_search_circuit_breaker_allows_one_probe_and_reopens_on_failure(
    monkeypatch,
) -> None:
    clock = [100.0]
    monkeypatch.setattr(research.time, "monotonic", lambda: clock[0])
    breaker = research._SearchCircuitBreaker()
    monkeypatch.setattr(research, "_SEARCH_CIRCUIT_BREAKER", breaker)
    outcomes = iter([OSError("initial one"), OSError("initial two"), OSError("probe failed")])
    calls: list[str] = []

    def searcher(query: str, limit: int) -> list[dict[str, str]]:
        calls.append(query)
        error = next(outcomes, None)
        if error:
            raise error
        return []

    tool = WebSearchTool(searcher=searcher)
    assert not tool.execute({"query": "failure one"}).success
    assert not tool.execute({"query": "failure two"}).success
    clock[0] += 300.0

    # Exactly one caller gets the half-open probe; another concurrent request is skipped.
    allowed, is_probe = breaker.allow_search()
    assert (allowed, is_probe) == (True, True)
    assert breaker.allow_search() == (False, False)
    breaker.record_failure(is_probe=True)

    # The failed probe starts a new full cooldown immediately.
    assert breaker.allow_search() == (False, False)
    clock[0] += 299.0
    assert breaker.allow_search() == (False, False)
    clock[0] += 1.0
    allowed, is_probe = breaker.allow_search()
    assert (allowed, is_probe) == (True, True)
    breaker.record_success()
    assert breaker.allow_search() == (True, False)


def test_search_circuit_breaker_probe_failure_reopens_via_execute(monkeypatch) -> None:
    clock = [500.0]
    monkeypatch.setattr(research.time, "monotonic", lambda: clock[0])
    breaker = research._SearchCircuitBreaker()
    monkeypatch.setattr(research, "_SEARCH_CIRCUIT_BREAKER", breaker)
    outcomes = iter([True, True, True, False, False])
    calls: list[str] = []

    def searcher(query: str, limit: int) -> list[dict[str, str]]:
        calls.append(query)
        if next(outcomes):
            raise OSError("probe offline")
        return []

    tool = WebSearchTool(searcher=searcher)
    assert not tool.execute({"query": "initial failure one"}).success
    assert not tool.execute({"query": "initial failure two"}).success
    clock[0] += 300.0
    assert not tool.execute({"query": "single probe"}).success
    assert len(calls) == 3
    assert not tool.execute({"query": "blocked after probe"}).success
    assert len(calls) == 3
    clock[0] += 300.0
    assert tool.execute({"query": "successful probe"}).success
    assert len(calls) == 4
    assert tool.execute({"query": "normal after reset"}).success
    assert len(calls) == 5



def test_grounded_search_returns_normalized_source_links_and_queries(monkeypatch) -> None:
    search_settings = type("SearchSettings", (), {"search_mode": "grounded"})()
    monkeypatch.setattr(research, "settings", search_settings)
    monkeypatch.setattr(research, "_SEARCH_CIRCUIT_BREAKER", research._SearchCircuitBreaker())
    tool = WebSearchTool(
        searcher=lambda query, limit: (_ for _ in ()).throw(AssertionError("DDGS must not run")),
        grounded_searcher=lambda query, limit: (
            [{
                "title": "Official Gemini docs",
                "url": "https://ai.google.dev/gemini-api/docs/google-search?utm_source=test",
                "snippet": "Grounding documentation",
            }],
            ["Gemini Google Search grounding"],
        ),
    )

    result = tool.execute({"query": "Gemini search grounding"})

    assert result.success
    assert result.output["provider"] == "grounded"
    assert result.output["search_queries"] == ["Gemini Google Search grounding"]
    assert result.output["results"][0]["url"] == "https://ai.google.dev/gemini-api/docs/google-search"
    assert result.output["results"][0]["domain"] == "ai.google.dev"


def test_auto_search_falls_back_to_ddgs_when_grounding_fails(monkeypatch, caplog) -> None:
    monkeypatch.setattr(research, "settings", type("SearchSettings", (), {"search_mode": "auto"})())
    monkeypatch.setattr(research, "_SEARCH_CIRCUIT_BREAKER", research._SearchCircuitBreaker())
    calls: list[str] = []

    def grounded(query: str, limit: int):
        calls.append("grounded")
        raise RuntimeError("Gemini unavailable")

    def ddgs(query: str, limit: int):
        calls.append("ddgs")
        return [
            {
                "title": "Fallback source",
                "href": "https://example.com/news",
                "body": "Fallback result",
            }
        ]

    result = WebSearchTool(searcher=ddgs, grounded_searcher=grounded).execute(
        {"query": "latest technology news"}
    )

    assert result.success
    assert calls == ["grounded", "ddgs"]
    assert result.output["results"][0]["title"] == "Fallback source"
    assert calls == ["grounded", "ddgs"]
    assert "Grounded search failed; trying Tavily" in caplog.text


def test_auto_search_falls_back_when_grounding_has_no_sources(monkeypatch) -> None:
    search_settings = type("SearchSettings", (), {"search_mode": "auto"})()
    monkeypatch.setattr(research, "settings", search_settings)
    monkeypatch.setattr(research, "_SEARCH_CIRCUIT_BREAKER", research._SearchCircuitBreaker())
    tool = WebSearchTool(
        searcher=lambda query, limit: [
            {"title": "DDGS result", "href": "https://example.org/story", "body": "Found"}
        ],
        grounded_searcher=lambda query, limit: ([], ["query issued"]),
    )

    result = tool.execute({"query": "current events"})

    assert result.success
    assert result.output["results"][0]["title"] == "DDGS result"


def test_ddgs_mode_preserves_existing_result_contract(monkeypatch) -> None:
    monkeypatch.setattr(research, "settings", type("SearchSettings", (), {"search_mode": "ddgs"})())
    monkeypatch.setattr(research, "_SEARCH_CIRCUIT_BREAKER", research._SearchCircuitBreaker())
    result = WebSearchTool(
        searcher=lambda query, limit: [
            {"title": "Existing result", "href": "https://example.net/"}
        ],
        grounded_searcher=lambda query, limit: (_ for _ in ()).throw(
            AssertionError("Grounding must not run in ddgs mode")
        ),
    ).execute({"query": "existing behavior"})

    assert result.success
    assert set(result.output) == {"query", "result_count", "results"}



def test_gemini_retry_classifier_only_retries_transient_and_quota_errors() -> None:
    assert research._is_retryable_gemini_error(RuntimeError("RESOURCE_EXHAUSTED"))
    assert research._is_retryable_gemini_error(RuntimeError("503 Service Unavailable"))
    assert not research._is_retryable_gemini_error(RuntimeError("401 API key not valid"))
    assert not research._is_retryable_gemini_error(RuntimeError("400 invalid argument"))


def test_grounded_search_rotates_keys_after_retryable_model_failures(monkeypatch) -> None:
    from types import SimpleNamespace

    import google.genai

    monkeypatch.setattr(
        research,
        "settings",
        SimpleNamespace(
            gemini_api_keys=("key-one", "key-two"),
            gemini_search_models=("model-primary", "model-fallback"),
        ),
    )
    calls: list[tuple[str, str]] = []

    class FakeModels:
        def __init__(self, key: str) -> None:
            self.key = key

        def generate_content(self, *, model, contents, config):
            calls.append((self.key, model))
            if self.key == "key-one":
                raise RuntimeError("429 RESOURCE_EXHAUSTED")
            return SimpleNamespace(candidates=[])

    class FakeClient:
        def __init__(self, *, api_key, http_options):
            self.models = FakeModels(api_key)

    monkeypatch.setattr(google.genai, "Client", FakeClient)

    results, queries = research._grounded_search("test query", 3)

    assert results == []
    assert queries == []
    # A project-level quota error skips the remaining models on that key.
    assert calls == [
        ("key-one", "model-primary"),
        ("key-two", "model-primary"),
    ]


def test_grounded_search_skips_invalid_key_and_tries_next_credential(monkeypatch) -> None:
    from types import SimpleNamespace

    import google.genai

    monkeypatch.setattr(
        research,
        "settings",
        SimpleNamespace(
            gemini_api_keys=("key-one", "key-two"),
            gemini_search_models=("model-primary", "model-fallback"),
        ),
    )
    calls: list[str] = []

    class FakeModels:
        def __init__(self, key: str) -> None:
            self.key = key

        def generate_content(self, *, model, contents, config):
            calls.append((self.key, model))
            if self.key == "key-one":
                raise RuntimeError("401 API key not valid")
            return SimpleNamespace(candidates=[])

    class FakeClient:
        def __init__(self, *, api_key, http_options):
            self.models = FakeModels(api_key)

    monkeypatch.setattr(google.genai, "Client", FakeClient)

    results, queries = research._grounded_search("test query", 3)

    assert results == []
    assert queries == []
    # A rejected credential is skipped; do not waste attempts on its other models.
    assert calls == [("key-one", "model-primary"), ("key-two", "model-primary")]



def test_auto_search_uses_tavily_after_grounding_failure(monkeypatch) -> None:
    monkeypatch.setattr(
        research,
        "settings",
        type("SearchSettings", (), {"search_mode": "auto", "tavily_api_key": "test-key"})(),
    )
    monkeypatch.setattr(research, "_SEARCH_CIRCUIT_BREAKER", research._SearchCircuitBreaker())
    calls: list[str] = []

    def grounded(query: str, limit: int):
        calls.append("grounded")
        raise RuntimeError("Gemini quota exhausted")

    def tavily(query: str, limit: int):
        calls.append("tavily")
        return ([{
            "title": "Tavily source",
            "url": "https://example.com/tavily",
            "snippet": "Source evidence",
        }], "A concise synthesized research answer.")

    def ddgs(query: str, limit: int):
        calls.append("ddgs")
        raise AssertionError("DDGS should not run after successful Tavily search")

    monkeypatch.setattr(research, "_tavily_search", tavily)
    result = WebSearchTool(searcher=ddgs, grounded_searcher=grounded).execute(
        {"query": "research topic"}
    )

    assert result.success
    assert calls == ["grounded", "tavily"]
    assert result.output["provider"] == "tavily"
    assert result.output["search_answer"] == "A concise synthesized research answer."
    assert result.output["results"][0]["snippet"] == "Source evidence"


def test_auto_search_uses_ddgs_when_tavily_fails(monkeypatch) -> None:
    monkeypatch.setattr(
        research,
        "settings",
        type("SearchSettings", (), {"search_mode": "auto", "tavily_api_key": "test-key"})(),
    )
    monkeypatch.setattr(research, "_SEARCH_CIRCUIT_BREAKER", research._SearchCircuitBreaker())
    calls: list[str] = []

    def grounded(query: str, limit: int):
        calls.append("grounded")
        raise RuntimeError("Gemini quota exhausted")

    def tavily(query: str, limit: int):
        calls.append("tavily")
        raise RuntimeError("Tavily unavailable")

    def ddgs(query: str, limit: int):
        calls.append("ddgs")
        return [{"title": "DDGS fallback", "href": "https://example.org/fallback"}]

    monkeypatch.setattr(research, "_tavily_search", tavily)
    result = WebSearchTool(searcher=ddgs, grounded_searcher=grounded).execute(
        {"query": "research topic"}
    )

    assert result.success
    assert calls == ["grounded", "tavily", "ddgs"]
    assert result.output["results"][0]["title"] == "DDGS fallback"


def test_tavily_mode_requires_a_configured_key(monkeypatch) -> None:
    monkeypatch.setattr(
        research,
        "settings",
        type("SearchSettings", (), {"search_mode": "tavily", "tavily_api_key": None})(),
    )
    monkeypatch.setattr(research, "_SEARCH_CIRCUIT_BREAKER", research._SearchCircuitBreaker())

    result = WebSearchTool().execute({"query": "research topic"})

    assert not result.success
    assert "Web search failed" in (result.error or "")


def test_default_search_uses_available_ddgs_backends(monkeypatch) -> None:
    import sys
    from types import SimpleNamespace

    calls = {}

    class FakeDDGS:
        def __init__(self, *, timeout):
            calls["timeout"] = timeout

        def text(self, query, **kwargs):
            calls["query"] = query
            calls.update(kwargs)
            return [
                {
                    "title": "Result",
                    "href": "https://example.com",
                    "body": "Snippet",
                }
            ]

    monkeypatch.setitem(sys.modules, "ddgs", SimpleNamespace(DDGS=FakeDDGS))

    results = WebSearchTool._default_search("test query", 4)

    assert results[0]["title"] == "Result"
    assert calls["timeout"] == 5
    assert calls["query"] == "test query"
    assert calls["max_results"] == 4
    assert calls["backend"] == "brave, yahoo, startpage, duckduckgo"
