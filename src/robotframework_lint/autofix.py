"""PostToolUse hook: apply safe robocop fixes to a Robot file right after an agent edits it.

A/B runs showed agents read "fix all: <command>" hints but never ran them, so the
fixable findings stayed. Fixing here costs the agent no turns. Silent by design:
the LSP push reports whatever is left.
"""

from __future__ import annotations

import json
import subprocess
import sys
import tempfile
from pathlib import Path

from .hints import FIX_COMMANDS
from .project_config import rule_active, rule_filter

ROBOT_SUFFIXES = {".robot", ".resource"}
# Two robocop runs must finish inside the hook's 120 s budget.
TIMEOUT_S = 50


def fix_runs(path: Path) -> list[list[str]]:
    """Robocop argument lists for the fixes the file's folder keeps; an empty select would fix every rule."""
    active = [rule for rule in FIX_COMMANDS if rule_active(rule, *rule_filter(path))]
    selects = [arg for rule in active if FIX_COMMANDS[rule].startswith("robocop check") for arg in ("--select", rule)]
    runs = []
    if any(FIX_COMMANDS[rule].startswith("robocop format") for rule in active):
        runs.append(["format", "--select", "ReplaceWithVAR", "--silent"])
    if selects:
        runs.append(["check", "--fix", "--custom-rules", "robotframework_lint", *selects])
    return runs


def fix_file(path: Path) -> None:
    # -I: the hook runs inside the edited repo, which must not shadow robocop with its own module.
    robocop = [sys.executable, "-I", "-m", "robocop"]
    runs = fix_runs(path)
    if not runs:
        return
    original = path.read_text(encoding="utf-8", newline="")
    # A temp copy keeps robocop from reading the repo's config, which can name Python rule files.
    with tempfile.TemporaryDirectory() as tmp:
        copy = Path(tmp) / f"buffer{path.suffix}"
        copy.write_text(original, encoding="utf-8", newline="")
        # TMPDIR can sit under a folder with its own robocop config; an explicit empty one wins.
        config = Path(tmp) / "robocop.toml"
        config.write_text("", encoding="utf-8")
        # Argument lists, never a shell: the path comes from the hook payload.
        for args in runs:
            subprocess.run([*robocop, *args, "--config", str(config), "--root", tmp, "--", str(copy)], cwd=tmp,
                           capture_output=True, timeout=TIMEOUT_S, check=False)
        fixed = copy.read_text(encoding="utf-8")  # robocop writes the OS line ending
    if "\r\n" in original:
        fixed = fixed.replace("\n", "\r\n")
    # The agent may have written again while robocop ran; never overwrite the newer text.
    if fixed != original and path.read_text(encoding="utf-8", newline="") == original:
        path.write_text(fixed, encoding="utf-8", newline="")


def main() -> int:
    try:
        payload = json.loads(sys.stdin.read())
        tool_input = payload["tool_input"]
        path = Path(tool_input["file_path"])
    except (ValueError, KeyError, TypeError):
        return 0
    if path.suffix.lower() in ROBOT_SUFFIXES and path.is_file():
        try:
            fix_file(path)
        except (OSError, ValueError, subprocess.TimeoutExpired):
            pass  # a failed fix must never block the agent's edit
    return 0


if __name__ == "__main__":
    sys.exit(main())
