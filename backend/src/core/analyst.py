"""The analyst: the strict parser, and nothing else."""
import logging

from .models import LogicSpec
from .prompt_parser import parse_prompt

logger = logging.getLogger(__name__)


class AnalystAgent:
    def __init__(self, model_name: str):
        self.model_name = model_name

    def analyze(self, user_prompt: str) -> LogicSpec:
        """
        Turn a request into a LogicSpec.

        Raises ValueError, with a message safe to show the user, when the request
        is not fully understood, cannot be answered or is over a size limit.
        Never guesses.
        """
        logger.info("[Analyst] Analyzing request: %r", user_prompt)
        return parse_prompt(user_prompt)
