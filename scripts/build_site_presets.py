#!/usr/bin/env python3
"""Build xrayui/core/sitepresets_data.py from the domain lists and our extras.

    python scripts/build_site_presets.py DATA_DIR SHA_FILE [-o OUT]

DATA_DIR holds the github.com/v2fly/domain-list-community list files (MIT,
Copyright (c) 2018-2019 V2Ray); SHA_FILE holds the commit they came from.
The extra AI sites live in EXTRA below. No network access: the data folder is
read as it is. No geosite: names are written on purpose -- another geo data
source may not ship them, and then Xray refuses to start.

The rules are the same every group goes through:

- every "include:" is followed, except the two the AI group does not want
  (envato and liveperson, marketplaces and a chat widget, not AI services);
- one host shared by two groups is kept by the one before it, so "ai" never
  holds a bare "github.com" the github group already owns;
- a "full:" host under a "domain:" a group already holds is dropped (the
  domain rule would match it anyway), and a domain whose parent a group
  already holds is dropped the same way;
- what is left is sorted, one matcher per line.
"""
from __future__ import annotations

import sys
from pathlib import Path

ROOT = Path(__file__).resolve().parent.parent
OUT = ROOT / "xrayui" / "core" / "sitepresets_data.py"

# The list file(s) each group is built from. "ai" is three categories plus
# the extras below.
SOURCES = {
    "youtube": ("youtube",),
    "instagram": ("instagram",),
    "telegram": ("telegram",),
    "github": ("github",),
    "ai": ("category-ai-!cn", "category-ai-cn", "category-ai-ru"),
}

# Two includes of the AI categories that are not AI services.
NOT_AI = {"envato", "liveperson"}

# Hosts more than one group lists: the first group in SOURCES order keeps
# them, so the later ones never re-render a name an earlier rule already owns.
SHARED = {"browser-intake-datadoghq.com"}  # openai/anthropic telemetry, kept by ai

# Our own AI sites, on top of the community lists (.worker/ai-extra.txt is
# the same list, kept there for the prototype).
EXTRA = [
    "suno.com", "suno.ai", "runwayml.com", "character.ai", "replicate.com",
    "replicate.delivery", "stability.ai", "leonardo.ai", "lovable.dev",
    "ideogram.ai", "lumalabs.ai", "pika.art", "civitai.com", "deepl.com",
    "quillbot.com", "grammarly.com", "gamma.app", "you.com", "phind.com",
    "tavily.com", "together.ai", "together.xyz", "fireworks.ai", "ai21.com",
    "wandb.ai", "v0.dev", "v0.app", "bolt.new", "replit.com",
    "augmentcode.com", "udio.com", "krea.ai", "recraft.ai", "heygen.com",
    "synthesia.io", "descript.com", "otter.ai", "copy.ai", "writesonic.com",
    "hix.ai", "consensus.app", "elicit.com", "scite.ai", "hailuoai.video",
    "lmarena.ai", "nousresearch.com", "inflection.ai", "pi.ai", "murf.ai",
    "assemblyai.com", "deepgram.com", "pinecone.io", "sambanova.ai",
    "novita.ai", "fal.ai", "chatpdf.com", "blackforestlabs.ai", "bfl.ai",
    "higgsfield.ai", "photoroom.com", "remove.bg", "playground.com",
    "tabnine.com", "sourcegraph.com", "venice.ai", "monica.im",
    "merlin.foyer.work", "chatbase.co", "hedra.com", "d-id.com",
    "invideo.io", "opus.pro", "captions.ai", "notta.ai", "fireflies.ai",
    "granola.ai", "speechify.com", "cartesia.ai", "resemble.ai",
    "llamaindex.ai", "modal.com", "baseten.co", "deepinfra.com",
    "lepton.ai", "firefly.adobe.com", "warp.dev", "roboflow.com",
    "kaggle.com",
]

# Telegram's own ranges, https://core.telegram.org/resources/cidr.txt
TELEGRAM_IPS = (
    "91.108.56.0/22", "91.108.4.0/22", "91.108.8.0/22", "91.108.16.0/22",
    "91.108.12.0/22", "149.154.160.0/20", "91.105.192.0/23",
    "91.108.20.0/22", "185.76.151.0/24", "2001:b28:f23d::/48",
    "2001:b28:f23f::/48", "2001:67c:4e8::/48", "2001:b28:f23c::/48",
    "2a0a:f280::/32",
)


