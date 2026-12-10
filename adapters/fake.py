"""Deterministic no-op adapter used while the real integrations are pending.

These functions let the core be wired and exercised without calling a model,
loading an ASR system, or depending on menu-matching infrastructure.
"""

from core.types import Operation


def parse_message(text: str, speaker: str, state_summary: str) -> list[Operation]:
    """Fake NLU port: report no operations for every message.

    Keeping the result empty avoids creating made-up orders while the real NLU
    adapter is not implemented.
    """
    return []


def transcribe_audio(file_path: str) -> str:
    """Fake ASR port: return no transcript until an ASR adapter is available."""
    return ""


def find_menu_items(query: str) -> list[str]:
    """Fake menu port: report no candidates until menu matching is implemented."""
    return []
