"""
core/monitor.py
定时轮询 QQ 音乐歌单 API，与本地 JSON 比对，检测新增歌曲。
"""

import logging
import re
import requests

import config
from core import json_manager, notifier, downloader

logger = logging.getLogger(__name__)


# ─────────────────────────────────────────────
# ID 提取工具
# ─────────────────────────────────────────────

def extract_id_from_url(url_str: str) -> str | None:
    """
    从 API url 字段中提取歌曲 ID。
    例：https://api.injahow.cn/meting/?server=tencent&type=url&id=0046zv6d1RsuET
    → "0046zv6d1RsuET"
    """
    match = re.search(r"[?&]id=([^&]+)", url_str)
    if match:
        return match.group(1)
    logger.warning(f"无法从 url 中提取 id：{url_str}")
    return None


def extract_pic_id(pic_url: str) -> str | None:
    """
    从 API pic 字段中提取封面 ID。
    例：https://api.injahow.cn/meting/?server=tencent&type=pic&id=003JfxzY1wpDaF
    → "003JfxzY1wpDaF"
    """
    match = re.search(r"[?&]id=([^&]+)", pic_url)
    if match:
        return match.group(1)
    logger.warning(f"无法从 pic url 中提取封面 id：{pic_url}")
    return None


# ─────────────────────────────────────────────
# API 拉取
# ─────────────────────────────────────────────

def fetch_qq_playlist() -> list | None:
    """
    拉取 QQ 音乐歌单 API，返回歌曲列表。
    失败时返回 None。
    每项结构示例：
    {
        "name": "歌曲名",
        "artist": "艺术家",
        "url": "https://api.injahow.cn/meting/?...&id=SONG_ID",
        "pic": "https://api.injahow.cn/meting/?...&id=PIC_ID",
        ...
    }
    """
    try:
        resp = requests.get(config.QQ_PLAYLIST_API, timeout=config.REQUEST_TIMEOUT)
        resp.raise_for_status()
        data = resp.json()
        if not isinstance(data, list):
            logger.error(f"QQ 音乐 API 返回格式异常：{type(data)}")
            return None
        logger.info(f"QQ 音乐 API 获取成功，共 {len(data)} 首")
        return data
    except Exception as e:
        logger.error(f"拉取 QQ 音乐 API 失败：{e}")
        return None


def fetch_online_db() -> dict | None:
    """
    拉取线上 JSON（通过 WebDAV）用于比对。
    失败时返回 None。
    """
    try:
        return json_manager.fetch_db()
    except Exception as e:
        logger.error(f"拉取线上 db.json 失败：{e}")
        return None


# ─────────────────────────────────────────────
# 比对逻辑
# ─────────────────────────────────────────────

def find_new_songs(api_items: list, first_qq_id: str | None) -> list:
    """
    从 API 列表头部开始比对，收集所有新增歌曲。

    规则：
    - 若 first_qq_id 为 None（JSON 中还没有 QQMusic 条目），则 API 全部视为新增
    - 从 API 第一项开始，逐项提取 id
    - 遇到与 first_qq_id 一致的项则停止
    - 停止前收集到的所有项即为新增，保持 API 顺序（index 0 = 最新）

    返回新增歌曲的 API 原始 dict 列表（保持顺序）。
    """
    new_songs = []
    for item in api_items:
        song_id = extract_id_from_url(item.get("url", ""))
        if song_id is None:
            logger.warning(f"跳过无法解析 id 的 API 条目：{item.get('name')}")
            continue
        if song_id == first_qq_id:
            logger.info(f"比对到已有歌曲：{item.get('name')}（id={song_id}），停止比对")
            break
        new_songs.append(item)
    return new_songs


# ─────────────────────────────────────────────
# 主检测流程
# ─────────────────────────────────────────────