def _entries(data: Path, name: str, seen: set[str]) -> list[tuple[str, str]]:
    """One list file, every include followed, as (kind, host) pairs."""
    if name in seen:
        return []
    seen.add(name)
    out: list[tuple[str, str]] = []
    for line in (data / name).read_text(encoding="utf-8").splitlines():
        line = line.split("#")[0].strip()
        if not line:
            continue
        parts = line.split()
        head, attrs = parts[0], parts[1:]
        kind, _, rest = head.partition(":")
        if not _:
            kind, rest = "domain", head
        if kind == "include":
            if rest in NOT_AI:
                continue
            if any(a.startswith("@") for a in attrs):
                print(f"filtered include {name}: {line}", file=sys.stderr)
            out.extend(_entries(data, rest, seen))
        else:
            out.append((kind, rest))
    return out


def _tidy(entries: list[tuple[str, str]]) -> list[tuple[str, str]]:
    """Drop every host another rule of the same group already matches, then
    sort. `full:` and `domain:` both survive only when nothing broader does."""
    domains = {host for kind, host in entries
               if kind == "domain" and host not in SHARED}
    keep: set[tuple[str, str]] = set()
    for kind, host in entries:
        if host in SHARED:
            continue
        labels = host.split(".")
        parents = {".".join(labels[i:]) for i in range(1, len(labels))}
        if kind == "domain" and parents & domains:
            continue
        if kind == "full" and (parents | {host}) & domains:
            continue
        keep.add((kind, host))
    return sorted(keep)


def _matchers(pairs: list[tuple[str, str]]) -> str:
    # A regexp entry holds backslashes, so it is written as a raw literal.
    return ",\n".join(f'    r"{kind}:{host}"' if kind == "regexp"
                      else f'    "{kind}:{host}"' for kind, host in pairs)


def build(data: Path, commit: str, copyright_line: str) -> str:
    groups: dict[str, list[tuple[str, str]]] = {}
    for name, sources in SOURCES.items():
        entries: list[tuple[str, str]] = []
        for source in sources:
            entries.extend(_entries(data, source, set()))
        if name == "ai":
            entries.extend(("domain", host) for host in EXTRA)
        groups[name] = _tidy(entries)
    body = ",\n".join(f'    "{name}": (\n{_matchers(groups[name])},\n    )'
                      for name in SOURCES)
    ips = ",\n".join(f'    "{ip}"' for ip in TELEGRAM_IPS)
    return f'''"""Ready-made site groups, built by scripts/build_site_presets.py.

Source: github.com/v2fly/domain-list-community, commit {commit}.
{copyright_line}
Telegram's IP ranges: https://core.telegram.org/resources/cidr.txt.
Every entry is an Xray matcher ("domain:", "full:" or "regexp:") -- never a
"geosite:" name, which another geo source may not ship.
"""
from __future__ import annotations

DOMAINS: dict[str, tuple[str, ...]] = {{
{body},
}}

IPS: dict[str, tuple[str, ...]] = {{
    "telegram": (
{ips},
    ),
}}
'''


def main(argv: list[str]) -> int:
    if len(argv) not in (3, 5):
        print("usage: build_site_presets.py DATA_DIR SHA_FILE [-o OUT]",
              file=sys.stderr)
        return 2
    data, sha_file = Path(argv[1]), Path(argv[2])
    out = OUT if len(argv) == 3 else Path(argv[4])
    commit = sha_file.read_text(encoding="utf-8").strip()
    licence = (data.parent / "LICENSE").read_text(encoding="utf-8")
    copyright_line = next((ln for ln in licence.splitlines()
                           if ln.startswith("Copyright")), "")
    text = build(data, commit, copyright_line)
    out.write_text(text, encoding="utf-8")
    print(f"wrote {out}")
    for name in SOURCES:
        print(f"  {name}: {len(groups_of(text, name))} matchers")
    print(f"  telegram ips: {len(TELEGRAM_IPS)}")
    return 0


def groups_of(text: str, name: str) -> list[str]:
    """One group's matchers as written, read back off the generated file."""
    block = text.split(f'"{name}": (', 1)[1].split("\n    ),", 1)[0]
    return [ln.split('"')[1] for ln in block.splitlines()
            if ln.strip().startswith(('r"', '"'))]


if __name__ == "__main__":
    sys.exit(main(sys.argv))
