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

# 导入路由（注册蓝图）
from web.routes import bp
app.register_blueprint(bp)


# ─────────────────────────────────────────────
# 处理触发逻辑（在后台线程中执行，不阻塞 HTTP 响应）
# ─────────────────────────────────────────────

_processing_lock = threading.Lock()


def try_process_song(song_id: str) -> None:
    """
    检查指定 song_id 是否三样文件齐全，若齐全则在后台线程触发完整处理流程。
    此函数本身不阻塞，处理在独立线程中进行。
    """
    def _run():
        with _processing_lock:
            state = json_manager.load_state()
            item = json_manager.get_pending_by_id(state, song_id)
            if not item:
                logger.warning(f"try_process_song：找不到 pending 条目 {song_id}")
                return

            # 检查文件
            files = processor.check_files_complete(song_id, item.get("music_ext"))
            state = json_manager.update_pending_item(state, song_id, {"files": files})
            json_manager.save_state(state)

            if not processor.is_complete(files):
                logger.info(f"{item['name']}（{song_id}）文件未齐全，等待上传")
                return

            # 标记为处理中
            state = json_manager.update_pending_item(state, song_id, {"status": "processing"})
            json_manager.save_state(state)

            # 执行处理
            json_entry = processor.process_song(item)
            if json_entry is None:
                state = json_manager.update_pending_item(state, song_id, {"status": "error"})
                json_manager.save_state(state)
                notifier.send(
                    title=f"❌ 处理失败：{item['name']}",
                    desp=f"id: {song_id}\n请检查日志",
                    tags=config.WEBHOOK_TAGS,
                )
                return

            # 标记为上传中
            state = json_manager.update_pending_item(state, song_id, {"status": "uploading"})
            json_manager.save_state(state)

            # 上传
            success = uploader.upload_song(item, json_entry)
            if success:
                state = json_manager.update_pending_item(state, song_id, {"status": "done"})
                json_manager.save_state(state)
                logger.info(f"{item['name']}（{song_id}）全流程完成")
                notifier.send(
                    title=f"✅ 上传完成：{item['name']}",
                    desp=f"artist: {item['artist']}\nid: {song_id}",
                    tags=config.WEBHOOK_TAGS,
                    short=f"{item['name']} 已发布",
                )
            else:
                state = json_manager.update_pending_item(state, song_id, {"status": "upload_failed"})
                json_manager.save_state(state)
                notifier.send(
                    title=f"❌ 上传失败：{item['name']}",
                    desp=f"id: {song_id}\n请检查 WebDAV 连接与日志",
                    tags=config.WEBHOOK_TAGS,
                )

    t = threading.Thread(target=_run, daemon=True)
    t.start()
