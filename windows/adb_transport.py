"""USB transport for WiCam using Android Debug Bridge port forwarding.

Only forwards the WiCam HTTP port. It never enables TCP/IP debugging, installs
packages, changes Android settings, or removes unrelated ADB forwards.
"""
from __future__ import annotations

import os
import re
import shutil
import subprocess
import sys
import tempfile
import threading
import urllib.request
import zipfile
from dataclasses import dataclass
from pathlib import Path
from typing import Iterable

REMOTE_PORT = 8765


def application_data_dir() -> Path:
    """Return a writable persistent location for downloaded ADB tools."""
    if getattr(sys, "frozen", False):
        base = Path(os.environ.get("LOCALAPPDATA") or Path.home()) / "WiCam"
    else:
        base = Path(__file__).resolve().parent
    base.mkdir(parents=True, exist_ok=True)
    return base


class AdbError(RuntimeError):
    """Actionable ADB transport error."""


@dataclass(frozen=True)
class AdbDevice:
    serial: str
    state: str
    model: str
    product: str
    details: str
    is_usb: bool

    @property
    def label(self) -> str:
        name = self.model.replace("_", " ") if self.model else self.product.replace("_", " ")
        name = name or "Android device"
        short_serial = self.serial[-8:] if len(self.serial) > 8 else self.serial
        state_label = "" if self.state == "device" else f" · {self.state}"
        return f"USB · {name} · {short_serial}{state_label}"


@dataclass(frozen=True)
class ForwardHandle:
    serial: str
    local_port: int
    remote_port: int = REMOTE_PORT

    @property
    def base_url(self) -> str:
        return f"https://127.0.0.1:{self.local_port}"


