#!/usr/bin/env python3
"""Collect installed third-party licence texts for the CI audit artifact.

This script does not decide licence compatibility. It snapshots the exact
installed environment used by the workflow and copies available upstream
licence/notice files into a reviewable bundle.
"""
from __future__ import annotations

import importlib.metadata as metadata
import json
import re
from pathlib import Path

ROOT = Path.cwd()
REPORTS = ROOT / "license-reports"
TEXT_DIR = REPORTS / "third-party-licence-texts"
TEXT_DIR.mkdir(parents=True, exist_ok=True)
PATTERN = re.compile(
    r"^(licen[cs]e|copying|notice|patents|copyright|authors?)([._ -].*)?$",
    re.IGNORECASE,
)
MAX_FILE_BYTES = 2_000_000


def safe_name(value: str) -> str:
    return re.sub(r"[^A-Za-z0-9_.+-]+", "_", value).strip("_") or "package"


def copy_text(source: Path, destination: Path) -> bool:
    try:
        if not source.is_file() or source.stat().st_size > MAX_FILE_BYTES:
            return False
        raw = source.read_bytes()
        text = raw.decode("utf-8", errors="replace")
        if not text.strip() or "\x00" in text[:4096]:
            return False
        destination.parent.mkdir(parents=True, exist_ok=True)
        destination.write_text(text, encoding="utf-8")
        return True
    except (OSError, ValueError):
        return False


def matching_files(directory: Path):
    if not directory.is_dir():
        return
    for path in directory.rglob("*"):
        if path.is_file() and PATTERN.match(path.name):
            yield path


def collect_python():
    records = []
    seen = set()
    for dist in metadata.distributions():
        name = dist.metadata.get("Name") or "unknown"
        version = dist.version or "unknown"
        key = (name.lower(), version)
        if key in seen or name.lower() == "mars-ai":
            continue
        seen.add(key)
        candidates = []
        for item in dist.files or []:
            filename = Path(str(item)).name
            if PATTERN.match(filename):
                candidates.append(Path(dist.locate_file(item)))
        folder = TEXT_DIR / "python" / f"{safe_name(name)}-{safe_name(version)}"
        copied = []
        for index, source in enumerate(candidates, start=1):
            target = folder / f"{index:02d}-{safe_name(source.parent.name)}-{source.name}"
            if copy_text(source, target):
                copied.append(str(target.relative_to(REPORTS)))
        records.append({
            "ecosystem": "python",
            "name": name,
            "version": version,
            "licence_files_copied": copied,
            "licence_text_found": bool(copied),
        })
    return records


def collect_npm():
    report = REPORTS / "npm.json"
    if not report.exists():
        return []
    data = json.loads(report.read_text(encoding="utf-8"))
    records = []
    for package_key, info in sorted(data.items()):
        name_version = package_key.rsplit("@", 1)
        name, version = name_version if len(name_version) == 2 else (package_key, "unknown")
        if name == "mars-studio":
            continue
        package_dir = Path(info.get("path", ""))
        candidates = []
        license_file = info.get("licenseFile")
        if license_file:
            candidates.append(Path(license_file))
        # Include nested licence bundles (notably sharp/libvips), not just the
        # single file selected by license-checker.
        candidates.extend(matching_files(package_dir))
        unique = []
        seen_paths = set()
        for source in candidates:
            marker = str(source)
            if marker not in seen_paths:
                seen_paths.add(marker)
                unique.append(source)
        folder = TEXT_DIR / "npm" / f"{safe_name(name)}-{safe_name(version)}"
        copied = []
        for index, source in enumerate(unique, start=1):
            target = folder / f"{index:02d}-{safe_name(source.parent.name)}-{source.name}"
            if copy_text(source, target):
                copied.append(str(target.relative_to(REPORTS)))
        records.append({
            "ecosystem": "npm",
            "name": name,
            "version": version,
            "licence": info.get("licenses", "UNKNOWN"),
            "repository": info.get("repository"),
            "licence_files_copied": copied,
            "licence_text_found": bool(copied),
        })
    return records


def main():
    python_records = collect_python()
    npm_records = collect_npm()
    records = python_records + npm_records
    (REPORTS / "third-party-notices-manifest.json").write_text(
        json.dumps(records, indent=2, sort_keys=True) + "\n", encoding="utf-8"
    )
    missing = [r for r in records if not r["licence_text_found"]]
    lines = [
        "M.A.R.S. — THIRD-PARTY LICENCE TEXT SNAPSHOT",
        "Generated from the installed CI environment; versions are those resolved in this run.",
        "This file is a collection aid, not a legal compatibility opinion.",
        "Retain each component's complete licence and notices when required by its terms.",
        "",
    ]
    for record in records:
        lines.extend([
            f"## {record['ecosystem']}: {record['name']} {record['version']}",
            f"Licence: {record.get('licence', 'see Python inventory metadata')}",
        ])
        if record.get("repository"):
            lines.append(f"Repository: {record['repository']}")
        if record["licence_files_copied"]:
            lines.append("Collected files: " + ", ".join(record["licence_files_copied"]))
        else:
            lines.append("NO LICENCE/NOTICE TEXT FILE FOUND — manual follow-up required.")
        lines.append("")
    lines.extend([
        "MISSING TEXT SUMMARY",
        (
            f"{len(missing)} of {len(records)} third-party package records "
            "had no matching text file copied."
        ),
        "Review third-party-notices-manifest.json and the per-package folders before distribution.",
        "",
    ])
    (REPORTS / "THIRD-PARTY-NOTICES-SUMMARY.txt").write_text(
        "\n".join(lines), encoding="utf-8"
    )
    print(
        f"Collected licence/notice files for {len(records) - len(missing)}/{len(records)} "
        f"third-party package records; {len(missing)} require manual follow-up."
    )
    # Missing texts are surfaced in the artifact and summary. Do not fail CI:
    # upstream packages sometimes expose licence metadata without shipping a
    # separate text file, and that needs human investigation rather than a
    # false claim that the build itself is broken.


if __name__ == "__main__":
    main()
