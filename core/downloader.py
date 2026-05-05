"""
core/downloader.py
下载封面图片到 workspace/pending/{id}/
"""

import logging
import os
import requests

import config

logger = logging.getLogger(__name__)


def get_cover_path(song_id: str, base: str = config.PENDING_DIR) -> str:
    """返回封面文件的本地路径（{base}/{id}/{id}.jpg）"""
    return os.path.join(base, song_id, f"{song_id}.jpg")


def download_cover(song_id: str, pic_id: str) -> bool:
    """
    根据 pic_id 拼接 y.gtimg.cn 封面链接并下载到 pending 目录。
    文件命名为 {id}.jpg。
    成功返回 True，失败返回 False（不抛出异常）。
    """
    url = config.QQ_COVER_URL_TEMPLATE.format(pic_id=pic_id)
    dest_dir  = os.path.join(config.PENDING_DIR, song_id)
    dest_path = os.path.join(dest_dir, f"{song_id}.jpg")

    os.makedirs(dest_dir, exist_ok=True)

    # 已存在则跳过
    if os.path.exists(dest_path):
        logger.info(f"封面已存在，跳过下载：{dest_path}")
        return True

    try:
        resp = requests.get(url, timeout=config.REQUEST_TIMEOUT, stream=True)
        resp.raise_for_status()
        with open(dest_path, "wb") as f:
            for chunk in resp.iter_content(chunk_size=8192):
                f.write(chunk)
        logger.info(f"封面下载成功：{dest_path}")
        return True
    except Exception as e:
        logger.error(f"封面下载失败（id={song_id}, pic_id={pic_id}）：{e}")
        return False


def download_cover_from_url(song_id: str, url: str, dest_dir: str) -> bool:
    """
    从任意 URL 下载封面（手动新增时使用）。
    文件命名为 {id}.jpg。
    """
    dest_path = os.path.join(dest_dir, f"{song_id}.jpg")
    os.makedirs(dest_dir, exist_ok=True)

    if os.path.exists(dest_path):
        logger.info(f"封面已存在，跳过下载：{dest_path}")
        return True

    try:
        resp = requests.get(url, timeout=config.REQUEST_TIMEOUT, stream=True)
        resp.raise_for_status()
        with open(dest_path, "wb") as f:
            for chunk in resp.iter_content(chunk_size=8192):
                f.write(chunk)
        logger.info(f"封面下载成功（自定义URL）：{dest_path}")
        return True
    except Exception as e:
        logger.error(f"封面下载失败（url={url}）：{e}")
        return False
