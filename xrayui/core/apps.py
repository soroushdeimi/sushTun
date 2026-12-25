"""The apps a user can put on a line of the Routes map.

One entry per installed program, running ones first, each with the text Xray
needs to recognise it. Xray's routing docs, section "process", give three
forms: an item with no slash matches a program name, one containing a slash
but not ending in one matches an absolute path, and one ending in a slash
matches a folder and every program under it
(https://xtls.github.io/en/config/routing.html).

Every matcher here is a path or a folder of a path, compared by Xray with
string equality (a path) or a prefix (a folder ending in "/") -- see
app/router/condition.go's ProcessNameMatcher -- so an app whose traffic
comes from somewhere else gets a note and no matcher rather than one that
never matches.

English only: the UI translates a note with i18n.tr() like any other string.

Read-only: nothing here is written, started or connected. The UI and the
routing part come later.
"""
from __future__ import annotations

import json
import os
import plistlib
import shutil
import subprocess
import sys
from dataclasses import dataclass
from pathlib import Path

from . import proc

IS_MAC = sys.platform == "darwin"
IS_WIN = sys.platform == "win32"

# sushTun's own programs: the app itself, its Xray core and its tun2socks
# bridge. None of them is an app a user would put on a line.
_OWN_EXES = ("sushtun", "xray", "tun2socks")

# Read-only command timeouts (seconds). The same bound core/netview.py uses.
_TIMEOUT_S = 10.0

# Two bundle ids whose traffic does not come from their own folder: Safari's
# process lives under the system's WebKit, and a Chrome web app's under Chrome.
_SAFARI_ID = "com.apple.Safari"
_CHROME_WEB_APP_ID = "com.google.Chrome.app."

# The one plain sentence per app that cannot be recognised. Fixed sentences,
# no parameters, so the UI translates each with one i18n.tr() call.
NOTE_SHARED_PROCESS = "Safari's traffic comes from a system process other apps share."
NOTE_CHROME_WEB_APP = "This web app's traffic comes from Chrome."
NOTE_FLATPAK = ("A Flatpak app starts through a wrapper, so the program that "
                "makes the connection cannot be named.")
NOTE_SNAP = ("A Snap app starts through a wrapper, so the program that makes "
             "the connection cannot be named.")
NOTE_SCRIPT = ("This app starts through a script, so its traffic cannot be "
               "told apart.")

# The folders a program is shared from on Linux, so its own path says nothing
# about which app it belongs to.
_SHARED_DIRS = frozenset({"/bin", "/sbin", "/usr/bin", "/usr/sbin",
                          "/usr/local/bin", "/usr/games", "/usr/local/games",
                          "/usr/lib", "/usr/lib64", "/opt"})


@dataclass(frozen=True)
class App:
    """One program a user could put on a line.

    `key` never changes between starts (the program's own path), `name` is
    what the user sees, `matchers` are the "process" entries that recognise
    it, `icon` is a file path or "", `running` says whether it runs now, and
    `note` is one plain sentence saying why it cannot be recognised, or ""
    when it can.
    """

    key: str
    name: str
    matchers: tuple[str, ...]
    icon: str
    running: bool
    note: str = ""


# -- the order and the rule ---------------------------------------------------

def _sort(apps: list[App]) -> list[App]:
    """Running first, then by name. Case is ignored in the name so the list
    reads the way a user expects; `key` breaks a tie deterministically."""
    return sorted(apps, key=lambda app: (not app.running, app.name.casefold(),
                                         app.key))


def process_rule(apps: list[App], tag: str) -> dict | None:
    """One routing rule naming every app that has a matcher, or None when
    none of them does. Xray refuses a rule with no effective field, so a rule
    with nothing in it is no rule at all."""
    processes: list[str] = []
    for app in apps:
        for matcher in app.matchers:
            if matcher not in processes:
                processes.append(matcher)
    if not processes:
        return None
    return {"type": "field", "process": processes, "outboundTag": tag}


