"""Internal data types shared by the order bot core and its adapters.

These are internal types. The public bot/score.py contract remains defined in
``contract/types.py`` and must not be changed.
"""

from dataclasses import dataclass, field
from typing import Literal, TypedDict, Union


OrderStatus = Literal["awaiting_clarification", "confirmed", "cancelled"]
MessageType = Literal["text", "audio", "image", "sticker"]
Size = Literal["M", "L"]


@dataclass
class Order:
    """One internally tracked drink order.

    ``item_id`` must refer to an item in ``menu.json``. Unknown drink names
    should be clarified instead of represented as invented IDs. The core
    computes price from the menu when exporting the public order table.
    """

    order_id: str
    person: str
    created_by: str
    item_id: str
    size: Size | None = None
    sugar: str | None = None
    ice: str | None = None
    qty: int = 1
    status: OrderStatus = "awaiting_clarification"


class AddOrder(TypedDict):
    """NLU operation for adding a drink; ``created_by`` comes from the event."""

    action: Literal["add_order"]
    person: str
    item_id: str
    size: Size | None
    sugar: str | None
    ice: str | None
    qty: int


class CopyOrder(TypedDict):
    """Copy a snapshot of an existing order for another person."""

    action: Literal["copy_order"]
    source_order_id: str
    target_person: str
    qty: int


class OrderChanges(TypedDict, total=False):
    """Fields an NLU adapter may request the core to change."""

    person: str
    item_id: str
    size: Size | None
    sugar: str | None
    ice: str | None
    qty: int


class ModifyOrder(TypedDict):
    """Modify selected fields on one existing order."""

    action: Literal["modify_order"]
    order_id: str
    changes: OrderChanges


class CancelOrder(TypedDict):
    """Cancel one existing order. The core checks the actor's permission."""

    action: Literal["cancel_order"]
    order_id: str


Operation = Union[AddOrder, CopyOrder, ModifyOrder, CancelOrder]


@dataclass
class MessageEvent:
    """Internal message event; the LINE/score adapter maps into this type."""

    id: str
    ts: str
    user: str
    type: MessageType
    text: str | None = None
    file: str | None = None


@dataclass
class BotState:
    """State for one group conversation."""

    orders: list[Order] = field(default_factory=list)
    processed_event_ids: set[str] = field(default_factory=set)
    closed: bool = False

