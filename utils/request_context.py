"""
请求上下文工具。

用 contextvars 存储 request_id，配合 logging filter 自动注入到所有日志，
不需要修改函数签名逐层传递。
"""

import contextvars
import logging
import uuid

_request_id: contextvars.ContextVar[str] = contextvars.ContextVar("request_id", default="-")

_LOG_FORMAT = "%(asctime)s %(levelname)s [%(request_id)s] %(name)s - %(message)s"


def new_request_id() -> str:
    return uuid.uuid4().hex[:12]


def set_request_id(rid: str) -> None:
    _request_id.set(rid)


def get_request_id() -> str:
    return _request_id.get()


class RequestIdFilter(logging.Filter):
    """自动在每条日志中注入 request_id 字段。"""

    def filter(self, record: logging.LogRecord) -> bool:
        record.request_id = get_request_id()
        return True


def setup_logging() -> None:
    """配置全局日志，所有 handler 自动带上 request_id。"""
    root = logging.getLogger()
    root.setLevel(logging.INFO)
    fmt = logging.Formatter(_LOG_FORMAT)
    filt = RequestIdFilter()
    if not root.handlers:
        handler = logging.StreamHandler()
        handler.setFormatter(fmt)
        handler.addFilter(filt)
        root.addHandler(handler)
    else:
        for handler in root.handlers:
            handler.setFormatter(fmt)
            handler.addFilter(filt)
