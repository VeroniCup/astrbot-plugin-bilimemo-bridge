"""Offline integration simulation: real AstrBot not required.

Mocks reproduce the documented BiliBot memory API and Mnemosyne's tool return.
"""
import asyncio
import importlib
import sys
import tempfile
import types
import unittest
from pathlib import Path

from test_bridge_core import BASE


class _Logger:
    def __getattr__(self, name):
        return lambda *args, **kwargs: None


def _register_astrbot_stubs():
    astrbot = types.ModuleType("astrbot")
    api = types.ModuleType("astrbot.api")
    api.AstrBotConfig = dict
    api.logger = _Logger()
    event = types.ModuleType("astrbot.api.event")
    event.AstrMessageEvent = object

    class _Filter:
        @staticmethod
        def command_group(_name):
            def decorate(func):
                func.command = lambda _sub: (lambda method: method)
                return func
            return decorate

        @staticmethod
        def on_llm_request():
            return lambda method: method

    event.filter = _Filter
    star = types.ModuleType("astrbot.api.star")
    star.Context = object
    star.Star = type("Star", (), {"__init__": lambda self, ctx: None})
    star.StarTools = type("StarTools", (), {"get_data_dir": staticmethod(lambda: _TEST_DIR)})
    sys.modules.update({
        "astrbot": astrbot,
        "astrbot.api": api,
        "astrbot.api.event": event,
        "astrbot.api.star": star,
    })


_TEST_DIR = Path(tempfile.mkdtemp(prefix="bilimemo-tests-"))
_register_astrbot_stubs()
sys.path.insert(0, str(Path(__file__).resolve().parents[2]))
bridge = importlib.import_module("astrbot_plugin_bilimemo_bridge.main")


class _Event:
    unified_msg_origin = "default_42:FriendMessage:owner"
    message_str = "今天看了什么视频？"

    def is_admin(self):
        return True


class _MemoryAPI:
    def get_recent_memories(self, **kwargs):
        assert kwargs["user_id"] == "self"
        assert kwargs["memory_types"] == {"video"}
        return [BASE]


class _BiliBot:
    memory_api = _MemoryAPI()


class _Mnemosyne:
    config = {"enable_llm_memory_tool": True}

    def __init__(self):
        self.saved = []

    async def remember_memory_tool(self, event, content):
        self.saved.append((event.unified_msg_origin, content))
        return "已写入长期记忆。"


class _Context:
    def __init__(self):
        self.memo = _Mnemosyne()
        self.bili = _BiliBot()

    def get_registered_star(self, name):
        return {bridge.BILIBOT: self.bili, bridge.MNEMOSYNE: self.memo}.get(name)


class OfflineIntegrationTests(unittest.IsolatedAsyncioTestCase):
    def setUp(self):
        global _TEST_DIR
        self.tmp = tempfile.TemporaryDirectory()
        _TEST_DIR = Path(self.tmp.name)
        self.context = _Context()
        self.config = {
            "owner_qq_umo": _Event.unified_msg_origin, "dry_run": True,
            "lookback_hours": 168, "min_score": 7, "max_per_sync": 2,
        }
        # The test record is dated 2026-11-25; freeze only candidate selection.
        self.original_select = bridge.choose_candidates
        from datetime import datetime
        bridge.choose_candidates = lambda records, **kwargs: self.original_select(records, **{**kwargs, "now": datetime(2026, 11, 25, 17, 0)})
        self.instance = bridge.BiliMemoBridge(self.context, self.config)

    def tearDown(self):
        bridge.choose_candidates = self.original_select
        self.tmp.cleanup()

    async def test_preview_no_write_then_sync_then_dedupe_and_persist(self):
        event = _Event()
        response = await self.instance._sync(event)
        self.assertIn("预览", response)
        self.assertEqual(self.context.memo.saved, [])
        self.config["dry_run"] = False
        response = await self.instance._sync(event)
        self.assertIn("成功 1 条", response)
        self.assertEqual(len(self.context.memo.saved), 1)
        self.assertTrue(self.instance._state_file.exists())
        response = await self.instance._sync(event)
        self.assertIn("没有新增记忆", response)
        self.assertEqual(len(self.context.memo.saved), 1)
        new_instance = bridge.BiliMemoBridge(self.context, self.config)
        response = await new_instance._sync(event)
        self.assertIn("没有新增记忆", response)

    async def test_refuses_group_or_wrong_owner(self):
        event = _Event()
        event.unified_msg_origin = "default_42:GroupMessage:owner"
        response = await self.instance._sync(event)
        self.assertIn("权限不足", response)
        self.config["owner_qq_umo"] = ""
        response = await self.instance._sync(_Event())
        self.assertIn("权限不足", response)


if __name__ == "__main__":
    unittest.main()
