import ast
import json
import threading
from concurrent.futures import ThreadPoolExecutor
from pathlib import Path


def test_local_asr_cache():
    tree = ast.parse((Path(__file__).parents[2] / 'core/connection.py').read_text())
    fn = next(n for n in tree.body if isinstance(n, ast.FunctionDef) and n.name == 'initialize_cached_local_asr')
    created = []
    def create(config):
        value = object()
        created.append(value)
        return value
    scope = {'json': json, '_local_asr_lock': threading.Lock(), '_local_asr_cache': None, 'initialize_asr': create}
    exec(compile(ast.Module(body=[fn], type_ignores=[]), '<cache>', 'exec'), scope)
    init = scope['initialize_cached_local_asr']
    config = {'selected_module': {'ASR': 'a'}, 'ASR': {'a': {'type': 'fun_local', 'language': 'auto'}}}
    with ThreadPoolExecutor(max_workers=8) as pool:
        values = list(pool.map(init, [config] * 16))
    assert len(created) == 1 and all(v is values[0] for v in values)
    config['ASR']['a']['language'] = 'zh'
    assert init(config) is not values[0] and len(created) == 2
    config['ASR']['a']['type'] = 'remote'
    assert init(config) is not init(config)
