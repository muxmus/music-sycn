"""
config.py - 所有配置的唯一入口
修改此文件来自定义程序行为，其他模块不得硬编码配置值
"""

import os

# ─────────────────────────────────────────────
# 路径配置
# ─────────────────────────────────────────────

# 项目根目录（自动解析为 config.py 所在目录）
BASE_DIR = os.path.dirname(os.path.abspath(__file__))

# 程序内部状态文件（记录 pending 队列、每首歌的处理状态）
STATE_FILE = os.path.join(BASE_DIR, "state.json")

# 工作目录：存放运行时临时/中间文件
WORKSPACE_DIR = os.path.join(BASE_DIR, "workspace")

# workspace 子目录
PENDING_DIR = os.path.join(WORKSPACE_DIR, "pending")   # 等待手动上传音乐+lrc
READY_DIR   = os.path.join(WORKSPACE_DIR, "ready")     # 三样齐全，已处理完毕，供手机下载
DONE_DIR    = os.path.join(WORKSPACE_DIR, "done")      # 已上传服务器，可手动清理

# ─────────────────────────────────────────────
# 外部 API
# ─────────────────────────────────────────────

# 本地已下载音乐的基准 JSON（线上版本，用于比对）
LOCAL_JSON_API = "https://api.muxmus.com/music"

# QQ 音乐歌单 API
QQ_PLAYLIST_API = "https://api.injahow.cn/meting/?server=tencent&type=playlist&id=860721878"

# QQ 音乐封面高清地址模板（{pic_id} 替换为实际 ID）
QQ_COVER_URL_TEMPLATE = "https://y.gtimg.cn/music/photo_new/T002R1500x1500M000{pic_id}.jpg"

# ─────────────────────────────────────────────
# WebDAV 配置
# ─────────────────────────────────────────────

WEBDAV_URL      = ""
WEBDAV_USERNAME = ""           # ← 替换
WEBDAV_PASSWORD = ""           # ← 替换

# WebDAV 上的 JSON 文件路径（相对于 WEBDAV_URL）
WEBDAV_JSON_PATH = ""

# WebDAV 上音乐文件根目录（末尾不含斜杠）
# 实际上传路径为 WEBDAV_MUSIC_ROOT/{source}/{id}.{ext}
WEBDAV_MUSIC_ROOT = ""

# ─────────────────────────────────────────────
# Webhook（Server 酱³）
# ─────────────────────────────────────────────

WEBHOOK_URL = ""

# 通知标签（Server 酱³ tags 字段）
WEBHOOK_TAGS = "音乐同步"

# ─────────────────────────────────────────────
# 轮询配置
# ─────────────────────────────────────────────

# 检测 QQ 音乐歌单的间隔（秒）
POLL_INTERVAL_SECONDS = 3600   # 1 小时

# ─────────────────────────────────────────────
# ffmpeg 压缩配置
# ─────────────────────────────────────────────

# ffmpeg 可执行文件路径（若在 PATH 中直接写 "ffmpeg"）
FFMPEG_BIN = "ffmpeg"

# 输出采样率
FFMPEG_SAMPLE_RATE = 44100

# 方案 A：libfdk_aac 编码器
# fdk_aac VBR 质量（1-5，4 即原始需求 VBR 4）
FFMPEG_FDK_VBR = 4

# 方案 B：内置 aac 编码器
# aac 编码质量（-q:a，近似 FDK VBR 4；范围 0.1-2，值越小质量越高）
FFMPEG_AAC_QUALITY = 1.4

# ─────────────────────────────────────────────
# Web 管理页面
# ─────────────────────────────────────────────

WEB_HOST = "0.0.0.0"
WEB_PORT = 5600

# 供外部访问的基础 URL（用于生成手机下载链接，末尾不含斜杠）
# 如果部署在公网服务器上，替换为实际域名或 IP
WEB_BASE_URL = ""

# ─────────────────────────────────────────────
# HTTP 请求超时（秒）
# ─────────────────────────────────────────────

REQUEST_TIMEOUT = 30

# ─────────────────────────────────────────────
# 初始化：确保工作目录存在
# ─────────────────────────────────────────────

def init_dirs():
    """启动时调用，确保所有工作目录存在"""
    for d in [WORKSPACE_DIR, PENDING_DIR, READY_DIR, DONE_DIR]:
        os.makedirs(d, exist_ok=True)
