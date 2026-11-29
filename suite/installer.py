"""Install prompts for missing required / optional / hardware-specific tools."""

from __future__ import annotations

import shutil
import subprocess

from . import tools as T
from .util import ask, info, warn, error, bold, run


class RequiredToolsMissing(Exception):
    pass


def _pacman_install(packages: list[str]) -> bool:
    if not packages:
        return True
    cmd = ["sudo", "pacman", "-S", "--needed", "--noconfirm", *sorted(set(packages))]
    info("running: " + " ".join(cmd))
    try:
        return subprocess.call(cmd) == 0
    except OSError as e:
        error(f"could not run pacman: {e}")
        return False


def _aur_helper() -> str | None:
    for h in ("yay", "paru"):
        if shutil.which(h):
            return h
    return None


def _aur_install(tool: T.Tool) -> str | None:
    """Install an AUR tool. Returns the package name installed, or None."""
    helper = _aur_helper()
    if not helper:
        warn(f"{tool.key}: no AUR helper (yay/paru) found - download manually: {tool.url}")
        return None
    for cand in tool.aur_candidates:
        if run([helper, "-Si", cand], timeout=60).ok:
            cmd = [helper, "-S", "--needed", "--noconfirm", cand]
            info("running: " + " ".join(cmd))
            try:
                if subprocess.call(cmd) == 0:
                    return cand
            except OSError as e:
                error(f"could not run {helper}: {e}")
            return None
    warn(f"{tool.key}: no AUR package found ({', '.join(tool.aur_candidates)}) - "
         f"download manually from {tool.url} and pass --tool-path {tool.key}=/path/to/binary")
    return None


def _describe(t: T.Tool) -> str:
    src = f"pkg {t.package}" if t.source == T.REPO else f"AUR: {'/'.join(t.aur_candidates)}"
    return f"  - {bold(t.key):<24} {t.purpose}  ({src})"


def _install(selected: list[T.Tool]) -> list[str]:
    """Install the selected tools. Returns package names that were installed."""
    installed: list[str] = []
    repo = [t for t in selected if t.source == T.REPO and t.package]
    if repo and _pacman_install([t.package for t in repo]):
        installed += sorted({t.package for t in repo})
    for t in selected:
        if t.source in (T.AUR, T.MANUAL):
            pkg = _aur_install(t)
            if pkg:
                installed.append(pkg)
    return installed


def resolve(tools: list[T.Tool], redetect, assume_yes: bool, no_install: bool) -> list[str]:
    """Prompt/install as needed. Raises RequiredToolsMissing if a required tool is unavailable.

    `redetect()` re-runs tool detection after installs.
    Returns the list of packages installed this run.
    """
    installed: list[str] = []

    # ------------------------------------------------------------ required
    missing_req = [t for t in tools if t.pool == T.REQUIRED and t.status == T.MISSING]
    if missing_req:
        print(bold("Required tools are missing:"))
        for t in missing_req:
            print(_describe(t))
        if no_install:
            raise RequiredToolsMissing(
                "required tools missing and installs are disabled (--no-install or no terminal): "
                + ", ".join(t.key for t in missing_req))
        if assume_yes or ask("Install required tools now?", "yn", "y") == "y":
            installed += _install(missing_req)
            redetect()
        still = [t for t in tools if t.pool == T.REQUIRED and t.status == T.MISSING]
        if still:
            raise RequiredToolsMissing(
                "cannot continue without required tools: "
                + ", ".join(f"{t.key} (pkg {t.package})" for t in still))

    # ------------------------------------------------------------ optional + hardware-specific
    missing_opt = [t for t in tools if t.pool in (T.OPTIONAL, T.HARDWARE) and t.status == T.MISSING]
    if not missing_opt:
        return installed

    if no_install:
        for t in missing_opt:
            t.status, t.note = T.DECLINED, "not installed (installs disabled)"
        return installed

    print(bold("Optional / hardware-specific tools that would make the benchmark more complete:"))
    for t in missing_opt:
        print(_describe(t))

    if assume_yes:
        choice = "y"
    else:
        choice = ask("Install them? (y = all, n = none, s = choose one by one)", "yns", "y")

    if choice == "y":
        selected = missing_opt
    elif choice == "s":
        selected = [t for t in missing_opt if ask(f"Install {t.key}?", "yn", "y") == "y"]
    else:
        selected = []

    if selected:
        installed += _install(selected)
        redetect()

    for t in missing_opt:
        if t.status == T.MISSING:
            if t in selected:
                t.status, t.note = T.DECLINED, "install failed - benchmark step skipped"
            else:
                t.status, t.note = T.DECLINED, "declined - benchmark step skipped"
    return installed
