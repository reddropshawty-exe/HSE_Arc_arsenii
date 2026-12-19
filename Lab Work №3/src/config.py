"""Конфигурация приложения, независимая от текущего рабочего каталога."""
from pathlib import Path
import tomllib
from pydantic import BaseModel, ConfigDict


class FeatureFlags(BaseModel):
    model_config = ConfigDict(strict=True, extra="forbid")
    allow_heuristic_demo: bool = False


def load_feature_flags(path: Path | None = None) -> FeatureFlags:
    path = path or Path(__file__).resolve().parents[1] / "config.toml"
    if not path.exists():
        return FeatureFlags()
    with path.open("rb") as stream:
        return FeatureFlags.model_validate(tomllib.load(stream).get("features", {}))
