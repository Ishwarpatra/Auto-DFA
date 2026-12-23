"""One module per machine type, over the shared interface in base.py."""
from .base import Machine, simulate
from .dfa import DFA

__all__ = ["DFA", "Machine", "simulate"]
