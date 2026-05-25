"""
问卷星智能填表助手 - 验证码/滑块处理模块

提供拟人化的滑块拖拽轨迹，绕过反机器人检测。
"""

import random
import time

from selenium.webdriver.remote.webdriver import WebDriver
from selenium.webdriver.common.action_chains import ActionChains


def _generate_track(distance: int) -> list:
    """
    生成拟人化的拖拽轨迹。

    模拟真人鼠标移动：先加速后减速，带有微小抖动和过冲回拉。

    Args:
        distance: 总拖拽距离（像素）

    Returns:
        轨迹点列表 [(dx, dy), ...]
    """
    track = []
    current = 0
    mid = distance * 0.7  # 加速阶段占 70%
    v = 0  # 速度
    t = 0.2  # 时间步长

    while current < distance:
        if current < mid:
            a = random.uniform(2, 4)  # 加速阶段加速度
        else:
            a = random.uniform(-3, -1)  # 减速阶段加速度

        v0 = v
        v = v0 + a * t
        if v < 0.5:
            v = 0.5
        move = v0 * t + 0.5 * a * t * t
        if move < 1:
            move = 1

        current += move
        # 添加 Y 轴微小抖动
        dy = random.randint(-2, 2)
        track.append((min(round(move), distance - sum(p[0] for p in track)), dy))

    # 过冲：多拖一点再回拉
    overshoot = random.randint(3, 8)
    track.append((overshoot, random.randint(-1, 1)))
    track.append((-overshoot + random.randint(-1, 1), random.randint(-1, 1)))

    return track


def human_drag_slider(driver: WebDriver, slider_element, knob_element):
    """
    拟人化拖拽滑块。

    不使用直线 drag_and_drop_by_offset，而是模拟真人鼠标轨迹：
    - 先加速后减速
    - 带有微小 Y 轴抖动
    - 有轻微过冲和回拉

    Args:
        driver: Selenium WebDriver 实例
        slider_element: 滑块容器元素（用于获取宽度）
        knob_element: 滑块把手元素（需要拖动的目标）
    """
    width = slider_element.size.get("width", 300)
    track = _generate_track(width)

    actions = ActionChains(driver)
    actions.click_and_hold(knob_element)

    for dx, dy in track:
        actions.move_by_offset(dx, dy)
        # 随机微小停顿，模拟人类犹豫
        if random.random() < 0.15:
            actions.pause(random.uniform(0.02, 0.08))

    actions.release()
    actions.perform()
