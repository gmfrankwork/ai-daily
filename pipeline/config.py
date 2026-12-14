from __future__ import annotations

import os
from dataclasses import dataclass
from pathlib import Path

import yaml

ROOT = Path(__file__).resolve().parent.parent
CONFIG_DIR = ROOT / "config"
DATA_DIR = ROOT / "data"


@dataclass
class Settings:
    raw: dict

    def __getitem__(self, key):
        return self.raw[key]

    def get(self, key, default=None):
        return self.raw.get(key, default)

    @property
    def site(self):
        return self.raw["site"]

    @property
    def collect(self):
        return self.raw["collect"]

    @property
    def rank(self):
        return self.raw["rank"]

    @property
    def llm(self):
        return self.raw["llm"]

    @property
    def publish(self):
        return self.raw["publish"]

    @property
    def site_dir(self) -> Path:
        return ROOT / self.publish["site_dir"]

    @property
    def daily_dir(self) -> Path:
        return ROOT / self.publish["data_dir"]

    @property
    def raw_dir(self) -> Path:
        return DATA_DIR / "raw"


def _load_dotenv():
    """极简 .env 加载：KEY=VALUE，忽略注释与已存在的环境变量。"""
    path = ROOT / ".env"
    if not path.exists():
        return
    for line in path.read_text(encoding="utf-8").splitlines():
        line = line.strip()
        if not line or line.startswith("#") or "=" not in line:
            continue
        key, _, val = line.partition("=")
        os.environ.setdefault(key.strip(), val.strip().strip('"\''))


def load() -> Settings:
    _load_dotenv()
    with open(CONFIG_DIR / "settings.yaml", encoding="utf-8") as f:
        return Settings(yaml.safe_load(f))


def load_sources() -> list:
    with open(CONFIG_DIR / "sources.yaml", encoding="utf-8") as f:
        return yaml.safe_load(f)["sources"]


def api_key(settings: Settings):
    return os.environ.get(settings.llm.get("api_key_env", ""), "").strip() or None