"""The builder's only use of the local model: a yes/no style label for a doubtful clause. If the model is missing,
too slow or answers badly, the builder carries on with its rules and says so in the report. Nothing is logged but counts."""
import logging
from typing import Optional

from app.petition.builder.clauses import ClauseLabel
from app.petition.services.ollama_client import OllamaClient, OllamaError, OllamaUnavailable

log = logging.getLogger("app.template_builder")
MAX_QUESTIONS = 25  # a CPU-only PC answers in about half a minute each; more doubtful clauses are treated as story


class ClauseAsker:
    def __init__(self, client: Optional[OllamaClient]) -> None:
        self.client, self.asked, self.failed = client, 0, 0
        self.unavailable = client is None

    def __call__(self, prompt: str) -> Optional[str]:
        if self.unavailable or self.client is None or self.asked >= MAX_QUESTIONS:
            return None
        self.asked += 1
        try:
            return self.client.ask_json(prompt, ClauseLabel).label
        except OllamaUnavailable:
            self.unavailable = True  # stop asking: the model is not running
            return None
        except OllamaError as exc:
            self.failed += 1
            log.warning("clause question failed: %s", type(exc).__name__)
            return None

    def summary(self) -> dict:
        return {"asked": self.asked, "failed": self.failed, "model_unavailable": self.unavailable}
