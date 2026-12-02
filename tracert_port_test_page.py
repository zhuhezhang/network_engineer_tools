"""Tracert 与端口测试页：纯 Python 路由追踪 + TCP/UDP 客户端/服务端测试"""
from __future__ import annotations

import base64
import errno
import json
import os
import platform as host_platform
import shlex
import shutil
import socket
import subprocess
import sys
import tempfile
import time
import uuid
from datetime import datetime
from pathlib import Path
from sys import platform
from typing import Optional

from PySide6.QtCore import Qt, QThread, QTimer, Signal
from PySide6.QtGui import QFont, QTextCursor
from PySide6.QtWidgets import (
    QApplication,
    QWidget,
    QVBoxLayout,
    QHBoxLayout,
    QLabel,
    QLineEdit,
    QPushButton,
    QSpinBox,
    QDoubleSpinBox,
    QTextEdit,
    QSplitter,
    QComboBox,
    QFormLayout,
    QMessageBox,
    QSizePolicy,
    QFrame,
)

class FirewallError(RuntimeError):
    """防火墙规则无法创建或删除"""

    def __init__(self, message: str = "", *, cancelled: bool = False):
        super().__init__(message)
        self.cancelled = cancelled


class FirewallRuleManager:
    """为一次端口测试创建唯一规则，并只清理自己创建的规则"""

    _app_id = "NetworkEngineerTools"

    def __init__(self):
        self._system = host_platform.system()
        self._rules: list[dict[str, str]] = []
        self._registry = Path(tempfile.gettempdir()) / "network_engineer_tools_firewall.json"

    def cleanup_stale(self) -> None:
        self._cleanup_stale_rules()

    def open_port(self, protocol: str, port: int) -> dict[str, str]:
        protocol = protocol.lower()
        if protocol not in {"tcp", "udp"}:
            raise FirewallError(f"不支持的协议：{protocol}")
        rule = {"id": uuid.uuid4().hex, "protocol": protocol, "port": str(port)}
        self._run_rule_command(rule, add=True)
        self._rules.append(rule)
        self._save_registry()
        return rule

    def close_port(self, rule: Optional[dict[str, str]]) -> None:
        if not rule:
            return
        try:
            self._run_rule_command(rule, add=False)
        finally:
            self._rules = [item for item in self._rules if item.get("id") != rule.get("id")]
            self._save_registry()

    def cleanup(self) -> None:
        for rule in list(self._rules):
            try:
                self._run_rule_command(rule, add=False)
            except FirewallError:
                pass
        self._rules.clear()
        self._save_registry()

    def _rule_name(self, rule: dict[str, str]) -> str:
        return f"{self._app_id}-{rule['protocol']}-{rule['port']}-{rule['id']}"

    def _run_rule_command(self, rule: dict[str, str], *, add: bool) -> None:
        if self._system == "Windows":
            self._run_windows(rule, add)
        elif self._system == "Darwin":
            self._run_macos(rule, add)
        elif self._system == "Linux":
            self._run_linux(rule, add)
        else:
            raise FirewallError(f"不支持的操作系统：{self._system}")

    def _run_windows(self, rule: dict[str, str], add: bool) -> None:
        action = "add" if add else "delete"
        command = ["netsh", "advfirewall", "firewall", action, "rule", f"name={self._rule_name(rule)}"]
        if add:
            command += ["dir=in", "action=allow", f"protocol={rule['protocol']}", f"localport={rule['port']}", "profile=any"]
        self._run_privileged(command)

    def _run_macos(self, rule: dict[str, str], add: bool) -> None:
        anchor = f"{self._app_id}/{rule['id']}"
        command = ["pfctl", "-a", anchor]
        if add:
            self._run_privileged(command + ["-f", "-"], f"pass in proto {rule['protocol']} to any port {rule['port']}\n")
        else:
            self._run_privileged(command + ["-F", "rules"])

    @staticmethod
    def _find_linux_command(name: str) -> Optional[str]:
        command = shutil.which(name)
        if command:
            return command
        for directory in ("/usr/sbin", "/usr/bin", "/sbin", "/bin"):
            candidate = os.path.join(directory, name)
            if os.path.isfile(candidate) and os.access(candidate, os.X_OK):
                return candidate
        return None

    def _run_linux(self, rule: dict[str, str], add: bool) -> None:
        ufw = self._find_linux_command("ufw")
        firewall_cmd = self._find_linux_command("firewall-cmd")
        nft = self._find_linux_command("nft")
        if ufw:
            command = [ufw, "allow" if add else "delete", f"{rule['port']}/{rule['protocol']}", "comment", self._rule_name(rule)]
            self._run_privileged(command)
            return
        if firewall_cmd:
            command = [firewall_cmd, "--permanent", "--add-port" if add else "--remove-port", f"{rule['port']}/{rule['protocol']}"]
            self._run_privileged(command)
            self._run_privileged([firewall_cmd, "--reload"])
            return
        if nft:
            table = f"{self._app_id.lower()}_{rule['id']}"
            if add:
                nft_script = (
                    f"add table inet {table}\n"
                    f"add chain inet {table} input {{ type filter hook input priority 0; policy accept; }}\n"
                    f"add rule inet {table} input {rule['protocol']} dport {rule['port']} accept\n"
                )
                self._run_privileged([nft, "-f", "-"], nft_script)
            else:
                self._run_privileged([nft, "delete", "table", "inet", table])
            return
        raise FirewallError("未找到 ufw、firewall-cmd 或 nft，无法管理 Linux 防火墙")

    @staticmethod
    def _is_auth_cancelled(returncode: Optional[int], output: str = "") -> bool:
        """识别 macOS 权限对话框 / Linux pkexec 被用户取消"""
        text = (output or "").lower()
        markers = ("user canceled", "user cancelled", "(-128)", "用户已取消")
        if any(marker in text for marker in markers):
            return True
        return returncode in (-128, 126)

    def _run_privileged(self, command: list[str], input_text: Optional[str] = None) -> None:
        needs_root = os.name != "nt" and hasattr(os, "geteuid") and os.geteuid() != 0
        run_input = input_text
        if needs_root and self._system == "Darwin":
            # 与网卡 IP 配置一致：通过 osascript 弹出系统管理员授权对话框
            if input_text is not None:
                shell = (
                    f"printf %s {shlex.quote(input_text)} | "
                    + " ".join(shlex.quote(arg) for arg in command)
                )
            else:
                shell = " ".join(shlex.quote(arg) for arg in command)
            escaped = shell.replace("\\", "\\\\").replace('"', '\\"')
            command = [
                "osascript",
                "-e",
                f'do shell script "{escaped}" with administrator privileges',
            ]
            run_input = None
        elif needs_root:
            pkexec = shutil.which("pkexec")
            if not pkexec:
                for candidate in ("/usr/bin/pkexec", "/bin/pkexec"):
                    if os.path.isfile(candidate) and os.access(candidate, os.X_OK):
                        pkexec = candidate
                        break
            if not pkexec:
                raise FirewallError("需要 root 权限，且系统未安装 pkexec")
            command = [pkexec, *command]
        try:
            result = subprocess.run(
                command,
                input=run_input,
                text=True,
                capture_output=True,
                check=False,
                timeout=120 if self._system == "Darwin" else 20,
            )
        except (OSError, subprocess.TimeoutExpired) as exc:
            raise FirewallError(str(exc)) from exc
        if result.returncode != 0:
            output = (result.stderr or result.stdout or "命令执行失败").strip()
            if self._is_auth_cancelled(result.returncode, output):
                raise FirewallError(output or "authorization cancelled", cancelled=True)
            raise FirewallError(output)

    def _save_registry(self) -> None:
        try:
            if self._rules:
                self._registry.write_text(json.dumps(self._rules), encoding="utf-8")
            elif self._registry.exists():
                self._registry.unlink()
        except OSError:
            pass

    def _cleanup_stale_rules(self) -> None:
        try:
            stale = json.loads(self._registry.read_text(encoding="utf-8"))
        except (OSError, json.JSONDecodeError):
            return
        if not isinstance(stale, list):
            return
        for rule in stale:
            if isinstance(rule, dict) and {"id", "protocol", "port"} <= rule.keys():
                try:
                    self._run_rule_command(rule, add=False)
                except FirewallError:
                    pass
        try:
            self._registry.unlink()
        except OSError:
            pass


