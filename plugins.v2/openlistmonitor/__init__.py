import os
import time
import shutil
import threading
from typing import Any, Dict, List, Tuple, Optional

from app.log import logger
from app.plugins import _PluginBase


class OpenlistMonitor(_PluginBase):
    # 插件元数据
    plugin_name = "OpenList 下载监控"
    plugin_desc = "监控 OpenList 下载目录，文件稳定后按原目录结构自动转移到目录监控整理目录。"
    plugin_version = "1.0.0"
    plugin_icon = "https://raw.githubusercontent.com/blackbean123/MoviePilot-Plugins/main/icons/openlist.svg"  # 可替换
    plugin_author = "blackbean123"
    author_url = "https://github.com/blackbean123"

    # V2 新增的插件配置属性
    plugin_config_prefix = "openlist_monitor_"  # 配置项前缀，保持唯一[reference:8]
    plugin_order = 50                           # 插件加载顺序[reference:9]

    # 配置项
    _enabled: bool = False
    _watch_dir: Optional[str] = None
    _target_dir: Optional[str] = None
    _check_interval: int = 180
    _stable_checks: int = 3
    _monitor_thread: Optional[threading.Thread] = None
    _stop_event: threading.Event = threading.Event()

    def init_plugin(self, config: dict = None):
        """
        插件初始化[reference:10][reference:11]
        """
        if config:
            self._enabled = config.get("enabled", False)
            self._watch_dir = config.get("watch_dir")
            self._target_dir = config.get("target_dir")
            self._check_interval = config.get("check_interval", 5)
            self._stable_checks = config.get("stable_checks", 3)

        if self._enabled and self._watch_dir and self._target_dir:
            self._stop_event.clear()
            if self._monitor_thread is None or not self._monitor_thread.is_alive():
                self._monitor_thread = threading.Thread(target=self._monitor_loop, daemon=True)
                self._monitor_thread.start()
                logger.info(f"OpenlistMonitor 已启动，监控目录: {self._watch_dir}")
        else:
            self.stop_service()

    def get_state(self) -> bool:
        """返回插件启用状态[reference:12][reference:13]"""
        return self._enabled

    @staticmethod
    def get_command() -> List[Dict[str, Any]]:
        """没有远程命令时返回空列表[reference:14]"""
        return []

    def get_api(self) -> List[Dict[str, Any]]:
        """没有插件 API 时返回空列表[reference:15][reference:16]"""
        return []

    def get_form(self) -> Tuple[List[dict], Dict[str, Any]]:
        """
        返回配置页 JSON 和默认配置模型[reference:17]
        """
        return [
            {
                "component": "VForm",
                "content": [
                    {
                        "component": "VRow",
                        "content": [
                            {
                                "component": "VCol",
                                "props": {"cols": 12, "md": 4},
                                "content": [
                                    {
                                        "component": "VSwitch",
                                        "props": {
                                            "model": "enabled",
                                            "label": "启用插件",
                                        },
                                    }
                                ],
                            },
                            {
                                "component": "VCol",
                                "props": {"cols": 12, "md": 8},
                                "content": [
                                    {
                                        "component": "VTextField",
                                        "props": {
                                            "model": "watch_dir",
                                            "label": "监控目录",
                                            "placeholder": "请输入 OpenList 下载目录路径",
                                            "hint": "例如: /downloads/openlist",
                                            "persistent-hint": True,
                                        },
                                    }
                                ],
                            },
                            {
                                "component": "VCol",
                                "props": {"cols": 12, "md": 8},
                                "content": [
                                    {
                                        "component": "VTextField",
                                        "props": {
                                            "model": "target_dir",
                                            "label": "目标目录 (媒体整理目录)",
                                            "placeholder": "请输入媒体整理目录路径",
                                            "hint": "例如: /media/scan",
                                            "persistent-hint": True,
                                        },
                                    }
                                ],
                            },
                            {
                                "component": "VCol",
                                "props": {"cols": 12, "md": 6},
                                "content": [
                                    {
                                        "component": "VTextField",
                                        "props": {
                                            "model": "check_interval",
                                            "label": "检查间隔 (秒)",
                                            "placeholder": "180",
                                            "type": "number",
                                        },
                                    }
                                ],
                            },
                            {
                                "component": "VCol",
                                "props": {"cols": 12, "md": 6},
                                "content": [
                                    {
                                        "component": "VTextField",
                                        "props": {
                                            "model": "stable_checks",
                                            "label": "稳定检测次数",
                                            "placeholder": "3",
                                            "type": "number",
                                            "hint": "文件大小连续多少次不变，视为下载完成",
                                            "persistent-hint": True,
                                        },
                                    }
                                ],
                            },
                        ],
                    }
                ],
            }
        ], {
            "enabled": False,
            "watch_dir": "",
            "target_dir": "",
            "check_interval": 5,
            "stable_checks": 3,
        }

    def get_page(self) -> List[dict]:
        """
        返回详情页 JSON[reference:18]
        """
        if self._enabled and self._watch_dir and self._target_dir:
            status_text = f"✅ 监控中\n监控目录: {self._watch_dir}\n目标目录: {self._target_dir}"
        else:
            status_text = "⏸️ 插件未启用或配置不完整"

        return [
            {
                "component": "VAlert",
                "props": {
                    "type": "info" if self._enabled else "warning",
                    "variant": "tonal",
                    "text": status_text,
                },
            }
        ]

    def stop_service(self):
        """插件停止时清理后台任务[reference:19]"""
        self._enabled = False
        self._stop_event.set()
        if self._monitor_thread and self._monitor_thread.is_alive():
            self._monitor_thread.join(timeout=2)
            logger.info("OpenlistMonitor 监控线程已停止")

    def _is_file_stable(self, file_path: str) -> bool:
        """检查文件大小是否稳定"""
        last_size = -1
        stable_count = 0
        for _ in range(self._stable_checks):
            if not os.path.exists(file_path):
                return False
            try:
                current_size = os.path.getsize(file_path)
            except OSError:
                return False

            if current_size == last_size and current_size > 0:
                stable_count += 1
            else:
                stable_count = 0
                last_size = current_size

            for _ in range(self._check_interval):
                if self._stop_event.is_set():
                    return False
                time.sleep(1)

        return stable_count >= self._stable_checks

    def _monitor_loop(self):
        """监控主循环"""
        logger.info("监控循环已启动")
        while not self._stop_event.is_set():
            try:
                if not self._watch_dir or not os.path.exists(self._watch_dir):
                    time.sleep(self._check_interval)
                    continue

                for filename in os.listdir(self._watch_dir):
                    if self._stop_event.is_set():
                        return
                    file_path = os.path.join(self._watch_dir, filename)

                    if os.path.isdir(file_path):
                        continue

                    if self._is_file_stable(file_path):
                        self._handle_file(file_path)

                time.sleep(self._check_interval)

            except Exception as e:
                logger.error(f"监控循环发生错误: {str(e)}")
                time.sleep(self._check_interval * 2)

    def _handle_file(self, file_path: str):
        """
        处理已完成的文件：按原目录结构移动到目标目录
        """
        try:
            if not os.path.exists(file_path):
                return

            # 获取相对路径，保留目录结构
            rel_path = os.path.relpath(file_path, self._watch_dir)
            if rel_path.startswith('..'):
                logger.warning(f"文件位于监控目录之外，跳过: {file_path}")
                return

            target_path = os.path.join(self._target_dir, rel_path)
            target_dir = os.path.dirname(target_path)

            # 创建目标子目录
            os.makedirs(target_dir, exist_ok=True)

            if os.path.exists(target_path):
                logger.warning(f"目标文件已存在，跳过: {target_path}")
                return

            logger.info(f"移动文件: {file_path} -> {target_path}")
            shutil.move(file_path, target_path)

        except Exception as e:
            logger.error(f"处理文件失败 {file_path}: {str(e)}")
