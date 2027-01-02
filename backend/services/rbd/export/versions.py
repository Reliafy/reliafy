"""The package versions a downloaded script names: the pins it reads, and the install and run
commands written into the script.
"""

from __future__ import annotations

from backend.optional import noted
import re
from functools import lru_cache
from pathlib import Path
from typing import Optional

_REPO_ROOT = Path(__file__).resolve().parents[4]
_DEFAULT_VERSIONS = {"surpyval": "0.36", "repyability": "0.23"}
_REPYABILITY_GIT = "https://github.com/derrynknife/RePyability.git"


# ---------------------------------------------------------------------------
# Versions
# ---------------------------------------------------------------------------
def _pin_from(path: Path, pattern: str) -> Optional[str]:
    try:
        match = re.search(pattern, path.read_text(encoding="utf-8"))
    except OSError:
        return None
    return match.group(1) if match else None


def _installed(dist: str) -> Optional[str]:
    try:
        from importlib.metadata import version

        return version(dist)
    except Exception:  # noqa: BLE001 - not installed / no metadata
        noted("services.rbd.export.versions._installed")
        return None


@lru_cache(maxsize=1)
def detect_versions() -> dict:
    """The SurPyval / RePyability versions this deployment is built with.

    Read from the pins the build uses (SurPyval in ``requirements.txt``,
    RePyability in the ``Dockerfile``); in the runtime image, where only
    ``requirements.txt`` is copied, fall back to the installed package and
    finally to the known-good defaults.
    """
    # Only a version reads as one: the Dockerfile pins RePyability by commit,
    # and a commit hash that starts with a digit (1f7701c9...) isn't a version.
    # Its comment names the tag that commit is ("RePyability v0.18"), or the
    # pin itself is a tag ("RePyability.git@v0.18").
    surpyval = _pin_from(
        _REPO_ROOT / "requirements.txt", r"(?m)^surpyval==([0-9]+\.[0-9][\w.\-]*)"
    ) or _installed("surpyval")
    repyability = _pin_from(
        _REPO_ROOT / "Dockerfile", r"RePyability(?:\.git@| )v([0-9]+\.[0-9][\w.\-]*)"
    ) or _installed("repyability")
    return {
        "surpyval": surpyval or _DEFAULT_VERSIONS["surpyval"],
        "repyability": repyability or _DEFAULT_VERSIONS["repyability"],
    }


def install_commands(versions: Optional[dict] = None) -> list[str]:
    """The shell commands that install what an exported script needs, pinned
    to this deployment's versions: SurPyval from PyPI, RePyability's two extra
    dependencies, then RePyability from git with ``--no-deps`` (so pip can't
    re-resolve SurPyval to a newer release than the one it was tested on). The script
    header and the MCP export's
    ``run`` field both come from here."""
    v = versions or detect_versions()
    return [
        f'pip install "surpyval=={v["surpyval"]}"',
        "pip install networkx tqdm",
        f'pip install --no-deps "git+{_REPYABILITY_GIT}@v{v["repyability"]}"',
    ]


def run_command(file_name: str, versions: Optional[dict] = None) -> str:
    """One shell line that installs the pinned packages and runs the script."""
    return " && ".join([*install_commands(versions), f"python {file_name}"])
