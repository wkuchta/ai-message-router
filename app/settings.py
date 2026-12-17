from dataclasses import dataclass
import os


@dataclass(frozen=True)
class Settings:
    model: str = os.getenv("MODEL", "qwen3:1.7b")
    ollama_url: str = "http://ollama:11434"
    smtp_host: str = "mailpit"
    smtp_port: int = 1025
    smtp_timeout: float = 5
    inference_timeout: float = 90
    mailpit_url: str = "http://mailpit:8025"
    preview_ttl: int = 600

    @property
    def options(self):
        return {"temperature": 0, "num_ctx": 4096, "num_thread": 2, "num_predict": 96}
