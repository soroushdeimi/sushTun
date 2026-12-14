"""AI lock interface (core/ai_lock.py) — blocks AI services outside the tunnel."""
from __future__ import annotations

import ipaddress
import json
import logging
import os
import socket
import tempfile
from pathlib import Path

from .. import paths
from . import settings, strict

logger = logging.getLogger(__name__)


class AiLockError(Exception):
    """AI lock operation failed."""
    pass


# Layer A: names blocked in the OS hosts file when the tunnel is down.
IP_HOSTS = [
    "anthropic.com", "api.anthropic.com", "console.anthropic.com",
    "statsig.anthropic.com", "claude.ai", "www.claude.ai", "claude.com",
    "www.claude.com", "platform.claude.com", "code.claude.com", "openai.com",
    "www.openai.com", "api.openai.com", "auth.openai.com", "platform.openai.com",
    "chatgpt.com", "www.chatgpt.com", "ab.chatgpt.com", "cdn.oaistatic.com",
    "files.oaiusercontent.com", "perplexity.ai", "www.perplexity.ai", "x.ai",
    "api.x.ai", "grok.com", "mistral.ai", "chat.mistral.ai", "api.mistral.ai",
    "cohere.com", "api.cohere.com", "deepseek.com", "chat.deepseek.com",
    "api.deepseek.com", "poe.com", "midjourney.com", "www.midjourney.com",
    "replicate.com", "openrouter.ai", "together.ai", "api.together.ai",
    "groq.com", "api.groq.com", "character.ai", "copilot.microsoft.com"
]

NAME_ONLY_HOSTS = [
    "gemini.google.com", "bard.google.com", "aistudio.google.com",
    "makersuite.google.com", "alkalimakersuite-pa.clients6.google.com",
    "generativelanguage.googleapis.com", "notebooklm.google.com", "labs.google"
]

# Layer A hosts block marker in the OS hosts file.
HOSTS_BLOCK_START = "# >>> sushtun-ai-lock >>>"
HOSTS_BLOCK_END = "# <<<"

# Module constant so tests can redirect it to a tmp path.
HOSTS_PATH = Path("/etc/hosts")

# Layer B: learned AI IPs stored as JSON in state_dir.
STATE_FILE = "ai_lock.json"
MAX_LEARNED_IPS = 2000


def supported() -> bool:
    raise NotImplementedError


def is_enabled() -> bool:
    return bool((settings.load().get("firewall") or {}).get("ai_lock"))


def is_active() -> bool:
    raise NotImplementedError


def enable() -> None:
    raise NotImplementedError


def disable() -> list[str]:
    raise NotImplementedError


def apply_saved() -> None:
    raise NotImplementedError


def tunnel_up(tun_alias: str, server_ips) -> None:
    raise NotImplementedError


def tunnel_down() -> None:
    raise NotImplementedError


def refresh() -> int:
    raise NotImplementedError


def blocked_names() -> list[str]:
    """All names that should be blocked when the tunnel is down (layer A).

    Both IP_HOSTS and NAME_ONLY_HOSTS plus strict.protected_domains with
    ai_protect=True (which already includes the curated AI list).
    """
    result = set(IP_HOSTS)
    result.update(NAME_ONLY_HOSTS)

    # strict.protected_domains with ai_protect True already returns the curated
    # list plus any user domains.
    strict_cfg = settings.load().get("strict", {})
    strict_cfg_with_ai = {**strict_cfg, "ai_protect": True}
    result.update(strict.protected_domains(strict_cfg_with_ai))

    return sorted(result)


def hosts_with_block(text: str) -> str:
    """Add the AI lock block if not already present (idempotent).

    Keeps all other lines byte-for-byte; only inserts the block at the end.
    """
    if HOSTS_BLOCK_START in text:
        # Already present, no change.
        return text

    names = blocked_names()
    lines = [HOSTS_BLOCK_START]
    for name in names:
        # Both IPv4 and IPv6 blackhole addresses.
        lines.append(f"0.0.0.0 {name}")
        lines.append(f":: {name}")
    lines.append(HOSTS_BLOCK_END)
    block = "\n".join(lines)

    # Preserve the original line ending style and ensure the block is at the end.
    if not text.endswith("\n") and not text.endswith("\r"):
        text += "\n"

    return text + block


