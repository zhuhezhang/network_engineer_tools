"""批量 Ping 页：PingInfoView 风格的表格实时统计"""
from __future__ import annotations

import asyncio
import base64
import json
import math
import os
import itertools
import re
import shutil
import subprocess
import sys
from dataclasses import asdict, dataclass
from typing import Dict, List, Optional, Tuple

from PySide6.QtCore import Qt, QThread, QTimer, Signal
from PySide6.QtGui import QColor, QBrush
from PySide6.QtWidgets import (
    QWidget,
    QVBoxLayout,
    QHBoxLayout,
    QLabel,
    QTextEdit,
    QPushButton,
    QSpinBox,
    QDoubleSpinBox,
    QTableWidget,
    QTableWidgetItem,
    QHeaderView,
    QAbstractItemView,
    QMessageBox,
)

# 单行 IP 段展开上限（避免误输入过大区间卡死 UI）
_MAX_EXPAND_HOSTS = 1024
# 匹配整段 IPv4，其中某一/多个八位组可为 start-end
_IP_RANGE_TOKEN_RE = re.compile(
    r"^("
    r"(?:\d{1,3}|\d{1,3}-\d{1,3})\."
    r"(?:\d{1,3}|\d{1,3}-\d{1,3})\."
    r"(?:\d{1,3}|\d{1,3}-\d{1,3})\."
    r"(?:\d{1,3}|\d{1,3}-\d{1,3})"
    r")$"
)

try:
    from icmplib import async_ping
    from icmplib.exceptions import NameLookupError, SocketPermissionError, ICMPLibError

    _ICMPLIB_AVAILABLE = True
except ImportError:  # pragma: no cover
    async_ping = None
    NameLookupError = Exception
    SocketPermissionError = Exception
    ICMPLibError = Exception
    _ICMPLIB_AVAILABLE = False


PAGE_TRANSLATIONS = {
    "zh": {
        "host_placeholder": (
            "每行一个 IP / 域名 / IP 段，例如：\n"
            "8.8.8.8\n"
            "www.baidu.com\n"
            "192.168.1.1-254\n"
            "192.168.1-254.1\n"
            "192.168.1-254.1-254"
        ),
        "concurrent": "并发数",
        "interval": "间隔(秒)",
        "timeout": "超时(秒)",
        "start": "开始",
        "stop": "停止",
        "reset": "重置计数",
        "reset_defaults": "恢复默认",
        "col_host": "主机",
        "col_ip": "IP",
        "col_status": "状态",
        "col_ok": "成功",
        "col_fail": "失败",
        "col_loss": "丢包率",
        "col_last": "最新时延",
        "col_min": "最小时延",
        "col_avg": "平均时延",
        "col_max": "最大时延",
        "status_idle": "待测",
        "status_ok": "成功",
        "status_fail": "失败",
        "status_resolve_fail": "解析失败",
        "status_error": "错误",
        "empty_hosts": "请先输入要 Ping 的目标地址",
        "missing_icmplib": "未安装 icmplib，请执行：pip install icmplib",
        "permission_error": "无法创建 ICMP 套接字（已尝试非特权和特权模式）。请检查 root/CAP_NET_RAW 权限；Linux 还可检查 net.ipv4.ping_group_range",
        "pkexec_not_found": "系统未安装 pkexec，无法请求 ICMP 管理员授权",
        "authorization_cancelled": "已取消 ICMP 管理员授权",
        "round_error": "本轮探测失败：{err}",
        "invalid_ip_range": "无效的 IP 段：{token}",
        "expand_too_many": "IP 段展开后超过 {limit} 个地址（当前约 {count}），请缩小范围",
    },
    "en": {
        "host_placeholder": (
            "One IP / hostname / IP range per line, for example:\n"
            "8.8.8.8\n"
            "www.baidu.com\n"
            "192.168.1.1-254\n"
            "192.168.1-254.1\n"
            "192.168.1-254.1-254"
        ),
        "concurrent": "Concurrency",
        "interval": "Interval(s)",
        "timeout": "Timeout(s)",
        "start": "Start",
        "stop": "Stop",
        "reset": "Reset Counters",
        "reset_defaults": "Reset Defaults",
        "col_host": "Host",
        "col_ip": "IP",
        "col_status": "Status",
        "col_ok": "Succeeded",
        "col_fail": "Failed",
        "col_loss": "Loss %",
        "col_last": "Latest Latency",
        "col_min": "Min Latency",
        "col_avg": "Avg Latency",
        "col_max": "Max Latency",
        "status_idle": "Idle",
        "status_ok": "OK",
        "status_fail": "Failed",
        "status_resolve_fail": "Resolve failed",
        "status_error": "Error",
        "empty_hosts": "Please enter target addresses to ping",
        "missing_icmplib": "icmplib is not installed. Run: pip install icmplib",
        "permission_error": "Unable to create an ICMP socket after trying unprivileged and privileged modes. Check root/CAP_NET_RAW permissions; on Linux also check net.ipv4.ping_group_range",
        "pkexec_not_found": "pkexec is not installed, so ICMP administrator authorization cannot be requested",
        "authorization_cancelled": "ICMP administrator authorization was cancelled",
        "round_error": "Round failed: {err}",
        "invalid_ip_range": "Invalid IP range: {token}",
        "expand_too_many": "Expanded IP range exceeds {limit} hosts (about {count}). Please narrow it.",
    },
}

