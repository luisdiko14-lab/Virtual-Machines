#!/usr/bin/env python3
"""Syntax-check the files changed in a pull request.

Reads NUL-separated file paths on stdin (the output of `git diff --name-only -z`)
and checks every supported file without executing it. Exits 1 when any file has
a syntax error, and writes GitHub Actions annotations and a job summary.

Supported: Python, JavaScript, shell, JSON, YAML, XML/XAML/csproj, PowerShell,
HTML, and the shell scripts inside GitHub Actions workflow `run:` steps.
"""
from __future__ import annotations

import json
import os
import re
import shutil
import subprocess
import sys
import xml.etree.ElementTree as ET
from pathlib import Path


class Problem(Exception):
    """The file has a syntax error."""


class Skip(Exception):
    """The file could not be checked (for example a tool is missing)."""


def run(cmd: list[str], env: dict[str, str] | None = None) -> tuple[int, str]:
    result = subprocess.run(cmd, capture_output=True, text=True, timeout=120, env=env)
    return result.returncode, (result.stdout + result.stderr).strip()


def need(tool: str) -> None:
    if shutil.which(tool) is None:
        raise Skip(f"{tool} is not installed")


def local_path(path: str) -> str:
    """Make a path safe to pass to a tool (never starts with '-')."""
    return path if os.path.isabs(path) else os.path.join(".", path)


def check_python(path: str) -> None:
    try:
        compile(Path(path).read_bytes(), path, "exec")
    except (SyntaxError, ValueError) as exc:  # UnicodeDecodeError is a ValueError
        raise Problem(str(exc))


def check_node(path: str) -> None:
    need("node")
    code, output = run(["node", "--check", local_path(path)])
    if code:
        raise Problem(output)


def check_shell(path: str) -> None:
    need("bash")
    code, output = run(["bash", "-n", local_path(path)])
    if code:
        raise Problem(output)


def check_json(path: str) -> None:
    try:
        json.loads(Path(path).read_text(encoding="utf-8-sig"))
    except ValueError as exc:
        raise Problem(str(exc))


def check_xml(path: str) -> None:
    try:
        ET.parse(path)
    except ET.ParseError as exc:
        raise Problem(str(exc))


def load_yaml():
    try:
        import yaml  # type: ignore
    except ImportError:
        raise Skip("PyYAML is not installed")
    return yaml


def check_yaml(path: str) -> None:
    yaml = load_yaml()
    try:
        with open(path, encoding="utf-8") as handle:
            list(yaml.safe_load_all(handle))
    except yaml.YAMLError as exc:
        raise Problem(str(exc))


def check_workflow(path: str) -> None:
    """YAML syntax, basic workflow structure, and `bash -n` on every run step."""
    yaml = load_yaml()
    try:
        with open(path, encoding="utf-8") as handle:
            data = yaml.safe_load(handle)
    except yaml.YAMLError as exc:
        raise Problem(str(exc))

    if not isinstance(data, dict):
        raise Problem("workflow is not a YAML mapping")
    # PyYAML reads the bare key `on` as the boolean True.
    if "on" not in data and True not in data:
        raise Problem("workflow has no `on:` trigger")
    jobs = data.get("jobs")
    if not isinstance(jobs, dict) or not jobs:
        raise Problem("workflow has no `jobs:`")

    problems: list[str] = []
    for job_id, job in jobs.items():
        if not isinstance(job, dict):
            problems.append(f"job `{job_id}` is not a mapping")
            continue
        if "runs-on" not in job and "uses" not in job:
            problems.append(f"job `{job_id}` has neither `runs-on` nor `uses`")
        default_shell = (job.get("defaults") or {}).get("run", {}).get("shell")
        for index, step in enumerate(job.get("steps") or []):
            script = step.get("run") if isinstance(step, dict) else None
            if not script:
                continue
            shell = str(step.get("shell") or default_shell or "bash").split()[0]
            if shell not in ("bash", "sh"):
                continue
            need(shell)
            # Replace ${{ expressions }} with a placeholder so the shell parser sees plain text.
            plain = re.sub(r"\$\{\{.*?\}\}", "EXPR", script, flags=re.S)
            result = subprocess.run([shell, "-n"], input=plain, capture_output=True, text=True, timeout=60)
            if result.returncode:
                name = step.get("name") or f"step {index + 1}"
                problems.append(f"job `{job_id}`, step `{name}`: {result.stderr.strip()}")
    if problems:
        raise Problem("\n".join(problems))


