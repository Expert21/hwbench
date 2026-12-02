"""Shared test helpers: import path, fixture locations, temporary copies of fixture runs."""

from __future__ import annotations

import atexit
import json
import os
import shutil
import sys
import tempfile

TESTS = os.path.dirname(os.path.abspath(__file__))
ROOT = os.path.dirname(TESTS)
FIXTURES = os.path.join(TESTS, "fixtures")
RAW = os.path.join(FIXTURES, "raw")
RUNS = os.path.join(FIXTURES, "runs")
GOLDEN = os.path.join(TESTS, "golden")

sys.dont_write_bytecode = True
if ROOT not in sys.path:
    sys.path.insert(0, ROOT)

# every temporary file or directory the tests make goes in one place, removed when the tests end
if not getattr(tempfile, "_hwbench_tests", False):
    tempfile.tempdir = tempfile.mkdtemp(prefix="hwbench-tests-")
    tempfile._hwbench_tests = True
    atexit.register(shutil.rmtree, tempfile.tempdir, True)


def raw(name: str) -> str:
    with open(os.path.join(RAW, name), errors="replace") as f:
        return f.read()


def raw_blocks(text: str) -> list[str]:
    """The stdout of each command in a raw/<name>.txt file (they hold "$ cmd / # exit=... / output")."""
    out = []
    for block in ("\n" + text).split("\n$ ")[1:]:
        body = block.split("\n", 2)[2] if block.count("\n") >= 2 else ""
        out.append(body.split("\n# --- stderr ---\n")[0])
    return out


def fixture_runs() -> list[str]:
    return sorted(os.listdir(RUNS))


def copy_run(version: str, parent: str | None = None) -> str:
    """A fixture run copied into its own temporary results dir (so runs never see each other's history)."""
    parent = parent or tempfile.mkdtemp(prefix="hwbench-test-")
    dst = os.path.join(parent, f"2026-01-01_00000{fixture_runs().index(version)}")
    shutil.copytree(os.path.join(RUNS, version), dst)
    return dst


def load_json(path: str) -> dict:
    with open(path) as f:
        return json.load(f)