COLUMNS = (
    "col_host",
    "col_ip",
    "col_status",
    "col_ok",
    "col_fail",
    "col_loss",
    "col_last",
    "col_min",
    "col_avg",
    "col_max",
)

FAIL_BG = QColor(255, 220, 220)
OK_BG = QColor(0, 0, 0, 0)


@dataclass
class HostStats:
    host: str
    ip: str = ""
    sent: int = 0
    ok: int = 0
    fail: int = 0
    last_rtt: Optional[float] = None
    status: str = "idle"  # idle | ok | fail | resolve_fail | error
    last_error: str = ""
    _rtt_min: Optional[float] = None
    _rtt_max: Optional[float] = None
    _rtt_sum: float = 0.0
    _rtt_count: int = 0

    @property
    def loss_percent(self) -> float:
        if self.sent == 0:
            return 0.0
        return 100.0 * self.fail / self.sent

    @property
    def min_rtt(self) -> Optional[float]:
        return self._rtt_min

    @property
    def avg_rtt(self) -> Optional[float]:
        if self._rtt_count == 0:
            return None
        return self._rtt_sum / self._rtt_count

    @property
    def max_rtt(self) -> Optional[float]:
        return self._rtt_max

    def add_rtt(self, rtt: float) -> None:
        self.last_rtt = rtt
        self._rtt_sum += rtt
        self._rtt_count += 1
        self._rtt_min = rtt if self._rtt_min is None else min(self._rtt_min, rtt)
        self._rtt_max = rtt if self._rtt_max is None else max(self._rtt_max, rtt)

    def reset_counters(self) -> None:
        self.sent = 0
        self.ok = 0
        self.fail = 0
        self.last_rtt = None
        self.status = "idle"
        self.last_error = ""
        self._rtt_min = None
        self._rtt_max = None
        self._rtt_sum = 0.0
        self._rtt_count = 0


@dataclass
class HostRoundResult:
    host: str
    ip: str = ""
    alive: bool = False
    rtt: Optional[float] = None
    resolve_failed: bool = False
    error: str = ""


_LINUX_PING_RTT_RE = re.compile(r"\btime[=<]?\s*([0-9.]+)\s*ms", re.IGNORECASE)
_LINUX_PING_ADDRESS_RE = re.compile(r"^PING\s+.*?\(([^()]+)\)", re.MULTILINE)
_LINUX_PING_RESOLVE_ERRORS = (
    "name or service not known",
    "temporary failure in name resolution",
    "unknown host",
    "bad address",
)


def _linux_ping_result(host: str, returncode: int, output: str) -> HostRoundResult:
    address_match = _LINUX_PING_ADDRESS_RE.search(output)
    address = address_match.group(1).strip() if address_match else ""
    if any(marker in output.lower() for marker in _LINUX_PING_RESOLVE_ERRORS):
        return HostRoundResult(
            host=host, ip=address, resolve_failed=True, error="resolve_fail"
        )
    rtt_match = _LINUX_PING_RTT_RE.search(output)
    rtt = float(rtt_match.group(1)) if rtt_match else None
    if returncode in (0, 1):
        return HostRoundResult(
            host=host,
            ip=address,
            alive=returncode == 0,
            rtt=rtt,
        )
    return HostRoundResult(host=host, ip=address, error=output.strip() or f"ping exited with {returncode}")


