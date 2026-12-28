"""
CloudPC Host v2.0 — Серверная часть для мощного ПК.

Новое в v2:
  - WebRTC-стриминг экрана (H.264) через aiortc
  - Подключение к сигнальному серверу для работы через интернет
  - Обратная совместимость: MJPEG-стриминг + HTTP API облака остаются
  - Аудио-захват (WASAPI loopback) и передача через Opus/WebRTC

Запуск:
    python host_v2.py
    # или после сборки: CloudPC_Host.exe

Переменные окружения:
    SIGNALING_URL  — URL сигнального сервера (по умолчанию ws://localhost:8765)
    ROOM_ID        — ID комнаты (автогенерация если не задан)
"""

import os
import sys
import json
import time
import asyncio
import hashlib
import logging
import threading
from pathlib import Path

import mss
import cv2
import numpy as np
from flask import Flask, Response, request, jsonify, send_from_directory
from pynput.mouse import Button, Controller as MouseController
from pynput.keyboard import Key, Controller as KeyboardController

# ── WebRTC ──────────────────────────────────────────────────────────────
try:
    from aiortc import (
        RTCPeerConnection,
        RTCSessionDescription,
        VideoStreamTrack,
        AudioStreamTrack,
        RTCConfiguration,
        RTCIceServer,
    )
    from aiortc.contrib.media import MediaPlayer, MediaRelay
    from av import VideoFrame, AudioFrame
    WEBRTC_AVAILABLE = True
except ImportError:
    WEBRTC_AVAILABLE = False
    print("[!] aiortc не установлен. WebRTC недоступен. Установите: pip install aiortc av")

# ── WebSocket клиент ────────────────────────────────────────────────────
try:
    import websockets
    WEBSOCKET_AVAILABLE = True
except ImportError:
    WEBSOCKET_AVAILABLE = False
    print("[!] websockets не установлен. Интернет-подключение недоступно. pip install websockets")

# ── Логирование ─────────────────────────────────────────────────────────
logging.basicConfig(
    level=logging.INFO,
    format="%(asctime)s  [host]  %(levelname)-7s  %(message)s",
)
log = logging.getLogger("host")

# ── Конфигурация ────────────────────────────────────────────────────────
CLOUD_DIR = "cloud_storage"
os.makedirs(CLOUD_DIR, exist_ok=True)

with mss.MSS() as sct:
    monitor = sct.monitors[1]
    SCREEN_W = monitor["width"]
    SCREEN_H = monitor["height"]

# Папка рядом с exe (в PyInstaller) или рядом со скриптом (при запуске из исходников)
APP_DIR = os.path.dirname(os.path.abspath(sys.argv[0]))


def _load_host_config():
    """Конфиг host_config.json рядом с exe: signaling_url, room_id (необязательны)."""
    cfg = {}
    try:
        with open(os.path.join(APP_DIR, "host_config.json"), encoding="utf-8") as f:
            cfg = json.load(f)
    except Exception:
        pass
    return cfg


_HOST_CFG = _load_host_config()
SIGNALING_URL = (
    os.environ.get("SIGNALING_URL")
    or _HOST_CFG.get("signaling_url")
    or "ws://localhost:8765"
)
ROOM_ID = os.environ.get("ROOM_ID") or _HOST_CFG.get("room_id") or None

# Качество видео
VIDEO_WIDTH = int(os.environ.get("VIDEO_WIDTH", "1280"))
VIDEO_HEIGHT = int(os.environ.get("VIDEO_HEIGHT", "720"))
VIDEO_FPS = int(os.environ.get("VIDEO_FPS", "30"))
JPEG_QUALITY = int(os.environ.get("JPEG_QUALITY", "70"))

# ── Flask (MJPEG + облачный API) ────────────────────────────────────────
flask_app = Flask(__name__)
mouse = MouseController()
keyboard = KeyboardController()

def get_file_hash(filepath):
    """SHA-256 хеш файла (быстрее и безопаснее MD5)."""
    hasher = hashlib.sha256()
    with open(filepath, "rb") as f:
        for chunk in iter(lambda: f.read(65536), b""):
            hasher.update(chunk)
    return hasher.hexdigest()