class AdbManager:
    """Discover physical USB Android devices and manage WiCam-only forwards."""

    def __init__(self, adb_path: str | None = None, timeout: float = 12.0) -> None:
        self._configured_path = adb_path
        self.timeout = timeout
        self._lock = threading.RLock()
        self._owned_forwards: set[ForwardHandle] = set()

    def resolve_adb(self) -> str:
        candidates: list[str] = []
        if self._configured_path:
            candidates.append(self._configured_path)
        env_path = os.environ.get("WICAM_ADB_PATH")
        if env_path:
            candidates.append(env_path)
        found = shutil.which("adb")
        if found:
            candidates.append(found)

        sdk_roots = [
            os.environ.get("ANDROID_SDK_ROOT"),
            os.environ.get("ANDROID_HOME"),
        ]
        local_app_data = os.environ.get("LOCALAPPDATA")
        user_profile = os.environ.get("USERPROFILE")
        if local_app_data:
            sdk_roots.append(str(Path(local_app_data) / "Android" / "Sdk"))
        if user_profile:
            sdk_roots.append(str(Path(user_profile) / "AppData" / "Local" / "Android" / "Sdk"))
        for root in sdk_roots:
            if root:
                candidates.append(str(Path(root) / "platform-tools" / ("adb.exe" if os.name == "nt" else "adb")))

        exe = "adb.exe" if os.name == "nt" else "adb"
        folders = [application_data_dir() / "platform-tools"]
        if os.name == "nt":
            folders += [Path.home() / "Downloads" / "platform-tools", Path("C:/platform-tools")]
        candidates += [str(folder / exe) for folder in folders]

        for candidate in candidates:
            path = Path(candidate).expanduser()
            if path.is_file():
                return str(path.resolve())
        raise AdbError(
            "Không tìm thấy ADB. Cài Android SDK Platform-Tools, thêm thư mục platform-tools vào PATH, "
            "hoặc đặt biến WICAM_ADB_PATH trỏ tới adb.exe. Tài liệu: "
            "https://developer.android.com/tools/releases/platform-tools"
        )

    def _run(self, args: Iterable[str], timeout: float | None = None) -> str:
        adb = self.resolve_adb()
        command = [adb, *list(args)]
        try:
            result = subprocess.run(
                command,
                capture_output=True,
                text=True,
                encoding="utf-8",
                errors="replace",
                timeout=timeout or self.timeout,
                check=False,
                creationflags=getattr(subprocess, "CREATE_NO_WINDOW", 0),
            )
        except subprocess.TimeoutExpired as error:
            raise AdbError("ADB phản hồi quá lâu. Kiểm tra cáp USB và trạng thái điện thoại.") from error
        except OSError as error:
            raise AdbError(f"Không chạy được ADB: {error}") from error
        stdout = (result.stdout or "").strip()
        stderr = (result.stderr or "").strip()
        if result.returncode != 0:
            detail = stderr or stdout or f"exit code {result.returncode}"
            lowered = detail.lower()
            if "unauthorized" in lowered:
                detail = "Điện thoại chưa cấp quyền USB debugging. Mở khóa điện thoại và chấp nhận hộp thoại RSA."
            elif "no devices/emulators found" in lowered:
                detail = "ADB không thấy điện thoại. Kiểm tra cáp USB hỗ trợ truyền dữ liệu và bật USB debugging."
            raise AdbError(detail)
        return stdout

    @staticmethod
    def parse_devices(output: str) -> list[AdbDevice]:
        devices: list[AdbDevice] = []
        for raw_line in output.splitlines():
            line = raw_line.strip()
            if not line or line.lower().startswith("list of devices") or line.startswith("*"):
                continue
            parts = line.split()
            if len(parts) < 2:
                continue
            serial, state = parts[0], parts[1]
            details = " ".join(parts[2:])
            # adb on Windows does not print "usb:", so exclude non-USB transports instead.
            # Exclude emulator and network/TCP transports even if their names
            # happen not to be IPv4 addresses.
            network_serial = bool(re.match(r"^\d{1,3}(?:\.\d{1,3}){3}:\d+$", serial)) or ":" in serial
            network_serial = network_serial or "._adb-tls" in serial
            is_usb = not serial.startswith("emulator-") and not network_serial
            if not is_usb:
                continue
            model_match = re.search(r"(?:^|\s)model:([^\s]+)", details)
            product_match = re.search(r"(?:^|\s)product:([^\s]+)", details)
            devices.append(AdbDevice(
                serial=serial,
                state=state,
                model=model_match.group(1) if model_match else "",
                product=product_match.group(1) if product_match else "",
                details=details,
                is_usb=True,
            ))
        return devices

    def start_server(self) -> None:
        """Start the daemon without captured pipes; on Windows it would otherwise keep them open and time out."""
        try:
            subprocess.Popen(
                [self.resolve_adb(), "start-server"],
                stdout=subprocess.DEVNULL, stderr=subprocess.DEVNULL,
                creationflags=getattr(subprocess, "CREATE_NO_WINDOW", 0),
            ).wait(timeout=20)
        except (OSError, subprocess.TimeoutExpired):
            pass  # The following command reports an actionable error.

    def reverse(self, serial: str, device_port: int, host_port: int) -> None:
        """Let the phone reach a server on this computer through the USB cable."""
        self._run(["-s", serial, "reverse", f"tcp:{device_port}", f"tcp:{host_port}"], timeout=6)

    def restore_forward(self, handle: ForwardHandle) -> None:
        """Recreate our forward after a cable replug; fails harmlessly if it still exists."""
        try:
            self._run(["-s", handle.serial, "forward", "--no-rebind",
                       f"tcp:{handle.local_port}", f"tcp:{handle.remote_port}"], timeout=4)
        except AdbError:
            pass

    def list_usb_devices(self) -> list[AdbDevice]:
        self.start_server()
        output = self._run(["devices", "-l"])
        return self.parse_devices(output)

    def create_wicam_forward(self, serial: str, remote_port: int = REMOTE_PORT) -> ForwardHandle:
        if not serial or not re.fullmatch(r"[A-Za-z0-9._:-]+", serial):
            raise AdbError("Serial ADB không hợp lệ.")
        if not 1 <= int(remote_port) <= 65535:
            raise AdbError("Cổng Android không hợp lệ.")
        devices = {device.serial: device for device in self.list_usb_devices()}
        device = devices.get(serial)
        if device is None:
            raise AdbError("Điện thoại USB không còn trong danh sách ADB. Hãy tìm thiết bị lại.")
        if device.state == "unauthorized":
            raise AdbError("Điện thoại chưa cấp quyền USB debugging. Mở khóa màn hình và nhấn Allow/Cho phép trong hộp thoại RSA.")
        if device.state != "device":
            raise AdbError(f"ADB đang báo trạng thái '{device.state}'. Rút/cắm lại cáp và xác nhận USB debugging.")

        # Prefer a stable local port so an OBS Browser Source URL survives
        # reconnects. --no-rebind guarantees we never replace another app's
        # existing forward. Fall back to ADB's tcp:0 allocator on collision.
        try:
            self._run([
                "-s", serial, "forward", "--no-rebind",
                f"tcp:{remote_port}", f"tcp:{remote_port}",
            ])
            local_port = int(remote_port)
        except AdbError:
            output = self._run(["-s", serial, "forward", "tcp:0", f"tcp:{remote_port}"])
            port_match = re.search(r"(?m)^\s*(\d{1,5})\s*$", output)
            local_port = int(port_match.group(1)) if port_match else 0
            if not 1 <= local_port <= 65535:
                # Some platform-tools versions may not print the allocated port;
                # query the forwarding table and accept only our exact mapping.
                forward_list = self._run(["-s", serial, "forward", "--list"])
                for line in forward_list.splitlines():
                    parts = line.split()
                    if len(parts) == 3 and parts[0] == serial and parts[2] == f"tcp:{remote_port}":
                        match = re.fullmatch(r"tcp:(\d+)", parts[1])
                        if match:
                            local_port = int(match.group(1))
                            break
        if not 1 <= local_port <= 65535:
            raise AdbError(f"ADB đã tạo forwarding nhưng không xác định được cổng local. Output: {output!r}")

        handle = ForwardHandle(serial, local_port, int(remote_port))
        with self._lock:
            self._owned_forwards.add(handle)
        return handle

    def release_forward(self, handle: ForwardHandle | None) -> None:
        if handle is None:
            return
        with self._lock:
            if handle not in self._owned_forwards:
                return
            self._owned_forwards.remove(handle)
        try:
            self._run(["-s", handle.serial, "forward", "--remove", f"tcp:{handle.local_port}"])
        except AdbError:
            # The device may already have disconnected or adb server restarted.
            pass

    def release_all(self) -> None:
        with self._lock:
            handles = list(self._owned_forwards)
        for handle in handles:
            self.release_forward(handle)


PLATFORM_TOOLS_URL = "https://dl.google.com/android/repository/platform-tools-latest-windows.zip"


def download_platform_tools() -> Path:
    """Fetch Google's official Platform-Tools into this folder (Windows)."""
    target = application_data_dir()
    with tempfile.TemporaryDirectory() as temp:
        archive = Path(temp) / "platform-tools.zip"
        with urllib.request.urlopen(PLATFORM_TOOLS_URL, timeout=30) as response, archive.open("wb") as output:
            shutil.copyfileobj(response, output)
        with zipfile.ZipFile(archive) as bundle:
            bundle.extractall(target)
    return target / "platform-tools"
