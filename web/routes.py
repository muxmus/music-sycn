"""
web/routes.py
所有 HTTP 路由：管理页面、文件上传、下载、删除、手动新增。
"""

import logging
import os
import shutil

from flask import (
    Blueprint, jsonify, render_template,
    request, send_file, abort
)

import config
from core import json_manager, downloader, processor

logger = logging.getLogger(__name__)

bp = Blueprint("main", __name__)

ALLOWED_MUSIC_EXTS = {"flac", "ogg", "mp3", "m4a", "aac"}


# ─────────────────────────────────────────────
# 工具函数
# ─────────────────────────────────────────────

def _ext(filename: str) -> str:
    return filename.rsplit(".", 1)[-1].lower() if "." in filename else ""


def _save_upload(file_obj, dest_path: str) -> None:
    """将上传的文件保存到指定路径，目录不存在则创建"""
    os.makedirs(os.path.dirname(dest_path), exist_ok=True)
    file_obj.save(dest_path)


# ─────────────────────────────────────────────
# 主页（单页应用入口）
# ─────────────────────────────────────────────

@bp.route("/")
def index():
    return render_template("index.html")


# ─────────────────────────────────────────────
# API：已构建音乐列表（JSON 中的数据）
# ─────────────────────────────────────────────

@bp.route("/api/library")
def api_library():
    try:
        db = json_manager.fetch_db()
        music = json_manager.get_music_list(db)  # 按 sort 降序
        return jsonify({"ok": True, "data": music})
    except Exception as e:
        logger.error(f"/api/library 失败：{e}")
        return jsonify({"ok": False, "error": str(e)}), 500


# ─────────────────────────────────────────────
# API：待上传队列（pending 列表）
# ─────────────────────────────────────────────

@bp.route("/api/pending")
def api_pending():
    state = json_manager.load_state()
    changed = False

    for item in state.get("pending", []):
        if item.get("status") in ("done",):
            continue
        # 用磁盘实际情况修正 files 状态
        actual = processor.check_files_complete(item["id"], item.get("music_ext"))
        if actual != item.get("files"):
            item["files"] = actual
            changed = True

    if changed:
        json_manager.save_state(state)

    items = sorted(state.get("pending", []), key=lambda x: int(x.get("sort", 0)), reverse=True)
    return jsonify({"ok": True, "data": items})


# ─────────────────────────────────────────────
# API：上传音乐文件（手动）
# ─────────────────────────────────────────────

@bp.route("/api/pending/<song_id>/upload/music", methods=["POST"])
def upload_music(song_id: str):
    """
    接收手动上传的音乐原始文件。
    文件统一重命名为 {song_id}.{ext}，存入 pending/{song_id}/。
    上传后自动检查是否三样齐全，齐全则触发处理。
    """
    from web.app import try_process_song

    state = json_manager.load_state()
    item = json_manager.get_pending_by_id(state, song_id)
    if not item:
        return jsonify({"ok": False, "error": "找不到该歌曲"}), 404

    if "file" not in request.files:
        return jsonify({"ok": False, "error": "未收到文件"}), 400

    file = request.files["file"]
    ext = _ext(file.filename)
    if ext not in ALLOWED_MUSIC_EXTS:
        return jsonify({"ok": False, "error": f"不支持的格式：{ext}"}), 400

    dest = os.path.join(config.PENDING_DIR, song_id, f"{song_id}.{ext}")
    _save_upload(file, dest)

    # 更新 music_ext 与 files 状态
    state = json_manager.update_pending_item(state, song_id, {
        "music_ext": ext,
        "files": {**item.get("files", {}), "music": True},
    })
    json_manager.save_state(state)

    logger.info(f"音乐文件上传：{song_id}.{ext}")
    try_process_song(song_id)
    return jsonify({"ok": True, "message": f"上传成功，正在检查是否可处理"})


# ─────────────────────────────────────────────
# API：上传 lrc 歌词文件（服务器版）
# ─────────────────────────────────────────────