SECTION_STYLE = """
QFrame#sectionBox {
    background-color: #f7f8fa;
    border: 1px solid #c5cad3;
    border-radius: 0px;
}
"""

try:
    from icmplib import (
        ICMPv4Socket,
        ICMPv6Socket,
        ICMPRequest,
        resolve,
        is_hostname,
        is_ipv6_address,
    )
    from icmplib.utils import unique_identifier
    from icmplib.exceptions import (
        TimeExceeded,
        ICMPLibError,
        NameLookupError,
        SocketPermissionError,
    )

    _ICMPLIB_AVAILABLE = True
except ImportError:  # pragma: no cover
    ICMPv4Socket = None
    ICMPv6Socket = None
    ICMPRequest = None
    resolve = None
    is_hostname = None
    is_ipv6_address = None
    unique_identifier = None
    TimeExceeded = Exception
    ICMPLibError = Exception
    NameLookupError = Exception
    SocketPermissionError = Exception
    _ICMPLIB_AVAILABLE = False


PAGE_TRANSLATIONS = {
    "zh": {
        "section_tracert": "tracert",
        "section_port": "端口测试",
        "target": "目标主机",
        "target_placeholder": "IP 或域名，例如 8.8.8.8",
        "max_hops": "最大跳数",
        "probes": "每跳探测数",
        "timeout": "超时(秒)",
        "start": "开始",
        "stop": "停止",
        "clear": "清空日志",
        "reset_defaults": "恢复默认",
        "mode": "角色",
        "mode_client": "客户端",
        "mode_server": "服务端",
        "protocol": "协议",
        "host": "目标主机",
        "host_client_placeholder": "目标 IP 或域名",
        "port": "端口",
        "payload": "发送内容",
        "payload_placeholder": "可选；留空则仅探测连通性（TCP）或发送探测包（UDP）",
        "listen_hint": "本机作为服务端监听指定端口，停止后释放端口。端口已被占用时会弹窗提示。",
        "elevate_title": "需要管理员权限",
        "elevate_text": "端口服务端需要管理员权限来配置 Windows 防火墙规则。是否以管理员身份重新启动程序？",
        "elevate_failed": "未能启动管理员进程，可能已取消 UAC 授权",
        "empty_target": "请输入目标主机",
        "empty_host": "请输入目标主机地址",
        "invalid_port": "端口需在 1–65535 之间",
        "tracert_running": "正在执行路由追踪…",
        "tracert_to": "追踪路由到 {target} [{ip}]，最大跳数 {hops}",
        "tracert_done": "追踪结束",
        "tracert_stopped": "已停止追踪",
        "tracert_failed": "追踪失败：{err}",
        "tracert_resolve_fail": "域名解析失败",
        "missing_icmplib": "未安装 icmplib，请执行：pip install icmplib",
        "permission_error": "无法创建 ICMP 套接字（已尝试非特权和特权模式）。请检查 root/CAP_NET_RAW 权限；Linux 还可检查 net.ipv4.ping_group_range",
        "pkexec_not_found": "系统未安装 pkexec，无法请求 ICMP 管理员授权",
        "authorization_cancelled": "已取消 ICMP 管理员授权",
        "tcp_connecting": "正在连接 {host}:{port} …",
        "tcp_connected": "TCP 已连接，耗时 {ms:.1f} ms",
        "tcp_sent": "已发送 {n} 字节",
        "tcp_recv": "收到 {n} 字节：{data}",
        "tcp_no_data": "已连接，对端未在超时内返回数据",
        "tcp_closed": "对端关闭连接",
        "tcp_listen": "TCP 服务端监听 {host}:{port}",
        "tcp_accepted": "接受来自 {peer} 的连接",
        "tcp_client_closed": "客户端 {peer} 已断开",
        "udp_sending": "正在向 {host}:{port} 发送 UDP …",
        "udp_sent": "已发送 {n} 字节",
        "udp_recv": "收到来自 {peer} 的 {n} 字节：{data}",
        "udp_no_reply": "已发送，超时内未收到回复（UDP 无响应不一定表示端口关闭）",
        "udp_listen": "UDP 服务端绑定 {host}:{port}",
        "bind_error": "绑定失败：{err}",
        "firewall_opened": "已放行 {protocol} 端口 {port}",
        "firewall_error": "防火墙规则创建失败：{err}。\n请手动添加防火墙规则或直接关闭防火墙",
        "firewall_auth_cancelled": "已取消授权，未添加防火墙规则。\n服务端仍会启动；如需外网访问请手动放行端口或关闭防火墙",
        "firewall_cleanup_error": "防火墙规则清理失败：{err}",
        "port_in_use": "端口已被占用：{host}:{port}\n请更换端口，或先停止占用该端口的程序",
        "connect_error": "连接失败：{err}",
        "send_error": "发送失败：{err}",
        "result_reach": "测试结果：通",
        "result_unreachable": "测试结果：不通",
        "result_udp_no_reply": "测试结果：不通（超时无响应）",
        "server_stopped": "服务端已停止",
        "test_stopped": "已停止",
        "echo_note": "服务端默认回显收到的数据",
    },
    "en": {
        "section_tracert": "tracert",
        "section_port": "Port Test",
        "target": "Target",
        "target_placeholder": "IP or hostname, e.g. 8.8.8.8",
        "max_hops": "Max hops",
        "probes": "Probes/hop",
        "timeout": "Timeout(s)",
        "start": "Start",
        "stop": "Stop",
        "clear": "Clear Log",
        "reset_defaults": "Reset Defaults",
        "mode": "Role",
        "mode_client": "Client",
        "mode_server": "Server",
        "protocol": "Protocol",
        "host": "Target Host",
        "host_client_placeholder": "Target IP or hostname",
        "port": "Port",
        "payload": "Payload",
        "payload_placeholder": "Optional; empty = TCP reachability check or UDP probe packet",
        "listen_hint": "This host listens as the server on the chosen port, stopping releases it. A dialog appears if the port is already in use. ",
        "elevate_title": "Administrator Required",
        "elevate_text": "The port server needs administrator privileges to configure the Windows Firewall rule. Restart the program as administrator?",
        "elevate_failed": "Failed to start the elevated process. The UAC authorization may have been cancelled",
        "empty_target": "Please enter a target host",
        "empty_host": "Please enter a target host address",
        "invalid_port": "Port must be between 1 and 65535",
        "tracert_running": "Running traceroute…",
        "tracert_to": "Tracing route to {target} [{ip}], max hops {hops}",
        "tracert_done": "Traceroute finished",
        "tracert_stopped": "Traceroute stopped",
        "tracert_failed": "Traceroute failed: {err}",
        "tracert_resolve_fail": "Name resolution failed",
        "missing_icmplib": "icmplib is not installed. Run: pip install icmplib",
        "permission_error": "Unable to create an ICMP socket after trying unprivileged and privileged modes. Check root/CAP_NET_RAW permissions; on Linux also check net.ipv4.ping_group_range",
        "pkexec_not_found": "pkexec is not installed, so ICMP administrator authorization cannot be requested",
        "authorization_cancelled": "ICMP administrator authorization was cancelled",
        "tcp_connecting": "Connecting to {host}:{port} …",
        "tcp_connected": "TCP connected in {ms:.1f} ms",
        "tcp_sent": "Sent {n} bytes",
        "tcp_recv": "Received {n} bytes: {data}",
        "tcp_no_data": "Connected; no data from peer within timeout",
        "tcp_closed": "Peer closed the connection",
        "tcp_listen": "TCP server listening on {host}:{port}",
        "tcp_accepted": "Accepted connection from {peer}",
        "tcp_client_closed": "Client {peer} disconnected",
        "udp_sending": "Sending UDP to {host}:{port} …",
        "udp_sent": "Sent {n} bytes",
        "udp_recv": "Received {n} bytes from {peer}: {data}",
        "udp_no_reply": "Sent; no reply within timeout (no UDP reply does not always mean closed)",
        "udp_listen": "UDP server bound to {host}:{port}",
        "bind_error": "Bind failed: {err}",
        "firewall_opened": "Allowed {protocol} port {port}",
        "firewall_error": "Failed to create firewall rule: {err}.\nPlease add the firewall rule manually or disable the firewall",
        "firewall_auth_cancelled": "Authorization cancelled; firewall rule was not added.\nThe server will still start; open the port manually or disable the firewall for external access",
        "firewall_cleanup_error": "Failed to remove firewall rule: {err}",
        "port_in_use": "Port already in use: {host}:{port}\nChoose another port, or stop the process using it",
        "connect_error": "Connect failed: {err}",
        "send_error": "Send failed: {err}",
        "result_reach": "Result: Reachable",
        "result_unreachable": "Result: Unreachable",
        "result_udp_no_reply": "Result: Unreachable (no reply)",
        "server_stopped": "Server stopped",
        "test_stopped": "Stopped",
        "echo_note": "Server echoes received data by default",
    },
}