def run_check() -> None:
    """
    执行一次完整检测流程：
    1. 拉取 QQ 音乐 API 与线上 JSON
    2. 比对，找出新增歌曲
    3. 分配 sort，写入 state.json pending 队列
    4. 下载封面
    5. 发送 Webhook 通知
    """
    logger.info("开始检测 QQ 音乐歌单...")

    # 1. 拉取数据
    api_items = fetch_qq_playlist()
    if not api_items:
        logger.warning("QQ 音乐 API 返回为空，跳过本次检测")
        return

    db = fetch_online_db()
    if db is None:
        logger.warning("无法获取线上 JSON，跳过本次检测")
        return

    first_qq_id = json_manager.get_first_qq_id(db)
    logger.info(f"当前 JSON 最新 QQMusic id：{first_qq_id}")

    # 2. 比对
    new_songs = find_new_songs(api_items, first_qq_id)
    if not new_songs:
        logger.info("没有新增歌曲")
        return

    logger.info(f"发现 {len(new_songs)} 首新增歌曲：{[s.get('name') for s in new_songs]}")

    # 3. 分配 sort
    # API 靠前 = sort 更大 = 排在 JSON 顶部
    # new_songs[0] 是最新的（API 最前），分配最大的 sort
    max_sort = json_manager.get_max_sort(db)
    # 先把 pending 中已有的最大 sort 也考虑进来（避免并发时冲突）
    state = json_manager.load_state()
    pending_sorts = [int(i.get("sort", 0)) for i in state.get("pending", [])]
    if pending_sorts:
        max_sort = max(max_sort, max(pending_sorts))

    # new_songs[0] 获得最大 sort，依次递减
    # 例：max_sort=10，3首新歌 → sort 13, 12, 11
    total_new = len(new_songs)
    pending_items = []
    for i, song in enumerate(new_songs):
        song_id = extract_id_from_url(song.get("url", ""))
        pic_id  = extract_pic_id(song.get("pic", ""))
        assigned_sort = max_sort + (total_new - i)  # 最新的 sort 最大

        pending_item = {
            "id":          song_id,
            "name":        song.get("name", ""),
            "artist":      song.get("artist", ""),
            "source":      "QQMusic",
            "coversource": "QQMusic",
            "coverid":     pic_id,
            "sort":        assigned_sort,
            "api_order":   i,
            "status":      "waiting_upload",
            "files": {
                "cover":      False,
                "music":      False,
                "lrc_server": False,
                "lrc_phone":  False,
            },
            "music_ext":   None,
            "manual":      False,
            "notified":    False,   # 待上传通知是否已发送
        }
        pending_items.append(pending_item)

    # 写入 state.json（add_pending_items 自动跳过已存在的 id）
    state = json_manager.add_pending_items(state, pending_items)
    json_manager.save_state(state)

    # 4. 下载封面（异步触发，不阻塞检测）
    for item in pending_items:
        if item["coverid"]:
            downloader.download_cover(item["id"], item["coverid"])
        else:
            logger.warning(f"歌曲 {item['name']} 没有封面 ID，跳过封面下载")

    # 5. Webhook 通知（只通知从未通知过的歌曲）
    # 重新读取 state，过滤出 notified=False 的条目（即本次真正新增的）
    state = json_manager.load_state()
    to_notify = [
        i for i in state.get("pending", [])
        if not i.get("notified", False)
        and i.get("source") == "QQMusic"
    ]

    if to_notify:
        song_list_md = "\n".join(
            f"- **{s['name']}** — {s['artist']}" for s in to_notify
        )
        notifier.send(
            title=f"🎵 QQ 音乐新增 {len(to_notify)} 首歌曲",
            desp=f"请上传音乐文件和歌词：\n\n{song_list_md}",
            tags=config.WEBHOOK_TAGS,
            short=f"新增 {len(to_notify)} 首：{to_notify[0]['name']} 等",
        )
        # 标记已通知
        for item in state.get("pending", []):
            if not item.get("notified", False):
                item["notified"] = True
        json_manager.save_state(state)

    logger.info("本次检测完成")
