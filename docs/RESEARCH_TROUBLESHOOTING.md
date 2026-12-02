# Research troubleshooting

Use this guide when MARS answers a research question without current sources, fails during a live request, or returns an empty answer.

## 1. Run the live research smoke test

The smoke test exercises the configured Gemini provider and the registered, read-only web research tools. It also checks that the final answer cites a URL returned by `web_search`.

Linux/macOS:

```bash
export GEMINI_API_KEY="your-key"
python scripts/smoke_test_research.py
```

Windows PowerShell:

```powershell
$env:GEMINI_API_KEY = "your-key"
python scripts/smoke_test_research.py
```

You can pass a specific research question as an argument:

```bash
python scripts/smoke_test_research.py "latest official NASA Artemis update"
```

The script reads the key from the environment and does not print it. Do not paste API keys, bearer tokens, or complete secret-bearing environment files into issue reports or logs.

## 2. Read the failure stage

The smoke test exits with a non-zero status when a required stage fails. Its messages help narrow the investigation:

- **`GEMINI_API_KEY is not set`** — the process cannot see the provider key. Set it in the same shell where you run the command.
- **Live request raised an exception** — inspect the exception type and message. Check provider credentials, provider availability, network access, and configured model settings.
- **No successful `web_search` execution** — the model did not complete a successful search-tool call. Inspect tool selection, permission handling, and tool execution diagnostics.
- **No usable source URLs** — the search tool ran but returned no usable source links. Check the search service response and configuration.
- **Answer URLs do not match search results** — the answer did not cite a URL returned by the search tool. Inspect the tool-result handoff and citation instructions.

A passing smoke test confirms this live research path works for that run; it does not prove every query or deployment environment works.

## 3. Compare local and deployed behavior

If the smoke test passes locally but the deployed API fails, compare the deployment's server-side configuration with the local environment:

- Confirm the deployment has the required provider and API credentials configured as server-side environment variables.
- Confirm the deployed service is using the expected branch and commit.
- Check runtime logs for the same request window and correlate errors by timestamp.
- Verify the dashboard proxy targets the intended API base URL and uses the server-side API token.

Never move provider keys or `MARS_API_TOKEN` into browser-visible `NEXT_PUBLIC_*` variables.

## 4. Preserve the safety boundaries

Research tools are read-only. Keep tool execution behind the permissioned registry, preserve network safety checks and response-size limits, and treat retrieved web content as untrusted data rather than instructions. Do not work around a research failure by granting broader tool permissions.
