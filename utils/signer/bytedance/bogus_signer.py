import atexit
import os
import urllib.parse
import random
import threading
from py_mini_racer._mini_racer import MiniRacer


class BogusSigner:
    """字节跳动 / 抖音系（a_bogus, x_bogus, ms_token）JS 签名与 Token 生成器。

    每个进程复用一组 V8 Context，避免每次解析都创建并销毁原生 V8 实例。
    """

    _instance = None
    _instance_lock = threading.Lock()
    _init_lock = threading.Lock()
    _call_lock = threading.RLock()

    def __new__(cls, *args, **kwargs):
        if cls._instance is None:
            with cls._instance_lock:
                if cls._instance is None:
                    cls._instance = super(BogusSigner, cls).__new__(cls)
                    cls._instance._initialized = False
        return cls._instance

    def __init__(self):
        with self._init_lock:
            if self._initialized:
                return

            self.user_agent = (
                'Mozilla/5.0 (Windows NT 10.0; Win64; x64) '
                'AppleWebKit/537.36 (KHTML, like Gecko) '
                'Chrome/123.0.0.0 Safari/537.36'
            )

            js_path = os.path.dirname(os.path.abspath(__file__))
            self.x_bogus_js_path = os.path.join(js_path, 'x_bogus.js')
            self.a_bogus_js_path = os.path.join(js_path, 'a_bogus.js')

            with open(self.x_bogus_js_path, 'r', encoding='utf-8') as f:
                x_bogus_js_code = f.read()
            self.x_bogus_ctx = MiniRacer()
            self.x_bogus_ctx.eval(x_bogus_js_code)

            with open(self.a_bogus_js_path, 'r', encoding='utf-8') as f:
                a_bogus_js_code = f.read()
            self.a_bogus_ctx = MiniRacer()
            self.a_bogus_ctx.eval(a_bogus_js_code)

            self._initialized = True
            atexit.register(self.close)

    def close(self):
        """显式释放共享 V8 上下文，避免解释器退出时依赖析构顺序。"""
        with self._call_lock:
            contexts = (self.x_bogus_ctx, self.a_bogus_ctx)
            self.x_bogus_ctx = None
            self.a_bogus_ctx = None
            for context in contexts:
                if context is not None:
                    try:
                        context.close()
                    except Exception:
                        pass

    def get_xbogus(self, req_url, user_agent):
        """生成 x_bogus 签名。"""
        query = urllib.parse.urlparse(req_url).query
        with self._call_lock:
            return self.x_bogus_ctx.call('sign', query, user_agent)

    def get_abogus(self, req_url, user_agent):
        """生成 a_bogus 签名。"""
        query = urllib.parse.urlparse(req_url).query
        with self._call_lock:
            return self.a_bogus_ctx.call('generate_a_bogus', query, user_agent)

    def get_ms_token(self, randomlength=107):
        """根据传入长度生成随机 ms_token 字符串。"""
        random_str = ''
        base_str = 'ABCDEFGHIGKLMNOPQRSTUVWXYZabcdefghigklmnopqrstuvwxyz0123456789='
        length = len(base_str) - 1
        for _ in range(randomlength):
            random_str += base_str[random.randint(0, length)]
        return random_str
