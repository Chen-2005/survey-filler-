"""
问卷星智能填表助手 - 配置文件

优先从环境变量读取，未设置时使用下方默认值。
可通过 .env 文件或系统环境变量配置。
"""

import os
from dotenv import load_dotenv

load_dotenv()

# AI 配置（OpenAI-compatible API）
AI_BASE_URL = os.getenv("AI_BASE_URL", "https://api.openai.com/v1")
AI_API_KEY = os.getenv("AI_API_KEY", "")
AI_MODEL = os.getenv("AI_MODEL", "gpt-4o-mini")

# Selenium 配置
CHROME_DRIVER_PATH = os.getenv("CHROME_DRIVER_PATH", "")
PAGE_LOAD_TIMEOUT = int(os.getenv("PAGE_LOAD_TIMEOUT", "15"))
INTERACTION_DELAY = float(os.getenv("INTERACTION_DELAY", "2.0"))

# 浏览器反检测配置
SCRAPE_HEADLESS = os.getenv("SCRAPE_HEADLESS", "true").lower() == "true"
FILL_HEADLESS = os.getenv("FILL_HEADLESS", "false").lower() == "true"
WINDOW_SIZES = [
    (1366, 768), (1440, 900), (1536, 864),
    (1600, 900), (1280, 720), (1920, 1080),
]
CHROME_VERSION_MAIN = os.getenv("CHROME_VERSION_MAIN", "")  # 可选，指定 Chrome 主版本号

# 延迟与重试
DELAY_MIN = float(os.getenv("DELAY_MIN", "0.5"))
DELAY_MAX = float(os.getenv("DELAY_MAX", "2.0"))
RETRY_MAX = int(os.getenv("RETRY_MAX", "3"))
RETRY_BACKOFF = float(os.getenv("RETRY_BACKOFF", "2.0"))

# 运行参数默认值
DEFAULT_TARGET_NUM = int(os.getenv("DEFAULT_TARGET_NUM", "10"))
DEFAULT_THREAD_COUNT = int(os.getenv("DEFAULT_THREAD_COUNT", "1"))
MAX_FAILURE_RATIO = float(os.getenv("MAX_FAILURE_RATIO", "0.25"))

# 代理配置
USE_PROXY = os.getenv("USE_PROXY", "false").lower() == "true"
PROXY_API_URL = os.getenv("PROXY_API_URL", "")
