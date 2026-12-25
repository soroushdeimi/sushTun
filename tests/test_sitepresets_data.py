"""The built site-group data: its counts, its forms and the hosts it covers."""
from __future__ import annotations

import re
import subprocess
import sys
from pathlib import Path

import pytest

ROOT = Path(__file__).resolve().parent.parent
sys.path.insert(0, str(ROOT))

from scripts import build_site_presets  # noqa: E402
from xrayui.core import sitepresets_data  # noqa: E402

# Counted at the commit named in the data file.
EXPECTED = {"youtube": 178, "instagram": 72, "telegram": 21, "github": 60,
            "ai": 482}


def test_every_group_has_its_count():
    for name, count in EXPECTED.items():
        assert len(sitepresets_data.DOMAINS[name]) == count, name


def test_telegram_has_the_fourteen_cidr_txt_ranges():
    # https://core.telegram.org/resources/cidr.txt
    assert sitepresets_data.IPS["telegram"] == build_site_presets.TELEGRAM_IPS
    assert len(sitepresets_data.IPS["telegram"]) == 14


@pytest.mark.parametrize("name", sorted(EXPECTED))
def test_every_matcher_is_a_sorted_xray_matcher(name):
    matchers = sitepresets_data.DOMAINS[name]
    assert list(matchers) == sorted(matchers), f"{name} is not sorted"
    for matcher in matchers:
        kind, _, rest = matcher.partition(":")
        assert kind in ("domain", "full", "regexp"), matcher
        assert rest and " " not in rest, matcher
        if kind == "domain":
            # A bare host, no prefix and no space left in it.
            assert re.match(r"^[a-z0-9][a-z0-9.-]*$", rest), matcher


def test_the_script_builds_the_groups_from_a_checkout(tmp_path):
    """A small made-up checkout: includes are followed, comments and
    attributes dropped, and a host its parent covers is not repeated."""
    data = tmp_path / "data"
    data.mkdir()
    lists = {name: "some.example\n" for sources in build_site_presets.SOURCES.values()
             for name in sources}
    lists["youtube"] = ("include:extra\nvideo.example @ads # a comment\n"
                        "cdn.video.example\nfull:one.example\n")
    lists["extra"] = "full:www.video.example\nother.example\n"
    for name, text in lists.items():
        (data / name).write_text(text, encoding="utf-8")
    (tmp_path / "SHA").write_text("abc123\n", encoding="utf-8")
    (tmp_path / "LICENSE").write_text("MIT\n\nCopyright (c) Someone\n",
                                      encoding="utf-8")
    out = tmp_path / "out.py"
    result = subprocess.run(
        [sys.executable, str(ROOT / "scripts" / "build_site_presets.py"),
         str(data), str(tmp_path / "SHA"), "-o", str(out)],
        capture_output=True, text=True, timeout=60)
    assert result.returncode == 0, result.stderr
    built: dict = {}
    exec(out.read_text(encoding="utf-8"), built)
    assert built["DOMAINS"]["youtube"] == (
        "domain:other.example", "domain:video.example", "full:one.example")
    assert "domain:suno.com" in built["DOMAINS"]["ai"]
    assert built["IPS"]["telegram"] == build_site_presets.TELEGRAM_IPS
    assert "abc123" in built["__doc__"]
    assert "Copyright (c) Someone" in built["__doc__"]


@pytest.mark.parametrize("host", ["chatgpt.com", "claude.ai",
                                  "gemini.google.com", "deepseek.com",
                                  "suno.com", "character.ai"])
def test_the_ai_group_covers_these_hosts(host):
    # Each one a domain: matcher of its own, so the rule catches it and its
    # subdomains.
    assert f"domain:{host}" in sitepresets_data.DOMAINS["ai"], host


@pytest.mark.parametrize("host", ["google.com", "github.com", "microsoft.com",
                                  "googleapis.com"])
def test_the_ai_group_holds_none_of_these_bare_hosts(host):
    """The AI group may hold sub-hosts (full:gemini.google.com is fine), but
    never the bare one: the github group owns github.com, and the bare
    google/microsoft/googleapis would swallow the whole internet."""
    for matcher in sitepresets_data.DOMAINS["ai"]:
        kind, _, rest = matcher.partition(":")
        assert rest != host, f"{host} is in the ai group as {matcher}"


def test_the_github_group_holds_github_com_itself():
    assert "domain:github.com" in sitepresets_data.DOMAINS["github"]


def test_the_regexp_matcher_is_the_one_openai_host_the_lists_carry():
    # openai's list holds exactly one regexp: the webpubsub host. Its
    # backslashes must survive into the file as a raw literal.
    regs = [m for m in sitepresets_data.DOMAINS["ai"]
            if m.startswith("regexp:")]
    assert regs == [r"regexp:^chatgpt-async-webps-prod-\S+-\d+"
                    r"\.webpubsub\.azure\.com$"]
