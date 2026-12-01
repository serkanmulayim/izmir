"""`hermes izmir purge`: delete Izmir's data (paired devices, keys, chats) for every profile of this Hermes.

Deliberately careful, because nothing is kept:
- only folders named ``izmir`` directly inside a ``plugin-data`` folder of this Hermes's homes, never through a link;
- refused while any profile still serves Izmir or Izmir still answers on its port;
- shows exactly what will go, then asks twice, each time for a typed phrase; terminal only, no flag skips it.
Hermes's own data (sessions, logs, .env) and Izmir's code are never touched.
"""

import os
import re
import shutil
import socket
import sqlite3
from pathlib import Path
from typing import Callable, Optional

FIRST_PHRASE = "purge izmir"  # typed answer to the first question
PROFILE_NAME = re.compile(r"^[a-z0-9][a-z0-9_-]{0,63}$")  # Hermes's rule for profile names (skips e.g. .deleted)
HOME_MARKERS = ("config.yaml", ".env", "state.db")  # files that show a folder is a Hermes home


def root_from_env(environ: "os._Environ[str] | dict[str, str]") -> Path:
    """The main Hermes home from HERMES_HOME (set by Hermes for every command); refuses when it is missing,
    not a folder, or not a Hermes home. A profile's home (…/profiles/<name>) gives its main home."""
    raw = environ.get("HERMES_HOME", "").strip()
    if not raw:
        raise SystemExit("izmir: HERMES_HOME is not set; run purge as `hermes izmir purge`.")
    home = Path(raw).expanduser()
    root = home.parent.parent if home.parent.name == "profiles" else home
    for folder in (home, root):
        if not folder.is_dir() or folder.is_symlink():
            raise SystemExit(f"izmir: HERMES_HOME points to {folder}, which is not a Hermes home folder.")
        if not any((folder / marker).exists() for marker in HOME_MARKERS):
            raise SystemExit(f"izmir: {folder} does not look like a Hermes home (no {', '.join(HOME_MARKERS)}).")
    return root


def _is_enabled(home: Path) -> bool:
    """True when this home's .env still enables Izmir."""
    try:
        lines = (home / ".env").read_text().splitlines()
    except OSError:
        return False
    for line in lines:
        if line.startswith("IZMIR_ENABLED="):
            return line.split("=", 1)[1].strip().strip('"').lower() in ("1", "true", "yes", "on")
    return False


def homes(root: Path) -> list[tuple[str, Path]]:
    """(profile name, home) for the main home and every profile folder."""
    profiles = root / "profiles"
    found = [("default", root)]
    if profiles.is_dir() and not profiles.is_symlink():
        found += [(p.name, p) for p in sorted(profiles.iterdir())
                  if p.is_dir() and not p.is_symlink() and PROFILE_NAME.match(p.name)]
    return found


def targets(root: Path) -> list[tuple[str, Path]]:
    """Izmir's data folders that exist: the shared one in the main home and one per profile."""
    return [(name, home / "plugin-data" / "izmir") for name, home in homes(root)
            if (home / "plugin-data" / "izmir").exists() or (home / "plugin-data" / "izmir").is_symlink()]


def check_target(root: Path, path: Path) -> Optional[str]:
    """Why ``path`` must not be deleted, or None when it is safely one of Izmir's own data folders."""
    if path.name != "izmir" or path.parent.name != "plugin-data":
        return f"{path}: not an Izmir data folder"
    if path.is_symlink() or path.parent.is_symlink():
        return f"{path}: is a link; not followed"
    if not path.is_dir():
        return f"{path}: not a folder"
    try:
        path.resolve().relative_to(root.resolve())
    except ValueError:
        return f"{path}: outside this Hermes"
    return None


def blockers(root: Path, listener: Optional[tuple[str, int]]) -> list[str]:
    """Reasons to refuse: a profile still serves Izmir, or Izmir still answers on its port."""
    out = []
    for name, home in homes(root):
        link = home / "plugins" / "izmir"
        if _is_enabled(home) or (name != "default" and link.is_symlink()):
            out.append(f"profile '{name}' still serves Izmir: run `hermes izmir disable"
                       f"{'' if name == 'default' else ' ' + name}`")
    if listener and _answers(*listener):
        out.append(f"Izmir still answers on port {listener[1]}: restart the gateway (`hermes gateway restart`)")
    return out


def _answers(host: str, port: int) -> bool:
    """True when something accepts a connection on host:port."""
    target = "127.0.0.1" if host in ("0.0.0.0", "::", "", "localhost") else host
    try:
        with socket.create_connection((target, port), timeout=0.5):
            return True
    except OSError:
        return False