def _icmp_helper_command(payload: dict) -> List[str]:
    encoded = base64.urlsafe_b64encode(
        json.dumps(payload, ensure_ascii=False).encode("utf-8")
    ).decode("ascii")
    if getattr(sys, "frozen", False):
        command = [sys.executable]
    else:
        command = [sys.executable, os.path.abspath(sys.argv[0])]
    return [*command, "--icmp-helper", encoded]


def run_privileged_ping_helper(payload: dict) -> int:
    """由 pkexec 启动的批量 Ping 子进程入口。"""
    if not _ICMPLIB_AVAILABLE:
        print(json.dumps({"fatal": "missing_icmplib"}), flush=True)
        return 2

    hosts = [str(host) for host in payload.get("hosts", [])]
    timeout = max(0.1, float(payload.get("timeout", 2.0)))
    concurrent = max(1, int(payload.get("concurrent", 50)))

    async def probe_all() -> List[HostRoundResult]:
        semaphore = asyncio.Semaphore(min(concurrent, max(1, len(hosts))))

        async def probe(host: str) -> HostRoundResult:
            async with semaphore:
                try:
                    host_obj = await async_ping(
                        host,
                        count=1,
                        interval=0.2,
                        timeout=timeout,
                        privileged=True,
                    )
                    rtt = None
                    if host_obj.rtts:
                        rtt = float(host_obj.rtts[-1])
                    elif host_obj.is_alive and host_obj.avg_rtt is not None:
                        rtt = float(host_obj.avg_rtt)
                    return HostRoundResult(
                        host=host,
                        ip=str(host_obj.address or ""),
                        alive=bool(host_obj.is_alive),
                        rtt=rtt,
                    )
                except NameLookupError:
                    return HostRoundResult(
                        host=host, resolve_failed=True, error="resolve_fail"
                    )

        return await asyncio.gather(*(probe(host) for host in hosts))

    try:
        results = asyncio.run(probe_all())
    except SocketPermissionError:
        print(json.dumps({"fatal": "permission_error"}), flush=True)
        return 3
    except Exception as exc:
        print(json.dumps({"fatal": str(exc)}), flush=True)
        return 4

    for result in results:
        print(
            json.dumps({"result": asdict(result)}, ensure_ascii=False),
            flush=True,
        )
    return 0


def _parse_octet_part(part: str) -> List[int]:
    """解析八位组：单个值或 start-end（含端点，自动纠正起止顺序）"""
    if "-" in part:
        left, right = part.split("-", 1)
        start = int(left)
        end = int(right)
        if not (0 <= start <= 255 and 0 <= end <= 255):
            raise ValueError(part)
        if start > end:
            start, end = end, start
        return list(range(start, end + 1))
    value = int(part)
    if not 0 <= value <= 255:
        raise ValueError(part)
    return [value]


def expand_host_token(token: str) -> List[str]:
    """
    展开主机输入：
    - 普通 IP / 域名原样返回
    - IP 段如 192.168.1.1-254、192.168.1-254.1 按八位组笛卡尔积展开
    """
    if not _IP_RANGE_TOKEN_RE.match(token):
        return [token]
    if "-" not in token:
        return [token]

    parts = token.split(".")
    try:
        octet_lists = [_parse_octet_part(p) for p in parts]
    except ValueError as exc:
        raise ValueError(token) from exc

    count = 1
    for lst in octet_lists:
        count *= len(lst)
        if count > _MAX_EXPAND_HOSTS:
            raise OverflowError(count)

    return [".".join(str(o) for o in combo) for combo in itertools.product(*octet_lists)]