# -- the real user's home -----------------------------------------------------

def _user_home() -> Path:
    """The home of the user who started this app, never root's.

    The app runs elevated, and root's home holds none of their apps.
    core/userfs.py and core/desktop.py find that same user.
    """
    raw = os.environ.get("PKEXEC_UID") or os.environ.get("SUDO_UID")
    if raw and raw.isdigit() and int(raw) != 0:
        try:
            import pwd
            return Path(pwd.getpwuid(int(raw)).pw_dir)
        except (ImportError, KeyError, ValueError):
            pass
    return Path.home()


# -- macOS --------------------------------------------------------------------

_MAC_ROOTS = ("/Applications", "/Applications/Utilities")


def _macos_roots() -> list[Path]:
    """The three folders an app is installed in, one folder level below
    included -- see _bundles()."""
    return [Path(root) for root in _MAC_ROOTS] + [_user_home() / "Applications"]


def _running_paths() -> set[str]:
    """The full path of every running program, read from ps.

    The full path, not the program's name: two unrelated apps can ship a
    program called "Electron", and only the path says which is which.
    """
    try:
        done = proc.run(["ps", "-axo", "pid=,comm="], timeout=_TIMEOUT_S)
    except (subprocess.TimeoutExpired, OSError):
        return set()
    if done.returncode != 0:
        return set()
    return {parts[1].strip()
            for parts in (line.strip().split(None, 1)
                          for line in done.stdout.splitlines())
            if len(parts) == 2 and parts[1].strip()}


def _runs_under(matcher: str, running: set[str]) -> bool:
    """True when a running program is this matcher: the same path, or inside
    the folder a matcher ending in "/" names."""
    if not matcher:
        return False
    if matcher.endswith("/"):
        return any(path.startswith(matcher) for path in running)
    return matcher in running


def _bundles(root: Path) -> list[Path]:
    """Every *.app in a folder, and every one directly inside its folders."""
    out: list[Path] = []
    try:
        entries = sorted(root.iterdir())
    except OSError:
        return out
    for entry in entries:
        if entry.suffix == ".app":
            out.append(entry)
    for entry in entries:
        if not entry.is_dir() or entry.suffix == ".app":
            continue
        try:
            out.extend(sorted(child for child in entry.iterdir()
                              if child.suffix == ".app"))
        except OSError:
            continue
    return out


def _macos_icon(bundle: Path, data: dict) -> str:
    key = str(data.get("CFBundleIconFile") or data.get("CFBundleIconName") or "")
    if not key:
        return ""
    if not key.endswith(".icns"):
        key += ".icns"
    path = bundle / "Contents" / "Resources" / key
    return str(path) if path.is_file() else ""


def _macos_note(identifier: str) -> str:
    """Why a bundle's own folder cannot recognise it, or "" when it can."""
    if identifier == _SAFARI_ID:
        return NOTE_SHARED_PROCESS
    if identifier.startswith(_CHROME_WEB_APP_ID):
        return NOTE_CHROME_WEB_APP
    return ""


def _macos_app(bundle: Path, running: set[str]) -> App | None:
    """One bundle, or None when it is broken or is one of our own programs."""
    plist = bundle / "Contents" / "Info.plist"
    if not plist.is_file():
        return None
    try:
        data = plistlib.loads(plist.read_bytes())
    except (OSError, ValueError, plistlib.InvalidFileException):
        return None
    name = str(data.get("CFBundleDisplayName") or data.get("CFBundleName")
               or bundle.stem)
    exe = str(data.get("CFBundleExecutable") or "")
    if exe.casefold() in _OWN_EXES:
        return None
    path = bundle.resolve()  # the matcher must name the real folder, symlinks included
    matcher = f"{path}/"
    note = _macos_note(str(data.get("CFBundleIdentifier") or ""))
    # No matcher for an app whose traffic comes from somewhere else: one that
    # never matches would read as "this app is protected".
    return App(key=str(path), name=name,
               matchers=() if note else (matcher,),
               icon=_macos_icon(bundle, data),
               running=_runs_under(matcher, running), note=note)


