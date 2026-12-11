"""Fail closed on repository-level secret exposure in deployment configuration."""

from __future__ import annotations

import json
import re
import subprocess
import sys
from pathlib import PurePosixPath
from typing import Any

SECRET_KEY = re.compile(r"(?:secret|password|token|api[_-]?key|auth[_-]?token)", re.I)
PUBLIC_SECRET_ENV = re.compile(
    r"NEXT_PUBLIC_[A-Z0-9_]*(?:SECRET|TOKEN|API_KEY|AUTH)", re.I
)
PLACEHOLDERS = {
    "replace-me",
    "replace-with-a-long-random-secret",
    "replace-with-at-least-32-random-bytes",
    "changeme",
    "your-secret-here",
    "example",
}


def tracked_files() -> list[str]:
    result = subprocess.run(
        ["git", "ls-files", "-z"],
        check=True,
        capture_output=True,
    )
    return [item.decode("utf-8") for item in result.stdout.split(b"\0") if item]


def inspect_config(value: Any, path: str = "vercel.json") -> list[str]:
    findings: list[str] = []
    if isinstance(value, dict):
        for key, child in value.items():
            child_path = f"{path}.{key}"
            if SECRET_KEY.search(str(key)) and isinstance(child, str):
                normalized = child.strip().lower()
                if normalized and normalized not in PLACEHOLDERS:
                    findings.append(f"{child_path} contains an inline secret-like value")
            findings.extend(inspect_config(child, child_path))
    elif isinstance(value, list):
        for index, child in enumerate(value):
            findings.extend(inspect_config(child, f"{path}[{index}]"))
    return findings


def main() -> int:
    findings: list[str] = []
    files = tracked_files()

    for path in files:
        name = PurePosixPath(path).name
        if name == ".env" or (name.startswith(".env.") and name != ".env.example"):
            findings.append(f"{path} is tracked; only .env.example may be committed")

        if path.startswith("frontend/") and path.endswith(
            (".ts", ".tsx", ".js", ".jsx", ".mjs", ".json")
        ):
            source = open(path, encoding="utf-8").read()
            if PUBLIC_SECRET_ENV.search(source):
                findings.append(
                    f"{path} references a secret-like NEXT_PUBLIC_ variable"
                )

    config_path = PurePosixPath("vercel.json")
    if config_path.exists():
        config = json.loads(config_path.read_text(encoding="utf-8"))
        findings.extend(inspect_config(config))

    if findings:
        print("Deployment configuration security check failed:")
        for finding in findings:
            print(f"- {finding}")
        return 1

    print("Deployment configuration check passed; no tracked env files or inline secrets found.")
    print(
        "Note: provider dashboards and encrypted deployment variables must be reviewed "
        "separately; this check does not decrypt or inspect hosted secret values."
    )
    return 0


if __name__ == "__main__":
    sys.exit(main())
