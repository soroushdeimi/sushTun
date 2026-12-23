"""Tests for Xray CAPTURE_GID launch kwargs and process startup."""
from __future__ import annotations

import os
import sys
from unittest.mock import Mock

from xrayui.core import proc, xray


def test_xray_launch_kwargs_darwin_root(monkeypatch):
    monkeypatch.setattr(sys, "platform", "darwin")
    monkeypatch.setattr(os, "geteuid", lambda: 0)
    assert proc.xray_launch_kwargs() == {
        "group": proc.CAPTURE_GID,
        "extra_groups": [proc.CAPTURE_GID],
    }


def test_xray_launch_kwargs_darwin_non_root(monkeypatch):
    monkeypatch.setattr(sys, "platform", "darwin")
    monkeypatch.setattr(os, "geteuid", lambda: 501)
    assert proc.xray_launch_kwargs() == {}


def test_xray_launch_kwargs_linux_root(monkeypatch):
    # The Linux lockdown recognises Xray's sockets by group id too.
    monkeypatch.setattr(sys, "platform", "linux")
    monkeypatch.setattr(os, "geteuid", lambda: 0)
    assert proc.xray_launch_kwargs() == {
        "group": proc.CAPTURE_GID,
        "extra_groups": [proc.CAPTURE_GID],
    }


def test_xray_launch_kwargs_linux_non_root(monkeypatch):
    monkeypatch.setattr(sys, "platform", "linux")
    monkeypatch.setattr(os, "geteuid", lambda: 1000)
    assert proc.xray_launch_kwargs() == {}


def test_xray_process_start_passes_launch_kwargs(monkeypatch, tmp_path):
    monkeypatch.setattr(sys, "platform", "darwin")
    monkeypatch.setattr(os, "geteuid", lambda: 0)
    monkeypatch.setattr(xray.paths, "log_file", lambda: tmp_path / "xray.log")
    monkeypatch.setattr(xray.paths, "base_dir", lambda: tmp_path)
    monkeypatch.setattr(xray.paths, "asset_dir", lambda: tmp_path)
    monkeypatch.setattr(xray, "_kill_all", lambda: None)

    popen_mock = Mock()
    popen_mock.poll.return_value = None
    captured_kwargs = {}

    def fake_popen(*args, **kwargs):
        captured_kwargs.update(kwargs)
        return popen_mock

    monkeypatch.setattr(xray.subprocess, "Popen", fake_popen)

    process = xray.XrayProcess()
    process.start(tmp_path / "config.json")

    assert captured_kwargs.get("group") == proc.CAPTURE_GID
    assert captured_kwargs.get("extra_groups") == [proc.CAPTURE_GID]
