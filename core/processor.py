"""
core/processor.py
音频处理核心：压缩 m4a、嵌入封面、读取 metadata、构建 JSON 条目。
三样文件齐全后由此模块处理，处理完移至 ready 目录。
"""

import json
import logging
import os
import shutil
import subprocess

from mutagen.mp4 import MP4, MP4Cover
from mutagen.flac import FLAC
from mutagen.oggvorbis import OggVorbis
from mutagen.id3 import ID3, APIC
import mutagen

import config
from core import json_manager

logger = logging.getLogger(__name__)

# 支持嵌入封面的原始格式
SUPPORTED_MUSIC_EXTS = {"flac", "ogg", "mp3", "m4a", "aac"}


# ─────────────────────────────────────────────
# 文件路径工具
# ─────────────────────────────────────────────

def pending_dir(song_id: str) -> str:
    return os.path.join(config.PENDING_DIR, song_id)

def ready_dir(song_id: str) -> str:
    return os.path.join(config.READY_DIR, song_id)

def cover_path(base_dir: str, song_id: str) -> str:
    return os.path.join(base_dir, f"{song_id}.jpg")

def music_path(base_dir: str, song_id: str, ext: str) -> str:
    return os.path.join(base_dir, f"{song_id}.{ext}")

def lrc_server_path(base_dir: str, song_id: str) -> str:
    return os.path.join(base_dir, "server", f"{song_id}.lrc")

def lrc_phone_path(base_dir: str, song_id: str) -> str:
    return os.path.join(base_dir, "phone", f"{song_id}.lrc")

def m4a_path(base_dir: str, song_id: str) -> str:
    return os.path.join(base_dir, f"{song_id}.m4a")


# ─────────────────────────────────────────────
# 文件完整性检查
# ─────────────────────────────────────────────

def check_files_complete(song_id: str, music_ext: str | None) -> dict:
    """
    检查 pending/{id}/ 下四样文件是否齐全。
    返回 {"cover": bool, "music": bool, "lrc_server": bool, "lrc_phone": bool}
    """
    base = pending_dir(song_id)
    result = {
        "cover":      os.path.exists(cover_path(base, song_id)),
        "lrc_server": os.path.exists(lrc_server_path(base, song_id)),
        "lrc_phone":  os.path.exists(lrc_phone_path(base, song_id)),
        "music":      False,
    }
    if music_ext:
        result["music"] = os.path.exists(music_path(base, song_id, music_ext))
    return result


def is_complete(files: dict) -> bool:
    return all(files.values())


# ─────────────────────────────────────────────
# 压缩为 m4a（ffmpeg 内置 aac）
# ─────────────────────────────────────────────

def compress_to_m4a(src_path: str, dst_path: str) -> bool:
    """
    使用 ffmpeg 内置 aac 编码器将音频压缩为 m4a。
    格式: AAC, VBR 近似 4（-q:a 1.4），采样率 44100 Hz。
    成功返回 True，失败返回 False。
    """
    cmd = [
        config.FFMPEG_BIN,
        "-y",                        # 覆盖输出
        "-i", src_path,
        "-vn",                       # 不处理视频流
        "-c:a", "aac",
        "-q:a", str(config.FFMPEG_AAC_QUALITY),
        "-ar", str(config.FFMPEG_SAMPLE_RATE),
        dst_path,
    ]
    logger.info(f"压缩 m4a：{' '.join(cmd)}")
    try:
        result = subprocess.run(
            cmd,
            stdout=subprocess.PIPE,
            stderr=subprocess.PIPE,
            timeout=600,
        )
        if result.returncode != 0:
            logger.error(f"ffmpeg 失败：{result.stderr.decode(errors='replace')}")
            return False
        logger.info(f"m4a 压缩成功：{dst_path}")
        return True
    except subprocess.TimeoutExpired:
        logger.error("ffmpeg 超时")
        return False
    except Exception as e:
        logger.error(f"ffmpeg 异常：{e}")
        return False


# ─────────────────────────────────────────────
# 封面嵌入（原始文件，供手机下载）
# ─────────────────────────────────────────────