def _macos_apps(roots: list[Path], running: set[str]) -> list[App]:
    out: list[App] = []
    seen: set[str] = set()
    for root in roots:
        for bundle in _bundles(root):
            app = _macos_app(bundle, running)
            if app is None or app.key in seen:
                continue
            seen.add(app.key)
            out.append(app)
    return _sort(out)


# -- Windows ------------------------------------------------------------------

# One PowerShell call, the way core/netview.py reads the network: it prints
# JSON and the parser below is a pure function of that text. Start Menu
# shortcuts for every user, plus the programs running now. No admin rights.
_WINDOWS_PS = r"""
$ErrorActionPreference = 'SilentlyContinue'
$shell = New-Object -ComObject WScript.Shell
$roots = @(
  (Join-Path $env:APPDATA 'Microsoft\Windows\Start Menu\Programs'),
  (Join-Path $env:ProgramData 'Microsoft\Windows\Start Menu\Programs')
)
$links = @()
foreach ($root in $roots) {
  if (-not (Test-Path -LiteralPath $root)) { continue }
  $links += Get-ChildItem -LiteralPath $root -Filter *.lnk -Recurse
}
$start = @($links | ForEach-Object {
  $link = $shell.CreateShortcut($_.FullName)
  if (-not $link.TargetPath) { return }  # `continue` here would end the whole script
  @{ Name = $_.BaseName; Target = $link.TargetPath
     Arguments = $link.Arguments; Icon = $link.IconLocation }
})
$running = @(Get-Process | Where-Object { $_.Path } |
  ForEach-Object { @{ Name = $_.ProcessName; Path = $_.Path } })
@{ start = $start; running = $running } | ConvertTo-Json -Depth 4 -Compress
"""


def _as_list(value) -> list:
    """ConvertTo-Json turns a one-item list into a bare object; accept both."""
    if value is None:
        return []
    return value if isinstance(value, list) else [value]


def _windows_path(text: str) -> str:
    """The path in the form the docs ask for: forward slashes, .exe kept
    ("When using absolute paths, the .exe suffix cannot be ignored.")."""
    return (text or "").strip().replace("\\", "/")


def _windows_icon(location: str, program: str) -> str:
    """A shortcut's icon: "C:\\icons\\app.ico,0" is the file plus an index.
    Most say only ",0", the program's own; "%...%" is not a path yet."""
    icon = (location or "").split(",")[0].strip()
    return icon if icon and "%" not in icon else program


def _windows_skipped(path: str, name: str) -> bool:
    """An uninstaller, something inside the Windows folder, or a shortcut to a
    document: none is an app a user would put on a line."""
    if not path.casefold().endswith((".exe", "/", "\\")):
        return True
    parts = [part for part in _windows_path(path).casefold().split("/") if part]
    if "windows" in parts:
        return True
    return "uninstall" in name.casefold() or "uninstall" in parts[-1:]


def _process_start(target: str, arguments: str) -> str:
    """The folder a launcher-style shortcut really runs the app from.

    Discord, Slack and others point at "...\\Discord\\Update.exe" with
    "--processStart Discord.exe": the program the user means lives in
    "...\\Discord\\app-1.2.3\\", so the launcher's own folder is what names
    the app -- and every program under it is that same app.
    """
    if not arguments or "--processstart" not in arguments.casefold():
        return ""
    folder = _windows_path(target).rsplit("/", 1)[0]
    return f"{folder}/" if folder else ""


