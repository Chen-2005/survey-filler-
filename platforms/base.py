"""
Base interface for questionnaire platform adapters.
"""

from abc import ABC, abstractmethod
from typing import Any, Callable, Dict, List, Optional

from platforms.schema import Question


class PlatformAdapter(ABC):
    platform_id: str

    @classmethod
    @abstractmethod
    def detect_platform(cls, url: str) -> bool:
        """Return whether the adapter supports the given URL."""

    @abstractmethod
    def scrape(self, url: str, headless: bool = True) -> List[Question]:
        """Extract normalized question data from the target questionnaire."""

    @abstractmethod
    def fill(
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
        """Execute questionnaire filling and return completion statistics.

        on_progress(completed, failed) is called after each attempt.
        """