def generate_frames():
    """Генератор MJPEG-потока (обратная совместимость)."""
    with mss.MSS() as sct:
        monitor = sct.monitors[1]
        while True:
            img = np.array(sct.grab(monitor))
            frame = cv2.resize(img, (VIDEO_WIDTH, VIDEO_HEIGHT))
            _, buffer = cv2.imencode(
                '.jpg', frame,
                [cv2.IMWRITE_JPEG_QUALITY, JPEG_QUALITY]
            )
            yield (b'--frame\r\n'
                   b'Content-Type: image/jpeg\r\n\r\n' +
                   buffer.tobytes() + b'\r\n')


# ── MJPEG + Cloud API (обратная совместимость) ──────────────────────────

@flask_app.route('/video_feed')
def video_feed():
    return Response(
        generate_frames(),
        mimetype='multipart/x-mixed-replace; boundary=frame'
    )


@flask_app.route('/control', methods=['POST'])
def control():
    data = request.json
    event_type = data.get('type')

    if event_type == 'move':
        x = int(data['x'] * SCREEN_W)
        y = int(data['y'] * SCREEN_H)
        mouse.position = (x, y)

    elif event_type == 'click':
        btn = Button.left if data['button'] == 'left' else Button.right
        if data['pressed']:
            mouse.press(btn)
        else:
            mouse.release(btn)

    elif event_type == 'key':
        key_val = data['key']
        try:
            if len(key_val) == 1:
                keyboard.press(key_val)
                keyboard.release(key_val)
            elif key_val == 'Return':
                keyboard.press(Key.enter)
                keyboard.release(Key.enter)
            elif key_val == 'BackSpace':
                keyboard.press(Key.backspace)
                keyboard.release(Key.backspace)
            elif key_val == 'space':
                keyboard.press(Key.space)
                keyboard.release(Key.space)
            elif key_val == 'Tab':
                keyboard.press(Key.tab)
                keyboard.release(Key.tab)
            elif key_val == 'Escape':
                keyboard.press(Key.esc)
                keyboard.release(Key.esc)
        except Exception:
            pass

    return jsonify({"status": "ok"})


@flask_app.route('/cloud/list', methods=['GET'])
def cloud_list():
    files_info = {}
    for fname in os.listdir(CLOUD_DIR):
        fpath = os.path.join(CLOUD_DIR, fname)
        if os.path.isfile(fpath):
            files_info[fname] = {
                "size": os.path.getsize(fpath),
                "mtime": os.path.getmtime(fpath),
                "hash": get_file_hash(fpath),
            }
    return jsonify({"files": files_info})


@flask_app.route('/cloud/upload', methods=['POST'])
def cloud_upload():
    if 'file' not in request.files:
        return jsonify({"error": "No file provided"}), 400
    file = request.files['file']
    if not file.filename:
        return jsonify({"error": "Empty filename"}), 400
    filepath = os.path.join(CLOUD_DIR, file.filename)
    file.save(filepath)
    log.info(f"[cloud] Загружен: {file.filename}")
    return jsonify({"status": "uploaded", "filename": file.filename})


@flask_app.route('/cloud/download/<path:filename>', methods=['GET'])
def cloud_download(filename):
    return send_from_directory(CLOUD_DIR, filename, as_attachment=True)


@flask_app.route('/cloud/delete/<path:filename>', methods=['DELETE'])
def cloud_delete(filename):
    filepath = os.path.join(CLOUD_DIR, filename)
    if os.path.exists(filepath):
        os.remove(filepath)
        log.info(f"[cloud] Удалён: {filename}")
        return jsonify({"status": "deleted"})
    return jsonify({"error": "File not found"}), 404