@bp.route("/api/pending/<song_id>/upload/lrc_server", methods=["POST"])
def upload_lrc_server(song_id: str):
    from web.app import try_process_song

    state = json_manager.load_state()
    item = json_manager.get_pending_by_id(state, song_id)
    if not item:
        return jsonify({"ok": False, "error": "找不到该歌曲"}), 404

    if "file" not in request.files:
        return jsonify({"ok": False, "error": "未收到文件"}), 400

    file = request.files["file"]
    dest_dir = os.path.join(config.PENDING_DIR, song_id, "server")
    os.makedirs(dest_dir, exist_ok=True)
    file.save(os.path.join(dest_dir, f"{song_id}.lrc"))

    state = json_manager.update_pending_item(state, song_id, {
        "files": {**item.get("files", {}), "lrc_server": True},
    })
    json_manager.save_state(state)

    logger.info(f"server lrc 上传：{song_id}.lrc")
    try_process_song(song_id)
    return jsonify({"ok": True, "message": "上传成功"})


# ─────────────────────────────────────────────
# API：上传 lrc 歌词文件（手机版）
# ─────────────────────────────────────────────

@bp.route("/api/pending/<song_id>/upload/lrc_phone", methods=["POST"])
def upload_lrc_phone(song_id: str):
    from web.app import try_process_song

    state = json_manager.load_state()
    item = json_manager.get_pending_by_id(state, song_id)
    if not item:
        return jsonify({"ok": False, "error": "找不到该歌曲"}), 404

    if "file" not in request.files:
        return jsonify({"ok": False, "error": "未收到文件"}), 400

    file = request.files["file"]
    dest_dir = os.path.join(config.PENDING_DIR, song_id, "phone")
    os.makedirs(dest_dir, exist_ok=True)
    file.save(os.path.join(dest_dir, f"{song_id}.lrc"))

    state = json_manager.update_pending_item(state, song_id, {
        "files": {**item.get("files", {}), "lrc_phone": True},
    })
    json_manager.save_state(state)

    logger.info(f"phone lrc 上传：{song_id}.lrc")
    try_process_song(song_id)
    return jsonify({"ok": True, "message": "上传成功"})


# ─────────────────────────────────────────────
# API：上传封面（手动新增时）
# ─────────────────────────────────────────────

@bp.route("/api/pending/<song_id>/upload/cover", methods=["POST"])
def upload_cover(song_id: str):
    from web.app import try_process_song

    state = json_manager.load_state()
    item = json_manager.get_pending_by_id(state, song_id)
    if not item:
        return jsonify({"ok": False, "error": "找不到该歌曲"}), 404

    if "file" not in request.files:
        return jsonify({"ok": False, "error": "未收到文件"}), 400

    file = request.files["file"]
    dest = os.path.join(config.PENDING_DIR, song_id, f"{song_id}.jpg")
    _save_upload(file, dest)

    state = json_manager.update_pending_item(state, song_id, {
        "files": {**item.get("files", {}), "cover": True},
    })
    json_manager.save_state(state)

    logger.info(f"封面文件上传：{song_id}.jpg")
    try_process_song(song_id)
    return jsonify({"ok": True, "message": "上传成功"})


# ─────────────────────────────────────────────
# API：手动新增非 QQ 音乐歌曲
# ─────────────────────────────────────────────

