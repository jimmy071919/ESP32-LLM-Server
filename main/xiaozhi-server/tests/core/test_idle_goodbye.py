import ast
import asyncio
import queue
import time
import uuid
from pathlib import Path
from types import SimpleNamespace
from unittest.mock import AsyncMock, Mock
from typing import Any

ROOT = Path(__file__).parents[2]

def load_function(path, name, scope) -> Any:
    tree = ast.parse((ROOT / path).read_text())
    fn = next(n for n in tree.body if isinstance(n, (ast.FunctionDef, ast.AsyncFunctionDef)) and n.name == name)
    fn.returns = None
    for arg in fn.args.args:
        arg.annotation = None
    exec(compile(ast.Module(body=[fn], type_ignores=[]), str(path), 'exec'), scope)
    return scope[name]

def test_idle_goodbye():
    class DTO:
        def __init__(self, **kwargs):
            self.__dict__.update(kwargs)
    class Message(DTO):
        pass
    types = SimpleNamespace(FIRST='first', LAST='last')
    content = SimpleNamespace(ACTION='action', TEXT='text')
    scope = dict(TTSMessageDTO=DTO, SentenceType=types, ContentType=content, Message=Message)
    speak = load_function('core/handle/intentHandler.py', 'speak_txt', scope)
    close = load_function('core/handle/receiveAudioHandle.py', 'no_voice_close_connect',
                          dict(time=time, uuid=uuid, speak_txt=speak, TAG='test'))
    q = queue.Queue()
    tts = SimpleNamespace(tts_text_queue=q, store_tts_text=Mock(), tts_one_sentence=Mock())
    conn = SimpleNamespace(last_activity_time=1, config={}, close_after_chat=False, client_abort=True,
                           tts=tts, dialogue=SimpleNamespace(put=Mock()), close=AsyncMock(), logger=Mock())
    asyncio.run(close(conn, False))
    assert conn.close_after_chat and not conn.client_abort
    assert q.get_nowait().sentence_type == 'first'
    tts.tts_one_sentence.assert_called_once_with(conn, 'text', content_detail='再見')
    assert q.get_nowait().sentence_type == 'last' and q.empty()
    asyncio.run(close(conn, False))
    tts.tts_one_sentence.assert_called_once()
    conn.close_after_chat = False
    conn.config = {'end_prompt': {'enable': False}}
    asyncio.run(close(conn, False))
    conn.close.assert_awaited_once()
    tts.tts_one_sentence.assert_called_once()

if __name__ == '__main__':
    test_idle_goodbye()
    print('idle goodbye test passed')
