"""Exercise the real chat method with lightweight providers, no server dependencies."""
import ast
import asyncio
import json
import queue
import re
import threading
import time
import unittest
import uuid
from pathlib import Path
from types import SimpleNamespace
from unittest.mock import Mock

source = Path(__file__).resolve().parents[2] / "core/connection.py"
tree = ast.parse(source.read_text())
cls = next(n for n in tree.body if isinstance(n, ast.ClassDef) and n.name == "ConnectionHandler")
methods = [n for n in cls.body if isinstance(n, ast.FunctionDef) and n.name in ("chat", "_handle_function_result")]
ns = dict(uuid=uuid, threading=threading, time=time, json=json, re=re, TAG="test",
          Message=lambda **kw: SimpleNamespace(**kw),
          TTSMessageDTO=lambda **kw: SimpleNamespace(**kw),
          SentenceType=SimpleNamespace(FIRST=1, MIDDLE=2, LAST=3),
          ContentType=SimpleNamespace(ACTION=1, TEXT=2),
          Action=SimpleNamespace(RESPONSE=1, NOTFOUND=2, ERROR=3, REQLLM=4, RECORD=5),
          report_query_details=Mock(return_value=True), get_system_error_response=lambda c: "error")
exec(compile(ast.Module(body=methods, type_ignores=[]), str(source), "exec"), ns)

class QuerySplitTest(unittest.TestCase):
    def setUp(self):
        ns["report_query_details"].reset_mock(return_value=True)
        ns["report_query_details"].return_value = True
        self.c = SimpleNamespace(
            logger=Mock(), memory=None, current_speaker=None, system_introduced_speakers=set(),
            config={"selected_module": {"LLM": "x"}, "LLM": {"x": {"type": "openai"}}},
            web_chat_mode=False, intent_type="none", client_abort=False, features={"emoji": False},
            session_id="s", sentence_id="s", read_config_from_api=True, need_bind=False,
            report_tts_enable=True, chat_history_conf=1,
            tts=SimpleNamespace(tts_text_queue=queue.Queue(), store_tts_text=Mock()),
            dialogue=Mock(), llm=Mock())
        self.c.dialogue.get_llm_dialogue_with_memory.return_value = [{"role": "system", "content": "short"}]
        self.c.llm.response.return_value = iter(["詳細資料 ", "https://example.org/source"])
        self.c._add_device_location_context = lambda q: q
    def test_split_and_ordinary(self):
        ns["chat"](self.c, None, depth=1, detailed_query=True)
        spoken = [x.content_detail for x in list(self.c.tts.tts_text_queue.queue)]
        self.assertEqual(spoken, ["查詢回覆已上報，請到小智後台查看；若看不到，請確認紀錄設定。"])
        self.assertEqual(ns["report_query_details"].call_args.args[1], "詳細資料 https://example.org/source")
        self.c.tts.tts_text_queue.queue.clear()
        self.c.llm.response.return_value = iter(["普通回答"])
        ns["chat"](self.c, None, depth=1)
        self.assertEqual(self.c.tts.tts_text_queue.get().content_detail, "普通回答")
    def test_explicit_query_without_visible_tool_call(self):
        self.c.chat_history_conf = 2
        ns["chat"](self.c, "幫我搜尋今天新聞", depth=0)
        spoken = [x.content_detail for x in self.c.tts.tts_text_queue.queue if x.content_type == 2]
        self.assertEqual(spoken, ["查詢回覆已上報，請到小智後台查看；若看不到，請確認紀錄設定。"])
        self.assertNotIn("https", "".join(spoken))
        self.assertEqual(ns["report_query_details"].call_args.args[1], "詳細資料 https://example.org/source")
        prompt = self.c.llm.response.call_args.args[1][-1]["content"]
        self.assertIn("不要編造", prompt)

    def test_empty_response(self):
        self.c.llm.response.return_value = iter([])
        ns["chat"](self.c, "上網查詢天氣", depth=0)
        spoken = [x.content_detail for x in self.c.tts.tts_text_queue.queue if x.content_type == 2]
        self.assertEqual(spoken, ["沒有收到查詢回覆，請稍後再試。"])
        ns["report_query_details"].assert_not_called()

    def test_disabled_history_is_honest(self):
        self.c.chat_history_conf = 0
        ns["report_query_details"].return_value = None
        ns["chat"](self.c, None, depth=1, detailed_query=True)
        self.assertIn("未啟用", self.c.tts.tts_text_queue.get().content_detail)
    def test_stream_error_does_not_claim_success(self):
        def broken():
            yield "部分內容"
            raise RuntimeError("stream failed")
        self.c.llm.response.return_value = broken()
        ns["chat"](self.c, None, depth=1, detailed_query=True)
        self.assertEqual(self.c.tts.tts_text_queue.get().content_detail, "error")
        ns["report_query_details"].assert_not_called()
    def test_search_success_and_failure_routing(self):
        self.c.chat = Mock()
        for result, expected in [("來源 https://example.org/a", True), ("搜尋逾時", False)]:
            response = SimpleNamespace(action=ns["Action"].REQLLM, result=result)
            call = {"name": "web_search", "arguments": "{}", "id": "id"}
            ns["_handle_function_result"](self.c, [(response, call)], depth=0)
            self.assertEqual(self.c.chat.call_args.kwargs["detailed_query"], expected)

