import os
from dataclasses import dataclass
from pathlib import Path


ENV_KEYS = {"GITHUB_TOKEN", "AI_BASE_URL", "AI_MODEL", "AI_API_KEY", "TRANSLATION_ENABLED"}
DEFAULT_SETTINGS = {
    "cadence": "weekly", "threshold": 70, "maxRepos": 16, "autoPublish": False,
    "queries": [
        "topic:creative-coding stars:>10 archived:false pushed:>{recent}",
        "topic:generative-art stars:>10 archived:false created:>{recent}",
        "topic:animation stars:>10 archived:false created:>{recent}",
        "topic:ai-agent stars:>10 archived:false created:>{recent}",
        "topic:desktop-pet stars:>5 archived:false created:>{recent}",
    ],
}


def read_dotenv(path):
    """Read literal key/value data. Never execute a shell or expand variables."""
    values = {}
    if not path.is_file():
        return values
    if path.stat().st_size > 65536:
        raise ValueError(".env 文件超过 64 KiB，请仅保留后台所需配置。")
    for line in path.read_text(encoding="utf-8").splitlines():
        line = line.strip()
        if not line or line.startswith("#") or "=" not in line:
            continue
        key, value = line.split("=", 1)
        key, value = key.strip(), value.strip()
        if key not in ENV_KEYS:
            continue
        if len(value) >= 2 and value[0] == value[-1] and value[0] in "\"'":
            value = value[1:-1]
        elif " #" in value:
            value = value.split(" #", 1)[0].rstrip()
        values[key] = value
    return values


@dataclass
class Config:
    root: Path
    github_token: str = ""
    ai_base_url: str = ""
    ai_model: str = ""
    ai_api_key: str = ""
    timeout: float = 10.0
    max_bytes: int = 2 * 1024 * 1024
    translation_enabled: bool = False

    @classmethod
    def load(cls, root=None, environ=None):
        root = Path(root or Path(__file__).resolve().parent.parent).resolve()
        values = read_dotenv(root / ".env")
        environment = os.environ if environ is None else environ
        values.update({key: environment[key] for key in ENV_KEYS if key in environment})
        return cls(root=root, github_token=values.get("GITHUB_TOKEN", "").strip(),
                   ai_base_url=values.get("AI_BASE_URL", "").strip().rstrip("/"),
                   ai_model=values.get("AI_MODEL", "").strip(),
                   ai_api_key=values.get("AI_API_KEY", "").strip(),
                   translation_enabled=values.get("TRANSLATION_ENABLED", "1").strip().lower() not in ("0", "false", "off"))

    @property
    def model_configured(self):
        return bool(self.ai_base_url and self.ai_model and self.ai_api_key)

    @property
    def database_path(self):
        return self.root / ".work" / "discovery.sqlite3"