def _now() -> str:
    return datetime.now().strftime("%H:%M:%S")


def _preview_bytes(data: bytes, limit: int = 200) -> str:
    try:
        text = data.decode("utf-8", errors="replace")
    except Exception:
        text = repr(data)
    text = text.replace("\r", "\\r").replace("\n", "\\n")
    if len(text) > limit:
        return text[:limit] + "…"
    return text


def _is_addr_in_use(exc: OSError) -> bool:
    if exc.errno in (errno.EADDRINUSE, getattr(errno, "WSAEADDRINUSE", 10048)):
        return True
    if getattr(exc, "winerror", None) == 10048:
        return True
    msg = str(exc).lower()
    return (
        "address already in use" in msg
        or "only one usage of each socket address" in msg
        or "通常每个套接字地址" in str(exc)
        or "地址已在使用" in str(exc)
    )


def _format_hop_line(ttl: int, address: Optional[str], rtts: list) -> str:
    """格式化为类似系统 traceroute 的一行"""
    if not address and not any(r is not None for r in rtts):
        stars = "  ".join("*" for _ in (rtts or [None, None, None]))
        return f"{ttl:2d}  {stars}"

    addr = address or "*"
    parts = []
    for rtt in rtts:
        if rtt is None:
            parts.append("*")
        else:
            parts.append(f"{rtt:.1f} ms")
    if not parts:
        parts = ["*"]
    return f"{ttl:2d}  {addr:<15}  " + "  ".join(parts)


def _icmp_helper_command(payload: dict) -> list[str]:
    encoded = base64.urlsafe_b64encode(
        json.dumps(payload, ensure_ascii=False).encode("utf-8")
    ).decode("ascii")
    if getattr(sys, "frozen", False):
        command = [sys.executable]
    else:
        command = [sys.executable, os.path.abspath(sys.argv[0])]
    return [*command, "--icmp-helper", encoded]


def run_privileged_tracert_helper(payload: dict) -> int:
    """由 pkexec 启动的 ICMP 路由追踪子进程入口。"""
    if not _ICMPLIB_AVAILABLE:
        print(json.dumps({"fatal": "missing_icmplib"}), flush=True)
        return 2

    address = str(payload.get("address", "")).strip()
    max_hops = max(1, int(payload.get("max_hops", 30)))
    timeout_sec = max(0.1, float(payload.get("timeout", 2.0)))
    probes = max(1, min(5, int(payload.get("probes", 3))))
    socket_cls = ICMPv6Socket if is_ipv6_address(address) else ICMPv4Socket

    try:
        sock = socket_cls(None, privileged=True)
        request_id = unique_identifier()
        host_reached = False
        ttl = 1
        try:
            while not host_reached and ttl <= max_hops:
                reply = None
                rtts = []
                for sequence in range(probes):
                    request = ICMPRequest(
                        destination=address,
                        id=request_id,
                        sequence=sequence,
                        ttl=ttl,
                    )
                    try:
                        sock.send(request)
                        reply = sock.receive(request, timeout_sec)
                        rtt = (reply.time - request.time) * 1000.0
                        rtts.append(rtt)
                        reply.raise_for_status()
                        host_reached = True
                    except TimeExceeded:
                        time.sleep(0.05)
                    except ICMPLibError:
                        rtts.append(None)
                hop_addr = reply.source if reply is not None else None
                print(
                    json.dumps(
                        {"line": _format_hop_line(ttl, hop_addr, rtts)},
                        ensure_ascii=False,
                    ),
                    flush=True,
                )
                ttl += 1
        finally:
            sock.close()
    except SocketPermissionError:
        print(json.dumps({"fatal": "permission_error"}), flush=True)
        return 3
    except Exception as exc:
        print(json.dumps({"fatal": str(exc)}), flush=True)
        return 4
    return 0


