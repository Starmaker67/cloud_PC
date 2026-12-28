"""
CloudPC Client v2.0 — Клиент для слабого ноутбука.

Новое в v2:
  - Подключение через интернет по ID комнаты (не нужен IP)
  - WebRTC-стриминг с низкой задержкой
  - Современный GUI (CustomTkinter) с тёмной темой
  - Обратная совместимость: MJPEG-режим для LAN
  - Встроенное окно трансляции (без отдельного cv2 окна)

Запуск:
    python client_v2.py
    # или: CloudPC_Client.exe

Переменные окружения:
    SIGNALING_URL  — URL сигнального сервера (по умолчанию ws://localhost:8765)
"""

import os
import sys
import json
import time
import asyncio
import hashlib
import queue
import logging
import threading
from pathlib import Path

import cv2
import numpy as np
import requests
from PIL import Image, ImageTk

# ── GUI ─────────────────────────────────────────────────────────────────
try:
    import customtkinter as ctk
    CTK_AVAILABLE = True
except ImportError:
    import tkinter as tk
    import tkinter.ttk as ttk
    from tkinter import messagebox, filedialog
    CTK_AVAILABLE = False
    print("[!] customtkinter не установлен. Используем обычный Tkinter. pip install customtkinter")

if not CTK_AVAILABLE:
    import tkinter as tk
    from tkinter import ttk, messagebox, filedialog

# ── WebSocket клиент ────────────────────────────────────────────────────
try:
    import websockets
    WS_AVAILABLE = True
except ImportError:
    WS_AVAILABLE = False
    print("[!] websockets не установлен. Интернет-подключение недоступно.")

# ── WebRTC клиент ───────────────────────────────────────────────────────
try:
    from aiortc import (
        RTCPeerConnection,
        RTCSessionDescription,
        RTCConfiguration,
        RTCIceServer,
        MediaStreamTrack,
    )
    from aiortc.contrib.media import MediaPlayer, MediaRecorder
    WEBRTC_AVAILABLE = True
except ImportError:
    WEBRTC_AVAILABLE = False
    print("[!] aiortc не установлен. WebRTC недоступен.")

# ── Логирование ─────────────────────────────────────────────────────────
logging.basicConfig(
    level=logging.INFO,
    format="%(asctime)s  [client]  %(levelname)-7s  %(message)s",
)
log = logging.getLogger("client")

# ── Конфигурация ────────────────────────────────────────────────────────
# Папка рядом с exe (в PyInstaller) или рядом со скриптом (при запуске из исходников)
APP_DIR = os.path.dirname(os.path.abspath(sys.argv[0]))


def _load_client_config():
    """Конфиг client_config.json рядом с exe: signaling_url, host_ip."""
    cfg = {}
    try:
        with open(os.path.join(APP_DIR, "client_config.json"), encoding="utf-8") as f:
            cfg = json.load(f)
    except Exception:
        pass
    return cfg


_CLIENT_CFG = _load_client_config()
SIGNALING_URL = (
    os.environ.get("SIGNALING_URL")
    or _CLIENT_CFG.get("signaling_url")
    or "ws://localhost:8765"
)
LOCAL_CLOUD_DIR = "my_cloud_sync"
os.makedirs(LOCAL_CLOUD_DIR, exist_ok=True)

# Обратная совместимость: LAN-режим с прямым IP
FALLBACK_HOST_IP = (
    os.environ.get("HOST_IP")
    or _CLIENT_CFG.get("host_ip")
    or "192.168.1.110"
)
FALLBACK_URL = f"http://{FALLBACK_HOST_IP}:5000"

VIDEO_WIDTH = 1280
VIDEO_HEIGHT = 720


# ── Утилиты ─────────────────────────────────────────────────────────────

def get_file_hash(filepath):
    hasher = hashlib.sha256()
    with open(filepath, "rb") as f:
        for chunk in iter(lambda: f.read(65536), b""):
            hasher.update(chunk)
    return hasher.hexdigest()


# ── Основное приложение ─────────────────────────────────────────────────

