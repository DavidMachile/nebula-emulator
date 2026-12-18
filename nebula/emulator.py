"""模拟器进程与实例运行时管理。

每个实例对应一个由 Android Emulator (QEMU) 驱动的独立 Android 虚拟机：
  - console port (telnet 控制台，用于旋转/定位等)
  - adb port (连接我们私有 adb server)
  - gRPC port (画面帧、触控、按键、剪贴板、传感器等控制通道)
"""
from __future__ import annotations

import json
import os
import shutil
import signal
import socket
import subprocess
import threading
import time
from dataclasses import dataclass, field
from pathlib import Path
from typing import Any, Optional

from .paths import (
    ADB_BIN,
    ADB_SERVER_PORT_BASE,
    AVD_HOME,
    DATA_DIR,
    EMULATOR_BIN,
    LOG_DIR,
    RUNTIME_DIR,
    SDK_ROOT,
    SYSTEM_IMAGE_DIR,
    ensure_dirs,
)
from .instances import Instance, InstanceManager

PORT_BASE = 5600          # console 端口起始，成对分配（console, console+1）
GRPC_PORT_BASE = 8650     # gRPC 端口起始
RUN_DIR = DATA_DIR / "run"

_alloc_lock = threading.Lock()


def _port_free(port: int) -> bool:
    for host in ("127.0.0.1",):
        with socket.socket(socket.AF_INET, socket.SOCK_STREAM) as s:
            s.setsockopt(socket.SOL_SOCKET, socket.SO_REUSEADDR, 1)
            try:
                s.bind((host, port))
            except OSError:
                return False
    return True


def allocate_ports(manager: InstanceManager) -> tuple[int, int, int]:
    """为实例挑选空闲的 (console, adb, grpc) 端口三元组。"""
    with _alloc_lock:
        used_console = {i.console_port for i in manager.instances if i.console_port}
        console = PORT_BASE
        while console < PORT_BASE + 400:
            if console not in used_console and _port_free(console) and _port_free(console + 1) \
                    and _port_free(console + 2):
                break
            console += 2
        used_grpc = {i.grpc_port for i in manager.instances if i.grpc_port}
        grpc = GRPC_PORT_BASE
        while grpc < GRPC_PORT_BASE + 400:
            if grpc not in used_grpc and _port_free(grpc):
                break
            grpc += 1
        return console, console + 1, grpc


def adb_env(server_port: int | None = None) -> dict[str, str]:
    env = os.environ.copy()
    env["ANDROID_ADB_SERVER_PORT"] = str(server_port or ADB_SERVER_PORT_BASE)
    if not ADB_BIN.exists():
        env["PATH"] = f"{PATH_EXTRA}:{env.get('PATH', '')}"
    return env


PATH_EXTRA = ""


def run_adb(args: list[str], server_port: int | None = None, timeout: float = 30.0,
            serial: str | None = None) -> tuple[int, str, str]:
    """调用私有 adb，不干扰系统默认 adb server（避免与其它模拟器的默认端口冲突）。"""
    adb = str(ADB_BIN) if ADB_BIN.exists() else (shutil.which("adb") or "adb")
    cmd = [adb]
    if serial:
        cmd += ["-s", serial]
    cmd += args
    env = adb_env(server_port)
    if not ADB_BIN.exists():
        env["PATH"] = f"{Path(adb).parent}:{env.get('PATH', '')}"
    try:
        p = subprocess.run(cmd, capture_output=True, text=True, timeout=timeout, env=env)
        return p.returncode, p.stdout, p.stderr
    except subprocess.TimeoutExpired as e:
        return 124, (e.stdout or b"").decode(errors="replace") if isinstance(e.stdout, bytes) else (e.stdout or ""), "timeout"
    except OSError as e:
        return 127, "", str(e)