def _windows_apps_from(data: dict) -> list[App]:
    """The recorded JSON of one PowerShell call -> one App per program.

    A Start Menu shortcut wins over the running-process entry for the same
    program: it carries the name and the icon the user knows it by. A
    launcher-style shortcut is read as the folder it runs the app from, and
    every program inside that folder -- the launcher itself, the app, a helper
    -- belongs to that one entry.

    `key` is the shortcut's own path, case-folded, whether the app runs or
    not: it is what the user's settings save. The matcher is the same path in
    the disk's own case, because Xray compares it case-sensitively.
    """
    running_paths = {_windows_path(str(item.get("Path") or ""))
                     for item in _as_list(data.get("running"))
                     if isinstance(item, dict) and item.get("Path")}
    # path (the matcher), name, icon, key, folder
    shortcuts: list[tuple[str, str, str, str, str]] = []
    for item in _as_list(data.get("start")):
        if not isinstance(item, dict):
            continue
        target = str(item.get("Target") or "").strip()
        if not target:
            continue
        name = str(item.get("Name") or "").strip()
        folder = _process_start(target, str(item.get("Arguments") or ""))
        # A launcher app is named by its folder for good: the version folder
        # under it changes with every update, and a rule naming one would
        # silently stop matching the next. The folder is in the shortcut's own
        # spelling, so it goes through the disk's case like any other path.
        matcher = _disk_case(folder or _windows_path(target))
        if folder:
            name = name or Path(folder.rstrip("/")).name
        shortcuts.append((matcher, name, _windows_icon(str(item.get("Icon") or ""), target),
                          _windows_path(matcher).casefold(), folder))
    apps: dict[str, App] = {}
    covered: set[str] = set()  # every path already spoken for, by path or by folder
    for matcher, name, icon, key, folder in shortcuts:
        if not key or key in apps or key in covered:
            continue  # a second shortcut of a program already listed
        if _windows_skipped(matcher, name):
            continue
        # Every running program of this path, or inside a launcher's folder,
        # is that app and not one of its own.
        running = any(other.casefold() == key
                      or (folder and other.casefold().startswith(folder.casefold()))
                      for other in running_paths)
        apps[key] = App(key=key, name=name or Path(key.rstrip("/")).stem,
                        matchers=(matcher,), icon=icon,
                        running=running)
        covered.add(key)
        covered.update(other.casefold() for other in running_paths
                       if folder and other.casefold().startswith(folder.casefold()))
    for item in _as_list(data.get("running")):
        if not isinstance(item, dict):
            continue
        path = str(item.get("Path") or "").strip()
        if not path:
            continue
        folded = _windows_path(path).casefold()
        if folded in apps or folded in covered:
            continue  # already listed through its shortcut
        name = str(item.get("Name") or "").strip()
        if _windows_skipped(path, name):
            continue
        # The path as the process list gave it, in the disk's own case: the
        # folded text is only ever the key, and would never match.
        apps[folded] = App(key=folded, name=name or Path(folded).stem,
                           matchers=(_disk_case(path),), icon=path, running=True)
    return _sort(list(apps.values()))


def _disk_case(path: str) -> str:
    """The path spelled as the disk spells it, in the docs' forward slashes.

    A shortcut may say c:\\program files\\... while Xray sees
    C:\\Program Files\\..., and a matcher is compared case-sensitively, so
    the resolved real path -- which carries the disk's own case -- wins.
    resolve() drops the trailing slash of a folder, so it goes back on.
    Resolved only on Windows, where the case is the problem.
    """
    if not IS_WIN:
        return _windows_path(path)
    try:
        resolved = str(Path(path).resolve())
    except OSError:
        return _windows_path(path)
    if path.endswith(("\\", "/")) and not resolved.endswith(("\\", "/")):
        resolved += "\\"
    return _windows_path(resolved)


def parse_windows(text: str) -> list[App]:
    """Recorded PowerShell output -> the app list. A wrapper that printed an
    error page instead yields nothing, never a traceback."""
    try:
        data = json.loads(text or "{}")
    except ValueError:
        return []
    return _windows_apps_from(data) if isinstance(data, dict) else []