def _count(db: Path, query: str) -> Optional[int]:
    """One number from a database, opened read-only; None if it can't be read."""
    if not db.is_file():
        return None
    try:
        con = sqlite3.connect(f"file:{db}?mode=ro", uri=True)
        try:
            return int(con.execute(query).fetchone()[0])
        finally:
            con.close()
    except sqlite3.Error:
        return None


def _size(path: Path) -> int:
    """Total size in bytes of the files under ``path`` (links not followed)."""
    total = 0
    for dirpath, _dirs, files in os.walk(path, followlinks=False):
        for f in files:
            try:
                total += (Path(dirpath) / f).lstat().st_size
            except OSError:
                pass
    return total


def describe(name: str, path: Path) -> str:
    """One line for the summary: the folder, its size and what it holds."""
    parts = [f"{_size(path) / 1024:.0f} KB"]
    devices = _count(path / "deployment.db", "SELECT COUNT(*) FROM devices WHERE revoked = 0")
    keks = _count(path / "deployment.db", "SELECT COUNT(*) FROM keks")
    chats = _count(path / "chats.db", "SELECT COUNT(*) FROM conversations")
    if devices is not None:
        parts.append(f"{devices} paired device(s)")
    if keks is not None:
        parts.append(f"{keks} encryption key(s), the master key, the pairing key and the HTTPS certificate")
    if chats is not None:
        parts.append(f"{chats} conversation(s)")
    return f"  {path}  ({name}): " + ", ".join(parts)


def run(environ: "os._Environ[str] | dict[str, str]", listener: Optional[tuple[str, int]], dry_run: bool = False,
        ask: Callable[[str], str] = input, interactive: Optional[bool] = None) -> int:
    """Purge Izmir's data after the checks and two typed confirmations; returns how many folders were deleted.
    HERMES_HOME (in ``environ``) decides which Hermes and is checked before anything else."""
    root = root_from_env(environ)
    found = targets(root)
    if not found:
        print("No Izmir data found; nothing to purge.")
        return 0
    problems = [p for p in (check_target(root, path) for _name, path in found) if p]
    if problems:
        raise SystemExit("izmir: purge refused:\n  " + "\n  ".join(problems))
    reasons = blockers(root, listener)
    if reasons:
        raise SystemExit("izmir: purge refused, Izmir is still in use:\n  " + "\n  ".join(reasons))
    print("This deletes Izmir's data for every profile of this Hermes:")
    for name, path in found:
        print(describe(name, path))
    print("Afterwards every phone must pair again, and the chats Izmir stored are gone; there is no backup.")
    print("Hermes's own sessions, logs and settings, and Izmir's code, are not touched.")
    if dry_run:
        print("Dry run: nothing was deleted.")
        return 0
    if interactive is None:
        interactive = os.isatty(0) and os.isatty(1)
    if not interactive:
        raise SystemExit("izmir: purge asks for confirmation; run it in a terminal.")
    second = f"delete {len(found)} folder{'s' if len(found) != 1 else ''}"
    try:
        if ask(f"Type '{FIRST_PHRASE}' to continue: ").strip() != FIRST_PHRASE:
            print("Cancelled; nothing was deleted.")
            return 0
        if ask(f"This cannot be undone. Type '{second}' to delete: ").strip() != second:
            print("Cancelled; nothing was deleted.")
            return 0
    except (EOFError, KeyboardInterrupt):
        print("\nCancelled; nothing was deleted.")
        return 0
    deleted, failed = 0, []
    for _name, path in found:
        problem = check_target(root, path)  # checked again right before deleting
        if problem:
            failed.append(problem)
            continue
        try:
            shutil.rmtree(path)
        except OSError as exc:
            failed.append(f"{path}: {exc.strerror or exc}")
        # Verify on disk rather than trusting the call: the folder must really be gone.
        if path.exists() or path.is_symlink():
            if not any(f.startswith(str(path)) for f in failed):
                failed.append(f"{path}: still there after deleting")
        else:
            deleted += 1
            print(f"  deleted {path}")
    if failed:
        raise SystemExit(f"izmir: purged {deleted} of {len(found)} folder(s); not deleted:\n  " + "\n  ".join(failed))
    print(f"Purged {deleted} folder(s); checked: none of them exists any more. "
          "Remove the plugin with `hermes plugins remove izmir` if you haven't.")
    return deleted
