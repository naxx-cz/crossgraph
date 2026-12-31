"""Locate the git executable for subprocess calls."""

from __future__ import annotations

import shutil


def git_executable() -> str:
    path = shutil.which("git")
    if not path:
        raise FileNotFoundError("git executable not found on PATH")
    return path
