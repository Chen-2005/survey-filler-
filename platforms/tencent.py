"""
腾讯问卷平台适配器。

支持 wj.qq.com 的问卷抓取与自动填写。
遇到微信登录墙时返回明确错误，不做无限等待。
"""

import logging
import random
import threading
import time
import traceback
from threading import Thread
from typing import Any, Callable, Dict, List, Optional

import numpy
from selenium.webdriver.common.by import By
from selenium.webdriver.remote.webdriver import WebDriver
from selenium.webdriver.support.ui import WebDriverWait
from selenium.webdriver.support import expected_conditions as EC

import config
from platforms.base import PlatformAdapter
from platforms.captcha import human_drag_slider
from platforms.schema import Question
from stealth import create_stealth_driver, random_delay

logger = logging.getLogger(__name__)

# 腾讯问卷题型映射（从 class 名 question-type-XXX 提取）
TYPE_MAP = {
    "radio": "single",
    "checkbox": "multiple",
    "select": "droplist",
    "text": "fill_blank",
    "textarea": "fill_blank",
    "matrix_star": "matrix",
    "matrix_radio": "matrix",
    "nps": "scale",
}


class TencentAdapter(PlatformAdapter):
    platform_id = "tencent"

    @classmethod
    def detect_platform(cls, url: str) -> bool:
        return "wj.qq.com" in url

    # ------------------------------------------------------------------ #
    #  scrape
    # ------------------------------------------------------------------ #

    def scrape(self, url: str, headless: bool = True) -> List[Question]:
        driver = create_stealth_driver(headless=headless)
        try:
            driver.get(url)

            if self._detect_login_wall(driver):
                raise RuntimeError(
                    "该问卷需要微信登录才能访问，请在浏览器中手动打开链接完成登录后重试。"
                    "\n提示：可以尝试使用不需要登录的问卷链接。"
                )

            WebDriverWait(driver, config.PAGE_LOAD_TIMEOUT).until(
                EC.presence_of_element_located((By.CSS_SELECTOR, 'section.question'))
            )
            time.sleep(2)

            return self._scrape_all(driver)

        finally:
            driver.quit()

    def _scrape_all(self, driver: WebDriver) -> List[Question]:
        questions: List[Question] = []
        containers = driver.find_elements(By.CSS_SELECTOR, 'section.question')

        for idx, container in enumerate(containers):
            current = idx + 1
            cls = container.get_attribute("class") or ""
            q_type = self._extract_type_from_class(cls)
            type_name = TYPE_MAP.get(q_type, "unknown")
            title = self._extract_title(container)

            q_data: Dict[str, Any] = {
                "question_num": current,
                "type": q_type,
                "type_name": type_name,
                "title": title,
                "platform": self.platform_id,
            }

            if type_name == "single":
                q_data["options"] = self._extract_radio_options(container)
            elif type_name == "multiple":
                q_data["options"] = self._extract_checkbox_options(container)
            elif type_name == "droplist":
                q_data["options"] = self._extract_droplist_options(container)
            elif type_name == "scale":
                q_data["options"] = self._extract_scale_options(container, q_type)
            elif type_name == "matrix":
                q_data["matrix"] = self._extract_matrix(container)
                q_data["options"] = []
            elif type_name == "fill_blank":
                q_data["options"] = []

            questions.append(q_data)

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
        proxy = None
        if use_proxy:
            import re
            p_url = proxy_url or config.PROXY_API_URL
            if p_url:
                try:
                    import requests as req
                    ip = req.get(p_url, timeout=5).text.strip()
                    if re.match(r"^\d+\.\d+\.\d+\.\d+:\d+$", ip):
                        proxy = ip
                except Exception:
                    pass

        while state["completed"] < state["target"]:
            if self._should_stop(stop_checker):
                return
            driver = create_stealth_driver(headless=headless, proxy=proxy)

            try:
                if self._should_stop(stop_checker):
                    return
                driver.get(url)

                if self._detect_login_wall(driver):
                    raise RuntimeError("遇到微信登录墙，请使用不需要登录的问卷链接")

                WebDriverWait(driver, config.PAGE_LOAD_TIMEOUT).until(
                    EC.presence_of_element_located((By.CSS_SELECTOR, '.question, .topic, [class*="question"]'))
                )
                time.sleep(2)

                url_before = driver.current_url
                if not self._fill_all(driver, params, fill_blank_texts, stop_checker, delay_min, delay_max):
                    return
                time.sleep(3)

                if self._should_stop(stop_checker):
                    return

                if url_before != driver.current_url or self._check_success(driver):
                    with lock:
                        state["completed"] += 1
                        if on_progress:
                            on_progress(state["completed"], state["failed"])
                    print(f"已完成 {state['completed']}/{state['target']}，失败 {state['failed']} 次 [{time.strftime('%H:%M:%S')}]")
                else:
                    raise RuntimeError("提交未成功")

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

    def _fill_all(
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
        droplist_probs = self._normalize_probs(params.get("droplist", {}))
        scale_probs = self._normalize_probs(params.get("scale", {}))

        single_list = list(single_probs.values())
        multiple_list = list(multiple_probs.values())
        droplist_list = list(droplist_probs.values())
        scale_list = list(scale_probs.values())

        fill_blank_probs: Dict[int, list] = {}
        for idx, texts in fill_blank_texts.items():
            fill_blank_probs[idx] = [1.0 / len(texts)] * len(texts)

        containers = driver.find_elements(By.CSS_SELECTOR, 'section.question')

        counters = {"single": 0, "multiple": 0, "fill_blank": 0, "droplist": 0, "scale": 0, "matrix": 0}

        for idx, container in enumerate(containers):
            if self._should_stop(stop_checker):
                return False
            cls = container.get_attribute("class") or ""
            q_type = self._extract_type_from_class(cls)
            type_name = TYPE_MAP.get(q_type, "unknown")

            try:
                if type_name == "single":
                    ci = counters["single"]
                    counters["single"] += 1
                    probs = single_list[ci] if ci < len(single_list) else -1
                    self._fill_single(container, idx + 1, probs)

                elif type_name == "multiple":
                    ci = counters["multiple"]
                    counters["multiple"] += 1
                    probs = multiple_list[ci] if ci < len(multiple_list) else [50] * 10
                    self._fill_multiple(container, idx + 1, probs)

                elif type_name == "fill_blank":
                    ci = counters["fill_blank"]
                    counters["fill_blank"] += 1
                    seq = ci + 1
                    if seq in fill_blank_texts:
                        self._fill_text(container, fill_blank_texts[seq], fill_blank_probs[seq])
                    else:
                        self._fill_text(container, ["无", "没有", "不清楚", "暂无"], [0.25, 0.25, 0.25, 0.25])

                elif type_name == "droplist":
                    ci = counters["droplist"]
                    counters["droplist"] += 1
                    probs = droplist_list[ci] if ci < len(droplist_list) else None
                    self._fill_droplist(container, driver, probs)

                elif type_name == "scale":
                    ci = counters["scale"]
                    counters["scale"] += 1
                    probs = scale_list[ci] if ci < len(scale_list) else -1
                    self._fill_scale(container, probs)

                elif type_name == "matrix":
                    ci = counters["matrix"]
                    counters["matrix"] += 1
                    self._fill_matrix(container)

            except Exception as e:
                logger.warning(f"第{idx + 1}题填写失败: {e}")

            time.sleep(random.uniform(delay_min, delay_max))
            if self._should_stop(stop_checker):
                return False

        self._submit(driver)
        return True

    # ------------------------------------------------------------------ #
    #  DOM 辅助
    # ------------------------------------------------------------------ #

    @staticmethod
    def _should_stop(stop_checker: Optional[Callable[[], bool]]) -> bool:
        return bool(stop_checker and stop_checker())

    @staticmethod
    def _detect_login_wall(driver: WebDriver) -> bool:
        try:
            page_text = driver.find_element(By.TAG_NAME, "body").text
            login_markers = ["微信登录", "请使用微信扫描", "微信授权", "请登录", "微信扫码"]
            if any(m in page_text for m in login_markers):
                qr = driver.find_elements(By.CSS_SELECTOR, ".qrcode, .login-qr, img[src*='qrcode']")
                login_btn = driver.find_elements(By.CSS_SELECTOR, ".login-btn, .wechat-login, button[class*='login']")
                if qr or login_btn:
                    return True
            return False
        except Exception:
            return False

    @staticmethod
    def _extract_type_from_class(cls: str) -> str:
        """从 class 名提取题型，如 question-type-radio → radio"""
        import re
        m = re.search(r"question-type-(\w+)", cls)
        return m.group(1) if m else "unknown"

    @staticmethod
    def _extract_title(container) -> str:
        for sel in [".question-head", ".question-title", ".title", "label", "h3", "h4"]:
            try:
                el = container.find_element(By.CSS_SELECTOR, sel)
                text = el.text.strip()
                if text:
                    # 去掉序号和星号前缀
                    lines = [l.strip() for l in text.split("\n") if l.strip()]
                    # 跳过纯数字序号行和星号行
                    title_lines = [l for l in lines if not l.isdigit() and l != "*"]
                    return " ".join(title_lines[:2]) if title_lines else text
            except Exception:
                pass
        return ""

    @staticmethod
    def _extract_radio_options(container) -> List[str]:
        options = []
        for sel in [".question-option", ".option", "label"]:
            items = container.find_elements(By.CSS_SELECTOR, sel)
            for item in items:
                text = item.text.strip()
                if text and text not in options and not text.isdigit():
                    options.append(text)
        if not options:
            inputs = container.find_elements(By.CSS_SELECTOR, "input[type='radio']")
            for inp in inputs:
                label = inp.find_element(By.XPATH, "./..")
                text = label.text.strip()
                if text and text not in options:
                    options.append(text)
        return options

    @staticmethod
    def _extract_checkbox_options(container) -> List[str]:
        options = []
        for sel in [".question-option", ".option", "label"]:
            items = container.find_elements(By.CSS_SELECTOR, sel)
            for item in items:
                text = item.text.strip()
                if text and text not in options and not text.isdigit():
                    options.append(text)
        if not options:
            inputs = container.find_elements(By.CSS_SELECTOR, "input[type='checkbox']")
            for inp in inputs:
                label = inp.find_element(By.XPATH, "./..")
                text = label.text.strip()
                if text and text not in options:
                    options.append(text)
        return options

    @staticmethod
    def _extract_droplist_options(container) -> List[str]:
        try:
            select_input = container.find_element(By.CSS_SELECTOR, ".t-select.t-select-input")
            select_input.click()
            time.sleep(0.5)
            options = container.find_elements(By.CSS_SELECTOR, ".t-select-option")
            result = [o.text.strip() for o in options if o.text.strip()]
            # 点击空白处关闭下拉
            select_input.click()
            time.sleep(0.3)
            return result
        except Exception:
            return []

    @staticmethod
    def _extract_scale_options(container, q_type: str) -> List[str]:
        if q_type == "nps":
            # NPS: 0-10 分
            return [str(i) for i in range(11)]
        # matrix_star: 星级评分
        items = container.find_elements(By.CSS_SELECTOR, ".scale-item, .rating-item, .star-item")
        if items:
            return [i.text.strip() for i in items if i.text.strip()]
        return ["1", "2", "3", "4", "5"]

    @staticmethod
    def _extract_matrix(container) -> Dict[str, Any]:
        rows = []
        cols = []
        # matrix_star: .question-item 子行 + label.checkbtn-label 列
        items = container.find_elements(By.CSS_SELECTOR, ".question-item")
        if items:
            for item in items:
                # 行标签：第一段文字（去掉数字）
                text = item.text.strip().split("\n")[0].strip()
                if text and not text.isdigit() and text not in rows:
                    rows.append(text)
                # 列标签：从 label 中提取
                if not cols:
                    labels = item.find_elements(By.CSS_SELECTOR, "label.checkbtn-label")
                    cols = [l.text.strip() for l in labels if l.text.strip()]
            return {"rows": rows, "columns": cols}
        # matrix_radio: tbody tr 行 + thead th 列
        row_els = container.find_elements(By.CSS_SELECTOR, "tbody tr")
        for el in row_els:
            if el.find_elements(By.TAG_NAME, "th"):
                continue
            td = el.find_element(By.CSS_SELECTOR, "td:first-child")
            text = td.text.strip()
            if text and text not in rows:
                rows.append(text)
        col_els = container.find_elements(By.CSS_SELECTOR, "thead th")
        for el in col_els:
            text = el.text.strip()
            if text and text not in cols:
                cols.append(text)
        return {"rows": rows, "columns": cols}

    # ------------------------------------------------------------------ #
    #  填充器
    # ------------------------------------------------------------------ #

    @staticmethod
    def _fill_single(container, q_num: int, probs):
        options = container.find_elements(By.CSS_SELECTOR, ".question-option, .option, label")
        if not options:
            options = container.find_elements(By.CSS_SELECTOR, "input[type='radio']")
        if not options:
            return
        if probs == -1 or (isinstance(probs, list) and len(probs) != len(options)):
            r = random.randint(0, len(options) - 1)
        else:
            r = numpy.random.choice(a=numpy.arange(0, len(options)), p=probs)
        options[r].click()

    @staticmethod
    def _fill_multiple(container, q_num: int, probs: list):
        options = container.find_elements(By.CSS_SELECTOR, ".question-option, .option, label")
        if not options:
            options = container.find_elements(By.CSS_SELECTOR, "input[type='checkbox']")
        if not options:
            return
        if len(probs) != len(options):
            probs = [50] * len(options)
        selected = []
        while sum(selected) <= 1:
            selected = []
            for pct in probs[:len(options)]:
                sel = numpy.random.choice(a=numpy.arange(0, 2), p=[1 - pct / 100, pct / 100])
                selected.append(sel)
        for i, sel in enumerate(selected):
            if sel == 1:
                options[i].click()

    @staticmethod
    def _fill_text(container, texts: list, probs: list):
        textarea = container.find_elements(By.CSS_SELECTOR, "textarea, input[type='text']")
        if not textarea:
            return
        idx = numpy.random.choice(a=numpy.arange(0, len(probs)), p=probs)
        textarea[0].clear()
        textarea[0].send_keys(texts[idx])

    def _fill_droplist(self, container, driver: WebDriver, probs):
        try:
            select_input = container.find_element(By.CSS_SELECTOR, ".t-select.t-select-input")
            select_input.click()
            time.sleep(0.8)
            # TDesign 下拉 popup 可能在 body 层，用全局搜索
            options = driver.find_elements(By.CSS_SELECTOR, ".t-select__dropdown .t-select-option")
            if not options:
                options = driver.find_elements(By.CSS_SELECTOR, ".t-select-option")
            visible_opts = [o for o in options if o.is_displayed()]
            if not visible_opts:
                return
            if probs and len(probs) == len(visible_opts):
                r = numpy.random.choice(a=numpy.arange(0, len(visible_opts)), p=probs)
            else:
                r = random.randint(0, len(visible_opts) - 1)
            visible_opts[r].click()
            time.sleep(0.3)
        except Exception as e:
            logger.warning(f"下拉题填写失败: {e}")

    @staticmethod
    def _fill_scale(container, probs):
        # 腾讯问卷量表：可能有多行（matrix_star），每行独立选一个
        rows = container.find_elements(By.CSS_SELECTOR, ".question-item")
        if rows:
            # 多行量表（如 matrix_star），每行选一个
            scale_idx = 0
            for row in rows:
                labels = row.find_elements(By.CSS_SELECTOR, "label.checkbtn-label")
                if not labels:
                    continue
                if isinstance(probs, list) and len(probs) == len(labels):
                    r = numpy.random.choice(a=numpy.arange(0, len(labels)), p=probs)
                else:
                    r = random.randint(0, len(labels) - 1)
                labels[r].click()
                scale_idx += 1
        else:
            # 单行量表（如 nps）
            items = container.find_elements(By.CSS_SELECTOR, "label.checkbtn-label")
            if not items:
                items = container.find_elements(By.CSS_SELECTOR, ".scale-item, .rating-item, li")
            if not items:
                return
            if probs == -1 or (isinstance(probs, list) and len(probs) != len(items)):
                r = random.randint(0, len(items) - 1)
            else:
                r = numpy.random.choice(a=numpy.arange(0, len(items)), p=probs)
            items[r].click()

    @staticmethod
    def _fill_matrix(container):
        # matrix_radio: tbody tr 行 + td 内的可点击选项（优先匹配，因为 matrix_star 也有 .question-item）
        rows = container.find_elements(By.CSS_SELECTOR, "tbody tr")
        if rows:
            for row in rows:
                if row.find_elements(By.TAG_NAME, "th"):
                    continue
                # 只匹配外层 label.clickBlock，避免匹配到内层嵌套的 label
                labels = row.find_elements(By.CSS_SELECTOR, "label.clickBlock")
                if not labels:
                    labels = row.find_elements(By.CSS_SELECTOR, "div.matrix-option > label")
                if not labels:
                    labels = row.find_elements(By.CSS_SELECTOR, "td input[type='radio']")
                if labels:
                    r = random.randint(0, len(labels) - 1)
                    try:
                        labels[r].click()
                    except Exception:
                        driver = container.parent
                        driver.execute_script("arguments[0].click();", labels[r])
            return
        # matrix_star: .question-item 子行 + label.checkbtn-label
        items = container.find_elements(By.CSS_SELECTOR, ".question-item")
        if items:
            for item in items:
                labels = item.find_elements(By.CSS_SELECTOR, "label.checkbtn-label")
                if labels:
                    r = random.randint(0, len(labels) - 1)
                    labels[r].click()

    @staticmethod
    def _submit(driver: WebDriver):
        submit_btns = driver.find_elements(By.CSS_SELECTOR,
            'button[type="submit"], .submit-btn, .btn-submit, .next-btn, input[type="submit"]'
        )
        if submit_btns:
            submit_btns[0].click()
            time.sleep(2)

    @staticmethod
    def _check_success(driver: WebDriver) -> bool:
        try:
            page_text = driver.find_element(By.TAG_NAME, "body").text
            markers = ["感谢", "提交成功", "已完成", "问卷到此结束", "thank"]
            return any(m in page_text.lower() for m in markers)
        except Exception:
            return False

    @staticmethod
    def _normalize_probs(probs: Dict[str, Any]) -> Dict[str, Any]:
        normalized = {}
        for key, val in probs.items():
            if isinstance(val, list) and val:
                total = sum(val)
                normalized[key] = [x / total for x in val] if total > 0 else val
            else:
                normalized[key] = val
        return normalized
