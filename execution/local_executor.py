"""
Local browser executor.
"""

import logging
from typing import Any, Callable, Dict, List, Optional

from platforms import get_adapter_for_url

logger = logging.getLogger(__name__)


class LocalExecutor:
    def execute(
        self,
        url: str,
        params: Dict[str, Any],
        fill_blank_texts: Dict[int, List[str]],
        target_num: int = 10,
        thread_count: int = 1,
        use_proxy: bool = False,
        proxy_url: str = "",
        delay_min: float = 0.5,
        delay_max: float = 2.0,
        headless: bool = False,
        stop_checker: Optional[Callable[[], bool]] = None,
        on_progress: Optional[Callable[[int, int], None]] = None,
    ) -> Dict[str, Any]:
        adapter = get_adapter_for_url(url)
        return adapter.fill(
            url=url,
            params=params,
            fill_blank_texts=fill_blank_texts,
            target_num=target_num,
            thread_count=thread_count,
            use_proxy=use_proxy,
            proxy_url=proxy_url,
            delay_min=delay_min,
            delay_max=delay_max,
            headless=headless,
            stop_checker=stop_checker,
            on_progress=on_progress,
        )
