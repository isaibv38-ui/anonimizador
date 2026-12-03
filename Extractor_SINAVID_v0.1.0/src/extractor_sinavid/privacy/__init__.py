"""Local JSON masking and optional encrypted recovery."""

from .masking import Anonimizador
from .recovery import create_recovery, restore_document

__all__ = ["Anonimizador", "create_recovery", "restore_document"]
