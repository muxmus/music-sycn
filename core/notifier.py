"""
core/notifier.py
通过 Server 酱³ 发送 Webhook 通知
"""

import logging
import requests

import config

logger = logging.getLogger(__name__)


def send(title: str, desp: str = "", tags: str = "", short: str = "") -> bool:
    """
    发送 Server 酱³ 通知。

    参数：
        title: 消息标题（必填）
        desp:  正文，支持 Markdown
        tags:  标签（逗号分隔）
        short: 摘要（推送卡片上显示的简短文字）

    返回 True 表示发送成功，False 表示失败（不抛出异常）。
    """
    payload = {
        "title": title,
        "desp":  desp,
        "tags":  tags,
        "short": short,
    }
    try:
        resp = requests.post(
            config.WEBHOOK_URL,
            json=payload,
            headers={"Content-Type": "application/json"},
            timeout=config.REQUEST_TIMEOUT,
        )
        resp.raise_for_status()
        result = resp.json()
        if result.get("code") == 0:
            logger.info(f"Webhook 发送成功：{title}")
            return True
        else:
            logger.warning(f"Webhook 返回非 0 code：{result}")
            return False
    except Exception as e:
        logger.error(f"Webhook 发送失败：{e}")
        return False