@bp.route("/api/manual-add", methods=["POST"])
def manual_add():
    """
    接收表单数据（JSON）与三个文件（multipart）。
    表单字段：name, artist, source, id, coversource, coverid
    文件字段：music, cover, lrc
    """
    from web.app import try_process_song

    # 解析字段
    required_fields = ["name", "artist", "source", "id", "coversource"]
    data = {}
    for field in required_fields:
        val = request.form.get(field, "").strip()
        if not val:
            return jsonify({"ok": False, "error": f"缺少字段：{field}"}), 400
        data[field] = val

    data["coverid"] = request.form.get("coverid", "").strip()
    song_id = data["id"]

    # 计算 sort（手动新增排在 pending 队列后面，即最新最大 sort 基础上 +1）
    state = json_manager.load_state()
    existing = json_manager.get_pending_by_id(state, song_id)
    if existing:
        return jsonify({"ok": False, "error": "该 id 已在队列中"}), 409

    try:
        db = json_manager.fetch_db()
        max_sort = json_manager.get_max_sort(db)
    except Exception:
        max_sort = 0

    pending_sorts = [int(i.get("sort", 0)) for i in state.get("pending", [])]
    if pending_sorts:
        max_sort = max(max_sort, max(pending_sorts))

    assigned_sort = max_sort + 1

    # 保存上传文件
    dest_dir = os.path.join(config.PENDING_DIR, song_id)
    os.makedirs(dest_dir, exist_ok=True)

    files_status = {"cover": False, "music": False, "lrc_server": False, "lrc_phone": False}
    music_ext = None

    if "music" in request.files:
        f = request.files["music"]
        ext = _ext(f.filename)
        if ext in ALLOWED_MUSIC_EXTS:
            f.save(os.path.join(dest_dir, f"{song_id}.{ext}"))
            files_status["music"] = True
            music_ext = ext

    if "cover" in request.files:
        f = request.files["cover"]
        f.save(os.path.join(dest_dir, f"{song_id}.jpg"))
        files_status["cover"] = True

    if "lrc_server" in request.files:
        f = request.files["lrc_server"]
        server_dir = os.path.join(dest_dir, "server")
        os.makedirs(server_dir, exist_ok=True)
        f.save(os.path.join(server_dir, f"{song_id}.lrc"))
        files_status["lrc_server"] = True

    if "lrc_phone" in request.files:
        f = request.files["lrc_phone"]
        phone_dir = os.path.join(dest_dir, "phone")
        os.makedirs(phone_dir, exist_ok=True)
        f.save(os.path.join(phone_dir, f"{song_id}.lrc"))
        files_status["lrc_phone"] = True

    # 写入 pending
    new_item = {
        "id":          song_id,
        "name":        data["name"],
        "artist":      data["artist"],
        "source":      data["source"],
        "coversource": data["coversource"],
        "coverid":     data["coverid"],
        "sort":        assigned_sort,
        "api_order":   -1,
        "status":      "waiting_upload",
        "files":       files_status,
        "music_ext":   music_ext,
        "manual":      True,
    }
    state = json_manager.add_pending_items(state, [new_item])
    json_manager.save_state(state)

    logger.info(f"手动新增：{data['name']}（{song_id}），sort={assigned_sort}")

    # 若三样齐全直接触发处理
    if all(files_status.values()):
        try_process_song(song_id)

    return jsonify({"ok": True, "message": "新增成功", "sort": assigned_sort})


# ─────────────────────────────────────────────
# 封面缩略图（pending 目录，供网页预览）
# ─────────────────────────────────────────────

@bp.route("/cover_thumb/<song_id>")
def cover_thumb(song_id: str):
    path = os.path.join(config.PENDING_DIR, song_id, f"{song_id}.jpg")
    if not os.path.exists(path):
        abort(404)
    return send_file(path, mimetype="image/jpeg")


# ─────────────────────────────────────────────
# API：可下载文件列表（ready 目录）
# ─────────────────────────────────────────────

@bp.route("/api/downloads")
def api_downloads():
    """
    列出 ready 目录中所有已处理完成、供手机下载的文件。
    返回每首歌的下载 URL（内嵌封面的原始文件 + lrc）。
    """
    result = []
    if not os.path.exists(config.READY_DIR):
        return jsonify({"ok": True, "data": []})

    # 同时读取 state 以获取歌曲名等信息
    state = json_manager.load_state()
    pending_map = {i["id"]: i for i in state.get("pending", [])}

    for song_id in os.listdir(config.READY_DIR):
        song_dir = os.path.join(config.READY_DIR, song_id)
        if not os.path.isdir(song_dir):
            continue

        item = pending_map.get(song_id, {})
        files = {}
        for fname in os.listdir(song_dir):
            ext = _ext(fname)
            if ext in ALLOWED_MUSIC_EXTS and ext != "m4a":
                files["music_url"] = f"{config.WEB_BASE_URL}/download/{song_id}/music"
                files["music_ext"] = ext
            elif ext == "jpg":
                files["cover_url"] = f"{config.WEB_BASE_URL}/download/{song_id}/cover"

        # phone lrc 在子目录
        phone_lrc = os.path.join(song_dir, "phone", f"{song_id}.lrc")
        if os.path.exists(phone_lrc):
            files["lrc_url"] = f"{config.WEB_BASE_URL}/download/{song_id}/lrc_phone"

        result.append({
            "id":     song_id,
            "name":   item.get("name", song_id),
            "artist": item.get("artist", ""),
            "sort":   item.get("sort", 0),
            **files,
        })

    result.sort(key=lambda x: x.get("sort", 0), reverse=True)
    return jsonify({"ok": True, "data": result})