def hosts_without_block(text: str) -> str:
    """Remove the AI lock block if present (idempotent).

    Keeps all other lines byte-for-byte.
    """
    if HOSTS_BLOCK_START not in text:
        return text

    lines = text.splitlines(keepends=True)
    result = []
    in_block = False

    for line in lines:
        stripped = line.strip()
        if stripped == HOSTS_BLOCK_START:
            in_block = True
            continue
        if stripped == HOSTS_BLOCK_END and in_block:
            in_block = False
            continue
        if not in_block:
            result.append(line)

    return "".join(result)


def write_hosts(blocked: bool) -> None:
    """Write the OS hosts file with or without the AI lock block.

    Atomic (writes to a temp file, then renames). Refuses a symlink.
    """
    if HOSTS_PATH.is_symlink():
        raise AiLockError(f"Refusing to write to symlinked hosts file: {HOSTS_PATH}")

    try:
        text = HOSTS_PATH.read_text(encoding="utf-8")
    except FileNotFoundError:
        text = ""

    if blocked:
        new_text = hosts_with_block(text)
    else:
        new_text = hosts_without_block(text)

    # Atomic write: create a temp file in the same directory, write, then rename.
    # Use a named temp file so we can clean it up on error.
    tmp_fd, tmp_path = tempfile.mkstemp(
        dir=HOSTS_PATH.parent, prefix=".ai_lock_hosts_", suffix=".tmp"
    )
    try:
        with os.fdopen(tmp_fd, "w", encoding="utf-8") as f:
            f.write(new_text)
            f.flush()
            os.fsync(f.fileno())
        # Rename is atomic on POSIX and Windows.
        Path(tmp_path).replace(HOSTS_PATH)
    except Exception:
        # Clean up the temp file on error.
        try:
            Path(tmp_path).unlink()
        except FileNotFoundError:
            pass
        raise


def _state_path() -> Path:
    """Path to the JSON file storing learned IPs."""
    return paths.state_dir() / STATE_FILE


def _load_saved_ips() -> set[str]:
    """Load previously learned IPs from the state file."""
    path = _state_path()
    if not path.exists():
        return set()
    try:
        data = json.loads(path.read_text(encoding="utf-8"))
        return set(data.get("ips", []))
    except Exception:
        logger.warning("ai_lock: failed to load saved IPs from %s", path)
        return set()


def _save_ips(ips: set[str]) -> None:
    """Save learned IPs to the state file."""
    path = _state_path()
    path.parent.mkdir(parents=True, exist_ok=True)
    data = {"ips": sorted(ips)}
    path.write_text(json.dumps(data, indent=2), encoding="utf-8")


def learn_ips(server_ips: list[str]) -> list[str]:
    """Learn AI service IPs by resolving IP_HOSTS (layer B).

    Only runs when the tunnel is up (caller must ensure). Resolves IP_HOSTS
    with socket.getaddrinfo, keeps only globally routable IPs (is_global),
    drops the proxy server IPs, merges with saved IPs, caps at MAX_LEARNED_IPS,
    saves to JSON in state_dir, and returns the full learned set.

    A name that fails to resolve is skipped.
    """
    saved = _load_saved_ips()
    server_set = set(server_ips)

    for name in IP_HOSTS:
        try:
            # getaddrinfo returns (family, type, proto, canonname, sockaddr)
            # where sockaddr is (ip, port) for IPv4 and (ip, port, flow, scope)
            # for IPv6.
            infos = socket.getaddrinfo(name, None, socket.AF_UNSPEC, socket.SOCK_STREAM)
            for info in infos:
                sockaddr = info[4]
                ip_str = sockaddr[0]
                try:
                    ip_obj = ipaddress.ip_address(ip_str)
                    # Only globally routable (not loopback, private, etc.).
                    if ip_obj.is_global and ip_str not in server_set:
                        saved.add(ip_str)
                except ValueError:
                    # Not a valid IP (shouldn't happen, but defensive).
                    continue
        except socket.gaierror:
            # Name resolution failed; skip this name.
            logger.debug("ai_lock: failed to resolve %s", name)
            continue

    # Cap at the limit.
    result = list(saved)[:MAX_LEARNED_IPS]
    _save_ips(set(result))

    return result