def embed_cover_to_file(music_file: str, cover_file: str, ext: str) -> bool:
    """
    将 cover.jpg 嵌入原始音乐文件（in-place 修改）。
    支持 flac / ogg / mp3 / m4a。
    成功返回 True，失败返回 False。
    """
    try:
        with open(cover_file, "rb") as f:
            cover_data = f.read()

        ext = ext.lower()

        if ext == "flac":
            from mutagen.flac import Picture
            audio = FLAC(music_file)
            pic = Picture()
            pic.type = 3  # Cover (front)
            pic.mime = "image/jpeg"
            pic.data = cover_data
            audio.clear_pictures()
            audio.add_picture(pic)
            audio.save()

        elif ext == "ogg":
            import base64
            from mutagen.flac import Picture
            audio = OggVorbis(music_file)
            pic = Picture()
            pic.type = 3
            pic.mime = "image/jpeg"
            pic.data = cover_data
            encoded = base64.b64encode(pic.write()).decode("ascii")
            audio["metadata_block_picture"] = [encoded]
            audio.save()

        elif ext == "mp3":
            audio = ID3(music_file)
            audio.delall("APIC")
            audio.add(APIC(
                encoding=3,
                mime="image/jpeg",
                type=3,
                desc="Cover",
                data=cover_data,
            ))
            audio.save()

        elif ext in ("m4a", "aac"):
            audio = MP4(music_file)
            audio["covr"] = [MP4Cover(cover_data, imageformat=MP4Cover.FORMAT_JPEG)]
            audio.save()

        else:
            logger.warning(f"不支持嵌入封面的格式：{ext}")
            return False

        logger.info(f"封面嵌入成功：{music_file}")
        return True

    except Exception as e:
        logger.error(f"封面嵌入失败（{music_file}）：{e}")
        return False


# ─────────────────────────────────────────────
# 读取 m4a metadata
# ─────────────────────────────────────────────

def read_m4a_metadata(m4a_file: str) -> dict:
    """
    用 ffprobe 读取 m4a 文件的全部 metadata。
    name / artist / album 均从文件 tag 读取（ffmpeg 压缩时已从原始文件复制）。
    tag 不存在时回落为空字符串。
    返回符合 JSON schema 的 metadata dict。
    """
    meta = {
        "name":            "",
        "artist":          "",
        "album":           "",
        "filesize":        0,
        "containerformat": "MPEG-4",
        "codec":           "AAC",
        "channel":         2,
        "duration":        0.0,
        "samplingrate":    config.FFMPEG_SAMPLE_RATE,
        "bitrate":         0,
    }

    # 文件大小
    try:
        meta["filesize"] = os.path.getsize(m4a_file)
    except Exception:
        pass

    # 用 ffprobe 读取流信息与 tag
    cmd = [
        "ffprobe", "-v", "quiet",
        "-print_format", "json",
        "-show_streams", "-show_format",
        m4a_file,
    ]
    try:
        result = subprocess.run(cmd, capture_output=True, timeout=30)
        if result.returncode == 0:
            info = json.loads(result.stdout)
            fmt     = info.get("format", {})
            streams = info.get("streams", [])
            # ffprobe tag 键名可能大写或小写，两者都取
            tags = fmt.get("tags", {})
            tags_lower = {k.lower(): v for k, v in tags.items()}

            # name / artist / album 全部来自 tag
            meta["name"]   = tags_lower.get("title",  "")
            meta["artist"] = tags_lower.get("artist", "")
            meta["album"]  = tags_lower.get("album",  "")

            # duration（秒，保留三位小数）
            try:
                meta["duration"] = round(float(fmt.get("duration", 0)), 3)
            except Exception:
                pass

            # bitrate（bps）
            try:
                meta["bitrate"] = int(fmt.get("bit_rate", 0))
            except Exception:
                pass

            # channel / sample_rate 从 audio stream 读取
            for stream in streams:
                if stream.get("codec_type") == "audio":
                    meta["channel"]      = stream.get("channels", 2)
                    meta["samplingrate"] = int(stream.get("sample_rate", config.FFMPEG_SAMPLE_RATE))
                    break

    except Exception as e:
        logger.warning(f"ffprobe 读取失败，使用默认值：{e}")

    return meta


