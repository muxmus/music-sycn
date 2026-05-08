"""
web/app.py
Flask 应用初始化 + 文件上传后触发处理的核心逻辑。
"""

import logging
import os
import threading

from flask import Flask

import config
from core import json_manager, processor, uploader, notifier

logger = logging.getLogger(__name__)

app = Flask(__name__, template_folder="templates")
app.config["MAX_CONTENT_LENGTH"] = 500 * 1024 * 1024  # 500 MB 上传限制

from web.routes import bp
app.register_blueprint(bp)


# ─────────────────────────────────────────────
# 批量完成通知
# ─────────────────────────────────────────────

_completion_lock   = threading.Lock()
_completion_buffer = []   # 本批次完成的 pending_item 列表
_notify_timer      = None
_NOTIFY_DELAY      = 60   # 秒：最后一首完成后等待多久发通知

def _send_batch_notification():
    """定时器触发：把缓冲区里所有完成的歌一次性发出去"""
    global _notify_timer, _completion_buffer
    with _completion_lock:
        if not _completion_buffer:
            return
        items = list(_completion_buffer)
        _completion_buffer.clear()
        _notify_timer = None

    if len(items) == 1:
        item = items[0]
        notifier.send(
            title=f"✅ 上传完成：{item['name']}",
            desp=f"**{item['artist']}**\nid: `{item['id']}`",
            tags=config.WEBHOOK_TAGS,
            short=f"{item['name']} 已发布",
        )
    else:
        song_list = "\n".join(f"- **{i['name']}** — {i['artist']}" for i in items)
        notifier.send(
            title=f"✅ 批量上传完成，共 {len(items)} 首",
            desp=f"已发布：\n\n{song_list}",
            tags=config.WEBHOOK_TAGS,
            short=f"{items[0]['name']} 等 {len(items)} 首已发布",
        )


def _queue_completion(pending_item: dict):
    """将一首完成的歌加入通知缓冲区，重置定时器"""
    global _notify_timer, _completion_buffer
    with _completion_lock:
        _completion_buffer.append(pending_item)
        if _notify_timer is not None:
            _notify_timer.cancel()
        _notify_timer = threading.Timer(_NOTIFY_DELAY, _send_batch_notification)
        _notify_timer.daemon = True
        _notify_timer.start()


# ─────────────────────────────────────────────
# 处理触发逻辑
# ─────────────────────────────────────────────

_processing_lock = threading.Lock()


def try_process_song(song_id: str) -> None:
    """
    检查指定 song_id 是否四样文件齐全，若齐全则在后台线程触发完整处理流程。
    """
    def _run():
        with _processing_lock:
            state = json_manager.load_state()
            item = json_manager.get_pending_by_id(state, song_id)
            if not item:
                logger.warning(f"try_process_song：找不到 pending 条目 {song_id}")
                return

            files = processor.check_files_complete(song_id, item.get("music_ext"))
            state = json_manager.update_pending_item(state, song_id, {"files": files})
            json_manager.save_state(state)

            if not processor.is_complete(files):
                logger.info(f"{item['name']}（{song_id}）文件未齐全，等待上传")
                return

            state = json_manager.update_pending_item(state, song_id, {"status": "processing"})
            json_manager.save_state(state)

            json_entry = processor.process_song(item)
            if json_entry is None:
                state = json_manager.update_pending_item(state, song_id, {"status": "error"})
                json_manager.save_state(state)
                notifier.send(
                    title=f"❌ 处理失败：{item['name']}",
                    desp=f"id: `{song_id}`\n请检查日志",
                    tags=config.WEBHOOK_TAGS,
                )
                return

            state = json_manager.update_pending_item(state, song_id, {"status": "uploading"})
            json_manager.save_state(state)

            success = uploader.upload_song(item, json_entry)
            if success:
                state = json_manager.update_pending_item(state, song_id, {"status": "done"})
                json_manager.save_state(state)
                logger.info(f"{item['name']}（{song_id}）全流程完成")
                _queue_completion(item)   # 加入批量通知缓冲区
            else:
                state = json_manager.update_pending_item(state, song_id, {"status": "upload_failed"})
                json_manager.save_state(state)
                notifier.send(
                    title=f"❌ 上传失败：{item['name']}",
                    desp=f"id: `{song_id}`\n请检查 WebDAV 连接与日志",
                    tags=config.WEBHOOK_TAGS,
                )

    t = threading.Thread(target=_run, daemon=True)
    t.start()
