"""
校验 URL → 平台适配器的路由逻辑。
"""

import os
import sys

import pytest

sys.path.insert(0, os.path.dirname(os.path.dirname(os.path.abspath(__file__))))

from platforms import get_adapter_for_url, get_supported_platforms
from platforms.wjx import WJXAdapter
from platforms.tencent import TencentAdapter


class TestDetectPlatformWJX:
    """问卷星 URL 匹配"""

    def test_wjx_vm(self):
        assert WJXAdapter.detect_platform("https://v.wjx.cn/vm/mlfydbY.aspx")

    def test_wjx_www(self):
        assert WJXAdapter.detect_platform("https://www.wjx.cn/vm/abc123.aspx")

    def test_wjx_com(self):
        assert WJXAdapter.detect_platform("https://wjx.com/survey/123")


class TestDetectPlatformTencent:
    """腾讯问卷 URL 匹配"""

    def test_wj_qq(self):
        assert TencentAdapter.detect_platform("https://wj.qq.com/s/abc123")

    def test_non_tencent(self):
        assert not TencentAdapter.detect_platform("https://v.wjx.cn/vm/test.aspx")


class TestGetAdapterForUrl:
    """get_adapter_for_url 路由"""

    def test_wjx_url(self):
        adapter = get_adapter_for_url("https://v.wjx.cn/vm/test.aspx")
        assert adapter.platform_id == "wjx"

    def test_tencent_url(self):
        adapter = get_adapter_for_url("https://wj.qq.com/s/test")
        assert adapter.platform_id == "tencent"

    def test_unsupported_url_raises(self):
        with pytest.raises(ValueError, match="不支持的问卷平台"):
            get_adapter_for_url("https://example.com/survey")


class TestGetSupportedPlatforms:
    """get_supported_platforms 返回已注册平台"""

    def test_all_platforms_registered(self):
        platforms = get_supported_platforms()
        assert "wjx" in platforms
        assert "tencent" in platforms

    def test_returns_list(self):
        platforms = get_supported_platforms()
        assert isinstance(platforms, list)
        assert len(platforms) == 2