class PingWorker(QThread):
    """在后台线程并发执行一轮 ICMP 探测；每台主机完成后立即上报结果"""

    hostResult = Signal(object)  # HostRoundResult
    roundFinished = Signal()
    roundFailed = Signal(str)

    def __init__(
        self,
        hosts: List[str],
        timeout: float,
        concurrent: int = 50,
        parent=None,
    ):
        super().__init__(parent)
        self.hosts = list(hosts)
        self.timeout = timeout
        self.concurrent = max(1, int(concurrent))
        self._process = None
        self._async_processes = set()

    def requestInterruption(self) -> None:
        super().requestInterruption()
        process = self._process
        if process is not None:
            try:
                process.terminate()
            except OSError:
                pass
        for async_process in list(self._async_processes):
            try:
                async_process.terminate()
            except (ProcessLookupError, OSError):
                pass

    def run(self) -> None:
        try:
            if sys.platform.startswith("linux"):
                ping_command = shutil.which("ping")
                if ping_command:
                    asyncio.run(self._async_linux_command_round(ping_command))
                elif hasattr(os, "geteuid") and os.geteuid() != 0:
                    if not _ICMPLIB_AVAILABLE:
                        self.roundFailed.emit("missing_icmplib")
                        return
                    self._run_linux_elevated_round()
                else:
                    if not _ICMPLIB_AVAILABLE:
                        self.roundFailed.emit("missing_icmplib")
                        return
                    asyncio.run(self._async_round())
            else:
                if not _ICMPLIB_AVAILABLE:
                    self.roundFailed.emit("missing_icmplib")
                    return
                asyncio.run(self._async_round())
            if self.isInterruptionRequested():
                return
            self.roundFinished.emit()
        except asyncio.CancelledError:
            return
        except SocketPermissionError:
            if not self.isInterruptionRequested():
                self.roundFailed.emit("permission_error")
        except ICMPLibError as exc:
            if not self.isInterruptionRequested():
                self.roundFailed.emit(str(exc))
        except Exception as exc:  # pragma: no cover
            if not self.isInterruptionRequested():
                self.roundFailed.emit(str(exc))
        finally:
            self._process = None
            self._async_processes.clear()

    async def _async_linux_command_round(self, ping_command: str) -> None:
        concurrent = min(self.concurrent, max(1, len(self.hosts)))
        semaphore = asyncio.Semaphore(concurrent)
        env = os.environ.copy()
        env.update({"LC_ALL": "C", "LANG": "C"})

        async def ping_one(host: str) -> HostRoundResult:
            if self.isInterruptionRequested():
                raise asyncio.CancelledError()
            async with semaphore:
                try:
                    process = await asyncio.create_subprocess_exec(
                        ping_command,
                        "-n",
                        "-c",
                        "1",
                        "-W",
                        str(max(1, math.ceil(self.timeout))),
                        host,
                        stdout=asyncio.subprocess.PIPE,
                        stderr=asyncio.subprocess.STDOUT,
                        env=env,
                    )
                except OSError as exc:
                    return HostRoundResult(host=host, error=str(exc))
                self._async_processes.add(process)
                try:
                    output_bytes, _ = await asyncio.wait_for(
                        process.communicate(), timeout=self.timeout + 5.0
                    )
                except (asyncio.TimeoutError, asyncio.CancelledError):
                    try:
                        process.kill()
                    except ProcessLookupError:
                        pass
                    await process.wait()
                    if self.isInterruptionRequested():
                        raise asyncio.CancelledError()
                    return HostRoundResult(host=host)
                finally:
                    self._async_processes.discard(process)
                output = output_bytes.decode("utf-8", errors="replace")
                return _linux_ping_result(host, process.returncode, output)

        tasks = [asyncio.create_task(ping_one(host)) for host in self.hosts]
        pending = set(tasks)
        while pending:
            if self.isInterruptionRequested():
                for task in pending:
                    task.cancel()
                await asyncio.gather(*pending, return_exceptions=True)
                raise asyncio.CancelledError()
            done, pending = await asyncio.wait(
                pending, timeout=0.2, return_when=asyncio.FIRST_COMPLETED
            )
            for task in done:
                try:
                    result = task.result()
                except asyncio.CancelledError:
                    continue
                except Exception as exc:
                    result = HostRoundResult(host="", error=str(exc))
                if result.host and not self.isInterruptionRequested():
                    self.hostResult.emit(result)

    def _run_linux_elevated_round(self) -> None:
        pkexec = shutil.which("pkexec")
        if not pkexec:
            for candidate in ("/usr/bin/pkexec", "/bin/pkexec"):
                if os.path.isfile(candidate) and os.access(candidate, os.X_OK):
                    pkexec = candidate
                    break
        if not pkexec:
            raise RuntimeError("pkexec_not_found")

        payload = {
            "mode": "ping",
            "hosts": self.hosts,
            "timeout": self.timeout,
            "concurrent": self.concurrent,
        }
        command = [pkexec, *_icmp_helper_command(payload)]
        process = subprocess.Popen(
            command,
            stdout=subprocess.PIPE,
            stderr=subprocess.PIPE,
            text=True,
            encoding="utf-8",
            errors="replace",
        )
        self._process = process
        stdout, stderr = process.communicate()
        self._process = None
        if self.isInterruptionRequested():
            return

        fatal_error = ""
        for line in stdout.splitlines():
            try:
                message = json.loads(line)
            except json.JSONDecodeError:
                continue
            if "fatal" in message:
                fatal_error = str(message["fatal"])
                continue
            result_data = message.get("result")
            if isinstance(result_data, dict):
                self.hostResult.emit(HostRoundResult(**result_data))

        if process.returncode == 126:
            raise RuntimeError("authorization_cancelled")
        if fatal_error:
            raise RuntimeError(fatal_error)
        if process.returncode != 0:
            raise RuntimeError((stderr or stdout).strip() or f"pkexec exited with {process.returncode}")

    async def _async_round(self) -> None:
        concurrent = min(self.concurrent, max(1, len(self.hosts)))
        semaphore = asyncio.Semaphore(concurrent)

        async def ping_one(host: str) -> HostRoundResult:
            if self.isInterruptionRequested():
                raise asyncio.CancelledError()
            async with semaphore:
                if self.isInterruptionRequested():
                    raise asyncio.CancelledError()
                try:
                    try:
                        host_obj = await async_ping(
                            host,
                            count=1,
                            interval=0.2,
                            timeout=self.timeout,
                            privileged=False,
                        )
                    except SocketPermissionError:
                        host_obj = await async_ping(
                            host,
                            count=1,
                            interval=0.2,
                            timeout=self.timeout,
                            privileged=True,
                        )
                    rtt = None
                    if host_obj.rtts:
                        rtt = float(host_obj.rtts[-1])
                    elif host_obj.is_alive and host_obj.avg_rtt is not None:
                        rtt = float(host_obj.avg_rtt)
                    return HostRoundResult(
                        host=host,
                        ip=str(host_obj.address or ""),
                        alive=bool(host_obj.is_alive),
                        rtt=rtt,
                    )
                except NameLookupError:
                    return HostRoundResult(
                        host=host, resolve_failed=True, error="resolve_fail"
                    )
                except SocketPermissionError:
                    raise
                except asyncio.CancelledError:
                    raise
                except Exception as exc:  # pragma: no cover
                    return HostRoundResult(host=host, error=str(exc))

        tasks = [asyncio.create_task(ping_one(h)) for h in self.hosts]
        pending = set(tasks)
        while pending:
            if self.isInterruptionRequested():
                for task in pending:
                    task.cancel()
                await asyncio.gather(*pending, return_exceptions=True)
                raise asyncio.CancelledError()
            done, pending = await asyncio.wait(
                pending, timeout=0.2, return_when=asyncio.FIRST_COMPLETED
            )
            for task in done:
                try:
                    result = task.result()
                except asyncio.CancelledError:
                    continue
                except SocketPermissionError:
                    for leftover in pending:
                        leftover.cancel()
                    await asyncio.gather(*pending, return_exceptions=True)
                    raise
                else:
                    if not self.isInterruptionRequested():
                        self.hostResult.emit(result)