def _read_windows_json() -> str:
    try:
        done = proc.powershell(_WINDOWS_PS, timeout=_TIMEOUT_S)
    except (subprocess.TimeoutExpired, OSError):
        return ""
    return done.stdout if done.returncode == 0 else ""


# -- Linux --------------------------------------------------------------------

_LINUX_SYSTEM_DIRS = ("/usr/local/share/applications", "/usr/share/applications")


def _linux_dirs() -> list[Path]:
    """The XDG folders the .desktop files live in. XDG_DATA_HOME and
    XDG_DATA_DIRS fall back to the Base Directory Specification's defaults."""
    home = _user_home()
    data_home = os.environ.get("XDG_DATA_HOME") or str(home / ".local" / "share")
    data_dirs = os.environ.get("XDG_DATA_DIRS") or "/usr/local/share:/usr/share"
    return ([Path(data_home) / "applications"]
            + [Path(entry) / "applications" for entry in data_dirs.split(":")
               if entry.strip()]
            + [Path(entry) for entry in _LINUX_SYSTEM_DIRS])


def parse_desktop(text: str) -> dict[str, str]:
    """The keys of one .desktop file's [Desktop Entry] section.

    Hand-rolled on purpose: configparser lowercases its keys, and the file's
    other sections ([Desktop Action ...]) must not leak in.
    """
    out: dict[str, str] = {}
    in_entry = False
    for line in text.splitlines():
        line = line.strip()
        if line.startswith("["):
            in_entry = line == "[Desktop Entry]"
            continue
        if not in_entry or "=" not in line or line.startswith("#"):
            continue
        key, _, value = line.partition("=")
        out[key.strip()] = value.strip()
    return out


def _exec_words(exec_line: str) -> list[str]:
    """The words of an Exec line: quoted paths kept whole, field codes and
    arguments left out."""
    words: list[str] = []
    text = (exec_line or "").strip()
    while text:
        if text[0] == '"':
            end = text.find('"', 1)
            if end < 0:
                words.append(text[1:])
                break
            words.append(text[1:end])
            text = text[end + 1:].strip()
            continue
        word, _, text = text.partition(" ")
        if not word.startswith("%"):
            words.append(word)
        text = text.strip()
    return words


def _exec_program(exec_line: str) -> str:
    """The first word of an Exec line that is the program itself.

    `env BAMF_DESKTOP_FILE_HINT=... /snap/bin/firefox %u` starts
    /snap/bin/firefox, and `flatpak run org.example.App` starts flatpak's
    wrapper -- both are read here.
    """
    for word in _exec_words(exec_line):
        if word.casefold() == "env":
            continue  # only the environment of the program after it
        if "=" in word and not word.startswith("/"):
            continue  # an environment variable set for that program
        return word
    return ""


def _store_kind(program: str) -> str:
    """Flatpak or Snap when the program is one of their wrappers, else "".

    Their .desktop files name the wrapper, and the wrapper is not the program
    that opens the connection.
    """
    name = Path(program).name.casefold()
    if name == "flatpak" or program.startswith("/var/lib/flatpak/"):
        return "Flatpak"
    if name == "snap" or program.startswith("/snap/"):
        return "Snap"
    return ""


def _resolve_exec(program: str) -> Path | None:
    """The real path an Exec's program runs from, or None when there is none.

    Resolved, because the same program is reached by more than one path (a
    symlink, or /bin next to /usr/bin) and the list must name it once.
    """
    if not program:
        return None
    if "/" in program:
        path = Path(program)
        return path.resolve() if path.exists() else None
    found = shutil.which(program)
    return Path(found).resolve() if found else None


def _starts_with_shebang(path: Path) -> bool:
    """True when the file opens with "#!", so it is a script, not a program."""
    try:
        with path.open("rb") as handle:
            return handle.read(2) == b"#!"
    except OSError:
        return False