def check_powershell(path: str) -> None:
    need("pwsh")
    command = (
        "$errors = $null; $tokens = $null; "
        "[void][System.Management.Automation.Language.Parser]::ParseFile("
        "$env:PS_CHECK_FILE, [ref]$tokens, [ref]$errors); "
        "if ($errors.Count) { $errors | ForEach-Object { "
        "'line ' + $_.Extent.StartLineNumber + ': ' + $_.Message }; exit 1 }"
    )
    env = dict(os.environ, PS_CHECK_FILE=os.path.abspath(path))
    code, output = run(["pwsh", "-NoProfile", "-NonInteractive", "-Command", command], env=env)
    if code:
        raise Problem(output)


def check_html(path: str) -> None:
    need("tidy")
    # HTML Tidy exits 1 for warnings (valid SVG attributes such as `fill` trigger them)
    # and 2 for real errors, so only status 2 fails the check.
    code, output = run(["tidy", "-quiet", "-errors", local_path(path)])
    if code > 1:
        raise Problem(output)


SUFFIX_CHECKS = {
    ".py": ("Python", check_python),
    ".js": ("JavaScript", check_node),
    ".cjs": ("JavaScript", check_node),
    ".mjs": ("JavaScript", check_node),
    ".sh": ("Shell", check_shell),
    ".json": ("JSON", check_json),
    ".yml": ("YAML", check_yaml),
    ".yaml": ("YAML", check_yaml),
    ".xml": ("XML", check_xml),
    ".xaml": ("XAML", check_xml),
    ".csproj": ("MSBuild project", check_xml),
    ".ps1": ("PowerShell", check_powershell),
    ".psm1": ("PowerShell", check_powershell),
    ".html": ("HTML", check_html),
    ".htm": ("HTML", check_html),
}


def pick_check(path: str):
    if re.fullmatch(r"\.github/workflows/[^/]+\.ya?ml", path.replace("\\", "/")):
        return "Workflow", check_workflow
    return SUFFIX_CHECKS.get(Path(path).suffix.lower())


def escape_data(text: str) -> str:
    return text.replace("%", "%25").replace("\r", "%0D").replace("\n", "%0A")


def escape_property(text: str) -> str:
    return escape_data(text).replace(":", "%3A").replace(",", "%2C")


def main() -> int:
    paths = [os.fsdecode(raw) for raw in sys.stdin.buffer.read().split(b"\0") if raw]
    rows: list[tuple[str, str, str, str]] = []  # (status, path, kind, detail)

    for path in paths:
        check = pick_check(path)
        if check is None or not os.path.isfile(path):
            continue
        kind, function = check
        try:
            function(path)
        except Problem as exc:
            detail = str(exc) or "syntax error"
            rows.append(("fail", path, kind, detail))
            print(f"::error file={escape_property(path)}::{escape_data(kind + ' syntax error: ' + detail)}")
            print(f"FAIL {path} ({kind})\n{detail}\n")
        except Skip as exc:
            rows.append(("skip", path, kind, str(exc)))
            print(f"::warning file={escape_property(path)}::Skipped: {escape_data(str(exc))}")
            print(f"SKIP {path} ({kind}): {exc}")
        else:
            rows.append(("pass", path, kind, ""))
            print(f"ok   {path} ({kind})")

    failed = sum(1 for row in rows if row[0] == "fail")
    skipped = sum(1 for row in rows if row[0] == "skip")
    print(f"\nChecked {len(rows)} file(s): {len(rows) - failed - skipped} passed, {failed} failed, {skipped} skipped.")

    summary = os.environ.get("GITHUB_STEP_SUMMARY")
    if summary:
        with open(summary, "a", encoding="utf-8") as handle:
            handle.write("## Pull request syntax check\n\n")
            if not rows:
                handle.write("No checkable files were changed in this pull request.\n")
            else:
                handle.write(f"{len(rows)} file(s) checked: **{failed} failed**, {skipped} skipped.\n\n")
                handle.write("| Result | File | Type |\n| --- | --- | --- |\n")
                icons = {"pass": "passed", "fail": "FAILED", "skip": "skipped"}
                for status, path, kind, _ in sorted(rows, key=lambda row: (row[0] != "fail", row[1])):
                    handle.write(f"| {icons[status]} | `{path}` | {kind} |\n")

    if failed:
        print(f"::error::{failed} file(s) failed syntax checks.")
        return 1
    return 0


if __name__ == "__main__":
    sys.exit(main())
