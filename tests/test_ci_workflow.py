import re
from pathlib import Path

import pytest

CI = Path(__file__).resolve().parent.parent / ".github" / "workflows" / "ci.yml"


def _text() -> str:
    return CI.read_text(encoding="utf-8")


def test_text_has_macos_job_and_dispatch():
    text = _text()
    assert re.search(r"^\s*workflow_dispatch:", text, re.M)
    assert re.search(r"^  test-macos:", text, re.M)
    assert "macos-latest" in text
    assert "pytest -q -rs" in text
    assert "Pasteboard seen from root" in text
    assert "continue-on-error: true" in text
    assert "PASTEBOARD: root_sees_token=" in text


def test_text_ubuntu_job_keeps_ruff_and_pytest():
    head = _text().split("  test-macos:")[0]
    assert "ruff check ." in head
    assert "python -m pytest -q" in head
    assert "ubuntu-latest" in head


@pytest.fixture
def wf():
    yaml = pytest.importorskip("yaml")
    return yaml.safe_load(_text())


def _on(wf):
    # PyYAML parses the bare key `on` as boolean True.
    return wf.get("on", wf.get(True))


def test_yaml_triggers(wf):
    assert "workflow_dispatch" in _on(wf)


def test_yaml_ubuntu_job_unchanged(wf):
    job = wf["jobs"]["test"]
    assert job["runs-on"] == "ubuntu-latest"
    runs = [s.get("run", "") for s in job["steps"]]
    assert "ruff check ." in runs
    assert "python -m pytest -q" in runs


def test_yaml_macos_job(wf):
    job = wf["jobs"]["test-macos"]
    assert job["runs-on"] == "macos-latest"
    runs = [s.get("run", "") for s in job["steps"]]
    assert any("requirements-dev.txt" in r for r in runs)
    assert any("scripts/fetch_deps.py" in r for r in runs)
    pytest_steps = [s for s in job["steps"] if "pytest" in s.get("run", "")]
    assert pytest_steps
    assert "-rs" in pytest_steps[0]["run"]
    assert pytest_steps[0]["env"]["QT_QPA_PLATFORM"] == "offscreen"


def test_yaml_pasteboard_step(wf):
    steps = wf["jobs"]["test-macos"]["steps"]
    step = next(s for s in steps if s.get("name") == "Pasteboard seen from root")
    assert step["continue-on-error"] is True
    assert steps.index(step) > max(
        i for i, s in enumerate(steps) if "pytest" in s.get("run", ""))
    assert "set -u" in step["run"]
    assert "set -e" not in step["run"]
    assert "session_user" in step["run"] and "_as_user" in step["run"]


def test_yaml_pasteboard_uses_absolute_interpreter_under_sudo(wf):
    steps = wf["jobs"]["test-macos"]["steps"]
    run = next(s for s in steps if s.get("name") == "Pasteboard seen from root")["run"]
    assert 'PY="$(command -v python)"' in run
    assert '"$PY" -c' in run


# -- release.yml: the Linux artifacts install on Debian 12 -------------------
RELEASE = CI.parent / "release.yml"


def _release() -> str:
    return RELEASE.read_text(encoding="utf-8")


def test_release_builds_linux_inside_the_old_glibc_container():
    text = _release()
    # The portable linux build and the .deb both run inside ubuntu:22.04.
    assert "linux-portable:" in text
    assert "container: ubuntu:22.04" in text
    assert text.count("container: ubuntu:22.04") >= 2


def _job_body(text: str, name: str) -> str:
    start = text.index(f"  {name}:")
    rest = text[start + len(name) + 3:]
    nxt = re.search(r"^  [a-z][a-z0-9-]*:$", rest, re.M)
    return rest[:nxt.start()] if nxt else rest


def test_the_container_jobs_use_a_self_contained_python():
    # actions/setup-python hands a container the runner's own cached Python,
    # built for Ubuntu 24.04: libpython3.12.so.1.0 wants GLIBC_2.38, which
    # ubuntu:22.04 does not have. uv's managed build runs on any of them.
    text = _release()
    for job in ("linux-portable", "deb"):
        body = _job_body(text, job)
        # The comment explains why setup-python is gone; the step must not be.
        assert "uses: actions/setup-python" not in body, job
        assert "astral-sh/setup-uv@v6" in body, f"{job} does not use uv"
        assert "uv venv --managed-python --python 3.12 /opt/venv" in body
        assert 'echo /opt/venv/bin >> "$GITHUB_PATH"' in body


def test_the_other_jobs_keep_setup_python():
    text = _release()
    for job in ("build", "windows-installer", "macos-app"):
        assert "setup-python@v5" in _job_body(text, job), job


def test_release_publish_waits_for_every_artifact():
    text = _release()
    needs = re.search(r"publish:\n    needs: \[(.*?)\]", text).group(1)
    for job in ("build", "linux-portable", "windows-installer", "macos-app",
                "deb", "deb-smoke", "rpm"):
        assert job in needs, f"publish does not wait for {job}"


def test_release_deb_smoke_covers_three_distributions():
    text = _release()
    job = text[text.index("  deb-smoke:"):]
    assert "needs: deb" in job
    assert "debian:12" in job and "ubuntu:22.04" in job and "debian:13" in job
    # The installed package must be proven to load: both cores and the app.
    # PyInstaller's one-dir build keeps the data in _internal.
    assert "/opt/sushtun/_internal/xray version" in job
    assert "/opt/sushtun/_internal/legacy/xray version" in job
    assert "--self-check" in job


def test_release_deb_smoke_installs_nothing_but_the_package():
    # Pre-installing the Qt libraries would hide a missing Depends entry:
    # the smoke job may only apt-get update and install the .deb itself.
    text = _release()
    job = text[text.index("  deb-smoke:"):]
    for lib in ("libegl1", "libgl1", "libxkbcommon0", "libfontconfig1",
                "libdbus-1-3", "libxcb-cursor0", "libglib2.0-0"):
        assert lib not in job, f"deb-smoke pre-installs {lib}"
    assert "apt-get update" in job
    assert "apt-get install -y --no-install-recommends ./deb/sushtun_*.deb" in job