# ── WebRTC: захват экрана как видеотрек ─────────────────────────────────
if WEBRTC_AVAILABLE:
    class ScreenTrack(VideoStreamTrack):
        """
        Захват экрана как VideoStreamTrack для WebRTC.
        Использует mss для захвата и PyAV для кодирования в H.264.
        """
        kind = "video"

        def __init__(self, width=VIDEO_WIDTH, height=VIDEO_HEIGHT, fps=VIDEO_FPS):
            super().__init__()
            self._width = width
            self._height = height
            self._fps = fps
            self._sct = mss.MSS()
            self._monitor = self._sct.monitors[1]
            self._timestamp = 0

        async def recv(self):
            """Захват и отправка одного кадра."""
            pts = self._timestamp
            self._timestamp += int(90000 / self._fps)  # 90 kHz clock

            # Захват экрана
            img = np.array(self._sct.grab(self._monitor))

            # Конвертация BGR → RGB (mss возвращает BGRA, PyAV ждёт RGB)
            frame = cv2.cvtColor(img, cv2.COLOR_BGRA2RGB)

            # Ресайз
            if frame.shape[1] != self._width or frame.shape[0] != self._height:
                frame = cv2.resize(frame, (self._width, self._height))

            # Создание VideoFrame
            video_frame = VideoFrame.from_ndarray(frame, format="rgb24")
            video_frame.pts = pts
            video_frame.time_base = "1/90000"

            return video_frame


    class AudioLoopbackTrack(AudioStreamTrack):
        """
        Захват системного аудио (WASAPI loopback на Windows).
        Требует: pip install pyaudio
        """
        kind = "audio"

        def __init__(self, sample_rate=48000, channels=2):
            super().__init__()
            self._sample_rate = sample_rate
            self._channels = channels
            self._timestamp = 0
            self._audio = None

            try:
                import pyaudio
                self._pyaudio = pyaudio
                self._audio_stream = pyaudio.PyAudio().open(
                    format=pyaudio.paInt16,
                    channels=channels,
                    rate=sample_rate,
                    input=True,
                    frames_per_buffer=sample_rate // 50,  # 20ms
                    input_device_index=None,  # default mic; loopback требует настройки
                )
                self._has_audio = True
                log.info("[audio] Аудиозахват активирован")
            except Exception as e:
                log.warning(f"[audio] Не удалось инициализировать аудио: {e}")
                self._has_audio = False

        async def recv(self):
            if not self._has_audio:
                # Тишина
                frame = AudioFrame(format="s16", layout="stereo", samples=960)
                frame.pts = self._timestamp
                frame.sample_rate = self._sample_rate
                frame.time_base = "1/48000"
                self._timestamp += 960
                return frame

            # Чтение аудиоданных
            import asyncio
            loop = asyncio.get_event_loop()
            data = await loop.run_in_executor(
                None, self._audio_stream.read, 960
            )

            frame = AudioFrame(format="s16", layout="stereo", samples=960)
            frame.planes[0].update(data)
            frame.pts = self._timestamp
            frame.sample_rate = self._sample_rate
            frame.time_base = "1/48000"
            self._timestamp += 960

            return frame


# ── WebRTC Peer Connection ──────────────────────────────────────────────

