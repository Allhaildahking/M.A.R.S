"""Compare DDGS text backends with bounded live requests.

This is an opt-in CI diagnostic, not a production configuration change.
A backend is recommended only when all five probes succeed and median latency
is below three seconds. Results never include query text or returned snippets.
"""
from __future__ import annotations

import statistics
import time

from ddgs import DDGS

BACKENDS = (
    "bing",
    "brave",
    "duckduckgo",
    "mojeek",
    "yahoo",
    "startpage",
    "google",
    "yandex",
    "wikipedia",
    "grokipedia",
)
QUERIES = (
    "NASA Artemis official update",
    "World Bank Nigeria economic update",
    "Python 3.12 release notes",
    "WHO public health news",
    "European Central Bank latest press release",
)


def main() -> int:
    print(f"DDGS backend comparison; queries per backend={len(QUERIES)}; timeout=5s")
    try:
        import importlib.metadata
        print(f"ddgs_version={importlib.metadata.version('ddgs')}")
    except Exception:
        pass

    qualified: list[tuple[str, float]] = []
    for backend in BACKENDS:
        durations: list[float] = []
        successes = 0
        failures: list[str] = []
        for query in QUERIES:
            started = time.perf_counter()
            try:
                results = list(
                    DDGS(timeout=5).text(
                        query,
                        backend=backend,
                        region="wt-wt",
                        safesearch="moderate",
                        max_results=3,
                    )
                )
                elapsed = time.perf_counter() - started
                if results:
                    successes += 1
                    durations.append(elapsed)
                else:
                    failures.append("empty")
            except Exception as error:
                failures.append(type(error).__name__)
        median = statistics.median(durations) if durations else float("inf")
        passed = successes == len(QUERIES) and median < 3.0
        print(
            f"backend={backend} success={successes}/{len(QUERIES)} "
            f"median_seconds={median:.2f} qualified={passed} "
            f"failures={','.join(failures) or 'none'}"
        )
        if passed:
            qualified.append((backend, median))

    if qualified:
        best = min(qualified, key=lambda item: item[1])
        print(f"RECOMMENDED_BACKEND={best[0]} median_seconds={best[1]:.2f}")
    else:
        print("NO_BACKEND_QUALIFIED; keep automatic selection unchanged")
    return 0


if __name__ == "__main__":
    raise SystemExit(main())
