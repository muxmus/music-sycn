"""
core/json_manager.py
负责读取和写入 WebDAV 上的 db.json，以及本地 state.json 的管理
"""

import json
import logging
import os
import requests
from requests.auth import HTTPBasicAuth

import config

logger = logging.getLogger(__name__)


# ─────────────────────────────────────────────
# WebDAV db.json 操作
# ─────────────────────────────────────────────

def _auth():
    return HTTPBasicAuth(config.WEBDAV_USERNAME, config.WEBDAV_PASSWORD)


def fetch_db() -> dict:
    """
    从 WebDAV 拉取完整 db.json，返回解析后的 dict。
    失败时抛出异常。
    """
    url = config.WEBDAV_URL + config.WEBDAV_JSON_PATH
    resp = requests.get(url, auth=_auth(), timeout=config.REQUEST_TIMEOUT)
    resp.raise_for_status()
    return resp.json()


def push_db(db: dict) -> None:
    """
    将完整 db dict 序列化后写回 WebDAV db.json。
    失败时抛出异常。
    """
    url = config.WEBDAV_URL + config.WEBDAV_JSON_PATH
    data = json.dumps(db, ensure_ascii=False, indent=2)
    resp = requests.put(
        url,
        data=data.encode("utf-8"),
        auth=_auth(),
        headers={"Content-Type": "application/json; charset=utf-8"},
        timeout=config.REQUEST_TIMEOUT,
    )
    resp.raise_for_status()
    logger.info("db.json 已写回 WebDAV")


def get_music_list(db: dict) -> list:
    """从 db dict 中取出 music 列表（按 sort 降序）"""
    music = db.get("music", [])
    return sorted(music, key=lambda x: int(x.get("sort", 0)), reverse=True)


def get_first_qq_id(db: dict) -> str | None:
    """
    返回 music 列表中第一个 source == 'QQMusic' 的条目的 id。
    用于 monitor 比对。sort 最大的排最前，所以取 sort 最大的 QQMusic 条目。
    """
    music = get_music_list(db)
    for item in music:
        if item.get("source") == "QQMusic":
            return item.get("id")
    return None


def get_max_sort(db: dict) -> int:
    """返回当前 music 列表中最大的 sort 值，若为空则返回 0"""
    music = db.get("music", [])
    if not music:
        return 0
    return max(int(item.get("sort", 0)) for item in music)


def insert_music_entries(db: dict, new_entries: list[dict]) -> dict:
    """
    将新条目列表插入 db 的 music 字段，并按 sort 降序重排。

    new_entries 应已包含正确的 sort 值（由调用方在 processor 中赋值）。
    返回更新后的 db dict（不自动写回 WebDAV，由调用方决定时机）。
    """
    db.setdefault("music", [])
    db["music"].extend(new_entries)
    db["music"] = sorted(db["music"], key=lambda x: int(x.get("sort", 0)), reverse=True)
    logger.info(f"插入 {len(new_entries)} 条新音乐条目，当前总数：{len(db['music'])}")
    return db


# ─────────────────────────────────────────────
# 本地 state.json 操作
# ─────────────────────────────────────────────

def load_state() -> dict:
    """
    加载本地 state.json。
    若文件不存在则返回空状态结构。
    """
    if not os.path.exists(config.STATE_FILE):
        return {"pending": []}
    try:
        with open(config.STATE_FILE, "r", encoding="utf-8") as f:
            return json.load(f)
    except (json.JSONDecodeError, IOError) as e:
        logger.error(f"读取 state.json 失败：{e}，返回空状态")
        return {"pending": []}


def save_state(state: dict) -> None:
    """将 state dict 写入本地 state.json"""
    with open(config.STATE_FILE, "w", encoding="utf-8") as f:
        json.dump(state, f, ensure_ascii=False, indent=2)


def get_pending_list(state: dict) -> list:
    """返回 pending 列表（按 sort 升序，sort 小的先处理）"""
    return sorted(state.get("pending", []), key=lambda x: x.get("sort", 0))


def get_pending_by_id(state: dict, song_id: str) -> dict | None:
    """在 pending 列表中按 id 查找条目，不存在返回 None"""
    for item in state.get("pending", []):
        if item.get("id") == song_id:
            return item
    return None


def update_pending_item(state: dict, song_id: str, updates: dict) -> dict:
    """
    更新 pending 列表中指定 id 的条目字段。
    updates 是要合并的 key-value 对。
    返回更新后的 state（需调用方 save_state）。
    """
    for item in state.get("pending", []):
        if item.get("id") == song_id:
            item.update(updates)
            break
    return state


def remove_pending_item(state: dict, song_id: str) -> dict:
    """从 pending 列表中移除指定 id 的条目，返回更新后的 state"""
    state["pending"] = [i for i in state.get("pending", []) if i.get("id") != song_id]
    return state


def add_pending_items(state: dict, new_items: list[dict]) -> dict:
    """
    向 pending 列表追加新条目（跳过已存在的 id，避免重复）。
    new_items 每项结构：
    {
        "id": str,
        "name": str,
        "artist": str,
        "source": str,           # "QQMusic" 或手动填入
        "coversource": str,
        "coverid": str,          # 仅 QQMusic 有，用于拼接封面 URL
        "sort": int,             # 已确定的 sort 值
        "api_order": int,        # API 中的原始位置（0-based），用于调试
        "status": str,           # "waiting_upload" | "processing" | "uploading" | "done"
        "files": {
            "cover":      bool,
            "music":      bool,
            "lrc_server": bool,   # 上传到服务器的 lrc
            "lrc_phone":  bool,   # 供手机下载的 lrc
        },
        "music_ext": str | None, # 上传的音乐文件扩展名（如 "flac"、"ogg"）
        "manual": bool           # True 表示手动新增，False 表示 QQ 音乐自动检测
    }
    """
    existing_ids = {item["id"] for item in state.get("pending", [])}
    added = 0
    for item in new_items:
        if item["id"] not in existing_ids:
            state.setdefault("pending", []).append(item)
            existing_ids.add(item["id"])
            added += 1
    if added:
        logger.info(f"新增 {added} 首歌到 pending 队列")
    return state