class BatchPingPage(QWidget):
    """批量 Ping 页（PingInfoView 核心统计）"""

    def __init__(self, main_window=None):
        super().__init__()
        self.main_window = main_window
        self._stats: Dict[str, HostStats] = {}
        self._host_order: List[str] = []
        self._host_row: Dict[str, int] = {}
        self._running = False
        self._stopping = False
        self._worker: Optional[PingWorker] = None
        self._schedule_timer = QTimer(self)
        self._schedule_timer.setSingleShot(True)
        self._schedule_timer.timeout.connect(self._start_round)
        self._init_ui()
        self.retranslate_ui()

    def _lang(self) -> str:
        if self.main_window and getattr(self.main_window, "current_lang", None):
            return self.main_window.current_lang
        return "zh"

    def _tr(self, key: str) -> str:
        return PAGE_TRANSLATIONS[self._lang()].get(key, key)

    def _init_ui(self) -> None:
        layout = QVBoxLayout(self)
        layout.setContentsMargins(0, 0, 0, 0)

        self.host_input = QTextEdit()
        self.host_input.setMaximumHeight(120)
        layout.addWidget(self.host_input)

        controls = QHBoxLayout()
        self.concurrent_label = QLabel()
        self.concurrent_spin = QSpinBox()
        self.concurrent_spin.setRange(1, 500)
        self.concurrent_spin.setValue(50)
        self.interval_label = QLabel()
        self.interval_spin = QSpinBox()
        self.interval_spin.setRange(1, 60)
        self.interval_spin.setValue(1)
        self.timeout_label = QLabel()
        self.timeout_spin = QDoubleSpinBox()
        self.timeout_spin.setRange(0.5, 30.0)
        self.timeout_spin.setSingleStep(0.5)
        self.timeout_spin.setDecimals(1)
        self.timeout_spin.setValue(2.0)

        self.start_btn = QPushButton()
        self.start_btn.clicked.connect(self._on_start)
        self.stop_btn = QPushButton()
        self.stop_btn.clicked.connect(self._on_stop)
        self.stop_btn.setEnabled(False)
        self.reset_btn = QPushButton()
        self.reset_btn.clicked.connect(self._on_reset)
        self.reset_defaults_btn = QPushButton()
        self.reset_defaults_btn.clicked.connect(self._on_reset_defaults)

        controls.addWidget(self.concurrent_label)
        controls.addWidget(self.concurrent_spin)
        controls.addWidget(self.interval_label)
        controls.addWidget(self.interval_spin)
        controls.addWidget(self.timeout_label)
        controls.addWidget(self.timeout_spin)
        controls.addWidget(self.start_btn)
        controls.addWidget(self.stop_btn)
        controls.addWidget(self.reset_btn)
        controls.addWidget(self.reset_defaults_btn)
        controls.addStretch()
        layout.addLayout(controls)

        self.table = QTableWidget(0, len(COLUMNS))
        self.table.setEditTriggers(QAbstractItemView.EditTrigger.NoEditTriggers)
        self.table.setSelectionBehavior(QAbstractItemView.SelectionBehavior.SelectRows)
        self.table.setAlternatingRowColors(True)
        self.table.verticalHeader().setVisible(False)
        header = self.table.horizontalHeader()
        # Interactive：可拖动调整列宽；初始等分（不 stretch 最后一列，否则会多出一截）
        # 用户手动拖窄某列后，再打开 StretchLastSection，让最后一列补满右侧留白
        header.setSectionResizeMode(QHeaderView.ResizeMode.Interactive)
        header.setStretchLastSection(False)
        header.setMinimumSectionSize(50)
        header.sectionResized.connect(self._on_section_resized)
        self._equalizing_columns = False
        self._user_resized_columns = False
        # 等分完成前忽略 sectionResized，避免初始化/设表头时被误判为用户拖动
        self._track_column_resize = False
        layout.addWidget(self.table)

        self._set_running_ui(False)

    def retranslate_ui(self) -> None:
        self.host_input.setPlaceholderText(self._tr("host_placeholder"))
        self.concurrent_label.setText(self._tr("concurrent"))
        self.interval_label.setText(self._tr("interval"))
        self.timeout_label.setText(self._tr("timeout"))
        self.start_btn.setText(self._tr("start"))
        self.stop_btn.setText(self._tr("stop"))
        self.reset_btn.setText(self._tr("reset"))
        self.reset_defaults_btn.setText(self._tr("reset_defaults"))
        for col, key in enumerate(COLUMNS):
            item = self.table.horizontalHeaderItem(col)
            if item is None:
                item = QTableWidgetItem()
                self.table.setHorizontalHeaderItem(col, item)
            item.setText(self._tr(key))
        self._refresh_table()

    def _set_running_ui(self, running: bool) -> None:
        self.start_btn.setEnabled(not running)
        self.stop_btn.setEnabled(running)
        self.reset_defaults_btn.setEnabled(not running)
        self.host_input.setReadOnly(running)
        self.concurrent_spin.setEnabled(not running)
        self.interval_spin.setEnabled(not running)
        self.timeout_spin.setEnabled(not running)

    def _parse_hosts(self) -> Tuple[List[str], Optional[str]]:
        """解析输入主机列表；失败时返回 ([], 错误文案)"""
        seen = set()
        hosts: List[str] = []
        for line in self.host_input.toPlainText().splitlines():
            token = line.strip()
            if not token or token.startswith("#"):
                continue
            try:
                expanded = expand_host_token(token)
            except OverflowError as exc:
                return [], self._tr("expand_too_many").format(
                    limit=_MAX_EXPAND_HOSTS, count=int(exc.args[0])
                )
            except ValueError:
                return [], self._tr("invalid_ip_range").format(token=token)

            for host in expanded:
                if host in seen:
                    continue
                seen.add(host)
                hosts.append(host)
        return hosts, None

    def _on_start(self) -> None:
        linux_system_ping = sys.platform.startswith("linux") and shutil.which("ping")
        if not _ICMPLIB_AVAILABLE and not linux_system_ping:
            QMessageBox.warning(self, "", self._tr("missing_icmplib"))
            return

        hosts, err = self._parse_hosts()
        if err:
            QMessageBox.warning(self, "", err)
            return
        if not hosts:
            QMessageBox.information(self, "", self._tr("empty_hosts"))
            return

        self._stopping = False
        self._running = True
        self._host_order = hosts
        # 保留已有主机计数；新加入的主机初始化
        existing = set(self._stats)
        for host in hosts:
            if host not in self._stats:
                self._stats[host] = HostStats(host=host)
        # 移除本次未包含的主机统计（表格只显示当前列表）
        for host in list(existing):
            if host not in set(hosts):
                del self._stats[host]

        self._set_running_ui(True)
        self._rebuild_table_rows()
        self._start_round()

    def _on_stop(self) -> None:
        self._stopping = True
        self._running = False
        self._schedule_timer.stop()
        worker = self._worker
        if worker is not None:
            try:
                worker.hostResult.disconnect(self._on_host_result)
            except (TypeError, RuntimeError):
                pass
            try:
                worker.roundFinished.disconnect(self._on_round_finished)
            except (TypeError, RuntimeError):
                pass
            try:
                worker.roundFailed.disconnect(self._on_round_failed)
            except (TypeError, RuntimeError):
                pass
            worker.requestInterruption()
        self._set_running_ui(False)

    def _on_reset(self) -> None:
        for stats in self._stats.values():
            stats.reset_counters()
        self._refresh_table()

    def _on_reset_defaults(self) -> None:
        if self._running:
            return
        self.concurrent_spin.setValue(50)
        self.interval_spin.setValue(1)
        self.timeout_spin.setValue(2.0)

    def _start_round(self) -> None:
        if self._stopping or not self._running:
            return
        if self._worker is not None and self._worker.isRunning():
            return

        self._worker = PingWorker(
            hosts=self._host_order,
            timeout=float(self.timeout_spin.value()),
            concurrent=int(self.concurrent_spin.value()),
            parent=self,
        )
        self._worker.hostResult.connect(self._on_host_result)
        self._worker.roundFinished.connect(self._on_round_finished)
        self._worker.roundFailed.connect(self._on_round_failed)
        self._worker.finished.connect(self._on_worker_finished)
        self._worker.start()

    def _on_worker_finished(self) -> None:
        worker = self.sender()
        if worker is self._worker:
            self._worker = None

    def _on_round_failed(self, err_key: str) -> None:
        if err_key in (
            "missing_icmplib",
            "permission_error",
            "pkexec_not_found",
            "authorization_cancelled",
        ):
            msg = self._tr(err_key)
        else:
            msg = self._tr("round_error").format(err=err_key)
        QMessageBox.warning(self, "", msg)
        self._on_stop()

    def _on_host_result(self, item) -> None:
        if self._stopping or not isinstance(item, HostRoundResult):
            return

        stats = self._stats.get(item.host)
        if stats is None:
            stats = HostStats(host=item.host)
            self._stats[item.host] = stats

        stats.sent += 1
        if item.ip:
            stats.ip = item.ip

        if item.resolve_failed:
            stats.fail += 1
            stats.status = "resolve_fail"
            stats.last_rtt = None
        elif item.error:
            stats.fail += 1
            stats.status = "error"
            stats.last_error = item.error
            stats.last_rtt = None
        elif item.alive:
            stats.ok += 1
            stats.status = "ok"
            if item.rtt is not None:
                stats.add_rtt(item.rtt)
            else:
                stats.last_rtt = None
        else:
            stats.fail += 1
            stats.status = "fail"
            stats.last_rtt = None

        self._refresh_host_row(item.host)

    def _on_round_finished(self) -> None:
        if self._stopping:
            return
        if self._running and not self._stopping:
            interval_ms = int(self.interval_spin.value() * 1000)
            self._schedule_timer.start(interval_ms)

    def _rebuild_table_rows(self) -> None:
        self._host_row = {host: row for row, host in enumerate(self._host_order)}
        self.table.setRowCount(len(self._host_order))
        for row, host in enumerate(self._host_order):
            for col in range(len(COLUMNS)):
                if self.table.item(row, col) is None:
                    cell = QTableWidgetItem()
                    cell.setFlags(cell.flags() & ~Qt.ItemFlag.ItemIsEditable)
                    self.table.setItem(row, col, cell)
            self.table.item(row, 0).setText(host)
        self._refresh_table()

    def _fmt_rtt(self, value: Optional[float]) -> str:
        if value is None:
            return "-"
        return f"{value:.2f}"

    def _status_text(self, stats: HostStats) -> str:
        key_map = {
            "idle": "status_idle",
            "ok": "status_ok",
            "fail": "status_fail",
            "resolve_fail": "status_resolve_fail",
            "error": "status_error",
        }
        text = self._tr(key_map.get(stats.status, "status_idle"))
        if stats.status == "error" and stats.last_error:
            return f"{text}: {stats.last_error}"
        return text

    def _refresh_host_row(self, host: str) -> None:
        if self.table.rowCount() != len(self._host_order):
            self._rebuild_table_rows()
            return
        row = self._host_row.get(host)
        if row is None:
            return
        self._paint_row(row, host)

    def _refresh_table(self) -> None:
        if self.table.rowCount() != len(self._host_order):
            self._rebuild_table_rows()
            return
        if len(self._host_row) != len(self._host_order):
            self._host_row = {host: row for row, host in enumerate(self._host_order)}
        for row, host in enumerate(self._host_order):
            self._paint_row(row, host)

    def _paint_row(self, row: int, host: str) -> None:
        stats = self._stats.get(host) or HostStats(host=host)
        values = [
            host,
            stats.ip or "-",
            self._status_text(stats),
            str(stats.ok),
            str(stats.fail),
            f"{stats.loss_percent:.1f}%",
            self._fmt_rtt(stats.last_rtt),
            self._fmt_rtt(stats.min_rtt),
            self._fmt_rtt(stats.avg_rtt),
            self._fmt_rtt(stats.max_rtt),
        ]
        failed_now = stats.status in ("fail", "resolve_fail", "error")
        brush = QBrush(FAIL_BG if failed_now else OK_BG)
        for col, text in enumerate(values):
            item = self.table.item(row, col)
            if item is None:
                item = QTableWidgetItem()
                item.setFlags(item.flags() & ~Qt.ItemFlag.ItemIsEditable)
                self.table.setItem(row, col, item)
            item.setText(text)
            item.setBackground(brush)
            item.setTextAlignment(Qt.AlignmentFlag.AlignCenter)

    def _on_section_resized(self, _logical_index: int, _old: int, _new: int) -> None:
        # 程序自动等分 / 尚未完成首次等分时忽略；用户拖动后保留其设置
        if self._equalizing_columns or not self._track_column_resize:
            return
        self._user_resized_columns = True
        # 用户调窄其他列后，由最后一列自动占满剩余宽度，避免右侧留白
        self.table.horizontalHeader().setStretchLastSection(True)

    def _equalize_column_widths(self) -> None:
        """将所有列设为完全等宽占满表格（初始阶段不 stretch 最后一列）"""
        width = self.table.viewport().width()
        n = self.table.columnCount()
        if width <= 0 or n <= 0:
            return
        each = width // n
        remainder = width % n
        self._equalizing_columns = True
        try:
            header = self.table.horizontalHeader()
            header.setStretchLastSection(False)
            for i in range(n):
                self.table.setColumnWidth(i, each + (1 if i < remainder else 0))
        finally:
            self._equalizing_columns = False
            # 等分成功后再开始跟踪用户拖动
            self._track_column_resize = True

    def showEvent(self, event) -> None:  # noqa: N802
        super().showEvent(event)
        if not self._user_resized_columns:
            # 延后到布局完成后再等分，避免 width 仍为 0
            QTimer.singleShot(0, self._equalize_column_widths)

    def resizeEvent(self, event) -> None:  # noqa: N802
        super().resizeEvent(event)
        if not self._user_resized_columns:
            self._equalize_column_widths()

    def closeEvent(self, event) -> None:  # noqa: N802
        self._on_stop()
        if self._worker is not None and self._worker.isRunning():
            self._worker.wait(2000)
        super().closeEvent(event)
