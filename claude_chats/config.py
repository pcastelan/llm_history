from dataclasses import dataclass
from pathlib import Path
from typing import Mapping

DEFAULTS = {
    "CLAUDE_PROJECTS_DIR": "~/.claude/projects",
    "HOST": "127.0.0.1",
    "PORT": "8765",
    "FAVORITES_FILE": "cache/favorites.json",
}


@dataclass(frozen=True)
class Config:
    projects_dir: Path
    host: str
    port: int
    favorites_file: Path = Path("cache/favorites.json")


def _read_env_file(env_file: Path) -> dict[str, str]:
    try:
        lines = env_file.read_text(encoding="utf-8").splitlines()
    except FileNotFoundError:
        return {}
    values = {}
    for line in lines:
        line = line.strip()
        if not line or line.startswith("#") or "=" not in line:
            continue
        key, value = line.split("=", 1)
        value = value.strip()
        if len(value) >= 2 and value[0] == value[-1] and value[0] in "\"'":
            value = value[1:-1]
        values[key.strip()] = value
    return values


def load_config(env_file: Path, environ: Mapping[str, str]) -> Config:
    values = {**DEFAULTS, **_read_env_file(env_file)}
    values.update({k: environ[k] for k in DEFAULTS if k in environ})
    favorites_file = Path(values["FAVORITES_FILE"]).expanduser()
    if not favorites_file.is_absolute():
        favorites_file = env_file.parent / favorites_file
    return Config(
        projects_dir=Path(values["CLAUDE_PROJECTS_DIR"]).expanduser(),
        host=values["HOST"],
        port=int(values["PORT"]),
        favorites_file=favorites_file,
    )
