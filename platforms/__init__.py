"""
平台适配器路由。

根据 URL 自动识别平台并返回对应的适配器实例。
新增平台时只需：
1. 创建 platforms/xxx.py 实现 PlatformAdapter
2. 在 _ADAPTERS 列表中注册
"""

from typing import List, Type

from platforms.base import PlatformAdapter
from platforms.wjx import WJXAdapter
from platforms.tencent import TencentAdapter

# 注册所有平台适配器（按优先级排列）
_ADAPTERS: List[Type[PlatformAdapter]] = [
    WJXAdapter,
    TencentAdapter,
]


def get_adapter_for_url(url: str) -> PlatformAdapter:
    """
    根据 URL 返回对应的平台适配器实例。

    Raises:
        ValueError: 没有匹配的平台适配器
    """
    for cls in _ADAPTERS:
        if cls.detect_platform(url):
            return cls()
    raise ValueError(f"不支持的问卷平台: {url}")


def get_supported_platforms() -> List[str]:
    """返回已注册的平台标识列表"""
    return [cls.platform_id for cls in _ADAPTERS]