# ─────────────────────────────────────────────
# 构建 JSON 条目
# ─────────────────────────────────────────────

def build_json_entry(pending_item: dict, metadata: dict) -> dict:
    """
    根据 pending_item 和 metadata 构建最终写入 db.json 的条目。
    """
    return {
        "name":        pending_item["name"],
        "artist":      pending_item["artist"],
        "type":        "m4a",
        "source":      pending_item["source"],
        "id":          pending_item["id"],
        "coversource": pending_item["coversource"],
        "coverid":     pending_item.get("coverid", ""),
        "sort":        str(pending_item["sort"]),   # JSON 中 sort 为字符串（与示例一致）
        "metadata":    [metadata],
    }


# ─────────────────────────────────────────────
# 主处理流程
# ─────────────────────────────────────────────

def process_song(pending_item: dict) -> dict | None:
    """
    对一首歌执行完整处理流程：
    1. 检查 pending 目录四样文件是否齐全（cover / music / lrc_server / lrc_phone）
    2. 压缩 m4a
    3. 封面嵌入原始文件（供手机下载）
    4. 读取 metadata
    5. 将所有文件复制至 ready/{id}/
    6. 构建并返回 JSON 条目 dict（None 表示处理失败）

    ready 目录结构：
      ready/{id}/{id}.jpg
      ready/{id}/{id}.{music_ext}   ← 内嵌封面的原始文件
      ready/{id}/{id}.m4a
      ready/{id}/server/{id}.lrc   ← 上传服务器用
      ready/{id}/phone/{id}.lrc    ← 手机下载用

    调用方负责写入 db.json 和 state.json。
    """
    song_id   = pending_item["id"]
    name      = pending_item["name"]
    music_ext = pending_item.get("music_ext")

    p_dir = pending_dir(song_id)
    r_dir = ready_dir(song_id)
    os.makedirs(os.path.join(r_dir, "server"), exist_ok=True)
    os.makedirs(os.path.join(r_dir, "phone"),  exist_ok=True)

    src_cover      = cover_path(p_dir, song_id)
    src_music      = music_path(p_dir, song_id, music_ext) if music_ext else None
    src_lrc_server = lrc_server_path(p_dir, song_id)
    src_lrc_phone  = lrc_phone_path(p_dir, song_id)

    dst_cover      = cover_path(r_dir, song_id)
    dst_music      = music_path(r_dir, song_id, music_ext) if music_ext else None
    dst_m4a        = m4a_path(r_dir, song_id)
    dst_lrc_server = lrc_server_path(r_dir, song_id)
    dst_lrc_phone  = lrc_phone_path(r_dir, song_id)

    # ── 1. 检查文件完整性 ──
    files = check_files_complete(song_id, music_ext)
    if not is_complete(files):
        logger.warning(f"{name}（{song_id}）文件不齐全：{files}")
        return None

    # ── 2. 复制 cover 与两份 lrc 到 ready ──
    shutil.copy2(src_cover,      dst_cover)
    shutil.copy2(src_lrc_server, dst_lrc_server)
    shutil.copy2(src_lrc_phone,  dst_lrc_phone)

    # ── 3. 复制原始音乐到 ready，然后嵌入封面 ──
    shutil.copy2(src_music, dst_music)
    if not embed_cover_to_file(dst_music, dst_cover, music_ext):
        logger.error(f"{name}（{song_id}）封面嵌入失败，中止处理")
        return None

    # ── 4. 压缩为 m4a ──
    if not compress_to_m4a(src_music, dst_m4a):
        logger.error(f"{name}（{song_id}）m4a 压缩失败，中止处理")
        return None

    # ── 5. 读取 metadata（name/artist/album 全部从 m4a tag 读取）──
    metadata = read_m4a_metadata(dst_m4a)

    # ── 6. 构建 JSON 条目 ──
    entry = build_json_entry(pending_item, metadata)
    logger.info(f"{name}（{song_id}）处理完成，已移至 ready 目录")

    return entry
