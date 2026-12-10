"""Internal ports used by the order bot core.

Adapters implement these functions. The core calls the ports without depending
on a particular cloud model, local model, or speech recognition library.

Operation dictionaries use the agreed ``action`` field. Examples include
``add_order``, ``copy_order``, ``modify_order``, and ``cancel_order``. The
operation fields are typed in ``core/types.py``; update both interfaces
together if the team changes that shared schema.
"""

from core.types import Operation


def parse_message(text: str, speaker: str, state_summary: str) -> list[Operation]:
    """Convert a user's message into structured order operations.

    The state summary gives the language model enough context to resolve
    references such as "+1" or "same as Amy". This function interprets the
    message; the core validates menu values, permissions, and state changes.

    Example:
        >>> parse_message("我要四季春中杯半糖去冰", "Amy", "目前沒有訂單")
        [{"action": "add_order", "person": "Amy", "item_id": "TE03",
          "size": "M", "sugar": "半糖", "ice": "去冰", "qty": 1}]

    Args:
        text: Transcribed or typed message content.
        speaker: Name of the message sender, taken from the event (not guessed).
        state_summary: Short, plain-language summary of relevant current orders.

    Returns:
        Operations in the order they should be applied. An adapter should
        return an empty list when the message contains no order action.
    """
    raise NotImplementedError


def transcribe_audio(file_path: str) -> str:
    """Transcribe an audio message into Traditional Chinese text.

    Example:
        >>> transcribe_audio("phase2/dev/media/chat01_e05.m4a")
        "我要一杯四季春中杯微糖去冰"

    Args:
        file_path: Local path to the downloaded audio file.

    Returns:
        The recognized text. This port does not update orders; the core sends
        the returned text through ``parse_message``.
    """
    raise NotImplementedError


def find_menu_items(query: str) -> list[str]:
    """Return menu item IDs that are plausible matches for a drink phrase.

    Return only IDs that exist in ``menu.json``. The caller can pass these
    candidates to the NLU/model to choose from; this function must not invent
    a menu item.

    Example:
        >>> find_menu_items("四季春")
        ["TE03", "TE04"]

    Args:
        query: Drink name or phrase extracted from a message.

    Returns:
        Candidate ``item_id`` values ordered from most to least likely. Return
        an empty list when there is no plausible menu match.
    """
    raise NotImplementedError