class TracertWorker(QThread):
    """Linux 优先使用系统 traceroute，其他平台使用 icmplib。"""

    lineReceived = Signal(object)
    finishedOk = Signal()
    failed = Signal(str)

    def __init__(
        self,
        target: str,
        max_hops: int,
        timeout_sec: float,
        probes: int = 3,
        parent=None,
    ):
        super().__init__(parent)
        self.target = target
        self.max_hops = max_hops
        self.timeout_sec = timeout_sec
        self.probes = max(1, min(5, int(probes)))
        self._sock = None
        self._process = None

    def requestInterruption(self) -> None:
        super().requestInterruption()
        sock = self._sock
        if sock is not None:
            try:
                sock.close()
            except Exception:
                pass
        process = self._process
        if process is not None:
            try:
                process.terminate()
            except OSError:
                pass

    def run(self) -> None:
        try:
            if platform.startswith("linux"):
                traceroute_command = shutil.which("traceroute")
                address = self._resolve_linux_target()
                self._emit_trace_header(address)
                if traceroute_command:
                    self._trace_linux_command(traceroute_command, address)
                else:
                    if not _ICMPLIB_AVAILABLE:
                        self.failed.emit("missing_icmplib")
                        return
                    if hasattr(os, "geteuid") and os.geteuid() != 0:
                        self._trace_linux_elevated(address)
                    else:
                        self._trace(address)
            else:
                if not _ICMPLIB_AVAILABLE:
                    self.failed.emit("missing_icmplib")
                    return
                address = self.target
                if is_hostname(address):
                    address = resolve(address)[0]
                self._emit_trace_header(address)
                self._trace(address)
            if not self.isInterruptionRequested():
                self.finishedOk.emit()
        except (NameLookupError, socket.gaierror):
            if not self.isInterruptionRequested():
                self.failed.emit("resolve_fail")
        except SocketPermissionError:
            if not self.isInterruptionRequested():
                self.failed.emit("permission_error")
        except Exception as exc:  # pragma: no cover
            if not self.isInterruptionRequested():
                self.failed.emit(str(exc))
        finally:
            self._sock = None
            self._process = None

    def _resolve_linux_target(self) -> str:
        infos = socket.getaddrinfo(self.target, None, type=socket.SOCK_DGRAM)
        if not infos:
            raise socket.gaierror(self.target)
        return str(infos[0][4][0])

    def _emit_trace_header(self, address: str) -> None:
        self.lineReceived.emit(
            (
                "tracert_to",
                {
                    "target": self.target,
                    "ip": address,
                    "hops": self.max_hops,
                },
            )
        )

    def _trace_linux_command(self, traceroute_command: str, address: str) -> None:
        env = os.environ.copy()
        env.update({"LC_ALL": "C", "LANG": "C"})
        command = [
            traceroute_command,
            "-n",
            "-m",
            str(self.max_hops),
            "-q",
            str(self.probes),
            "-w",
            str(self.timeout_sec),
            address,
        ]
        process = subprocess.Popen(
            command,
            stdout=subprocess.PIPE,
            stderr=subprocess.STDOUT,
            text=True,
            encoding="utf-8",
            errors="replace",
            env=env,
            bufsize=1,
        )
        self._process = process
        output_lines = []
        if process.stdout is not None:
            for raw_line in process.stdout:
                if self.isInterruptionRequested():
                    process.terminate()
                    break
                line = raw_line.strip()
                if not line:
                    continue
                output_lines.append(line)
                if line.lower().startswith("traceroute to "):
                    continue
                self.lineReceived.emit(line)
        returncode = process.wait()
        self._process = None
        if self.isInterruptionRequested():
            return
        if returncode != 0:
            raise RuntimeError("\n".join(output_lines) or f"traceroute exited with {returncode}")

    def _trace_linux_elevated(self, address: str) -> None:
        pkexec = shutil.which("pkexec")
        if not pkexec:
            for candidate in ("/usr/bin/pkexec", "/bin/pkexec"):
                if os.path.isfile(candidate) and os.access(candidate, os.X_OK):
                    pkexec = candidate
                    break
        if not pkexec:
            raise RuntimeError("pkexec_not_found")

        payload = {
            "mode": "tracert",
            "address": address,
            "max_hops": self.max_hops,
            "timeout": self.timeout_sec,
            "probes": self.probes,
        }
        process = subprocess.Popen(
            [pkexec, *_icmp_helper_command(payload)],
            stdout=subprocess.PIPE,
            stderr=subprocess.STDOUT,
            text=True,
            encoding="utf-8",
            errors="replace",
            bufsize=1,
        )
        self._process = process
        fatal_error = ""
        unparsed_output = []
        if process.stdout is not None:
            for raw_line in process.stdout:
                if self.isInterruptionRequested():
                    process.terminate()
                    break
                line = raw_line.strip()
                if not line:
                    continue
                try:
                    message = json.loads(line)
                except json.JSONDecodeError:
                    unparsed_output.append(line)
                    continue
                if "fatal" in message:
                    fatal_error = str(message["fatal"])
                elif "line" in message:
                    self.lineReceived.emit(str(message["line"]))
        returncode = process.wait()
        self._process = None
        if self.isInterruptionRequested():
            return
        if returncode == 126:
            raise RuntimeError("authorization_cancelled")
        if fatal_error:
            raise RuntimeError(fatal_error)
        if returncode != 0:
            raise RuntimeError(
                "\n".join(unparsed_output) or f"pkexec exited with {returncode}"
            )

    def _trace(self, address: str) -> None:
        socket_cls = ICMPv6Socket if is_ipv6_address(address) else ICMPv4Socket
        # 优先使用非特权 ICMP；系统不允许时回退到特权原始套接字
        try:
            sock = socket_cls(None, privileged=False)
        except SocketPermissionError:
            sock = socket_cls(None, privileged=True)
        self._sock = sock
        request_id = unique_identifier()
        host_reached = False
        ttl = 1

        try:
            while not host_reached and ttl <= self.max_hops:
                if self.isInterruptionRequested():
                    return

                reply = None
                rtts = []
                for sequence in range(self.probes):
                    if self.isInterruptionRequested():
                        return
                    request = ICMPRequest(
                        destination=address,
                        id=request_id,
                        sequence=sequence,
                        ttl=ttl,
                    )
                    try:
                        sock.send(request)
                        reply = sock.receive(request, self.timeout_sec)
                        rtt = (reply.time - request.time) * 1000.0
                        rtts.append(rtt)
                        # Echo Reply → 到达目的地；Time Exceeded 在 except 中处理
                        reply.raise_for_status()
                        host_reached = True
                    except TimeExceeded:
                        # 中间网关响应，RTT 已记录
                        time.sleep(0.05)
                    except ICMPLibError:
                        rtts.append(None)

                hop_addr = reply.source if reply is not None else None
                self.lineReceived.emit(_format_hop_line(ttl, hop_addr, rtts))
                ttl += 1
        finally:
            try:
                sock.close()
            except Exception:
                pass
            self._sock = None


