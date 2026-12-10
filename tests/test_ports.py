"""Shared contract checks for adapters implementing the ports in ports.py.

Add each replacement adapter to ADAPTERS below; it will receive the same
port checks as the fake adapter.
"""

import json
import pathlib

import pytest

from adapters import fake


ROOT = pathlib.Path(__file__).resolve().parents[1]
MENU = json.loads((ROOT / "menu.json").read_text(encoding="utf-8"))
MENU_ITEM_IDS = {item["id"] for item in MENU["items"]}
SUGAR_LEVELS = set(MENU["sugar_levels"])
ICE_LEVELS = set(MENU["ice_levels"])

# Register future adapters here so each one must satisfy these same port checks.
ADAPTERS = [pytest.param(fake, id="fake")]


@pytest.fixture(params=ADAPTERS)
def adapter(request):
    return request.param


def _check_operation(operation):
    assert isinstance(operation, dict), "操作必須是 dict"
    action = operation.get("action")

    if action == "add_order":
        for field in ("person", "item_id", "size", "sugar", "ice", "qty"):
            assert field in operation, f"add_order 少了 {field}"
        assert isinstance(operation["person"], str) and operation["person"].strip()
        assert operation["item_id"] in MENU_ITEM_IDS
        assert operation["size"] in (None, "M", "L")
        assert operation["sugar"] is None or operation["sugar"] in SUGAR_LEVELS
        assert operation["ice"] is None or operation["ice"] in ICE_LEVELS
        assert type(operation["qty"]) is int and operation["qty"] >= 1
    elif action == "copy_order":
        assert isinstance(operation.get("source_order_id"), str)
        assert operation["source_order_id"]
        assert isinstance(operation.get("target_person"), str)
        assert operation["target_person"].strip()
        assert type(operation.get("qty")) is int and operation["qty"] >= 1
    elif action == "modify_order":
        assert isinstance(operation.get("order_id"), str) and operation["order_id"]
        changes = operation.get("changes")
        assert isinstance(changes, dict) and changes
        allowed = {"person", "item_id", "size", "sugar", "ice", "qty"}
        assert set(changes) <= allowed
        if "person" in changes:
            assert isinstance(changes["person"], str) and changes["person"].strip()
        if "item_id" in changes:
            assert changes["item_id"] in MENU_ITEM_IDS
        if "size" in changes:
            assert changes["size"] in (None, "M", "L")
        if "sugar" in changes:
            assert changes["sugar"] is None or changes["sugar"] in SUGAR_LEVELS
        if "ice" in changes:
            assert changes["ice"] is None or changes["ice"] in ICE_LEVELS
        if "qty" in changes:
            assert type(changes["qty"]) is int and changes["qty"] >= 1
    elif action == "cancel_order":
        assert isinstance(operation.get("order_id"), str) and operation["order_id"]
    else:
        pytest.fail(f"不支援的操作 action：{action!r}")


def test_parse_message_port(adapter):
    operations = adapter.parse_message(
        "我要四季春青茶中杯半糖去冰", "測試者", "目前沒有訂單"
    )
    assert isinstance(operations, list), "parse_message 必須回傳 list"
    for operation in operations:
        _check_operation(operation)


def test_transcribe_audio_port(adapter):
    # 使用專案內真實的短音檔，避免測試依賴外部檔案或網路下載。
    audio_path = ROOT / "tools" / "phase2" / "dev" / "media" / "chat01_e05.m4a"
    assert audio_path.is_file(), f"測試音檔不存在：{audio_path}"
    transcript = adapter.transcribe_audio(str(audio_path))
    assert isinstance(transcript, str), "transcribe_audio 必須回傳 str"


def test_find_menu_items_port(adapter):
    candidates = adapter.find_menu_items("四季春")
    assert isinstance(candidates, list), "find_menu_items 必須回傳 list"
    assert all(isinstance(item_id, str) for item_id in candidates)
    assert set(candidates) <= MENU_ITEM_IDS, "候選品項只能使用 menu.json 裡的 ID"
    assert len(candidates) == len(set(candidates)), "候選 ID 不應重複"
