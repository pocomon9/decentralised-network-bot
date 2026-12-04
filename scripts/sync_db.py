"""Sync local decentralised_network.db with the GitHub `db-state` branch."""

from __future__ import annotations

import os
import sys
from pathlib import Path

ROOT_DIR = Path(__file__).resolve().parent.parent
sys.path.insert(0, str(ROOT_DIR))

from dotenv import dotenv_values
from scripts.gh_runner import pull_db_from_state_branch, push_db_to_state_branch


def main() -> int:
    env_vals = dotenv_values(ROOT_DIR / ".env")
    for key in ("GITHUB_TOKEN", "GITHUB_DATA_REPO"):
        if not os.environ.get(key) and env_vals.get(key):
            os.environ[key] = str(env_vals[key])
    if env_vals.get("GITHUB_DATA_REPO") and not os.environ.get("GITHUB_REPOSITORY"):
        os.environ["GITHUB_REPOSITORY"] = str(env_vals["GITHUB_DATA_REPO"])

    cmd = sys.argv[1] if len(sys.argv) > 1 else "pull"
    if cmd == "pull":
        pull_db_from_state_branch()
        return 0
    if cmd == "push":
        ok = push_db_to_state_branch("Manual Local Admin DB sync [skip ci]")
        return 0 if ok else 1
    print(f"Usage: {sys.argv[0]} [pull|push]")
    return 1


if __name__ == "__main__":
    raise SystemExit(main())