def find_aapt2() -> str | None:
    """查找本机可用的 aapt2 / aapt（用于解析 APK 包名、应用名与启动 Activity）。"""
    candidates: list[str] = []
    # 与本项目 runtime 同级的 build-tools 优先，其次系统 Android SDK
    for sdk in (RUNTIME_DIR, Path.home() / "Library" / "Android" / "sdk"):
        bt = Path(sdk) / "build-tools"
        if bt.is_dir():
            for ver in sorted(bt.iterdir(), reverse=True):
                for name in ("aapt2", "aapt"):
                    exe = ver / name
                    if exe.exists():
                        candidates.append(str(exe))
    found = shutil.which("aapt2") or shutil.which("aapt")
    if found:
        candidates.append(found)
    return candidates[0] if candidates else None


def parse_apk_badging(apk_path: str) -> dict[str, str]:
    """解析 APK 的包名、应用标签与启动 Activity；解析失败返回空字段。"""
    import re as _re
    info = {"package": "", "label": "", "launchable": ""}
    exe = find_aapt2()
    if not exe:
        return info
    tool = "aapt2" if exe.endswith("aapt2") else "aapt"
    args = [exe, "dump", "badging", apk_path] if tool == "aapt2" else [exe, "dump", "badging", apk_path]
    try:
        p = subprocess.run(args, capture_output=True, text=True, timeout=30)
        out = p.stdout or ""
    except (OSError, subprocess.TimeoutExpired):
        return info
    m = _re.search(r"^package: name='([^']+)'", out, _re.M)
    if m:
        info["package"] = m.group(1)
    m = _re.search(r"^application-label:'([^']*)'", out, _re.M)
    if m:
        info["label"] = m.group(1)
    # 优先 default，再退回第一个 launchable
    for m in _re.finditer(r"^launchable-activity: name='([^']+)'", out, _re.M):
        if not info["launchable"]:
            info["launchable"] = m.group(1)
            # default 标志在下一行 label=... 里，取第一个即可
            break
    return info


LABEL_CACHE_FILE = DATA_DIR / "app_labels.json"


def _load_label_cache() -> dict[str, str]:
    try:
        return json.loads(LABEL_CACHE_FILE.read_text(encoding="utf-8"))
    except (OSError, json.JSONDecodeError):
        return {}


def _save_label_cache(cache: dict[str, str]) -> None:
    try:
        LABEL_CACHE_FILE.parent.mkdir(parents=True, exist_ok=True)
        LABEL_CACHE_FILE.write_text(json.dumps(cache, ensure_ascii=False, indent=2), encoding="utf-8")
    except OSError:
        pass


def ensure_adb_server(server_port: int = ADB_SERVER_PORT_BASE) -> bool:
    rc, out, err = run_adb(["start-server"], server_port=server_port, timeout=15)
    return rc == 0


def read_console_token() -> str:
    candidates = []
    home = os.environ.get("ANDROID_USER_HOME") or os.environ.get("ANDROID_EMULATOR_HOME")
    if home:
        candidates.append(Path(home) / ".emulator_console_auth_token")
    candidates.append(Path.home() / ".emulator_console_auth_token")
    for p in candidates:
        try:
            return p.read_text(encoding="utf-8").strip()
        except OSError:
            continue
    return ""


def console_command(port: int, command: str, timeout: float = 3.0) -> str:
    """向模拟器 console 端口发送一条命令并返回响应。"""
    token = read_console_token()
    try:
        with socket.create_connection(("127.0.0.1", port), timeout=timeout) as s:
            s.settimeout(0.35)

            def drain() -> str:
                buf = b""
                deadline = time.time() + timeout
                while time.time() < deadline:
                    try:
                        chunk = s.recv(4096)
                        if not chunk:
                            break
                        buf += chunk
                    except socket.timeout:
                        break
                return buf.decode(errors="replace")

            drain()
            if token:
                s.sendall(f"auth {token}\n".encode())
                drain()
            s.sendall(f"{command}\n".encode())
            return drain()
    except OSError:
        return ""


