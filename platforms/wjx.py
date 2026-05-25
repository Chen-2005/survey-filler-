"""
问卷星平台适配器。

将 survey_scraper.py 和 survey_filler.py 中的问卷星特定逻辑集中到此处，
通过 PlatformAdapter 接口对外提供统一的 scrape / fill 能力。
"""

import logging
import random
import threading
import time
import traceback
from threading import Thread
from typing import Any, Callable, Dict, List, Optional

import numpy
import requests
from selenium.webdriver.common.by import By
from selenium.webdriver.remote.webdriver import WebDriver
from selenium.webdriver.support.ui import WebDriverWait
from selenium.webdriver.support import expected_conditions as EC

import config
from platforms.base import PlatformAdapter
from platforms.schema import Question
from platforms.captcha import human_drag_slider
from stealth import create_stealth_driver

logger = logging.getLogger(__name__)

# 题型映射
TYPE_MAP = {
    "1": "fill_blank",
    "2": "fill_blank",
    "3": "single",
    "4": "multiple",
    "5": "scale",
    "6": "matrix",
    "7": "droplist",
    "8": "slider",
    "11": "reorder",
}


class WJXAdapter(PlatformAdapter):
    platform_id = "wjx"

    @classmethod
    def detect_platform(cls, url: str) -> bool:
        return "wjx.cn" in url or "wjx.com" in url

    # ------------------------------------------------------------------ #
    #  scrape
    # ------------------------------------------------------------------ #

    def scrape(self, url: str, headless: bool = True) -> List[Question]:
        driver = create_stealth_driver(headless=headless)
        try:
            driver.get(url)
            WebDriverWait(driver, config.PAGE_LOAD_TIMEOUT).until(
                EC.presence_of_element_located((By.CSS_SELECTOR, '[id^="div"][type]'))
            )
            return self._scrape_all(driver)
        finally:
            driver.quit()

    def _scrape_all(self, driver: WebDriver) -> List[Question]:
        q_list = self._detect_pages(driver)
        questions: List[Question] = []
        current = 0

        for page_questions in q_list:
            for _ in range(page_questions):
                current += 1
                WebDriverWait(driver, config.PAGE_LOAD_TIMEOUT).until(
                    EC.presence_of_element_located((By.CSS_SELECTOR, f"#div{current}"))
                )
                q_type = driver.find_element(By.CSS_SELECTOR, f"#div{current}").get_attribute("type")
                type_name = TYPE_MAP.get(q_type, "unknown")
                title = self._get_question_title(driver, current)

                q_data: Dict[str, Any] = {
                    "question_num": current,
                    "type": q_type,
                    "type_name": type_name,
                    "title": title,
                    "platform": self.platform_id,
                }

                if type_name in ("single", "multiple"):
                    q_data["options"] = self._extract_options_single(driver, current)
                elif type_name == "scale":
                    q_data["options"] = self._extract_options_scale(driver, current)
                elif type_name == "matrix":
                    q_data["matrix"] = self._extract_matrix(driver, current)
                elif type_name == "droplist":
                    q_data["options"] = self._extract_options_droplist(driver, current)
                elif type_name == "reorder":
                    q_data["options"] = self._extract_reorder(driver, current)
                elif type_name == "fill_blank":
                    q_data["options"] = []

                questions.append(q_data)

            try:
                next_btn = driver.find_element(By.CSS_SELECTOR, "#divNext")
                next_btn.click()
                WebDriverWait(driver, config.PAGE_LOAD_TIMEOUT).until(EC.staleness_of(next_btn))
            except Exception:
                pass

        return questions

    # ------------------------------------------------------------------ #
    #  fill
    # ------------------------------------------------------------------ #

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
        state: Dict[str, Any] = {"completed": 0, "failed": 0, "target": target_num}
        lock = threading.Lock()

        threads: List[Thread] = []
        for _ in range(thread_count):
            t = Thread(
                target=self._run_single,
                args=(url, params, fill_blank_texts, use_proxy, proxy_url, delay_min, delay_max, headless, stop_checker, state, lock, on_progress),
            )
            threads.append(t)
            t.start()

        for t in threads:
            t.join()

        return {"completed": state["completed"], "failed": state["failed"]}

    def _run_single(
        self,
        url: str,
        params: Dict[str, Any],
        fill_blank_texts: Dict[int, List[str]],
        use_proxy: bool,
        proxy_url: str,
        delay_min: float,
        delay_max: float,
        headless: bool,
        stop_checker: Optional[Callable[[], bool]],
        state: Dict[str, Any],
        lock: threading.Lock,
        on_progress: Optional[Callable[[int, int], None]] = None,
    ):
        while state["completed"] < state["target"]:
            if self._should_stop(stop_checker):
                return
            proxy = self._get_proxy_ip(proxy_url) if use_proxy else None
            driver = create_stealth_driver(headless=headless, proxy=proxy)

            try:
                if self._should_stop(stop_checker):
                    return
                driver.get(url)
                url_before = driver.current_url

                attempt = 0
                while attempt <= config.RETRY_MAX:
                    try:
                        if not self._brush(driver, params, fill_blank_texts, stop_checker, delay_min, delay_max):
                            return
                        time.sleep(4)

                        if self._should_stop(stop_checker):
                            return

                        if self._check_submit_success(driver, url_before):
                            with lock:
                                state["completed"] += 1
                                if on_progress:
                                    on_progress(state["completed"], state["failed"])
                            print(f"已完成 {state['completed']}/{state['target']}，失败 {state['failed']} 次 [{time.strftime('%H:%M:%S')}]")
                            break
                        else:
                            raise RuntimeError("提交未成功：URL 未变化且无成功标识")
                    except Exception as e:
                        attempt += 1
                        if attempt <= config.RETRY_MAX:
                            wait = config.RETRY_BACKOFF ** attempt + random.uniform(0, 1)
                            logger.warning(f"填写失败（第{attempt}次重试，等待{wait:.1f}s）: {e}")
                            time.sleep(wait)
                            driver.get(url)
                            time.sleep(2)
                        else:
                            raise

            except Exception:
                traceback.print_exc()
                with lock:
                    state["failed"] += 1
                    if on_progress:
                        on_progress(state["completed"], state["failed"])
                fail_threshold = state["target"] * config.MAX_FAILURE_RATIO + 1
                if state["failed"] >= fail_threshold:
                    logger.critical("失败次数过多，停止运行。")
                    driver.quit()
                    return
            finally:
                driver.quit()

    # ------------------------------------------------------------------ #
    #  内部方法：页面检测与 DOM 提取
    # ------------------------------------------------------------------ #

    @staticmethod
    def _detect_pages(driver: WebDriver) -> List[int]:
        WebDriverWait(driver, config.PAGE_LOAD_TIMEOUT).until(
            EC.presence_of_element_located((By.XPATH, '//*[@id="divQuestion"]/fieldset'))
        )
        pages = driver.find_elements(By.XPATH, '//*[@id="divQuestion"]/fieldset')
        q_list = []
        for i in range(1, len(pages) + 1):
            questions = driver.find_elements(By.XPATH, f'//*[@id="fieldset{i}"]/div')
            valid_count = sum(1 for q in questions if q.get_attribute("topic") and q.get_attribute("topic").isdigit())
            q_list.append(valid_count)
        return q_list

    @staticmethod
    def _get_question_title(driver: WebDriver, q_num: int) -> str:
        for selector in [f"#div{q_num} .topic-html", f"#div{q_num} .topic-text", f"#div{q_num} > div:first-child"]:
            try:
                return driver.find_element(By.CSS_SELECTOR, selector).text.strip()
            except Exception:
                pass
        return ""

    @staticmethod
    def _extract_options_single(driver: WebDriver, q_num: int) -> List[str]:
        options = driver.find_elements(By.XPATH, f'//*[@id="div{q_num}"]/div[2]/div')
        return [opt.text.strip() for opt in options if opt.text.strip()]

    @staticmethod
    def _extract_options_scale(driver: WebDriver, q_num: int) -> List[str]:
        items = driver.find_elements(By.XPATH, f'//*[@id="div{q_num}"]/div[2]/div/ul/li')
        return [item.text.strip() for item in items if item.text.strip()]

    @staticmethod
    def _extract_matrix(driver: WebDriver, q_num: int) -> Dict[str, Any]:
        rows = driver.find_elements(By.XPATH, f'//*[@id="divRefTab{q_num}"]/tbody/tr')
        row_labels = []
        for tr in rows:
            if tr.get_attribute("rowindex") is not None:
                first_td = tr.find_element(By.CSS_SELECTOR, "td:first-child")
                row_labels.append(first_td.text.strip())
        col_labels = []
        if row_labels:
            first_row = driver.find_elements(By.XPATH, f'//*[@id="drv{q_num}_1"]/td')
            col_labels = [td.text.strip() for td in first_row[1:] if td.text.strip()]
        return {"rows": row_labels, "columns": col_labels}

    @staticmethod
    def _extract_options_droplist(driver: WebDriver, q_num: int) -> List[str]:
        try:
            driver.find_element(By.CSS_SELECTOR, f"#select2-q{q_num}-container").click()
            WebDriverWait(driver, 3).until(
                EC.presence_of_element_located((By.XPATH, f"//*[@id='select2-q{q_num}-results']/li"))
            )
            items = driver.find_elements(By.XPATH, f"//*[@id='select2-q{q_num}-results']/li")
            options = [li.text.strip() for li in items if li.text.strip()]
            driver.find_element(By.CSS_SELECTOR, f"#select2-q{q_num}-container").click()
            return options
        except Exception:
            return []

    @staticmethod
    def _extract_reorder(driver: WebDriver, q_num: int) -> List[str]:
        items = driver.find_elements(By.XPATH, f'//*[@id="div{q_num}"]/ul/li')
        return [item.text.strip() for item in items if item.text.strip()]

    # ------------------------------------------------------------------ #
    #  内部方法：填写逻辑
    # ------------------------------------------------------------------ #

    @staticmethod
    def _get_proxy_ip(proxy_url: str = "") -> Optional[str]:
        url = proxy_url or config.PROXY_API_URL
        if not url:
            return None
        try:
            ip = requests.get(url, timeout=5).text.strip()
            pattern = r"^((25[0-5]|2[0-4][0-9]|[01]?[0-9][0-9]?)\.){3}(25[0-5]|2[0-4][0-9]|[01]?[0-9][0-9]?):(\d{1,5})$"
            import re
            if re.match(pattern, ip):
                return ip
        except Exception:
            pass
        return None

    @staticmethod
    def _normalize_probs(probs: Dict[str, Any]) -> Dict[str, Any]:
        normalized = {}
        for key, val in probs.items():
            if isinstance(val, list) and val:
                total = sum(val)
                if total > 0:
                    normalized[key] = [x / total for x in val]
                else:
                    normalized[key] = val
            else:
                normalized[key] = val
        return normalized

    @staticmethod
    def _check_submit_success(driver: WebDriver, url_before: str) -> bool:
        if url_before != driver.current_url:
            return True
        try:
            page_text = driver.find_element(By.TAG_NAME, "body").text
            success_markers = ["您已完成", "提交成功", "感谢您的参与", "问卷到此结束"]
            if any(marker in page_text for marker in success_markers):
                return True
        except Exception:
            pass
        return False

    def _brush(
        self,
        driver: WebDriver,
        params: Dict[str, Any],
        fill_blank_texts: Dict[int, List[str]],
        stop_checker: Optional[Callable[[], bool]] = None,
        delay_min: float = 0.5,
        delay_max: float = 2.0,
    ) -> bool:
        single_probs = self._normalize_probs(params.get("single", {}))
        multiple_probs = params.get("multiple", {})
        scale_probs = self._normalize_probs(params.get("scale", {}))
        matrix_probs = self._normalize_probs(params.get("matrix", {}))
        droplist_probs = self._normalize_probs(params.get("droplist", {}))

        single_list = list(single_probs.values())
        multiple_list = list(multiple_probs.values())
        scale_list = list(scale_probs.values())
        matrix_list = list(matrix_probs.values())
        droplist_list = list(droplist_probs.values())

        fill_blank_probs: Dict[int, list] = {}
        for idx, texts in fill_blank_texts.items():
            fill_blank_probs[idx] = [1.0 / len(texts)] * len(texts)

        q_list = self._detect_pages(driver)
        counters = {"single": 0, "multiple": 0, "scale": 0, "matrix": 0, "droplist": 0, "fill_blank": 0}
        current = 0

        for page_questions in q_list:
            for _ in range(page_questions):
                if self._should_stop(stop_checker):
                    return False
                current += 1
                WebDriverWait(driver, config.PAGE_LOAD_TIMEOUT).until(
                    EC.presence_of_element_located((By.CSS_SELECTOR, f"#div{current}"))
                )
                q_type = driver.find_element(By.CSS_SELECTOR, f"#div{current}").get_attribute("type")

                if q_type in ("1", "2"):
                    idx = counters["fill_blank"]
                    counters["fill_blank"] += 1
                    seq = idx + 1
                    if seq in fill_blank_texts:
                        self._fill_vacant(driver, current, fill_blank_texts[seq], fill_blank_probs[seq])
                    else:
                        self._fill_vacant(driver, current, ["无", "没有", "不清楚", "暂无"], [0.25, 0.25, 0.25, 0.25])

                elif q_type == "3":
                    idx = counters["single"]
                    counters["single"] += 1
                    probs = single_list[idx] if idx < len(single_list) else -1
                    self._fill_single(driver, current, probs)

                elif q_type == "4":
                    idx = counters["multiple"]
                    counters["multiple"] += 1
                    if idx < len(multiple_list):
                        self._fill_multiple(driver, current, multiple_list[idx])
                    else:
                        options = driver.find_elements(By.XPATH, f'//*[@id="div{current}"]/div[2]/div')
                        self._fill_multiple(driver, current, [50] * len(options))

                elif q_type == "5":
                    idx = counters["scale"]
                    counters["scale"] += 1
                    probs = scale_list[idx] if idx < len(scale_list) else -1
                    self._fill_scale(driver, current, probs)

                elif q_type == "6":
                    idx = counters["matrix"]
                    flat_matrix = []
                    for v in matrix_list[idx:]:
                        if isinstance(v, list):
                            flat_matrix.append(v)
                        elif v == -1:
                            flat_matrix.append(-1)
                    consumed = self._fill_matrix(driver, current, flat_matrix)
                    counters["matrix"] += consumed

                elif q_type == "7":
                    idx = counters["droplist"]
                    counters["droplist"] += 1
                    if idx < len(droplist_list):
                        self._fill_droplist(driver, current, droplist_list[idx])
                    else:
                        options = driver.find_elements(By.XPATH, f"//*[@id='select2-q{current}-results']/li")
                        self._fill_droplist(driver, current, [1] * (len(options) - 1))

                elif q_type == "8":
                    self._fill_slider(driver, current)

                elif q_type == "11":
                    self._fill_reorder(driver, current)

                else:
                    logger.warning(f"第{current}题是不支持的题型: {q_type}")

            time.sleep(random.uniform(delay_min, delay_max))
            if self._should_stop(stop_checker):
                return False
            try:
                next_btn = driver.find_element(By.CSS_SELECTOR, "#divNext")
                next_btn.click()
                WebDriverWait(driver, config.PAGE_LOAD_TIMEOUT).until(EC.staleness_of(next_btn))
            except Exception:
                driver.find_element(By.XPATH, '//*[@id="ctlNext"]').click()

        if self._should_stop(stop_checker):
            return False

        self._submit(driver)
        return True

    @staticmethod
    def _should_stop(stop_checker: Optional[Callable[[], bool]]) -> bool:
        return bool(stop_checker and stop_checker())

    # ------------------------------------------------------------------ #
    #  填充器
    # ------------------------------------------------------------------ #

    @staticmethod
    def _fill_single(driver: WebDriver, current: int, probs):
        xpath = f'//*[@id="div{current}"]/div[2]/div'
        options = driver.find_elements(By.XPATH, xpath)
        if not options:
            return
        if probs == -1 or len(probs) != len(options):
            if probs != -1 and len(probs) != len(options):
                logger.warning(f"第{current}题单选参数长度 {len(probs)} != 选项数 {len(options)}，使用随机选择")
            r = random.randint(1, len(options))
        else:
            r = numpy.random.choice(a=numpy.arange(1, len(options) + 1), p=probs)
        driver.find_element(By.CSS_SELECTOR, f"#div{current} > div.ui-controlgroup > div:nth-child({r})").click()

    @staticmethod
    def _fill_multiple(driver: WebDriver, current: int, probs: list):
        xpath = f'//*[@id="div{current}"]/div[2]/div'
        options = driver.find_elements(By.XPATH, xpath)
        if not options:
            return
        if len(options) != len(probs):
            logger.warning(f"第{current}题多选参数长度 {len(probs)} != 选项数 {len(options)}，使用均匀概率")
            probs = [50] * len(options)
        selected = []
        while sum(selected) <= 1:
            selected = []
            for pct in probs:
                sel = numpy.random.choice(a=numpy.arange(0, 2), p=[1 - pct / 100, pct / 100])
                selected.append(sel)
        for idx, sel in enumerate(selected):
            if sel == 1:
                css = f"#div{current} > div.ui-controlgroup > div:nth-child({idx + 1})"
                driver.find_element(By.CSS_SELECTOR, css).click()

    @staticmethod
    def _fill_scale(driver: WebDriver, current: int, probs):
        xpath = f'//*[@id="div{current}"]/div[2]/div/ul/li'
        items = driver.find_elements(By.XPATH, xpath)
        if not items:
            return
        if probs == -1 or len(probs) != len(items):
            if probs != -1 and len(probs) != len(items):
                logger.warning(f"第{current}题量表参数长度 {len(probs)} != 选项数 {len(items)}，使用随机选择")
            b = random.randint(1, len(items))
        else:
            b = numpy.random.choice(a=numpy.arange(1, len(items) + 1), p=probs)
        driver.find_element(By.CSS_SELECTOR, f"#div{current} > div.scale-div > div > ul > li:nth-child({b})").click()

    @staticmethod
    def _fill_matrix(driver: WebDriver, current: int, matrix_probs: list) -> int:
        rows = driver.find_elements(By.XPATH, f'//*[@id="divRefTab{current}"]/tbody/tr')
        q_num = sum(1 for tr in rows if tr.get_attribute("rowindex") is not None)
        cols = driver.find_elements(By.XPATH, f'//*[@id="drv{current}_1"]/td')
        col_count = len(cols)

        consumed = 0
        for i in range(1, q_num + 1):
            if consumed < len(matrix_probs):
                p = matrix_probs[consumed]
                consumed += 1
            else:
                p = -1
            if p == -1 or (isinstance(p, list) and len(p) != col_count - 1):
                opt = random.randint(2, col_count)
            else:
                opt = numpy.random.choice(a=numpy.arange(2, col_count + 1), p=p)
            driver.find_element(By.CSS_SELECTOR, f"#drv{current}_{i} > td:nth-child({opt})").click()

        return consumed

    @staticmethod
    def _fill_droplist(driver: WebDriver, current: int, probs):
        driver.find_element(By.CSS_SELECTOR, f"#select2-q{current}-container").click()
        WebDriverWait(driver, 3).until(
            EC.presence_of_element_located((By.XPATH, f"//*[@id='select2-q{current}-results']/li"))
        )
        options = driver.find_elements(By.XPATH, f"//*[@id='select2-q{current}-results']/li")
        n = len(options) - 1
        if n <= 0:
            return
        if probs == -1 or not isinstance(probs, list) or len(probs) != n:
            if probs != -1:
                logger.warning(f"第{current}题下拉参数异常，使用随机选择")
            r = random.randint(1, n)
        else:
            r = numpy.random.choice(a=numpy.arange(1, n + 1), p=probs)
        driver.find_element(By.XPATH, f"//*[@id='select2-q{current}-results']/li[{r + 1}]").click()

    @staticmethod
    def _fill_vacant(driver: WebDriver, current: int, texts: list, probs: list):
        idx = numpy.random.choice(a=numpy.arange(0, len(probs)), p=probs)
        driver.find_element(By.CSS_SELECTOR, f"#q{current}").send_keys(texts[idx])

    @staticmethod
    def _fill_slider(driver: WebDriver, current: int):
        score = random.randint(1, 100)
        driver.find_element(By.CSS_SELECTOR, f"#q{current}").send_keys(score)

    @staticmethod
    def _fill_reorder(driver: WebDriver, current: int):
        items = driver.find_elements(By.XPATH, f'//*[@id="div{current}"]/ul/li')
        for j in range(1, len(items) + 1):
            b = random.randint(j, len(items))
            driver.find_element(By.CSS_SELECTOR, f"#div{current} > ul > li:nth-child({b})").click()
            time.sleep(config.INTERACTION_DELAY)

    @staticmethod
    def _submit(driver: WebDriver):
        time.sleep(2)
        try:
            driver.find_element(By.XPATH, '//*[@id="layui-layer1"]/div[3]/a').click()
            time.sleep(2)
        except Exception:
            pass
        try:
            driver.find_element(By.XPATH, '//*[@id="SM_BTN_1"]').click()
            time.sleep(3)
        except Exception:
            pass
        try:
            slider = driver.find_element(By.XPATH, '//*[@id="nc_1__scale_text"]/span')
            slider_btn = driver.find_element(By.XPATH, '//*[@id="nc_1_n1z"]')
            if str(slider.text).startswith("请按住滑块"):
                human_drag_slider(driver, slider, slider_btn)
        except Exception:
            pass