class CloudPCClientApp:
    """Главное окно клиента CloudPC v2."""

    def __init__(self, root):
        self.root = root
        self.root.title("CloudPC v2 — Удалённый ПК + Облако")
        self.root.geometry("900x650")
        self.root.minsize(700, 500)

        # Состояние
        self.room_id = None
        self.connection_mode = None   # "lan" или "internet"
        self.auto_sync_enabled = ctk.BooleanVar(value=True) if CTK_AVAILABLE else tk.BooleanVar(value=True)
        self.video_frame_queue = queue.Queue(maxsize=5)
        self.stream_active = False
        self.webrtc_pc = None
        self.ws_connection = None

        # Тема
        if CTK_AVAILABLE:
            ctk.set_appearance_mode("dark")
            ctk.set_default_color_theme("blue")

        self._build_ui()
        self._start_background_sync()

    # ── Построение GUI ──────────────────────────────────────────────

    def _build_ui(self):
        if CTK_AVAILABLE:
            self._build_ctk_ui()
        else:
            self._build_tk_ui()

    def _build_ctk_ui(self):
        """Современный GUI на CustomTkinter."""
        # ── Верхняя панель: подключение ──
        top_bar = ctk.CTkFrame(self.root, fg_color="#1a1a2e", corner_radius=0)
        top_bar.pack(fill=ctk.X)

        ctk.CTkLabel(
            top_bar, text="CloudPC", font=ctk.CTkFont(size=18, weight="bold"),
            text_color="#4fc3f7",
        ).pack(side=ctk.LEFT, padx=15, pady=10)

        ctk.CTkLabel(
            top_bar, text="Комната:", font=ctk.CTkFont(size=12),
        ).pack(side=ctk.LEFT, padx=(20, 5))

        self.room_entry = ctk.CTkEntry(
            top_bar, placeholder_text="ID комнаты", width=140, height=32,
        )
        self.room_entry.pack(side=ctk.LEFT, padx=5)

        ctk.CTkLabel(
            top_bar, text="Сервер:", font=ctk.CTkFont(size=12),
        ).pack(side=ctk.LEFT, padx=(10, 3))

        self.server_entry = ctk.CTkEntry(
            top_bar, placeholder_text="ws://localhost:8765", width=175, height=32,
        )
        self.server_entry.insert(0, SIGNALING_URL)
        self.server_entry.pack(side=ctk.LEFT, padx=3)

        self.btn_connect = ctk.CTkButton(
            top_bar, text="▶ Подключиться", width=140, height=32,
            fg_color="#2563eb", hover_color="#1d4ed8",
            command=self._on_connect,
        )
        self.btn_connect.pack(side=ctk.LEFT, padx=10)

        self.connection_status = ctk.CTkLabel(
            top_bar, text="⬤ Не подключено", text_color="#ef4444",
            font=ctk.CTkFont(size=12),
        )
        self.connection_status.pack(side=ctk.LEFT, padx=15)

        # Кнопка LAN-режима
        self.btn_lan = ctk.CTkButton(
            top_bar, text="🏠 LAN", width=80, height=32,
            fg_color="#475569", hover_color="#334155",
            command=self._on_lan_connect,
        )
        self.btn_lan.pack(side=ctk.RIGHT, padx=10, pady=10)

        # ── Область трансляции ──
        self.video_frame = ctk.CTkFrame(
            self.root, fg_color="black",
        )
        self.video_frame.pack(fill=ctk.BOTH, expand=True, padx=10, pady=(10, 5))

        self.video_label = ctk.CTkLabel(
            self.video_frame, text="", fg_color="black",
        )
        self.video_label.place(relx=0.5, rely=0.5, anchor=ctk.CENTER)

        self.video_placeholder = ctk.CTkLabel(
            self.video_frame,
            text="Введите ID комнаты и нажмите «Подключиться»\n\n"
                 "Убедитесь, что на мощном ПК запущен CloudPC Host",
            font=ctk.CTkFont(size=14),
            text_color="#64748b",
        )
        self.video_placeholder.place(relx=0.5, rely=0.5, anchor=ctk.CENTER)

        # ── Вкладки: Файлы / Настройки ──
        self.tab_view = ctk.CTkTabview(self.root, height=200)
        self.tab_view.pack(fill=ctk.X, padx=10, pady=(0, 10))

        self.tab_files = self.tab_view.add("📁 Облачное хранилище")
        self.tab_settings = self.tab_view.add("⚙ Настройки")
        self.tab_view.set("📁 Облачное хранилище")

        self._build_files_tab_ctk()
        self._build_settings_tab_ctk()

    def _build_files_tab_ctk(self):
        """Вкладка файлового менеджера."""
        # Кнопки
        btn_frame = ctk.CTkFrame(self.tab_files, fg_color="transparent")
        btn_frame.pack(fill=ctk.X, pady=(10, 5))

        ctk.CTkButton(
            btn_frame, text="📤 Загрузить", width=110, height=30,
            fg_color="#16a34a", hover_color="#15803d",
            command=self._upload_file,
        ).pack(side=ctk.LEFT, padx=4)

        ctk.CTkButton(
            btn_frame, text="📥 Скачать", width=110, height=30,
            command=self._download_selected,
        ).pack(side=ctk.LEFT, padx=4)

        ctk.CTkButton(
            btn_frame, text="🔄 Обновить", width=110, height=30,
            fg_color="#475569", hover_color="#334155",
            command=self._refresh_files,
        ).pack(side=ctk.LEFT, padx=4)

        ctk.CTkButton(
            btn_frame, text="🗑 Удалить", width=110, height=30,
            fg_color="#dc2626", hover_color="#b91c1c",
            command=self._delete_selected,
        ).pack(side=ctk.LEFT, padx=4)

        self.sync_check = ctk.CTkCheckBox(
            btn_frame, text="Авто-синхронизация",
            variable=self.auto_sync_enabled,
        )
        self.sync_check.pack(side=ctk.RIGHT, padx=10)

        # Список файлов
        self.file_listbox = ctk.CTkTextbox(
            self.tab_files, height=120, font=ctk.CTkFont(size=12, family="Consolas"),
        )
        self.file_listbox.pack(fill=ctk.BOTH, expand=True, padx=5, pady=5)
        self.file_listbox.insert("1.0", "Файлы появятся здесь после подключения...\n")

        # Статус
        self.file_status = ctk.CTkLabel(
            self.tab_files,
            text=f"Локальная папка: {os.path.abspath(LOCAL_CLOUD_DIR)}",
            font=ctk.CTkFont(size=11),
            text_color="#64748b",
        )
        self.file_status.pack(anchor=ctk.W, padx=10, pady=(0, 5))

    def _build_settings_tab_ctk(self):
        """Вкладка настроек."""
        ctk.CTkLabel(
            self.tab_settings, text="Настройки подключения",
            font=ctk.CTkFont(size=14, weight="bold"),
        ).pack(anchor=ctk.W, padx=15, pady=(15, 10))

        ctk.CTkLabel(
            self.tab_settings,
            text=f"Сигнальный сервер: {SIGNALING_URL}",
            font=ctk.CTkFont(size=12),
            text_color="#94a3b8",
        ).pack(anchor=ctk.W, padx=15)

        ctk.CTkLabel(
            self.tab_settings,
            text=f"Локальная папка синхронизации: {os.path.abspath(LOCAL_CLOUD_DIR)}",
            font=ctk.CTkFont(size=12),
            text_color="#94a3b8",
        ).pack(anchor=ctk.W, padx=15)

        ctk.CTkLabel(
            self.tab_settings,
            text="Качество видео: 1280×720",
            font=ctk.CTkFont(size=12),
            text_color="#94a3b8",
        ).pack(anchor=ctk.W, padx=15, pady=(10, 0))

    # ── Tkinter fallback GUI ─────────────────────────────────────────

    def _build_tk_ui(self):
        """Fallback: обычный Tkinter если CustomTkinter не установлен."""
        # Верхняя панель
        toolbar = tk.Frame(self.root, bg="#1e293b", pady=8, padx=10)
        toolbar.pack(fill=tk.X)

        tk.Label(
            toolbar, text="Комната:", bg="#1e293b", fg="white",
            font=("Arial", 10),
        ).pack(side=tk.LEFT, padx=(0, 5))

        self.room_entry = tk.Entry(toolbar, width=16, font=("Arial", 11))
        self.room_entry.pack(side=tk.LEFT, padx=5)
        self.room_entry.insert(0, "")

        tk.Label(toolbar, text="Сервер:", bg="#0f172a", fg="#e2e8f0",
                 font=("Arial", 10)).pack(side=tk.LEFT, padx=(10, 2))
        self.server_entry = tk.Entry(toolbar, width=24, font=("Arial", 10))
        self.server_entry.insert(0, SIGNALING_URL)
        self.server_entry.pack(side=tk.LEFT, padx=3)

        self.btn_connect = tk.Button(
            toolbar, text="▶ Подключиться", command=self._on_connect,
            bg="#2563eb", fg="white", relief=tk.FLAT, padx=12, pady=2,
            font=("Arial", 10, "bold"),
        )
        self.btn_connect.pack(side=tk.LEFT, padx=8)

        self.connection_status = tk.Label(
            toolbar, text="⬤ Не подключено", bg="#1e293b", fg="#ef4444",
            font=("Arial", 10),
        )
        self.connection_status.pack(side=tk.LEFT, padx=10)

        self.btn_lan = tk.Button(
            toolbar, text="🏠 LAN", command=self._on_lan_connect,
            bg="#475569", fg="white", relief=tk.FLAT, padx=8,
        )
        self.btn_lan.pack(side=tk.RIGHT, padx=5)

        # Область видео
        self.video_frame = tk.Frame(self.root, bg="black")
        self.video_frame.pack(fill=tk.BOTH, expand=True, padx=10, pady=(10, 5))

        self.video_placeholder = tk.Label(
            self.video_frame, bg="black", fg="#64748b",
            text="Введите ID комнаты и нажмите «Подключиться»\n\n"
                 "Убедитесь, что на мощном ПК запущен CloudPC Host",
            font=("Arial", 12),
        )
        self.video_placeholder.pack(expand=True)

        self.video_label = tk.Label(self.video_frame, bg="black")
        self.video_label.pack(expand=True, fill=tk.BOTH)

        # Вкладки
        self.notebook = ttk.Notebook(self.root, height=150)
        self.notebook.pack(fill=tk.X, padx=10, pady=(0, 10))

        self.tab_files = tk.Frame(self.notebook)
        self.tab_settings = tk.Frame(self.notebook)
        self.notebook.add(self.tab_files, text="📁 Облачное хранилище")
        self.notebook.add(self.tab_settings, text="⚙ Настройки")

        self._build_files_tab_tk()
        self._build_settings_tab_tk()

    def _build_files_tab_tk(self):
        btn_frame = tk.Frame(self.tab_files, padx=5, pady=5)
        btn_frame.pack(fill=tk.X)

        tk.Button(
            btn_frame, text="📤 Загрузить", command=self._upload_file,
            bg="#16a34a", fg="white", relief=tk.FLAT, padx=8,
        ).pack(side=tk.LEFT, padx=3)

        tk.Button(
            btn_frame, text="📥 Скачать", command=self._download_selected,
            relief=tk.FLAT, padx=8,
        ).pack(side=tk.LEFT, padx=3)

        tk.Button(
            btn_frame, text="🔄 Обновить", command=self._refresh_files,
            bg="#475569", fg="white", relief=tk.FLAT, padx=8,
        ).pack(side=tk.LEFT, padx=3)

        tk.Button(
            btn_frame, text="🗑 Удалить", command=self._delete_selected,
            bg="#dc2626", fg="white", relief=tk.FLAT, padx=8,
        ).pack(side=tk.LEFT, padx=3)

        self.file_listbox = tk.Text(
            self.tab_files, height=8, font=("Consolas", 10),
            bg="#0f172a", fg="#e2e8f0", insertbackground="white",
        )
        self.file_listbox.pack(fill=tk.BOTH, expand=True, padx=5, pady=5)
        self.file_listbox.insert("1.0", "Файлы появятся после подключения...\n")

    def _build_settings_tab_tk(self):
        tk.Label(
            self.tab_settings, text="Настройки CloudPC v2",
            font=("Arial", 12, "bold"),
        ).pack(anchor=tk.W, padx=15, pady=(10, 5))

        tk.Label(
            self.tab_settings,
            text=f"Сигнальный сервер: {SIGNALING_URL}",
            fg="#64748b",
        ).pack(anchor=tk.W, padx=15)

        tk.Label(
            self.tab_settings,
            text=f"Локальная папка: {os.path.abspath(LOCAL_CLOUD_DIR)}",
            fg="#64748b",
        ).pack(anchor=tk.W, padx=15)

    # ── Подключение ─────────────────────────────────────────────────

    def _on_connect(self):
        """Обработчик кнопки «Подключиться» — режим Интернет."""
        room_id = self.room_entry.get().strip()
        if not room_id:
            self._update_connection_status("⬤ Введите ID комнаты", "#f59e0b")
            return

        self.room_id = room_id
        self.connection_mode = "internet"
        self._update_connection_status(f"⬤ Подключение к {room_id}...", "#f59e0b")
        self.btn_connect.configure(state="disabled")

        sig_url = self._get_signaling_url()
        self._save_server_url(sig_url)

        if WS_AVAILABLE and WEBRTC_AVAILABLE:
            threading.Thread(
                target=self._internet_connect_loop,
                args=(room_id,),
                daemon=True,
                name="webrtc-client",
            ).start()
        else:
            self._update_connection_status(
                "⬤ Нет WebRTC/WebSocket — установите aiortc, websockets",
                "#ef4444",
            )
            self.btn_connect.configure(state="normal")

    def _on_lan_connect(self):
        """Обработчик кнопки LAN — старый режим (обратная совместимость)."""
        self.connection_mode = "lan"
        self._update_connection_status(f"⬤ LAN: {FALLBACK_HOST_IP}", "#f59e0b")

        # Скрываем плейсхолдер
        if hasattr(self, 'video_placeholder'):
            self.video_placeholder.place_forget() if CTK_AVAILABLE else self.video_placeholder.pack_forget()

        threading.Thread(target=self._lan_stream_loop, daemon=True, name="lan-stream").start()
        threading.Thread(target=self._refresh_files, daemon=True).start()

    def _update_connection_status(self, text, color):
        """Обновление статуса подключения (thread-safe)."""
        def _update():
            self.connection_status.configure(text=text, text_color=color) if CTK_AVAILABLE else \
                self.connection_status.config(text=text, fg=color)
        self.root.after(0, _update)

    # ── Видео-стриминг (LAN / MJPEG) ─────────────────────────────────

    def _lan_stream_loop(self):
        """LAN-режим: MJPEG через OpenCV (как в v1)."""
        cap = cv2.VideoCapture(f"{FALLBACK_URL}/video_feed")

        # Привязываем мышь и клавиатуру к окну
        def on_mouse(event, x, y, flags, param):
            norm_x = x / VIDEO_WIDTH
            norm_y = y / VIDEO_HEIGHT
            payload = None
            if event == cv2.EVENT_MOUSEMOVE:
                payload = {"type": "move", "x": norm_x, "y": norm_y}
            elif event == cv2.EVENT_LBUTTONDOWN:
                payload = {"type": "click", "button": "left", "pressed": True}
            elif event == cv2.EVENT_LBUTTONUP:
                payload = {"type": "click", "button": "left", "pressed": False}
            elif event == cv2.EVENT_RBUTTONDOWN:
                payload = {"type": "click", "button": "right", "pressed": True}
            elif event == cv2.EVENT_RBUTTONUP:
                payload = {"type": "click", "button": "right", "pressed": False}

            if payload:
                threading.Thread(
                    target=self._send_control, args=(payload,), daemon=True,
                ).start()

        cv2.namedWindow("Remote PC (LAN)", cv2.WINDOW_NORMAL)
        cv2.resizeWindow("Remote PC (LAN)", VIDEO_WIDTH, VIDEO_HEIGHT)
        cv2.setMouseCallback("Remote PC (LAN)", on_mouse)

        self.stream_active = True
        self._update_connection_status(f"⬤ LAN активно ({FALLBACK_HOST_IP})", "#22c55e")

        while self.stream_active:
            ret, frame = cap.read()
            if not ret:
                break

            # Отображение в GUI
            rgb = cv2.cvtColor(frame, cv2.COLOR_BGR2RGB)
            img = Image.fromarray(rgb)
            imgtk = ImageTk.PhotoImage(image=img)
            self.root.after(0, lambda i=imgtk: self._update_video_frame(i))

            # Отображение в cv2 окне
            cv2.imshow("Remote PC (LAN)", frame)

            key = cv2.waitKey(1) & 0xFF
            if key == 27:  # ESC
                break
            elif key != 255:
                char = chr(key)
                threading.Thread(
                    target=self._send_control,
                    args=({"type": "key", "key": char},),
                    daemon=True,
                ).start()

        cap.release()
        cv2.destroyAllWindows()
        self.stream_active = False
        self._update_connection_status("⬤ Не подключено", "#ef4444")

    def _update_video_frame(self, imgtk):
        """Обновление изображения в GUI (thread-safe)."""
        self.video_label.configure(image=imgtk) if CTK_AVAILABLE else \
            self.video_label.config(image=imgtk)
        self.video_label.image = imgtk  # сохраняем ссылку

    # ── Интернет-подключение (WebSocket + WebRTC) ────────────────────

    def _get_signaling_url(self):
        """Адрес сервера из поля GUI (если заполнено), иначе из конфига/окружения."""
        entry = getattr(self, "server_entry", None)
        if entry is not None:
            val = entry.get().strip()
            if val:
                return val
        return SIGNALING_URL

    def _save_server_url(self, url):
        """Запоминаем адрес сервера в client_config.json рядом с exe."""
        if url == _CLIENT_CFG.get("signaling_url"):
            return
        try:
            cfg = dict(_CLIENT_CFG)
            cfg["signaling_url"] = url
            with open(os.path.join(APP_DIR, "client_config.json"), "w", encoding="utf-8") as f:
                json.dump(cfg, f, ensure_ascii=False, indent=2)
            log.info(f"[cfg] Адрес сервера сохранён: {url}")
        except Exception as e:
            log.warning(f"[cfg] Не удалось сохранить конфиг: {e}")

    def _internet_connect_loop(self, room_id: str):
        """
        Режим Интернет: подключаемся через сигнальный сервер
        и устанавливаем WebRTC P2P соединение.
        """
        async def _async_connect():
            sig_url = self._get_signaling_url()
            rest_url = sig_url.replace("ws://", "http://").replace("wss://", "https://")

            # 1. Подключаемся к комнате через REST
            try:
                resp = requests.post(
                    f"{rest_url}/api/rooms/join",
                    json={"room_id": room_id},
                    timeout=5,
                )
                if resp.status_code != 200:
                    detail = ""
                    try:
                        detail = resp.json().get("detail", "")
                    except Exception:
                        pass
                    self.root.after(0, lambda: self._update_connection_status(
                        f"⬤ Ошибка: {detail or 'комната не найдена'} ({sig_url})",
                        "#ef4444",
                    ))
                    self.root.after(0, lambda: self.btn_connect.configure(state="normal"))
                    return
                data = resp.json()
                ws_url = data["ws_url"]
            except Exception as e:
                self.root.after(0, lambda: self._update_connection_status(
                    f"⬤ Нет связи с сервером ({sig_url})", "#ef4444",
                ))
                self.root.after(0, lambda: self.btn_connect.configure(state="normal"))
                return

            # 2. WebSocket → сигнальный сервер
            try:
                async with websockets.connect(ws_url, ping_interval=20) as ws:
                    self.root.after(0, lambda: self._update_connection_status(
                        f"⬤ Подключён к комнате {room_id}", "#f59e0b",
                    ))

                    # 3. Настройка WebRTC
                    pc = RTCPeerConnection(configuration=RTCConfiguration([
                        RTCIceServer(urls=[
                            "stun:stun.l.google.com:19302",
                            "stun:stun1.l.google.com:19302",
                        ]),
                    ]))

                    self.webrtc_pc = pc
                    pending_candidates = []

                    @pc.on("track")
                    async def on_track(track):
                        log.info(f"[webrtc] Получен трек: {track.kind}")
                        if track.kind == "video":
                            self.root.after(0, lambda: self._update_connection_status(
                                f"⬤ Видео активно ({room_id})", "#22c55e",
                            ))
                            self.root.after(0, self._hide_placeholder)
                            # Запускаем цикл приёма кадров
                            asyncio.ensure_future(self._webrtc_video_loop(track))

                    @pc.on("icecandidate")
                    async def on_ice(candidate):
                        if candidate:
                            await ws.send(json.dumps({
                                "type": "ice",
                                "candidate": {
                                    "candidate": candidate.candidate,
                                    "sdpMid": candidate.sdpMid,
                                    "sdpMLineIndex": candidate.sdpMLineIndex,
                                },
                            }))

                    @pc.on("datachannel")
                    async def on_datachannel(channel):
                        log.info(f"[webrtc] DataChannel открыт: {channel.label}")
                        self._setup_datachannel(channel)

                    # 4. Ждём сигналов от сервера
                    async for raw in ws:
                        msg = json.loads(raw)
                        msg_type = msg.get("type", "")

                        if msg_type == "welcome":
                            log.info(f"[ws] Подключён как client к комнате {msg.get('room_id')}")

                        elif msg_type == "peer_connected":
                            log.info("[ws] Host найден! Ожидаем SDP offer...")
                            self.root.after(0, lambda: self._update_connection_status(
                                f"⬤ Host найден, WebRTC...", "#3b82f6",
                            ))

                        elif msg_type == "sdp":
                            sdp = msg["sdp"]
                            sdp_type = msg.get("sdp_type", "offer")

                            if sdp_type == "offer":
                                log.info("[sdp] Получен offer, создаём answer...")
                                await pc.setRemoteDescription(
                                    RTCSessionDescription(sdp=sdp, type="offer")
                                )
                                answer = await pc.createAnswer()
                                await pc.setLocalDescription(answer)
                                await ws.send(json.dumps({
                                    "type": "sdp",
                                    "sdp": pc.localDescription.sdp,
                                    "sdp_type": "answer",
                                }))
                                log.info("[sdp] Answer отправлен")

                        elif msg_type == "ice":
                            from aiortc import RTCIceCandidate
                            cand = msg.get("candidate", {})
                            candidate = RTCIceCandidate(
                                component=1,
                                foundation="",
                                ip="",
                                port=0,
                                priority=0,
                                protocol="udp",
                                type="host",
                                sdpMid=cand.get("sdpMid"),
                                sdpMLineIndex=cand.get("sdpMLineIndex", 0),
                                candidate=cand.get("candidate", ""),
                            )
                            await pc.addIceCandidate(candidate)

                        elif msg_type == "peer_disconnected":
                            log.warning("[ws] Host отключился")
                            self.root.after(0, lambda: self._update_connection_status(
                                "⬤ Host отключился", "#ef4444",
                            ))
                            break

            except websockets.exceptions.ConnectionClosed:
                log.warning("[ws] Соединение закрыто")
            except Exception as e:
                log.error(f"[ws] Ошибка: {e}")
            finally:
                if pc:
                    await pc.close()
                self.root.after(0, lambda: self._update_connection_status(
                    "⬤ Отключено", "#ef4444",
                ))
                self.root.after(0, lambda: self.btn_connect.configure(state="normal"))

        # Запускаем asyncio цикл в отдельном потоке
        loop = asyncio.new_event_loop()
        asyncio.set_event_loop(loop)
        try:
            loop.run_until_complete(_async_connect())
        except Exception as e:
            log.error(f"[client] Критическая ошибка подключения: {e}")
        finally:
            loop.close()

    async def _webrtc_video_loop(self, track):
        """Получение и отображение видеокадров из WebRTC трека."""
        import av
        codec = av.CodecContext.create("h264", "r")

        while True:
            try:
                frame = await track.recv()
                img = frame.to_ndarray(format="bgr24")

                # Ресайз под окно
                h, w = img.shape[:2]
                if w != VIDEO_WIDTH or h != VIDEO_HEIGHT:
                    img = cv2.resize(img, (VIDEO_WIDTH, VIDEO_HEIGHT))

                # Конвертация для Tkinter
                rgb = cv2.cvtColor(img, cv2.COLOR_BGR2RGB)
                pil_img = Image.fromarray(rgb)
                imgtk = ImageTk.PhotoImage(image=pil_img)
                self.root.after(0, lambda i=imgtk: self._update_video_frame(i))

            except Exception as e:
                log.error(f"[video] Ошибка кадра: {e}")
                break

    def _setup_datachannel(self, channel):
        """Настройка DataChannel для команд управления."""
        @channel.on("message")
        def on_message(message):
            # Обработка входящих сообщений (статус синхронизации и т.д.)
            try:
                data = json.loads(message)
                log.debug(f"[dc] Сообщение: {data.get('type')}")
            except json.JSONDecodeError:
                pass

        @channel.on("open")
        def on_open():
            log.info("[dc] DataChannel открыт")

    def _hide_placeholder(self):
        """Скрыть текст-плейсхолдер после подключения."""
        if hasattr(self, 'video_placeholder'):
            try:
                if CTK_AVAILABLE:
                    self.video_placeholder.place_forget()
                else:
                    self.video_placeholder.pack_forget()
            except Exception:
                pass

    # ── Управление ──────────────────────────────────────────────────

    def _send_control(self, payload):
        """Отправка команд управления на host."""
        try:
            requests.post(f"{FALLBACK_URL}/control", json=payload, timeout=0.2)
        except Exception:
            pass

    # ── Облачное хранилище ──────────────────────────────────────────

    def _refresh_files(self):
        """Обновление списка файлов в облаке."""
        def _fetch():
            try:
                res = requests.get(f"{FALLBACK_URL}/cloud/list", timeout=3)
                if res.status_code == 200:
                    files = res.json().get("files", {})
                    self.root.after(0, self._update_file_list, files)
            except Exception:
                pass
        threading.Thread(target=_fetch, daemon=True).start()

    def _update_file_list(self, files: dict):
        """Обновление отображения списка файлов."""
        text = ""
        if not files:
            text = "Облако пусто. Загрузите файлы через кнопку «📤 Загрузить».\n"
        else:
            for fname, info in sorted(files.items()):
                size_kb = info["size"] / 1024
                if size_kb > 1024:
                    size_str = f"{size_kb/1024:.1f} МБ"
                else:
                    size_str = f"{size_kb:.1f} КБ"
                text += f"  {fname:<40s}  {size_str:>10s}\n"

        if hasattr(self, 'file_listbox'):
            self.file_listbox.delete("1.0", "end")
            self.file_listbox.insert("1.0", text)

    def _upload_file(self):
        """Загрузка файла в облачное хранилище."""
        if CTK_AVAILABLE:
            filepath = ctk.filedialog.askopenfilename()
        else:
            filepath = filedialog.askopenfilename()

        if not filepath:
            return

        def _upload():
            try:
                with open(filepath, 'rb') as f:
                    res = requests.post(
                        f"{FALLBACK_URL}/cloud/upload",
                        files={'file': f},
                    )
                if res.status_code == 200:
                    self._refresh_files()
            except Exception as e:
                log.error(f"[cloud] Ошибка загрузки: {e}")
        threading.Thread(target=_upload, daemon=True).start()

    def _download_selected(self):
        """Скачивание выбранного файла."""
        # Упрощённая версия: запрашиваем имя файла
        if CTK_AVAILABLE:
            from customtkinter import CTkInputDialog
        else:
            from tkinter import simpledialog

        fname = None
        try:
            if CTK_AVAILABLE:
                dialog = CTkInputDialog(
                    text="Введите имя файла для скачивания:",
                    title="Скачать файл",
                )
                fname = dialog.get_input()
            else:
                fname = simpledialog.askstring("Скачать", "Имя файла:")
        except Exception:
            pass

        if not fname:
            return

        save_path = filedialog.asksaveasfilename(initialfile=fname) if not CTK_AVAILABLE else \
            filedialog.asksaveasfilename(initialfile=fname)

        if not save_path:
            return

        def _download():
            try:
                res = requests.get(
                    f"{FALLBACK_URL}/cloud/download/{fname}",
                    stream=True,
                )
                if res.status_code == 200:
                    with open(save_path, "wb") as f:
                        for chunk in res.iter_content(chunk_size=8192):
                            f.write(chunk)
                    log.info(f"[cloud] Скачано: {fname}")
            except Exception as e:
                log.error(f"[cloud] Ошибка скачивания: {e}")
        threading.Thread(target=_download, daemon=True).start()

    def _delete_selected(self):
        """Удаление файла из облака."""
        if CTK_AVAILABLE:
            from customtkinter import CTkInputDialog
            dialog = CTkInputDialog(
                text="Введите имя файла для удаления:",
                title="Удалить файл",
            )
            fname = dialog.get_input()
        else:
            from tkinter import simpledialog
            fname = simpledialog.askstring("Удалить", "Имя файла:")

        if not fname:
            return

        def _delete():
            try:
                requests.delete(f"{FALLBACK_URL}/cloud/delete/{fname}")
                self._refresh_files()
            except Exception:
                pass
        threading.Thread(target=_delete, daemon=True).start()

    # ── Фоновая синхронизация ───────────────────────────────────────

    def _start_background_sync(self):
        """Запуск фоновой двусторонней синхронизации."""
        def _sync_loop():
            while True:
                if self.auto_sync_enabled.get():
                    try:
                        res = requests.get(f"{FALLBACK_URL}/cloud/list", timeout=2)
                        if res.status_code == 200:
                            remote_files = res.json().get("files", {})
                            local_files = os.listdir(LOCAL_CLOUD_DIR)

                            # Загрузка локальных изменений
                            for fname in local_files:
                                lpath = os.path.join(LOCAL_CLOUD_DIR, fname)
                                if not os.path.isfile(lpath):
                                    continue
                                lhash = get_file_hash(lpath)
                                if (fname not in remote_files or
                                        remote_files[fname].get("hash") != lhash):
                                    with open(lpath, "rb") as f:
                                        requests.post(
                                            f"{FALLBACK_URL}/cloud/upload",
                                            files={"file": f},
                                        )

                            # Скачивание новых файлов
                            for fname, info in remote_files.items():
                                lpath = os.path.join(LOCAL_CLOUD_DIR, fname)
                                if not os.path.exists(lpath):
                                    dl = requests.get(
                                        f"{FALLBACK_URL}/cloud/download/{fname}",
                                        stream=True,
                                    )
                                    if dl.status_code == 200:
                                        with open(lpath, "wb") as f:
                                            for chunk in dl.iter_content(chunk_size=8192):
                                                f.write(chunk)

                            self.root.after(0, self._update_file_list, remote_files)
                    except Exception:
                        pass
                time.sleep(5)

        threading.Thread(target=_sync_loop, daemon=True, name="bg-sync").start()


# ── Точка входа ─────────────────────────────────────────────────────────

def main():
    log.info("=" * 56)
    log.info("  CloudPC Client v2")
    log.info(f"  Сигналинг: {SIGNALING_URL}")
    log.info(f"  LAN fallback: {FALLBACK_URL}")
    log.info(f"  Локальная папка: {os.path.abspath(LOCAL_CLOUD_DIR)}")
    log.info(f"  GUI: {'CustomTkinter' if CTK_AVAILABLE else 'Tkinter (fallback)'}")
    log.info("=" * 56)

    if CTK_AVAILABLE:
        root = ctk.CTk()
    else:
        root = tk.Tk()

    app = CloudPCClientApp(root)
    root.mainloop()


if __name__ == "__main__":
    main()