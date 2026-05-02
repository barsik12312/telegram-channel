"""Shared helpers for telegram-channel scripts.

Loads .env, parses config.yaml, resolves paths cross-platform.
Kept dependency-light: only python-dotenv + PyYAML (both in requirements.txt).
"""
from __future__ import annotations

import os
import sys
from dataclasses import dataclass
from pathlib import Path

import yaml
from dotenv import load_dotenv

REPO_ROOT = Path(__file__).resolve().parent.parent
DATA_DIR = REPO_ROOT / "data"
DRAFTS_DIR = DATA_DIR / "drafts"
CONFIG_PATH = REPO_ROOT / "config.yaml"
ENV_PATH = REPO_ROOT / ".env"


@dataclass
class Config:
    channel: str
    vault_path: Path
    posting_freq_per_week: int
    topics: list[str]
    raw: dict

    @classmethod
    def load(cls) -> Config:
        if ENV_PATH.exists():
            load_dotenv(ENV_PATH)

        if not CONFIG_PATH.exists():
            raise FileNotFoundError(
                f"config.yaml not found at {CONFIG_PATH}. "
                "Copy from the template or create it (see README)."
            )

        with CONFIG_PATH.open("r", encoding="utf-8") as f:
            raw = yaml.safe_load(f) or {}

        vault_env = os.getenv("OBSIDIAN_VAULT_PATH")
        vault_yaml = raw.get("vault_path")
        vault_str = vault_env or vault_yaml
        if not vault_str:
            raise ValueError(
                "Obsidian vault path is not set. "
                "Set OBSIDIAN_VAULT_PATH in .env or vault_path in config.yaml."
            )

        return cls(
            channel=str(raw.get("channel", "")).strip(),
            vault_path=Path(vault_str).expanduser(),
            posting_freq_per_week=int(raw.get("posting_freq_per_week", 3)),
            topics=list(raw.get("topics", [])),
            raw=raw,
        )


def ensure_data_dirs() -> None:
    DATA_DIR.mkdir(parents=True, exist_ok=True)
    DRAFTS_DIR.mkdir(parents=True, exist_ok=True)


def get_env(name: str, *, required: bool = True) -> str:
    if ENV_PATH.exists():
        load_dotenv(ENV_PATH)
    val = os.getenv(name)
    if required and not val:
        sys.exit(
            f"Environment variable {name} is not set. "
            f"Add it to {ENV_PATH} (see .env.example)."
        )
    return val or ""