class ConfirmedReportTest(unittest.TestCase):
    @classmethod
    def setUpClass(cls):
        path = source.parent / "handle/reportHandle.py"
        tree = ast.parse(path.read_text())
        method = next(n for n in tree.body if isinstance(n, ast.FunctionDef) and n.name == "report_query_details")
        method.returns = None
        for arg in method.args.args:
            arg.annotation = None
        cls.env = {"asyncio": asyncio, "time": time, "TAG": "test"}
        exec(compile(ast.Module(body=[method], type_ignores=[]), str(path), "exec"), cls.env)

    def setUp(self):
        self.conn = SimpleNamespace(read_config_from_api=True, need_bind=False,
            report_tts_enable=True, chat_history_conf=2, device_id="device", session_id="session", logger=Mock())
        class FakeClient:
            async def __aenter__(self):
                return self
            async def __aexit__(self, *args):
                pass
        self.client = FakeClient()
        self.instance = Mock()
        self.instance._build_client.return_value = self.client
        self.env["ManageApiClient"] = SimpleNamespace(_get_instance=lambda: self.instance)

    def test_acceptance_false_malformed_and_exception(self):
        for result in (True, False, None, {"success": True}):
            with self.subTest(result=result):
                self.instance._async_request = Mock(side_effect=lambda *a, **kw: async_value(result))
                self.assertIs(self.env["report_query_details"](self.conn, "details"), result is True)
                payload = self.instance._async_request.call_args.kwargs["json"]
                self.assertEqual((payload["content"], payload["chatType"], payload["audioBase64"]), ("details", 2, None))
        async def failure(*args, **kwargs):
            raise RuntimeError("sensitive exception")
        self.instance._async_request = failure
        self.assertIs(self.env["report_query_details"](self.conn, "details"), False)
        self.assertNotIn("sensitive exception", str(self.conn.logger.mock_calls))

    def test_disabled_and_timeout(self):
        self.conn.chat_history_conf = 0
        self.assertIsNone(self.env["report_query_details"](self.conn, "details"))
        self.instance._build_client.assert_not_called()
        self.conn.chat_history_conf = 2
        async def timeout(*args, **kwargs):
            raise asyncio.TimeoutError()
        self.instance._async_request = timeout
        self.assertIs(self.env["report_query_details"](self.conn, "details"), False)

async def async_value(value):
    return value

if __name__ == "__main__":
    unittest.main()
