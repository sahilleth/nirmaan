"""Tests for .env loading."""

from __future__ import annotations

import os

from nirmaan.env import load_env_file, load_env_files


def test_load_env_file(workspace, monkeypatch):
    monkeypatch.delenv("NIRMAAN_TEST_KEY", raising=False)
    env_path = workspace / ".env"
    env_path.write_text('NIRMAAN_TEST_KEY=from_file\n# comment\nEMPTY=""')
    count = load_env_file(env_path)
    assert count == 2
    assert os.environ["NIRMAAN_TEST_KEY"] == "from_file"


def test_load_env_does_not_override_existing(workspace, monkeypatch):
    monkeypatch.setenv("NIRMAAN_TEST_KEY", "existing")
    (workspace / ".env").write_text("NIRMAAN_TEST_KEY=from_file")
    load_env_files(workspace)
    assert os.environ["NIRMAAN_TEST_KEY"] == "existing"


def test_load_env_files_prefers_nirmaan_dotenv(workspace, monkeypatch):
    monkeypatch.delenv("NIRMAAN_TEST_KEY", raising=False)
    (workspace / ".nirmaan").mkdir()
    (workspace / ".nirmaan" / ".env").write_text("NIRMAAN_TEST_KEY=nirmaan_dir")
    (workspace / ".env").write_text("NIRMAAN_TEST_KEY=root")
    loaded = load_env_files(workspace)
    assert os.environ["NIRMAAN_TEST_KEY"] == "nirmaan_dir"
    assert len(loaded) == 1
