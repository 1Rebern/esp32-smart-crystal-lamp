import csv
import json
import socket
import threading
import time
from datetime import datetime
from typing import Dict, List, Optional

from PySide6.QtCore import QObject, QThread, Signal

UDP_DISCOVERY_PORT = 4210
TCP_CONTROL_PORT = 4211

# Пошук пристрою у локальній мережі через UDP Broadcast
def discover_lamps(timeout: float = 1.5) -> List[Dict]:
    found = []
    seen_ips = set()

    broadcast_addrs = {"255.255.255.255"}
    try:
        hostname = socket.gethostname()
        for ip in socket.gethostbyname_ex(hostname)[2]:
            parts = ip.split(".")
            if len(parts) == 4 and not ip.startswith("127."):
                broadcast_addrs.add(f"{parts[0]}.{parts[1]}.{parts[2]}.255")
    except Exception:
        pass

    sock = socket.socket(socket.AF_INET, socket.SOCK_DGRAM)
    sock.setsockopt(socket.SOL_SOCKET, socket.SO_BROADCAST, 1)
    sock.settimeout(0.3)

    payload = json.dumps({"cmd": "DISCOVER"}).encode("utf-8")
    for addr in broadcast_addrs:
        try:
            sock.sendto(payload, (addr, UDP_DISCOVERY_PORT))
        except Exception:
            pass

    deadline = time.time() + timeout
    while time.time() < deadline:
        try:
            data, sender = sock.recvfrom(512)
            info = json.loads(data.decode("utf-8"))
            if info.get("device") == "SmartCrystalLamp":
                ip = info.get("ip", sender[0])
                if ip not in seen_ips:
                    seen_ips.add(ip)
                    found.append(info)
        except socket.timeout:
            continue
        except Exception:
            continue

    sock.close()
    return found

# Фоновий потік для обміну JSON-пакетами зі світильником по TCP
class LampWorker(QThread):

    telemetry_received = Signal(dict)
    connection_changed = Signal(bool, str)
    error_occurred = Signal(str)

    def __init__(self, parent: Optional[QObject] = None):
        super().__init__(parent)
        self._host = ""
        self._port = TCP_CONTROL_PORT
        self._sock: Optional[socket.socket] = None
        self._lock = threading.Lock()
        self._running = False
        self._connected = False
        self._pending_commands: List[dict] = []

    @property
    def is_connected(self) -> bool:
        return self._connected and self._running

    def connect_to(self, host: str, port: int = TCP_CONTROL_PORT):
        self._host = host.strip()
        self._port = port
        if not self.isRunning():
            self._running = True
            self.start()

    def disconnect_lamp(self):
        self._running = False
        with self._lock:
            self._pending_commands.clear()
            if self._sock:
                try:
                    self._sock.close()
                except Exception:
                    pass
                self._sock = None
        if self._connected:
            self._connected = False
            self.connection_changed.emit(False, "Відключено")

    def enqueue_command(self, cmd_dict: dict) -> bool:
        if not self._running:
            return False
        with self._lock:
            if cmd_dict.get("cmd") == "set_decor":
                for i, existing in enumerate(self._pending_commands):
                    if existing.get("cmd") == "set_decor":
                        if existing.get("save"):
                            cmd_dict["save"] = True
                        self._pending_commands[i] = cmd_dict
                        return True
            self._pending_commands.append(cmd_dict)
        return True

    def _send_and_recv(self, cmd_dict: dict) -> Optional[dict]:
        if not self._sock:
            return None
        raw = (json.dumps(cmd_dict) + "\n").encode("utf-8")
        self._sock.sendall(raw)

        buf = b""
        while not buf.endswith(b"\n"):
            chunk = self._sock.recv(1024)
            if not chunk:
                raise ConnectionResetError("З'єднання розірвано пристроєм")
            buf += chunk
            if len(buf) > 4096:
                break
        return json.loads(buf.decode("utf-8").strip())

    def run(self):
        while self._running:
            if not self._connected:
                try:
                    s = socket.socket(socket.AF_INET, socket.SOCK_STREAM)
                    s.setsockopt(socket.IPPROTO_TCP, socket.TCP_NODELAY, 1)
                    s.settimeout(3.0)
                    s.connect((self._host, self._port))
                    s.settimeout(4.0)
                    with self._lock:
                        self._sock = s
                    self._connected = True
                    self.connection_changed.emit(True, f"Підключено до {self._host}:{self._port}")
                except Exception as e:
                    self.error_occurred.emit(f"Помилка підключення: {e}")
                    self.msleep(1500)
                    continue

            try:
                cmd_to_send = None
                with self._lock:
                    if self._pending_commands:
                        cmd_to_send = self._pending_commands.pop(0)

                if cmd_to_send is None:
                    cmd_to_send = {"cmd": "get_telemetry"}

                response = self._send_and_recv(cmd_to_send)
                if response and response.get("status") == "ok":
                    self.telemetry_received.emit(response)

                with self._lock:
                    has_more = len(self._pending_commands) > 0
                if not has_more:
                    self.msleep(400)

            except Exception as e:
                self._connected = False
                with self._lock:
                    if self._sock:
                        try:
                            self._sock.close()
                        except Exception:
                            pass
                        self._sock = None
                if self._running:
                    self.connection_changed.emit(False, f"Перепідключення ({e})...")
                    self.msleep(1000)

# Запис експериментальних даних телеметрії у CSV-файл
class TelemetryLogger:

    def __init__(self):
        self.active = False
        self._file = None
        self._writer = None
        self._start_time = 0.0
        self.filename = ""

    def start(self) -> str:
        ts = datetime.now().strftime("%Y%m%d_%H%M%S")
        self.filename = f"lamp_experiment_{ts}.csv"
        self._file = open(self.filename, mode="w", newline="", encoding="utf-8-sig")
        self._writer = csv.writer(self._file, delimiter=";")
        self._writer.writerow([
            "Час ПК",
            "Час досліду (с)",
            "Час МК (NTP)",
            "Стан автомата (FSM)",
            "Сира освітленість (лк)",
            "Фільтрована освітленість EMA (лк)",
            "Яскравість LED (%)",
            "Колірна температура (К)",
            "Хмарність (%)"
        ])
        self._start_time = time.time()
        self.active = True
        return self.filename

    def log_row(self, data: dict):
        if not self.active or not self._writer:
            return
        elapsed = round(time.time() - self._start_time, 2)
        self._writer.writerow([
            datetime.now().strftime("%H:%M:%S.%f")[:-3],
            elapsed,
            data.get("time", ""),
            data.get("state", ""),
            data.get("raw_lux", 0),
            data.get("lux", 0),
            data.get("brightness_pct", 0),
            data.get("cct_kelvin", 0),
            data.get("cloudiness", 0)
        ])
        self._file.flush()

    def stop(self) -> str:
        self.active = False
        if self._file:
            self._file.close()
            self._file = None
            self._writer = None
        return self.filename