class PortTestWorker(QThread):
    """TCP/UDP 客户端或服务端测试"""

    logLine = Signal(object)
    finishedOk = Signal()
    failed = Signal(object)

    def __init__(
        self,
        *,
        role: str,
        protocol: str,
        host: str,
        port: int,
        timeout: float,
        payload: bytes,
        firewall: Optional[FirewallRuleManager] = None,
        parent=None,
    ):
        super().__init__(parent)
        self.role = role  # client | server
        self.protocol = protocol  # tcp | udp
        self.host = host
        self.port = port
        self.timeout = timeout
        self.payload = payload
        self._sock: Optional[socket.socket] = None
        self._stop = False
        self.firewall = firewall if role == "server" else None
        self.firewall_rule: Optional[dict[str, str]] = None
        self._failed = False

    def requestInterruption(self) -> None:
        self._stop = True
        super().requestInterruption()
        sock = self._sock
        if sock is not None:
            try:
                sock.close()
            except OSError:
                pass

    def run(self) -> None:
        try:
            if self.role == "client":
                if self.protocol == "tcp":
                    self._run_tcp_client()
                else:
                    self._run_udp_client()
            else:
                if self.protocol == "tcp":
                    self._run_tcp_server()
                else:
                    self._run_udp_server()
            if not self._failed and not self._stop and not self.isInterruptionRequested():
                self.finishedOk.emit()
        except Exception as exc:  # pragma: no cover
            if not self._stop and not self.isInterruptionRequested():
                self.failed.emit(str(exc))
        finally:
            sock = self._sock
            self._sock = None
            if sock is not None:
                try:
                    sock.close()
                except OSError:
                    pass
            if self.firewall is not None and self.firewall_rule is not None:
                try:
                    self.firewall.close_port(self.firewall_rule)
                except FirewallError as exc:
                    self.logLine.emit(("firewall_cleanup_error", {"err": str(exc)}))
                self.firewall_rule = None

    def _run_tcp_client(self) -> None:
        self.logLine.emit(("tcp_connecting", {"host": self.host, "port": self.port}))
        sock = socket.socket(socket.AF_INET, socket.SOCK_STREAM)
        self._sock = sock
        sock.settimeout(self.timeout)
        started = time.perf_counter()
        try:
            sock.connect((self.host, self.port))
        except OSError as exc:
            self.logLine.emit(("connect_error", {"err": str(exc)}))
            self.logLine.emit("result_unreachable")
            return

        elapsed_ms = (time.perf_counter() - started) * 1000.0
        self.logLine.emit(("tcp_connected", {"ms": elapsed_ms}))
        self.logLine.emit("result_reach")

        if not self.payload:
            return

        try:
            sock.sendall(self.payload)
            self.logLine.emit(("tcp_sent", {"n": len(self.payload)}))
        except OSError as exc:
            self.logLine.emit(("send_error", {"err": str(exc)}))
            return

        sock.settimeout(self.timeout)
        try:
            data = sock.recv(65535)
        except socket.timeout:
            self.logLine.emit("tcp_no_data")
            return
        except OSError as exc:
            if self._stop:
                return
            self.logLine.emit(str(exc))
            return

        if not data:
            self.logLine.emit("tcp_closed")
        else:
            self.logLine.emit(
                ("tcp_recv", {"n": len(data), "data": _preview_bytes(data)})
            )

    def _run_udp_client(self) -> None:
        self.logLine.emit(("udp_sending", {"host": self.host, "port": self.port}))
        sock = socket.socket(socket.AF_INET, socket.SOCK_DGRAM)
        self._sock = sock
        sock.settimeout(self.timeout)
        # 空负载时发送短探测串，便于对端/回显服务识别
        payload = self.payload if self.payload else b"port-probe"
        try:
            sock.sendto(payload, (self.host, self.port))
            self.logLine.emit(("udp_sent", {"n": len(payload)}))
        except OSError as exc:
            self.logLine.emit(("send_error", {"err": str(exc)}))
            self.logLine.emit("result_unreachable")
            return

        try:
            data, peer = sock.recvfrom(65535)
            self.logLine.emit(
                (
                    "udp_recv",
                    {
                        "peer": f"{peer[0]}:{peer[1]}",
                        "n": len(data),
                        "data": _preview_bytes(data),
                    },
                )
            )
            self.logLine.emit("result_reach")
        except socket.timeout:
            self.logLine.emit("udp_no_reply")
            self.logLine.emit("result_udp_no_reply")
        except OSError as exc:
            if not self._stop:
                self.logLine.emit(str(exc))
                self.logLine.emit("result_unreachable")

    def _open_firewall(self) -> bool:
        if self.firewall is None:
            return True
        try:
            self.firewall.cleanup_stale()
            self.firewall_rule = self.firewall.open_port(self.protocol, self.port)
            self.logLine.emit(("firewall_opened", {"protocol": self.protocol, "port": self.port}))
            return True
        except FirewallError as exc:
            if exc.cancelled:
                self.failed.emit("firewall_auth_cancelled")
            else:
                self.failed.emit(("firewall_error", {"err": str(exc)}))
            return True

    def _run_tcp_server(self) -> None:
        # 本机服务端：固定监听所有本地地址
        bind_host = "0.0.0.0"
        if not self._open_firewall():
            return
        sock = socket.socket(socket.AF_INET, socket.SOCK_STREAM)
        self._sock = sock
        sock.setsockopt(socket.SOL_SOCKET, socket.SO_REUSEADDR, 1)
        try:
            sock.bind((bind_host, self.port))
            sock.listen(5)
        except OSError as exc:
            self._failed = True
            if _is_addr_in_use(exc):
                self.failed.emit(("port_in_use", {"host": bind_host, "port": self.port}))
            else:
                self.failed.emit(("bind_error", {"err": str(exc)}))
            return

        self.logLine.emit(("tcp_listen", {"host": bind_host, "port": self.port}))
        sock.settimeout(0.5)
        while not self._stop and not self.isInterruptionRequested():
            try:
                client, addr = sock.accept()
            except socket.timeout:
                continue
            except OSError:
                break
            peer = f"{addr[0]}:{addr[1]}"
            self.logLine.emit(("tcp_accepted", {"peer": peer}))
            self._handle_tcp_client(client, peer)

    def _handle_tcp_client(self, client: socket.socket, peer: str) -> None:
        client.settimeout(0.5)
        try:
            while not self._stop and not self.isInterruptionRequested():
                try:
                    data = client.recv(65535)
                except socket.timeout:
                    continue
                except OSError:
                    break
                if not data:
                    self.logLine.emit(("tcp_client_closed", {"peer": peer}))
                    break
                self.logLine.emit(
                    ("tcp_recv", {"n": len(data), "data": _preview_bytes(data)})
                )
                try:
                    client.sendall(data)
                    self.logLine.emit(("tcp_sent", {"n": len(data)}))
                except OSError as exc:
                    self.logLine.emit(("send_error", {"err": str(exc)}))
                    break
        finally:
            try:
                client.close()
            except OSError:
                pass

    def _run_udp_server(self) -> None:
        # 本机服务端：固定监听所有本地地址
        bind_host = "0.0.0.0"
        if not self._open_firewall():
            return
        sock = socket.socket(socket.AF_INET, socket.SOCK_DGRAM)
        self._sock = sock
        try:
            sock.bind((bind_host, self.port))
        except OSError as exc:
            self._failed = True
            if _is_addr_in_use(exc):
                self.failed.emit(("port_in_use", {"host": bind_host, "port": self.port}))
            else:
                self.failed.emit(("bind_error", {"err": str(exc)}))
            return

        self.logLine.emit(("udp_listen", {"host": bind_host, "port": self.port}))
        sock.settimeout(0.5)
        while not self._stop and not self.isInterruptionRequested():
            try:
                data, peer = sock.recvfrom(65535)
            except socket.timeout:
                continue
            except OSError:
                break
            peer_s = f"{peer[0]}:{peer[1]}"
            self.logLine.emit(
                (
                    "udp_recv",
                    {
                        "peer": peer_s,
                        "n": len(data),
                        "data": _preview_bytes(data),
                    },
                )
            )
            reply = self.payload if self.payload else data
            try:
                sock.sendto(reply, peer)
                self.logLine.emit(("udp_sent", {"n": len(reply)}))
            except OSError as exc:
                self.logLine.emit(("send_error", {"err": str(exc)}))