# ─────────────────────────────────────────────
# 文件下载端点
# ─────────────────────────────────────────────

def _find_file_in_ready(song_id: str, file_type: str):
    """
    在 ready/{song_id}/ 中找到对应类型的文件并返回路径。
    file_type: "music" | "lrc_phone" | "cover"
    """
    song_dir = os.path.join(config.READY_DIR, song_id)
    if not os.path.isdir(song_dir):
        return None

    if file_type == "music":
        for fname in os.listdir(song_dir):
            ext = _ext(fname)
            if ext in ALLOWED_MUSIC_EXTS and ext != "m4a":
                return os.path.join(song_dir, fname)

    elif file_type == "lrc_phone":
        path = os.path.join(song_dir, "phone", f"{song_id}.lrc")
        return path if os.path.exists(path) else None

    elif file_type == "cover":
        path = os.path.join(song_dir, f"{song_id}.jpg")
        return path if os.path.exists(path) else None

    return None


@bp.route("/download/<song_id>/<file_type>")
def download_file(song_id: str, file_type: str):
    """供手机下载：内嵌封面的原始音乐文件 / phone lrc / cover"""
    if file_type not in ("music", "lrc_phone", "cover"):
        abort(400)

    path = _find_file_in_ready(song_id, file_type)
    if not path:
        abort(404)

    # phone lrc 下载时文件名统一为 {id}.lrc
    download_name = f"{song_id}.lrc" if file_type == "lrc_phone" else os.path.basename(path)
    return send_file(path, as_attachment=True, download_name=download_name)


# ─────────────────────────────────────────────
# API：删除 ready 目录中的文件（手动清理）
# ─────────────────────────────────────────────

@bp.route("/api/downloads/<song_id>/delete", methods=["DELETE"])
def delete_download(song_id: str):
    """
    删除 ready/{song_id}/ 目录（手机下载完毕后手动清理）。
    同时将 state 中对应条目从 pending 移除。
    """
    song_dir = os.path.join(config.READY_DIR, song_id)
    if os.path.exists(song_dir):
        shutil.rmtree(song_dir)
        logger.info(f"已删除 ready/{song_id}")

    # 同时清理 pending 目录
    pending_song_dir = os.path.join(config.PENDING_DIR, song_id)
    if os.path.exists(pending_song_dir):
        shutil.rmtree(pending_song_dir)

    state = json_manager.load_state()
    state = json_manager.remove_pending_item(state, song_id)
    json_manager.save_state(state)

    return jsonify({"ok": True, "message": f"已删除 {song_id}"})


# ─────────────────────────────────────────────
# API：重试失败的处理
# ─────────────────────────────────────────────

@bp.route("/api/pending/<song_id>/retry", methods=["POST"])
def retry_song(song_id: str):
    from web.app import try_process_song

    state = json_manager.load_state()
    item = json_manager.get_pending_by_id(state, song_id)
    if not item:
        return jsonify({"ok": False, "error": "找不到该歌曲"}), 404

    state = json_manager.update_pending_item(state, song_id, {"status": "waiting_upload"})
    json_manager.save_state(state)

    try_process_song(song_id)
    return jsonify({"ok": True, "message": "已重新触发处理"})