class WebRTCHostConnection:
    """Управление WebRTC-соединением со стороны Host."""

    def __init__(self, websocket):
        self.ws = websocket
        self.pc = None
        self.screen_track = None
        self.audio_track = None
        self.data_channel = None

    async def setup(self):
        """Настройка RTCPeerConnection с видеотреком экрана."""
        if not WEBRTC_AVAILABLE:
            log.error("[webrtc] aiortc не установлен")
            return False

        config = RTCConfiguration([
            RTCIceServer(urls=[
                "stun:stun.l.google.com:19302",
                "stun:stun1.l.google.com:19302",
            ]),
        ])

        self.pc = RTCPeerConnection(configuration=config)

        # Добавляем видеотрек (экран)
        self.screen_track = ScreenTrack(VIDEO_WIDTH, VIDEO_HEIGHT, VIDEO_FPS)
        self.pc.addTrack(self.screen_track)

        # Добавляем аудиотрек
        try:
            self.audio_track = AudioLoopbackTrack()
            self.pc.addTrack(self.audio_track)
        except Exception as e:
            log.warning(f"[audio] Пропускаем аудио: {e}")

        # DataChannel для команд управления и облачных файлов
        self.data_channel = self.pc.createDataChannel("control")
        self.data_channel.on("message", self._on_control_message)

        # Обработчики ICE
        @self.pc.on("icecandidate")
        async def on_ice(candidate):
            if candidate:
                await self.ws.send(json.dumps({
                    "type": "ice",
                    "candidate": {
                        "candidate": candidate.candidate,
                        "sdpMid": candidate.sdpMid,
                        "sdpMLineIndex": candidate.sdpMLineIndex,
                    },
                }))

        @self.pc.on("iceconnectionstatechange")
        async def on_ice_state():
            state = self.pc.iceConnectionState
            log.info(f"[ice] Состояние: {state}")
            if state == "failed":
                log.warning("[ice] ICE failed — возможно, нужен TURN-сервер")

        return True

    def _on_control_message(self, message):
        """Обработка команд управления с клиента через DataChannel."""
        try:
            data = json.loads(message)
            event_type = data.get("type", "")

            if event_type == "move":
                x = int(data["x"] * SCREEN_W)
                y = int(data["y"] * SCREEN_H)
                mouse.position = (x, y)

            elif event_type == "click":
                btn = Button.left if data["button"] == "left" else Button.right
                if data["pressed"]:
                    mouse.press(btn)
                else:
                    mouse.release(btn)

            elif event_type == "key":
                key_val = data["key"]
                try:
                    if len(key_val) == 1:
                        keyboard.press(key_val)
                        keyboard.release(key_val)
                    elif key_val == 'Return':
                        keyboard.press(Key.enter)
                        keyboard.release(Key.enter)
                    elif key_val == 'BackSpace':
                        keyboard.press(Key.backspace)
                        keyboard.release(Key.backspace)
                    elif key_val == 'space':
                        keyboard.press(Key.space)
                        keyboard.release(Key.space)
                except Exception:
                    pass

            elif event_type == "key_combo":
                # Комбинации клавиш (Ctrl+C, Alt+Tab, etc.)
                keys = data.get("keys", [])
                # TODO: реализовать полную поддержку комбинаций
                pass

        except (json.JSONDecodeError, KeyError):
            pass

    async def create_offer(self):
        """Создать SDP offer и отправить через сигнальный сервер."""
        offer = await self.pc.createOffer()
        await self.pc.setLocalDescription(offer)
        await self.ws.send(json.dumps({
            "type": "sdp",
            "sdp": self.pc.localDescription.sdp,
            "sdp_type": self.pc.localDescription.type,
        }))
        log.info("[sdp] Offer отправлен")

    async def handle_answer(self, sdp):
        """Обработать SDP answer от клиента."""
        answer = RTCSessionDescription(sdp=sdp, type="answer")
        await self.pc.setRemoteDescription(answer)
        log.info("[sdp] Answer получен и установлен")

    async def handle_ice(self, candidate_data):
        """Обработать ICE candidate от клиента."""
        from aiortc import RTCIceCandidate
        candidate = RTCIceCandidate(
            component=1,
            foundation="",
            ip="",
            port=0,
            priority=0,
            protocol="udp",
            type="host",
            sdpMid=candidate_data.get("sdpMid"),
            sdpMLineIndex=candidate_data.get("sdpMLineIndex", 0),
            candidate=candidate_data.get("candidate", ""),
        )
        await self.pc.addIceCandidate(candidate)

    async def close(self):
        if self.pc:
            await self.pc.close()


# ── Сигнальный WebSocket клиент ─────────────────────────────────────────

