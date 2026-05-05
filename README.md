# Music Sync

自动监测 QQ 音乐歌单新增、半自动同步到服务器与手机的工具。

## 目录结构

```
music-sync/
├── main.py              # 启动入口
├── config.py            # 所有配置（修改这里）
├── state.json           # 程序运行状态（自动生成）
├── requirements.txt
├── core/
│   ├── monitor.py       # 定时轮询与比对
│   ├── notifier.py      # Webhook 通知
│   ├── downloader.py    # 封面下载
│   ├── processor.py     # 压缩、封面嵌入、metadata
│   ├── uploader.py      # WebDAV 上传
│   └── json_manager.py  # JSON 读写
└── web/
    ├── app.py           # Flask 应用
    ├── routes.py        # 所有路由
    └── templates/
        └── index.html   # 管理页面
```

## 安装

### 1. 系统依赖

```bash
# Debian/Ubuntu
sudo apt update
sudo apt install ffmpeg python3 python3-pip python3-venv
```

### 2. Python 依赖

```bash
cd music-sync
python3 -m venv venv
source venv/bin/activate
pip install -r requirements.txt
```

### 3. 修改配置

编辑 `config.py`，填写：

- `WEBDAV_USERNAME` / `WEBDAV_PASSWORD` — WebDAV 认证
- `WEB_BASE_URL` — 服务器公网地址（用于生成手机下载链接），如 `http://your-server-ip:5600`

其他配置按需调整（Webhook URL）。

## 启动

```bash
source venv/bin/activate
python main.py
```

管理页面：`http://your-server:5600`

### 后台运行（systemd）

```ini
# /etc/systemd/system/music-sync.service
[Unit]
Description=Music Sync
After=network.target

[Service]
WorkingDirectory=/path/to/music-sync
ExecStart=/path/to/music-sync/venv/bin/python main.py
Restart=always
RestartSec=10

[Install]
WantedBy=multi-user.target
```

```bash
sudo systemctl enable --now music-sync
sudo journalctl -u music-sync -f
```

## 使用流程

1. **自动检测**：程序每小时检测 QQ 音乐歌单，发现新增后：
   - 自动下载封面
   - 通过 Server 酱³ 发送通知
   - 在"待上传"页面显示待处理歌曲

2. **手动上传**：收到通知后，打开管理页面"待上传" Tab：
   - 点击对应歌曲的"上传音乐"按钮，上传解密后的 flac/ogg 文件
   - 点击"上传 LRC"按钮，上传歌词文件
   - 三样文件（cover 已自动下载）齐全后**自动触发**：
     - 压缩为 m4a（aac VBR≈4, 44100Hz）
     - 封面嵌入原始文件（供手机下载）
     - 上传 m4a + cover + lrc 到 WebDAV
     - 更新 db.json

3. **手机下载**：切换到"可下载" Tab，点击下载按钮获取：
   - 内嵌封面的原始文件（flac/ogg）
   - lrc 歌词
   - 下载完成后点"删除文件"清理本地临时文件

4. **手动新增**：在"待上传" Tab 顶部填写表单，上传音乐 + 封面 + lrc，提交后与自动流程相同。

## 文件命名规则

所有文件统一以 `{id}` 命名，无论原始文件名是什么：

| 文件 | 路径 |
|------|------|
| 封面 | `{id}.jpg` |
| 原始音乐（内嵌封面） | `{id}.flac` 或 `{id}.ogg` |
| 压缩音乐（服务器） | `{id}.m4a` |
| 歌词 | `{id}.lrc` |

## Sort 规则

- JSON 按 sort **降序**排列（sort 大的在上面）
- 最新收藏的歌 sort 最大，显示在最前
- 手动新增的歌插入到当前最大 sort + 1（排在最前面）
- 多首同时新增时，API 中越靠前（越新）的 sort 越大
