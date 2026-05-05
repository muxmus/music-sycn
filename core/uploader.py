"""
core/uploader.py
通过 WebDAV 上传处理完成的文件（m4a + cover + lrc）。
全部成功后才触发 db.json 更新，确保 JSON 始终是已发布的版本。
"""

import logging
import os
import shutil

import requests
from requests.auth import HTTPBasicAuth

import config
from core import json_manager

logger = logging.getLogger(__name__)


def _auth():
    return HTTPBasicAuth(config.WEBDAV_USERNAME, config.WEBDAV_PASSWORD)


def _ensure_remote_dir(remote_dir_url: str) -> bool:
    """
    确保 WebDAV 远端目录存在（MKCOL）。
    目录已存在时（405）视为成功。
    """
    try:
        resp = requests.request(
            "MKCOL",
            remote_dir_url,
            auth=_auth(),
            timeout=config.REQUEST_TIMEOUT,
        )
        if resp.status_code in (201, 405):  # 201=创建成功 405=已存在
            return True
        logger.error(f"MKCOL 失败 {remote_dir_url}：HTTP {resp.status_code}")
        return False
    except Exception as e:
        logger.error(f"MKCOL 异常：{e}")
        return False


def _upload_file(local_path: str, remote_url: str) -> bool:
    """上传单个文件到 WebDAV。成功返回 True。"""
    try:
        with open(local_path, "rb") as f:
            data = f.read()
        resp = requests.put(
            remote_url,
            data=data,
            auth=_auth(),
            timeout=config.REQUEST_TIMEOUT,
        )
        if resp.status_code in (200, 201, 204):
            logger.info(f"上传成功：{os.path.basename(local_path)} → {remote_url}")
            return True
        logger.error(f"上传失败 {local_path}：HTTP {resp.status_code} {resp.text[:200]}")
        return False
    except Exception as e:
        logger.error(f"上传异常 {local_path}：{e}")
        return False


def upload_song(pending_item: dict, json_entry: dict) -> bool:
    """
    上传一首歌的三样文件（m4a / cover / lrc）到 WebDAV，
    全部成功后更新 db.json。

    文件位于 ready/{id}/ 目录：
      {id}.m4a   → WebDAV /music/{source}/{id}.m4a
      {id}.jpg   → WebDAV /music/{source}/{id}.jpg
      {id}.lrc   → WebDAV /music/{source}/{id}.lrc

    成功后将 ready/{id}/ 移至 done/{id}/，返回 True。
    任一失败返回 False，不修改 db.json。
    """
    song_id   = pending_item["id"]
    source    = pending_item["source"]        # e.g. "QQMusic"
    music_ext = pending_item.get("music_ext", "flac")

    r_dir = os.path.join(config.READY_DIR, song_id)

    # 本地文件路径
    local_m4a       = os.path.join(r_dir, f"{song_id}.m4a")
    local_cover     = os.path.join(r_dir, f"{song_id}.jpg")
    local_lrc_server = os.path.join(r_dir, "server", f"{song_id}.lrc")

    # WebDAV 远端路径
    remote_base_url = f"{config.WEBDAV_URL}{config.WEBDAV_MUSIC_ROOT}/{source}"
    remote_m4a      = f"{remote_base_url}/{song_id}.m4a"
    remote_cover    = f"{remote_base_url}/{song_id}.jpg"
    remote_lrc      = f"{remote_base_url}/{song_id}.lrc"

    # 确保远端目录存在
    if not _ensure_remote_dir(remote_base_url):
        logger.error(f"无法创建远端目录：{remote_base_url}")
        return False

    # 上传三样（全部成功才继续）
    uploads = [
        (local_m4a,        remote_m4a),
        (local_cover,      remote_cover),
        (local_lrc_server, remote_lrc),
    ]
    for local, remote in uploads:
        if not os.path.exists(local):
            logger.error(f"本地文件不存在，无法上传：{local}")
            return False
        if not _upload_file(local, remote):
            return False

    # ── 全部上传成功，更新 db.json ──
    try:
        db = json_manager.fetch_db()
        db = json_manager.insert_music_entries(db, [json_entry])
        json_manager.push_db(db)
        logger.info(f"db.json 已更新，新增：{pending_item['name']}（{song_id}）")
    except Exception as e:
        logger.error(f"db.json 更新失败（文件已上传，需手动补录）：{e}")
        # 文件已上传但 JSON 未更新——记录错误，不返回 False
        # （避免重复上传文件，JSON 可后续手动或重试修复）

    # ── 移至 done 目录 ──
    done_dir = os.path.join(config.DONE_DIR, song_id)
    if os.path.exists(done_dir):
        shutil.rmtree(done_dir)
    shutil.move(r_dir, done_dir)
    logger.info(f"ready/{song_id} 已移至 done/")

    return True