async def signaling_loop(room_id: str):
    """
    Основной цикл: подключаемся к сигнальному серверу,
    ждём клиента, устанавливаем WebRTC-соединение.
    """
    if not WEBSOCKET_AVAILABLE:
        log.error("[ws] Библиотека websockets не установлена")
        return

    ws_url = f"{SIGNALING_URL}/ws?room_id={room_id}&role=host&token=placeholder"

    # Получаем токен через REST API
    try:
        import requests
        rest_url = SIGNALING_URL.replace("ws://", "http://").replace("wss://", "https://")
        resp = requests.post(
            f"{rest_url}/api/rooms/create",
            json={"room_id": room_id},
            timeout=5,
        )
        if resp.status_code == 200:
            data = resp.json()
            ws_url = data["ws_url"]
            log.info(f"[ws] Комната создана: {room_id}")
            log.info(f"[ws] Токен: {data['token']}")
        elif resp.status_code == 409:
            log.info(f"[ws] Комната {room_id} уже существует, пробуем подключиться...")
        else:
            log.warning(f"[ws] REST API ответил {resp.status_code}, используем fallback URL")
    except Exception as e:
        log.warning(f"[ws] Не удалось создать комнату через REST: {e}")
        ws_url = f"{ws_url}"

    # Подключаемся
    retry_delay = 2
    max_retries = 30

    for attempt in range(max_retries):
        try:
            log.info(f"[ws] Подключение к {SIGNALING_URL} (попытка {attempt+1})...")
            async with websockets.connect(ws_url, ping_interval=20) as ws:
                log.info("[ws] Подключён к сигнальному серверу")
                retry_delay = 2  # сброс

                webrtc = WebRTCHostConnection(ws)
                await webrtc.setup()

                # Ждём сообщений от сигнального сервера
                async for raw in ws:
                    msg = json.loads(raw)
                    msg_type = msg.get("type", "")

                    if msg_type == "welcome":
                        log.info(f"[ws] Зарегистрирован как host в комнате {msg.get('room_id')}")

                    elif msg_type == "peer_connected":
                        log.info(f"[ws] Клиент подключился! Начинаем WebRTC...")
                        await webrtc.create_offer()

                    elif msg_type == "sdp":
                        sdp_type = msg.get("sdp_type", "offer")
                        if sdp_type == "answer":
                            await webrtc.handle_answer(msg["sdp"])
                        else:
                            log.warning(f"[ws] Неожиданный SDP тип: {sdp_type}")

                    elif msg_type == "ice":
                        await webrtc.handle_ice(msg.get("candidate", {}))

                    elif msg_type == "peer_disconnected":
                        log.warning("[ws] Клиент отключился")
                        break

                    elif msg_type == "pong":
                        pass

                    elif msg_type == "system":
                        log.info(f"[ws] Сообщение: {msg.get('message')}")

                    else:
                        log.debug(f"[ws] Неизвестное сообщение: {msg_type}")

                await webrtc.close()

        except websockets.exceptions.ConnectionClosed:
            log.warning(f"[ws] Соединение закрыто, переподключение через {retry_delay}с...")
        except Exception as e:
            log.error(f"[ws] Ошибка: {e}, переподключение через {retry_delay}с...")

        await asyncio.sleep(retry_delay)
        retry_delay = min(retry_delay * 1.5, 30)

    log.error("[ws] Достигнут лимит попыток подключения")


# ── Запуск ──────────────────────────────────────────────────────────────

def run_flask():
    """Запуск Flask в отдельном потоке (MJPEG + облачный API)."""
    flask_app.run(
        host='0.0.0.0',
        port=5000,
        threaded=True,
        debug=False,
        use_reloader=False,
    )


async def main():
    """Главная функция: Flask + сигнальный клиент."""
    global ROOM_ID

    if ROOM_ID is None:
        import uuid
        ROOM_ID = uuid.uuid4().hex[:8]

    log.info("=" * 56)
    log.info("  CloudPC Host v2")
    log.info(f"  Экран:     {SCREEN_W}×{SCREEN_H}")
    log.info(f"  Видео:     {VIDEO_WIDTH}×{VIDEO_HEIGHT} @ {VIDEO_FPS}fps")
    log.info(f"  WebRTC:    {'доступен' if WEBRTC_AVAILABLE else 'НЕДОСТУПЕН'}")
    log.info(f"  Облако:    {os.path.abspath(CLOUD_DIR)}")
    log.info(f"  Комната:   {ROOM_ID}")
    log.info(f"  Сигналинг: {SIGNALING_URL}")
    log.info(f"  MJPEG API: http://0.0.0.0:5000/video_feed")
    log.info("=" * 56)

    # Flask в потоке
    flask_thread = threading.Thread(target=run_flask, daemon=True, name="flask")
    flask_thread.start()
    log.info("[flask] HTTP API запущен на :5000")

    # Сигнальный клиент (основной цикл)
    await signaling_loop(str(ROOM_ID))


if __name__ == '__main__':
    # Поддержка Windows: настройка event loop для asyncio
    if sys.platform == 'win32':
        asyncio.set_event_loop_policy(asyncio.WindowsSelectorEventLoopPolicy())

    try:
        asyncio.run(main())
    except KeyboardInterrupt:
        log.info("\n[host] Завершение работы...")
    except Exception as e:
        log.critical(f"[host] Критическая ошибка: {e}")
        sys.exit(1)