@dataclass
class RuntimeState:
    instance_id: str
    pid: int = 0
    console_port: int = 0
    adb_port: int = 0
    grpc_port: int = 0
    serial: str = ""
    started_at: float = 0.0
    log_path: str = ""
    process: Optional[subprocess.Popen] = None
    state: str = "stopped"   # starting / running / stopping / stopped / error
    booted: bool = False
    last_error: str = ""
    gpu_mode: str = "host"
    stopped_event: threading.Event = field(default_factory=threading.Event)


class EmulatorManager:
    """管理所有实例的模拟器进程与生命周期。"""

    def __init__(self, manager: InstanceManager) -> None:
        ensure_dirs()
        RUN_DIR.mkdir(parents=True, exist_ok=True)
        self.manager = manager
        self.states: dict[str, RuntimeState] = {}
        self._lock = threading.RLock()
        self._callbacks: list = []
        self._monitor_thread: Optional[threading.Thread] = None
        self._monitor_stop = threading.Event()
        self._start_monitor()
        self._recover_stale()

    # ---------- observers ----------
    def add_listener(self, cb) -> None:
        self._callbacks.append(cb)

    def _emit(self, inst_id: str, event: str) -> None:
        st = self.states.get(inst_id)
        for cb in list(self._callbacks):
            try:
                cb(inst_id, event, st)
            except Exception:
                pass

    # ---------- state ----------
    def state(self, inst_id: str) -> RuntimeState | None:
        return self.states.get(inst_id)

    def is_running(self, inst_id: str) -> bool:
        st = self.states.get(inst_id)
        if not st or st.state not in ("starting", "running"):
            return False
        if st.process is not None:
            return st.process.poll() is None
        return self._pid_alive(st.pid)

    def _recover_stale(self) -> None:
        # 清理上次异常退出的遗留 run 文件；对仍在运行的模拟器重建状态
        for f in RUN_DIR.glob("*.json"):
            try:
                data = json.loads(f.read_text(encoding="utf-8"))
                pid = int(data.get("pid", 0))
                if not self._pid_alive(pid):
                    f.unlink(missing_ok=True)
                    continue
                iid = str(data.get("instance_id", ""))
                if not iid or iid in self.states:
                    continue
                st = RuntimeState(
                    instance_id=iid,
                    pid=pid,
                    console_port=int(data.get("console_port", 0)),
                    adb_port=int(data.get("adb_port", 0)),
                    grpc_port=int(data.get("grpc_port", 0)),
                    serial=str(data.get("serial", "")),
                    started_at=float(data.get("started_at", 0.0)),
                    state="running",
                    booted=True,
                )
                self.states[iid] = st
            except Exception:
                f.unlink(missing_ok=True)

    @staticmethod
    def _pid_alive(pid: int) -> bool:
        if pid <= 0:
            return False
        try:
            os.kill(pid, 0)
            return True
        except OSError:
            return False

    # ---------- launch ----------
    def build_command(self, inst: Instance, gpu_mode: str = "host") -> list[str]:
        self.manager.write_avd_config(inst)
        self.manager.write_avd_ini(inst)
        cmd = [
            str(EMULATOR_BIN),
            "-avd", inst.avd_name,
            "-no-window",
            "-no-boot-anim",
            "-gpu", gpu_mode,
            "-memory", str(max(1024, int(inst.ram_mb))),
            "-cores", str(max(1, min(8, int(inst.cpu_cores)))),
            "-ports", f"{inst.console_port},{inst.adb_port}",
            "-grpc", str(inst.grpc_port),
            "-no-metrics",
        ]
        if inst.device_disk_writable:
            cmd.append("-writable-system")
        return cmd

    def launch(self, inst: Instance, *, wipe_data: bool = False, cold_boot: bool = False) -> RuntimeState:
        with self._lock:
            st0 = self.states.get(inst.id)
            if st0 is not None and st0.state == "error" and (st0.process is None or st0.process.poll() is not None):
                self.states.pop(inst.id, None)
            if self.is_running(inst.id):
                return self.states[inst.id]
            if not EMULATOR_BIN.exists():
                raise RuntimeError(f"缺少模拟器引擎: {EMULATOR_BIN}")
            if not SYSTEM_IMAGE_DIR.exists():
                raise RuntimeError(f"缺少系统镜像: {SYSTEM_IMAGE_DIR}")

            console, adb_port, grpc_port = allocate_ports(self.manager)
            inst.console_port, inst.adb_port, inst.grpc_port = console, adb_port, grpc_port
            self.manager.write_avd_ini(inst)
            self.manager.write_avd_config(inst)
            self.manager.save()

            LOG_DIR.mkdir(parents=True, exist_ok=True)
            log_path = LOG_DIR / f"{inst.avd_name}.log"

            gpu_mode = "host"
            cmd = self.build_command(inst, gpu_mode)
            if wipe_data:
                cmd.append("-wipe-data")
            if cold_boot:
                cmd.append("-no-snapshot-load")

            env = os.environ.copy()
            env["ANDROID_AVD_HOME"] = str(AVD_HOME)
            env["ANDROID_SDK_ROOT"] = str(RUNTIME_DIR)
            env["ANDROID_HOME"] = str(RUNTIME_DIR)
            env["ANDROID_ADB_SERVER_PORT"] = str(ADB_SERVER_PORT_BASE)
            env.setdefault("ANDROID_USER_HOME", str(DATA_DIR / "android_user"))
            env["PATH"] = f"{EMULATOR_BIN.parent}:{ADB_BIN.parent if ADB_BIN.exists() else ''}:{env.get('PATH', '')}"

            logf = open(log_path, "wb")
            try:
                proc = subprocess.Popen(cmd, stdout=logf, stderr=subprocess.STDOUT,
                                        stdin=subprocess.DEVNULL, env=env,
                                        start_new_session=True)
            except OSError as e:
                logf.close()
                raise RuntimeError(f"启动模拟器失败: {e}") from e

            st = RuntimeState(
                instance_id=inst.id,
                pid=proc.pid,
                console_port=console,
                adb_port=adb_port,
                grpc_port=grpc_port,
                serial=f"127.0.0.1:{adb_port}",
                started_at=time.time(),
                log_path=str(log_path),
                process=proc,
                state="starting",
                gpu_mode=gpu_mode,
            )
            self.states[inst.id] = st
            self._write_run_file(st)
            inst.last_launched = time.time()
            self.manager.save()

            threading.Thread(target=self._wait_ready, args=(inst, st), daemon=True).start()
            self._emit(inst.id, "launching")
            return st

    def _write_run_file(self, st: RuntimeState) -> None:
        try:
            data = {
                "instance_id": st.instance_id,
                "pid": st.pid,
                "console_port": st.console_port,
                "adb_port": st.adb_port,
                "grpc_port": st.grpc_port,
                "serial": st.serial,
                "started_at": st.started_at,
            }
            (RUN_DIR / f"{st.instance_id}.json").write_text(json.dumps(data), encoding="utf-8")
        except OSError:
            pass

    def _remove_run_file(self, inst_id: str) -> None:
        (RUN_DIR / f"{inst_id}.json").unlink(missing_ok=True)

    def _wait_ready(self, inst: Instance, st: RuntimeState) -> None:
        # 1) 等待 gRPC 端口可用并 booted；2) 同时把设备接入私有 adb server
        deadline = time.time() + 240
        adb_connected = False
        while time.time() < deadline:
            proc = st.process
            if proc is None or proc.poll() is not None:
                # 宿主 GPU 不可用时自动回退到软件渲染再试一次
                if st.gpu_mode == "host" and not getattr(st, "_gpu_retried", False):
                    st._gpu_retried = True
                    try:
                        self._relaunch_with_auto(inst, st)
                        continue
                    except Exception as e:  # noqa: BLE001
                        st.last_error = f"GPU 回退启动失败: {e}"
                st.state = "error"
                if not st.last_error:
                    st.last_error = f"模拟器进程提前退出 (exit={proc.poll() if proc else '?'})"
                self._remove_run_file(inst.id)
                self._emit(inst.id, "error")
                return
            if not adb_connected:
                rc, out, err = run_adb(["connect", f"127.0.0.1:{st.adb_port}"], timeout=8)
                if "connected" in (out + err).lower():
                    adb_connected = True
                elif rc == 0 and "already" in (out + err).lower():
                    adb_connected = True
            if adb_connected and self._check_booted(st):
                if inst.root_enable:
                    # 实例开启 Root 权限时，让 adbd 以 root 身份重启（AOSP userdebug 镜像支持）
                    run_adb(["root"], serial=f"127.0.0.1:{st.adb_port}", timeout=10)
                    time.sleep(2.5)
                st.booted = True
                st.state = "running"
                self._emit(inst.id, "ready")
                return
            time.sleep(1.0)
        # 超时
        if st.process and st.process.poll() is None:
            st.state = "error"
            st.last_error = "等待安卓系统启动超时"
        self._emit(inst.id, "error")

    def _relaunch_with_auto(self, inst: Instance, st: RuntimeState) -> None:
        """用 -gpu auto（软件渲染）重新拉起进程，保留同一组端口。"""
        log_path = Path(st.log_path) if st.log_path else (LOG_DIR / f"{inst.avd_name}.log")
        cmd = self.build_command(inst, "auto")
        env = os.environ.copy()
        env["ANDROID_AVD_HOME"] = str(AVD_HOME)
        env["ANDROID_SDK_ROOT"] = str(RUNTIME_DIR)
        env["ANDROID_HOME"] = str(RUNTIME_DIR)
        env["ANDROID_ADB_SERVER_PORT"] = str(ADB_SERVER_PORT_BASE)
        env.setdefault("ANDROID_USER_HOME", str(DATA_DIR / "android_user"))
        logf = open(log_path, "ab")
        proc = subprocess.Popen(cmd, stdout=logf, stderr=subprocess.STDOUT,
                                stdin=subprocess.DEVNULL, env=env,
                                start_new_session=True)
        st.process = proc
        st.pid = proc.pid
        st.gpu_mode = "auto"
        st.started_at = time.time()
        self._write_run_file(st)

    def _check_booted(self, st: RuntimeState) -> bool:
        # gRPC getStatus booted 最准
        try:
            import grpc
            from .proto import emulator_controller_pb2_grpc as pbg
            ch = grpc.insecure_channel(f"127.0.0.1:{st.grpc_port}")
            stub = pbg.EmulatorControllerStub(ch)
            from google.protobuf import empty_pb2
            status = stub.getStatus(empty_pb2.Empty(), timeout=1.5)
            ch.close()
            return bool(status.booted)
        except Exception:
            pass
        # 回退 adb
        rc, out, _ = run_adb(["shell", "getprop", "sys.boot_completed"],
                             serial=f"127.0.0.1:{st.adb_port}", timeout=3)
        return rc == 0 and out.strip() == "1"

    # ---------- stop ----------
    def stop(self, inst_id: str, timeout: float = 40.0, save_snapshot: bool = True) -> None:
        st = self.states.get(inst_id)
        if not st:
            return
        if not self.is_running(inst_id) and st.state != "starting":
            st.state = "stopped"
            self._remove_run_file(inst_id)
            self._emit(inst_id, "stopped")
            return
        st.state = "stopping"
        self._emit(inst_id, "stopping")
        proc = st.process
        # 1) 正常关闭：让模拟器保存 quickboot 快照
        if save_snapshot:
            resp = console_command(st.console_port, "kill", timeout=3)
            if not resp:
                # console 不可用时退回 adb emu kill
                try:
                    run_adb(["emu", "kill"], serial=f"127.0.0.1:{st.adb_port}", timeout=5)
                except Exception:
                    pass
        if proc is not None:
            try:
                proc.wait(timeout=timeout)
            except subprocess.TimeoutExpired:
                try:
                    proc.terminate()
                    proc.wait(timeout=8)
                except subprocess.TimeoutExpired:
                    pass
                if proc.poll() is None:
                    try:
                        proc.kill()
                    except OSError:
                        pass
                    try:
                        proc.wait(timeout=5)
                    except subprocess.TimeoutExpired:
                        pass
        else:
            # 恢复的进程（没有 Popen 句柄）：等待其退出
            deadline = time.time() + timeout
            while time.time() < deadline and self._pid_alive(st.pid):
                time.sleep(0.3)
            if self._pid_alive(st.pid):
                try:
                    os.kill(st.pid, signal.SIGTERM)
                except OSError:
                    pass
                deadline = time.time() + 8
                while time.time() < deadline and self._pid_alive(st.pid):
                    time.sleep(0.3)
            if self._pid_alive(st.pid):
                try:
                    os.kill(st.pid, signal.SIGKILL)
                except OSError:
                    pass
        try:
            run_adb(["disconnect", f"127.0.0.1:{st.adb_port}"], timeout=5)
        except Exception:
            pass
        st.state = "stopped"
        st.booted = False
        st.pid = 0
        self._remove_run_file(inst_id)
        st.stopped_event.set()
        self._emit(inst_id, "stopped")

    def stop_all(self) -> None:
        self._monitor_stop.set()
        with self._lock:
            ids = [iid for iid, st in self.states.items() if self.is_running(iid)]
        for iid in ids:
            try:
                self.stop(iid, timeout=25)
            except Exception:
                pass

    # ---------- device operations ----------
    def adb(self, inst_id: str, args: list[str], timeout: float = 30.0) -> tuple[int, str, str]:
        st = self.states.get(inst_id)
        serial = f"127.0.0.1:{st.adb_port}" if st else None
        return run_adb(args, serial=serial, timeout=timeout)

    def install_apk(self, inst_id: str, apk_path: str, timeout: float = 180.0,
                    launch: bool = False) -> tuple[bool, str]:
        st = self.states.get(inst_id)
        if not st:
            return False, "设备未运行"
        rc, out, err = run_adb(["install", "-r", "-g", apk_path],
                               serial=f"127.0.0.1:{st.adb_port}", timeout=timeout)
        ok = rc == 0 and "Success" in out and "Failure" not in (out + err)
        msg = (out + err).strip()
        if ok:
            info = parse_apk_badging(apk_path)
            pkg = info.get("package", "")
            if pkg and info.get("label"):
                cache = _load_label_cache()
                cache[pkg] = info["label"]
                _save_label_cache(cache)
        if ok and launch:
            info = parse_apk_badging(apk_path)
            pkg = info.get("package", "")
            if pkg:
                lrc, lout, lerr = run_adb(
                    ["shell", "monkey", "-p", pkg, "-c",
                     "android.intent.category.LAUNCHER", "1"],
                    serial=f"127.0.0.1:{st.adb_port}", timeout=15)
                if lrc != 0 or "Events injected: 1" not in lout:
                    la = info.get("launchable", "")
                    if la:
                        run_adb(["shell", "am", "start", "-n", la],
                                serial=f"127.0.0.1:{st.adb_port}", timeout=10)
        return ok, msg

    def query_packages(self, inst_id: str, third_party: bool = True,
                       timeout: float = 15.0) -> list[dict[str, str]]:
        """列出设备上的应用（含包名、应用名、启动 Activity）。"""
        st = self.states.get(inst_id)
        if not st or not self.is_running(inst_id):
            return []
        serial = f"127.0.0.1:{st.adb_port}"
        args = ["shell", "pm", "list", "packages"]
        if third_party:
            args.append("-3")
        rc, out, _err = run_adb(args, serial=serial, timeout=timeout)
        if rc != 0:
            return []
        pkgs = [ln.strip().split("package:", 1)[1] for ln in out.splitlines()
                if ln.startswith("package:")]
        result: list[dict[str, str]] = []
        for pkg in sorted(pkgs):
            label = pkg
            activity = ""
            rc2, out2, _ = run_adb(
                ["shell", "cmd", "package", "resolve-activity", "--brief",
                 "-c", "android.intent.category.LAUNCHER", pkg],
                serial=serial, timeout=8)
            if rc2 == 0 and out2.strip():
                lines = [ln.strip() for ln in out2.strip().splitlines() if ln.strip()]
                if lines:
                    cand = lines[-1]
                    if "/" in cand:
                        activity = cand
            cache = _load_label_cache()
            if pkg in cache:
                label = cache[pkg]
            # 未缓存标签时，尝试拉取 APK 解析应用名（仅当包数量不多时）
            if label == pkg and len(pkgs) <= 20:
                rc4, path_out, _ = run_adb(
                    ["shell", "pm", "path", pkg], serial=serial, timeout=8)
                apk_remote = ""
                for ln in path_out.splitlines():
                    if ln.strip().startswith("package:"):
                        apk_remote = ln.strip().split("package:", 1)[1]
                        break
                if apk_remote:
                    tmp = Path("/tmp") / f"nebula_label_{pkg}.apk"
                    try:
                        prc, _, _ = run_adb(["pull", apk_remote, str(tmp)],
                                            serial=serial, timeout=20)
                        if prc == 0 and tmp.exists():
                            info = parse_apk_badging(str(tmp))
                            if info.get("label"):
                                label = info["label"]
                                cache[pkg] = label
                                _save_label_cache(cache)
                            if info.get("launchable") and not activity:
                                activity = info["launchable"]
                    except Exception:
                        pass
                    finally:
                        try:
                            tmp.unlink(missing_ok=True)
                        except OSError:
                            pass
            result.append({"package": pkg, "label": label, "activity": activity})
        return result

    @staticmethod
    def parse_apk(apk_path: str) -> dict[str, str]:
        """解析 APK 的包名/应用名/启动 Activity。"""
        return parse_apk_badging(apk_path)

    def uninstall_app(self, inst_id: str, package: str, timeout: float = 60.0) -> tuple[bool, str]:
        rc, out, err = self.adb(inst_id, ["uninstall", package], timeout=timeout)
        ok = rc == 0 and "Success" in out
        return ok, (out + err).strip()

    def launch_app(self, inst_id: str, package: str, activity: str = "") -> tuple[bool, str]:
        st = self.states.get(inst_id)
        if not st:
            return False, "设备未运行"
        serial = f"127.0.0.1:{st.adb_port}"
        if activity and "/" in activity:
            component = activity
        else:
            component = package
        rc, out, err = run_adb(["shell", "monkey", "-p", package, "-c",
                                "android.intent.category.LAUNCHER", "1"],
                               serial=serial, timeout=15)
        if rc == 0 and "Events injected: 1" in out:
            return True, "已启动"
        rc, out, err = run_adb(["shell", "am", "start", "-n", component],
                               serial=serial, timeout=15)
        ok = rc == 0 and "Error" not in (out + err)
        return ok, (out + err).strip()

    # ---------- monitor ----------
    def _start_monitor(self) -> None:
        t = threading.Thread(target=self._monitor_loop, daemon=True)
        t.start()
        self._monitor_thread = t

    def _monitor_loop(self) -> None:
        while not self._monitor_stop.is_set():
            with self._lock:
                for iid, st in list(self.states.items()):
                    dead = False
                    if st.process is not None:
                        dead = st.process.poll() is not None
                    elif st.pid:
                        dead = not self._pid_alive(st.pid)
                    if dead and st.state not in ("stopped", "error"):
                        st.state = "stopped"
                        st.booted = False
                        self._remove_run_file(iid)
                        self._emit(iid, "stopped")
            self._monitor_stop.wait(1.0)
