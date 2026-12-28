"""
Общая конфигурация CloudPC v2.
Импортируется host_v2.py, client_v2.py и signaling_server.py.
"""

import os
import secrets
from pathlib import Path

# ── Сеть ─────────────────────────────────────────────────────────────────
SIGNALING_HOST = os.environ.get("SIGNALING_HOST", "0.0.0.0")
SIGNALING_PORT = int(os.environ.get("SIGNALING_PORT", "8765"))
SIGNALING_URL = os.environ.get(
    "SIGNALING_URL",
    f"ws://localhost:{SIGNALING_PORT}"
)

# ── Безопасность ─────────────────────────────────────────────────────────
SECRET_KEY = os.environ.get("SECRET_KEY", secrets.token_hex(32))
TOKEN_SALT = os.environ.get("TOKEN_SALT", "cloudpc-v2-2024")

# ── STUN/TURN серверы для WebRTC ─────────────────────────────────────────
STUN_SERVERS = [
    "stun:stun.l.google.com:19302",
    "stun:stun1.l.google.com:19302",
    "stun:stun2.l.google.com:19302",
]
TURN_SERVERS = []  # Добавьте свой TURN если нужно
# Пример: TURN_SERVERS = [{
#     "urls": "turn:turn.yourdomain.com:3478",
#     "username": "user",
#     "credential": "pass",
# }]

# ── Видео ────────────────────────────────────────────────────────────────
VIDEO_WIDTH = int(os.environ.get("VIDEO_WIDTH", "1280"))
VIDEO_HEIGHT = int(os.environ.get("VIDEO_HEIGHT", "720"))
VIDEO_FPS = int(os.environ.get("VIDEO_FPS", "30"))
JPEG_QUALITY = int(os.environ.get("JPEG_QUALITY", "70"))

# ── Аудио ────────────────────────────────────────────────────────────────
AUDIO_SAMPLE_RATE = int(os.environ.get("AUDIO_SAMPLE_RATE", "48000"))
AUDIO_CHANNELS = int(os.environ.get("AUDIO_CHANNELS", "2"))

# ── Хранилище ────────────────────────────────────────────────────────────
CLOUD_STORAGE_DIR = os.environ.get("CLOUD_STORAGE_DIR", "cloud_storage")
SYNC_INTERVAL_SEC = int(os.environ.get("SYNC_INTERVAL_SEC", "5"))

# ── Комнаты ──────────────────────────────────────────────────────────────
ROOM_CLEANUP_SEC = int(os.environ.get("ROOM_CLEANUP_SEC", "600"))
ROOM_ID_LENGTH = 8

# ── Автообновление ───────────────────────────────────────────────────────
VERSION = "2.0.0-alpha"
UPDATE_CHECK_URL = os.environ.get("UPDATE_CHECK_URL", "")