class TracertPortTestPage(QWidget):
    """Tracert + TCP/UDP 端口测试"""

    def __init__(self, main_window=None):
        super().__init__()
        self.main_window = main_window
        self._tracert_worker: Optional[TracertWorker] = None
        self._port_worker: Optional[PortTestWorker] = None
        self._firewall = FirewallRuleManager()
        self._elevated_server_pending = None
        self._init_ui()
        self.retranslate_ui()

    def _lang(self) -> str:
        if self.main_window and getattr(self.main_window, "current_lang", None):
            return self.main_window.current_lang
        return "zh"

    def _tr(self, key: str) -> str:
        return PAGE_TRANSLATIONS[self._lang()].get(key, key)

    def _format_msg(self, msg) -> str:
        if isinstance(msg, tuple):
            key, kwargs = msg
            template = self._tr(key)
            try:
                return template.format(**kwargs)
            except (KeyError, ValueError):
                return template
        if isinstance(msg, str) and msg in PAGE_TRANSLATIONS.get(self._lang(), {}):
            return self._tr(msg)
        return str(msg)

    def _append_log(self, edit: QTextEdit, text: str) -> None:
        edit.append(f"[{_now()}] {text}")
        edit.moveCursor(QTextCursor.MoveOperation.End)

    def _init_ui(self) -> None:
        layout = QVBoxLayout(self)
        layout.setContentsMargins(0, 0, 0, 0)
        layout.setSpacing(10)

        splitter = QSplitter(Qt.Orientation.Vertical)
        splitter.setChildrenCollapsible(False)
        splitter.setHandleWidth(10)
        splitter.addWidget(self._build_tracert_section())
        splitter.addWidget(self._build_port_section())
        splitter.setStretchFactor(0, 1)
        splitter.setStretchFactor(1, 1)
        layout.addWidget(splitter)

    def _section_title(self) -> QLabel:
        title = QLabel()
        title.setObjectName("sectionTitle")
        title.setStyleSheet(
            "QLabel#sectionTitle {"
            "font-size: 14px; font-weight: bold; color: #1f2937;"
            "padding-bottom: 6px;"
            "border-bottom: 1px solid #d0d5dd;"
            "}"
        )
        title.setWordWrap(True)
        return title

    def _make_section_box(self) -> tuple[QFrame, QVBoxLayout]:
        """带边框分区，与 IP 地址计算页一致"""
        box = QFrame()
        box.setObjectName("sectionBox")
        box.setStyleSheet(SECTION_STYLE)
        outer = QVBoxLayout(box)
        outer.setContentsMargins(10, 10, 10, 10)
        outer.setSpacing(8)
        return box, outer

    def _build_tracert_section(self) -> QWidget:
        page, layout = self._make_section_box()

        self.tracert_section_title = self._section_title()
        layout.addWidget(self.tracert_section_title)

        form = QFormLayout()
        form.setFieldGrowthPolicy(QFormLayout.FieldGrowthPolicy.ExpandingFieldsGrow)

        self.tracert_target_label = QLabel()
        self.tracert_target = QLineEdit()
        form.addRow(self.tracert_target_label, self.tracert_target)

        self.tracert_hops_label = QLabel()
        self.tracert_hops = QSpinBox()
        self.tracert_hops.setRange(1, 64)
        self.tracert_hops.setValue(30)
        form.addRow(self.tracert_hops_label, self.tracert_hops)

        self.tracert_probes_label = QLabel()
        self.tracert_probes = QSpinBox()
        self.tracert_probes.setRange(1, 5)
        self.tracert_probes.setValue(3)
        form.addRow(self.tracert_probes_label, self.tracert_probes)

        self.tracert_timeout_label = QLabel()
        self.tracert_timeout = QDoubleSpinBox()
        self.tracert_timeout.setRange(0.5, 30.0)
        self.tracert_timeout.setSingleStep(0.5)
        self.tracert_timeout.setDecimals(1)
        self.tracert_timeout.setValue(2.0)
        form.addRow(self.tracert_timeout_label, self.tracert_timeout)
        layout.addLayout(form)

        controls = QHBoxLayout()
        self.tracert_start_btn = QPushButton()
        self.tracert_start_btn.clicked.connect(self._on_tracert_start)
        self.tracert_stop_btn = QPushButton()
        self.tracert_stop_btn.clicked.connect(self._on_tracert_stop)
        self.tracert_stop_btn.setEnabled(False)
        self.tracert_reset_btn = QPushButton()
        self.tracert_reset_btn.clicked.connect(self._on_tracert_reset_defaults)
        self.tracert_clear_btn = QPushButton()
        self.tracert_clear_btn.clicked.connect(lambda: self.tracert_log.clear())
        controls.addWidget(self.tracert_start_btn)
        controls.addWidget(self.tracert_stop_btn)
        controls.addWidget(self.tracert_reset_btn)
        controls.addWidget(self.tracert_clear_btn)
        controls.addStretch()
        layout.addLayout(controls)

        self.tracert_log = QTextEdit()
        self.tracert_log.setReadOnly(True)
        self.tracert_log.setFont(QFont("Menlo" if platform == "darwin" else "Consolas", 10))
        self.tracert_log.setSizePolicy(
            QSizePolicy.Policy.Expanding, QSizePolicy.Policy.Expanding
        )
        layout.addWidget(self.tracert_log)
        return page

    def _build_port_section(self) -> QWidget:
        page, layout = self._make_section_box()

        self.port_section_title = self._section_title()
        layout.addWidget(self.port_section_title)

        form = QFormLayout()
        form.setFormAlignment(Qt.AlignmentFlag.AlignLeft | Qt.AlignmentFlag.AlignTop)
        form.setLabelAlignment(Qt.AlignmentFlag.AlignLeft | Qt.AlignmentFlag.AlignVCenter)
        form.setFieldGrowthPolicy(QFormLayout.FieldGrowthPolicy.ExpandingFieldsGrow)
        self._port_form = form

        self.port_mode_label = QLabel()
        self.port_mode = QComboBox()
        self.port_mode.addItem("", "client")
        self.port_mode.addItem("", "server")
        self.port_mode.currentIndexChanged.connect(self._on_port_mode_changed)
        form.addRow(self.port_mode_label, self.port_mode)

        self.port_proto_label = QLabel()
        self.port_proto = QComboBox()
        self.port_proto.addItem("TCP", "tcp")
        self.port_proto.addItem("UDP", "udp")
        self.port_proto.currentIndexChanged.connect(self._on_port_mode_changed)
        form.addRow(self.port_proto_label, self.port_proto)

        self.port_host_label = QLabel()
        self.port_host = QLineEdit()
        form.addRow(self.port_host_label, self.port_host)

        self.port_port_label = QLabel()
        self.port_port = QSpinBox()
        self.port_port.setRange(1, 65535)
        self.port_port.setValue(8080)
        form.addRow(self.port_port_label, self.port_port)

        self.port_timeout_label = QLabel()
        self.port_timeout = QDoubleSpinBox()
        self.port_timeout.setRange(0.5, 60.0)
        self.port_timeout.setSingleStep(0.5)
        self.port_timeout.setDecimals(1)
        self.port_timeout.setValue(3.0)
        form.addRow(self.port_timeout_label, self.port_timeout)

        self.port_payload_label = QLabel()
        self.port_payload = QLineEdit()
        form.addRow(self.port_payload_label, self.port_payload)
        layout.addLayout(form)

        self.port_hint = QLabel()
        self.port_hint.setWordWrap(True)
        self.port_hint.setVisible(False)
        layout.addWidget(self.port_hint)

        controls = QHBoxLayout()
        self.port_start_btn = QPushButton()
        self.port_start_btn.clicked.connect(self._on_port_start)
        self.port_stop_btn = QPushButton()
        self.port_stop_btn.clicked.connect(self._on_port_stop)
        self.port_stop_btn.setEnabled(False)
        self.port_reset_btn = QPushButton()
        self.port_reset_btn.clicked.connect(self._on_port_reset_defaults)
        self.port_clear_btn = QPushButton()
        self.port_clear_btn.clicked.connect(lambda: self.port_log.clear())
        controls.addWidget(self.port_start_btn)
        controls.addWidget(self.port_stop_btn)
        controls.addWidget(self.port_reset_btn)
        controls.addWidget(self.port_clear_btn)
        controls.addStretch()
        layout.addLayout(controls)

        self.port_log = QTextEdit()
        self.port_log.setReadOnly(True)
        self.port_log.setFont(QFont("Menlo" if platform == "darwin" else "Consolas", 10))
        self.port_log.setSizePolicy(
            QSizePolicy.Policy.Expanding, QSizePolicy.Policy.Expanding
        )
        layout.addWidget(self.port_log)
        return page

    def retranslate_ui(self) -> None:
        tr = self._tr
        self.tracert_section_title.setText(tr("section_tracert"))
        self.port_section_title.setText(tr("section_port"))

        self.tracert_target_label.setText(tr("target"))
        self.tracert_target.setPlaceholderText(tr("target_placeholder"))
        self.tracert_hops_label.setText(tr("max_hops"))
        self.tracert_probes_label.setText(tr("probes"))
        self.tracert_timeout_label.setText(tr("timeout"))
        self.tracert_start_btn.setText(tr("start"))
        self.tracert_stop_btn.setText(tr("stop"))
        self.tracert_reset_btn.setText(tr("reset_defaults"))
        self.tracert_clear_btn.setText(tr("clear"))

        self.port_mode_label.setText(tr("mode"))
        self.port_mode.setItemText(0, tr("mode_client"))
        self.port_mode.setItemText(1, tr("mode_server"))
        self.port_proto_label.setText(tr("protocol"))
        self.port_host_label.setText(tr("host"))
        self.port_host.setPlaceholderText(tr("host_client_placeholder"))
        self.port_port_label.setText(tr("port"))
        self.port_timeout_label.setText(tr("timeout"))
        self.port_payload_label.setText(tr("payload"))
        self.port_payload.setPlaceholderText(tr("payload_placeholder"))
        self.port_start_btn.setText(tr("start"))
        self.port_stop_btn.setText(tr("stop"))
        self.port_reset_btn.setText(tr("reset_defaults"))
        self.port_clear_btn.setText(tr("clear"))
        self._on_port_mode_changed()

    def _on_port_mode_changed(self) -> None:
        role = self.port_mode.currentData()
        is_server = role == "server"
        is_tcp = self.port_proto.currentData() == "tcp"
        # TCP 服务端固定回显，不使用「发送内容」
        show_payload = not (is_server and is_tcp)
        # 用 setRowVisible 折叠整行，避免仅 setVisible 后表单内容居中
        form = self._port_form
        form.setRowVisible(self.port_host, not is_server)
        form.setRowVisible(self.port_timeout, not is_server)
        form.setRowVisible(self.port_payload, show_payload)
        self.port_hint.setVisible(is_server)
        if is_server:
            self.port_hint.setText(f"{self._tr('listen_hint')}{self._tr('echo_note')}")
        else:
            self.port_hint.clear()
        # 运行中保持表单只读；结束后再恢复可编辑
        running = bool(self._port_worker and self._port_worker.isRunning())
        self._set_port_inputs_enabled(not running)

    def _on_tracert_reset_defaults(self) -> None:
        if self._tracert_worker and self._tracert_worker.isRunning():
            return
        self.tracert_target.clear()
        self.tracert_hops.setValue(30)
        self.tracert_probes.setValue(3)
        self.tracert_timeout.setValue(2.0)

    def _on_port_reset_defaults(self) -> None:
        if self._port_worker and self._port_worker.isRunning():
            return
        self.port_mode.setCurrentIndex(0)
        self.port_proto.setCurrentIndex(0)
        self.port_host.clear()
        self.port_port.setValue(8080)
        self.port_timeout.setValue(3.0)
        self.port_payload.clear()
        self._on_port_mode_changed()

    # ----- Tracert -----

    def _on_tracert_start(self) -> None:
        target = self.tracert_target.text().strip()
        if not target:
            QMessageBox.warning(self, "", self._tr("empty_target"))
            return
        if self._tracert_worker and self._tracert_worker.isRunning():
            return

        self._append_log(self.tracert_log, self._tr("tracert_running"))
        self.tracert_start_btn.setEnabled(False)
        self.tracert_stop_btn.setEnabled(True)
        self.tracert_reset_btn.setEnabled(False)
        self.tracert_target.setEnabled(False)
        self.tracert_hops.setEnabled(False)
        self.tracert_probes.setEnabled(False)
        self.tracert_timeout.setEnabled(False)

        worker = TracertWorker(
            target,
            self.tracert_hops.value(),
            self.tracert_timeout.value(),
            probes=self.tracert_probes.value(),
            parent=self,
        )
        worker.lineReceived.connect(self._on_tracert_line)
        worker.finishedOk.connect(self._on_tracert_finished)
        worker.failed.connect(self._on_tracert_failed)
        worker.finished.connect(self._on_tracert_thread_done)
        self._tracert_worker = worker
        worker.start()

    def _on_tracert_line(self, msg) -> None:
        self._append_log(self.tracert_log, self._format_msg(msg))

    def _on_tracert_stop(self) -> None:
        worker = self._tracert_worker
        if worker and worker.isRunning():
            worker.requestInterruption()
            self._append_log(self.tracert_log, self._tr("tracert_stopped"))

    def _on_tracert_finished(self) -> None:
        self._append_log(self.tracert_log, self._tr("tracert_done"))

    def _on_tracert_failed(self, err: str) -> None:
        mapping = {
            "missing_icmplib": "missing_icmplib",
            "permission_error": "permission_error",
            "pkexec_not_found": "pkexec_not_found",
            "authorization_cancelled": "authorization_cancelled",
            "resolve_fail": "tracert_resolve_fail",
        }
        key = mapping.get(err)
        msg = self._tr(key) if key else self._tr("tracert_failed").format(err=err)
        self._append_log(self.tracert_log, msg)
        if key in (
            "missing_icmplib",
            "permission_error",
            "pkexec_not_found",
            "authorization_cancelled",
        ):
            QMessageBox.warning(self, "", msg)

    def _on_tracert_thread_done(self) -> None:
        self.tracert_start_btn.setEnabled(True)
        self.tracert_stop_btn.setEnabled(False)
        self.tracert_reset_btn.setEnabled(True)
        self.tracert_target.setEnabled(True)
        self.tracert_hops.setEnabled(True)
        self.tracert_probes.setEnabled(True)
        self.tracert_timeout.setEnabled(True)

    # ----- Port test -----

    def _set_port_inputs_enabled(self, enabled: bool) -> None:
        self.port_mode.setEnabled(enabled)
        self.port_proto.setEnabled(enabled)
        self.port_host.setEnabled(enabled)
        self.port_port.setEnabled(enabled)
        self.port_timeout.setEnabled(enabled)
        self.port_payload.setEnabled(enabled)

    @staticmethod
    def _is_windows_admin() -> bool:
        if platform != "win32":
            return True
        try:
            import ctypes

            return bool(ctypes.windll.shell32.IsUserAnAdmin())
        except (AttributeError, OSError):
            return False

    @staticmethod
    def _relaunch_as_admin(arguments: list[str]) -> bool:
        if platform != "win32":
            return False
        try:
            import ctypes
            import sys

            if getattr(sys, "frozen", False):
                file_name = sys.executable
                parameters = subprocess.list2cmdline(list(arguments))
            else:
                file_name = sys.executable
                script = os.path.abspath(sys.argv[0])
                parameters = subprocess.list2cmdline([script, *arguments])
            result = ctypes.windll.shell32.ShellExecuteW(
                None, "runas", file_name, parameters, os.path.dirname(file_name), 1
            )
            return result > 32
        except (OSError, AttributeError):
            return False

    def _elevate_server(self, config: dict) -> bool:
        answer = QMessageBox.question(
            self,
            self._tr("elevate_title"),
            self._tr("elevate_text"),
            QMessageBox.StandardButton.Yes | QMessageBox.StandardButton.No,
            QMessageBox.StandardButton.No,
        )
        if answer != QMessageBox.StandardButton.Yes:
            return False

        payload = base64.urlsafe_b64encode(
            json.dumps(config, ensure_ascii=True).encode("utf-8")
        ).decode("ascii")
        arguments = ["--page", "tracert_port", "--elevated-port-config", payload]
        main_module = __import__("sys").modules.get("main")
        relaunch = getattr(main_module, "relaunch_as_admin", None)
        if relaunch:
            try:
                launched = bool(relaunch(arguments))
            except (OSError, AttributeError):
                launched = False
        else:
            launched = self._relaunch_as_admin(arguments)
        if not launched:
            QMessageBox.warning(self, self._tr("elevate_title"), self._tr("elevate_failed"))
            return False
        QApplication.instance().quit()
        return True

    def apply_elevated_port_config(self, config: dict) -> None:
        """接收管理员实例的服务端参数，并在事件循环启动后自动开始测试"""
        self._elevated_server_pending = config
        QTimer.singleShot(0, self._maybe_start_elevated_server)

    def _maybe_start_elevated_server(self) -> None:
        config = self._elevated_server_pending
        self._elevated_server_pending = None
        if not isinstance(config, dict):
            return
        if config.get("role") != "server":
            return
        server_index = self.port_mode.findData("server")
        if server_index >= 0:
            self.port_mode.setCurrentIndex(server_index)
        protocol_index = self.port_proto.findData(config.get("protocol"))
        self.port_proto.setCurrentIndex(protocol_index if protocol_index >= 0 else 0)
        self.port_port.setValue(max(1, min(65535, int(config.get("port", 8080)))))
        self.port_timeout.setValue(max(0.5, min(30.0, float(config.get("timeout", 3.0)))))
        self.port_payload.setText(str(config.get("payload", "")))
        self._on_port_start()

    def _on_port_start(self) -> None:
        if self._port_worker and self._port_worker.isRunning():
            return

        role = self.port_mode.currentData()
        protocol = self.port_proto.currentData()
        host = self.port_host.text().strip() if role == "client" else "0.0.0.0"
        port = self.port_port.value()
        timeout = self.port_timeout.value()
        payload_text = self.port_payload.text()
        payload = payload_text.encode("utf-8") if payload_text else b""

        if role == "client" and not host:
            QMessageBox.warning(self, "", self._tr("empty_host"))
            return
        if not (1 <= port <= 65535):
            QMessageBox.warning(self, "", self._tr("invalid_port"))
            return

        if role == "server" and platform == "win32" and not self._is_windows_admin():
            config = {
                "role": role,
                "protocol": protocol,
                "port": port,
                "timeout": timeout,
                "payload": payload_text,
            }
            self._elevate_server(config)
            return

        self.port_start_btn.setEnabled(False)
        self.port_stop_btn.setEnabled(True)
        self.port_reset_btn.setEnabled(False)
        self._set_port_inputs_enabled(False)

        worker = PortTestWorker(
            role=role,
            protocol=protocol,
            host=host,
            port=port,
            timeout=timeout,
            payload=payload,
            firewall=self._firewall,
            parent=self,
        )
        worker.logLine.connect(self._on_port_log)
        worker.finishedOk.connect(self._on_port_finished_ok)
        worker.failed.connect(self._on_port_failed)
        worker.finished.connect(self._on_port_thread_done)
        self._port_worker = worker
        worker.start()

    def _on_port_stop(self) -> None:
        worker = self._port_worker
        if worker and worker.isRunning():
            worker.requestInterruption()
            key = "server_stopped" if worker.role == "server" else "test_stopped"
            self._append_log(self.port_log, self._tr(key))

    def _on_port_log(self, msg) -> None:
        self._append_log(self.port_log, self._format_msg(msg))

    def _on_port_finished_ok(self) -> None:
        if self.port_mode.currentData() == "server":
            self._append_log(self.port_log, self._tr("server_stopped"))

    def _on_port_failed(self, err) -> None:
        msg = self._format_msg(err)
        self._append_log(self.port_log, msg)
        key = err[0] if isinstance(err, tuple) else err
        if key in {"port_in_use", "firewall_error", "firewall_auth_cancelled"}:
            QMessageBox.warning(self, "", msg)

    def _on_port_thread_done(self) -> None:
        self.port_start_btn.setEnabled(True)
        self.port_stop_btn.setEnabled(False)
        self.port_reset_btn.setEnabled(True)
        self._set_port_inputs_enabled(True)
        self._on_port_mode_changed()

    def shutdown(self) -> None:
        worker = self._port_worker
        if worker and worker.isRunning():
            worker.requestInterruption()
            worker.wait(3000)
        self._firewall.cleanup()