def _own_folder(path: Path) -> str:
    """The app's own folder, or "" when the program sits in a folder every
    program shares (/usr/bin, /bin, ...) and its path says nothing about it.

    A program's own folder names the app whatever the file is -- a script, a
    helper or the program itself -- because Xray matches a folder ending in
    "/" against every process under it.
    """
    folder = str(path.parent)
    return "" if folder in _SHARED_DIRS else f"{folder}/"


def _linux_matchers(path: Path) -> tuple[tuple[str, ...], str]:
    """(matchers, note) for one resolved program path."""
    folder = _own_folder(path)
    if folder:
        return (folder,), ""
    if _starts_with_shebang(path):
        # google-chrome-stable and many others are shell scripts that start
        # another program, so this path never matches.
        return (), NOTE_SCRIPT
    return (str(path),), ""


def _linux_icon(data: dict) -> str:
    """The Icon key when it is already a file path. A bare name would need
    the icon theme to resolve, which is not this module's business."""
    value = str(data.get("Icon") or "").strip()
    return value if value.startswith("/") else ""


def _linux_name(data: dict, entry: Path) -> str:
    return str(data.get("Name") or "").strip() or entry.stem


def _hidden(data: dict) -> bool:
    for key in ("NoDisplay", "Hidden"):
        if (data.get(key) or "").strip().lower() == "true":
            return True
    return False


def _linux_app(entry: Path, running: set[str]) -> App | None:
    """One .desktop file, or None when it is not an app a user can use."""
    try:
        data = parse_desktop(entry.read_text(encoding="utf-8", errors="replace"))
    except OSError:
        return None
    if data.get("Type", "Application") != "Application" or _hidden(data):
        return None
    exec_line = data.get("Exec", "")
    if not exec_line.strip():
        return None
    program = _exec_program(exec_line)
    kind = _store_kind(program)
    if kind:
        # A note instead of a guess: no path here surely names the program.
        return App(key=str(entry), name=_linux_name(data, entry), matchers=(),
                   icon=_linux_icon(data), running=False,
                   note=NOTE_FLATPAK if kind == "Flatpak" else NOTE_SNAP)
    path = _resolve_exec(program)
    if path is None:
        return None  # a broken entry is skipped, never the whole list
    if path.name.casefold() in _OWN_EXES:
        return None
    matchers, note = _linux_matchers(path)
    return App(key=str(path), name=_linux_name(data, entry), matchers=matchers,
               icon=_linux_icon(data),
               running=any(_runs_under(m, running) for m in matchers),
               note=note)


def _linux_apps(dirs: list[Path], running: set[str]) -> list[App]:
    out: list[App] = []
    seen: set[str] = set()
    for directory in dirs:
        try:
            entries = sorted(entry for entry in directory.iterdir()
                             if entry.suffix == ".desktop")
        except OSError:
            continue
        for entry in entries:
            app = _linux_app(entry, running)
            if app is None or app.key in seen:
                continue
            seen.add(app.key)
            out.append(app)
    return _sort(out)


def _running_exe_paths() -> set[str]:
    """The real path of every running program, read from /proc."""
    out: set[str] = set()
    try:
        entries = list(Path("/proc").iterdir())
    except OSError:
        return out
    for entry in entries:
        if not entry.name.isdigit():
            continue
        try:
            out.add(os.readlink(entry / "exe"))
        except OSError:
            continue
    return out


# -- the list -----------------------------------------------------------------

def list_apps() -> list[App]:
    """Every app this computer has, running ones first.

    Never raises: one broken bundle, shortcut or desktop file is skipped on
    its own, and a command that will not answer leaves its part empty.
    """
    try:
        if IS_WIN:
            return parse_windows(_read_windows_json())
        if IS_MAC:
            return _macos_apps(_macos_roots(), _running_paths())
        return _linux_apps(_linux_dirs(), _running_exe_paths())
    except Exception:  # the list is a convenience; a surprise must not empty it
        return []
