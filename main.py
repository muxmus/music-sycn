"""
main.py
程序启动入口：初始化目录、启动定时任务、启动 Web 服务。
"""

import logging
import sys

from apscheduler.schedulers.background import BackgroundScheduler

import config
from core.monitor import run_check
from web.app import app

# ─────────────────────────────────────────────
# 日志配置
# ─────────────────────────────────────────────

logging.basicConfig(
    level=logging.INFO,
    format="%(asctime)s [%(levelname)s] %(name)s: %(message)s",
    handlers=[
        logging.StreamHandler(sys.stdout),
        logging.FileHandler("music_sync.log", encoding="utf-8"),
    ],
)
logger = logging.getLogger(__name__)


# ─────────────────────────────────────────────
# 主入口
# ─────────────────────────────────────────────

def main():
    logger.info("=== Music Sync 启动 ===")

    # 1. 初始化工作目录
    config.init_dirs()
    logger.info(f"工作目录：{config.WORKSPACE_DIR}")

    # 2. 启动定时轮询任务
    scheduler = BackgroundScheduler(timezone="Asia/Shanghai")
    scheduler.add_job(
        run_check,
        trigger="interval",
        seconds=config.POLL_INTERVAL_SECONDS,
        id="monitor",
        replace_existing=True,
        max_instances=1,       # 避免上次未完成时重复触发
    )
    scheduler.start()
    logger.info(f"定时任务已启动，每 {config.POLL_INTERVAL_SECONDS // 60} 分钟检测一次")

    # 3. 启动时立即执行一次检测（可注释掉）
    logger.info("执行启动时首次检测…")
    run_check()

    # 4. 启动 Flask Web 服务
    logger.info(f"Web 管理页面：http://{config.WEB_HOST}:{config.WEB_PORT}")
    app.run(
        host=config.WEB_HOST,
        port=config.WEB_PORT,
        debug=False,           # 生产环境不开 debug
        use_reloader=False,    # 关闭 reloader，避免定时任务重复启动
        threaded=True,
    )


if __name__ == "__main__":
    main()
