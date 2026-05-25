"""
Browser bootstrap helpers for Selenium + undetected-chromedriver.
"""

import logging
import os
import random
import re
import subprocess
from typing import Optional

import undetected_chromedriver as uc
from undetected_chromedriver.patcher import Patcher
from selenium.webdriver.remote.webdriver import WebDriver

import config

logger = logging.getLogger(__name__)

# Monkey-patch: skip network calls in Patcher when using local chromedriver
_original_auto = Patcher.auto


def _offline_auto(self, executable_path=None, force=False, version_main=None, _=None):
    """Offline version of Patcher.auto() — skips all network calls."""
    if executable_path:
        self.executable_path = executable_path
        self._custom_exe_path = True

    if self._custom_exe_path:
        ispatched = self.is_binary_patched(self.executable_path)
        if not ispatched:
            return self.patch_exe()
        else:
            return

    # No custom path — try to use local chromedriver without downloading
    local = os.path.join(os.path.dirname(__file__), "chromedriver.exe")
    if os.path.exists(local):
        self.executable_path = local
        self._custom_exe_path = True
        ispatched = self.is_binary_patched(self.executable_path)
        if not ispatched:
            return self.patch_exe()
        return

    # Fallback to original (will try network)
    return _original_auto(self, executable_path, force, version_main, _)


Patcher.auto = _offline_auto


def _read_chrome_version_from_path(path: str) -> Optional[int]:
    if not path or not os.path.exists(path):
        return None

    try:
        completed = subprocess.run(
            [
                "powershell",
                "-NoProfile",
                "-Command",
                f"(Get-Item '{path}').VersionInfo.ProductVersion",
            ],
            check=True,
            capture_output=True,
            text=True,
        )
    except Exception:
        return None

    version = completed.stdout.strip()
    match = re.match(r"^(\d+)\.", version)
    if not match:
        return None

    return int(match.group(1))


def detect_chrome_major_version() -> Optional[int]:
    """Detect the installed Chrome major version from common Windows locations."""
    candidates = [
        os.getenv("CHROME_PATH", ""),
        r"C:\Program Files\Google\Chrome\Application\chrome.exe",
        r"C:\Program Files (x86)\Google\Chrome\Application\chrome.exe",
        os.path.expandvars(r"%LOCALAPPDATA%\Google\Chrome\Application\chrome.exe"),
    ]

    for candidate in candidates:
        major = _read_chrome_version_from_path(candidate)
        if major is not None:
            return major

    return None


def create_stealth_driver(
    headless: bool = True,
    proxy: Optional[str] = None,
) -> WebDriver:
    options = uc.ChromeOptions()

    if headless:
        options.add_argument("--headless=new")

    options.add_argument("--no-sandbox")
    options.add_argument("--disable-blink-features=AutomationControlled")
    options.add_argument("--disable-infobars")
    options.add_argument("--disable-dev-shm-usage")

    width, height = random.choice(config.WINDOW_SIZES)
    options.add_argument(f"--window-size={width},{height}")

    if proxy:
        options.add_argument(f"--proxy-server={proxy}")

    version_main = None
    if config.CHROME_VERSION_MAIN:
        try:
            version_main = int(config.CHROME_VERSION_MAIN)
        except ValueError:
            logger.warning("Invalid CHROME_VERSION_MAIN: %s", config.CHROME_VERSION_MAIN)
    else:
        version_main = detect_chrome_major_version()

    if version_main is not None:
        logger.info("Using Chrome major version %s for ChromeDriver", version_main)

    driver_path = os.path.join(os.path.dirname(__file__), "chromedriver.exe")
    if not os.path.exists(driver_path):
        driver_path = None

    driver = uc.Chrome(
        options=options,
        version_main=version_main,
        driver_executable_path=driver_path,
    )
    driver.execute_cdp_cmd(
        "Page.addScriptToEvaluateOnNewDocument",
        {"source": 'Object.defineProperty(navigator, "webdriver", {get: () => undefined})'},
    )
    return driver


def random_delay() -> float:
    return random.uniform(config.DELAY_MIN, config.DELAY_MAX)
