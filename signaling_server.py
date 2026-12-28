"""
Сигнальный WebSocket-сервер CloudPC.
Координирует соединение между Host (мощный ПК) и Client (ноутбук).

Протокол:
1. Host подключается: {"type": "register", "role": "host", "room_id": "...", "token": "..."}
2. Client подключается: {"type": "register", "role": "client", "room_id": "...", "token": "..."}
3. Сервер находит пару и отправляет им "peer_connected"
4. SDP-обмен: {"type": "sdp", "sdp": "..."}  — сервер пересылает второй стороне
5. ICE candidates: {"type": "ice", "candidate": "..."}  — сервер пересылает

Запуск:
    python signaling_server.py
    # Сервер на http://0.0.0.0:8765 (WebSocket: ws://0.0.0.0:8765)
    # В production: за nginx с TLS → wss://signal.yourdomain.com

Требования: pip install fastapi uvicorn websockets
"""

import json
import uuid
import hashlib
import secrets
import time
import logging
from datetime import datetime, timezone
from typing import Optional

from fastapi import FastAPI, HTTPException, Request, Depends, WebSocket
from fastapi.middleware.cors import CORSMiddleware
from fastapi.responses import JSONResponse
import uvicorn
from websockets.exceptions import ConnectionClosed

# ---------------------------------------------------------------------------
# Конфигурация (в production — переменные окружения)
# ---------------------------------------------------------------------------

SIGNALING_HOST = "0.0.0.0"
SIGNALING_PORT = 8765
ROOM_CLEANUP_SEC = 600          # удаляем комнату если нет активности 10 мин
SECRET_KEY = secrets.token_hex(32)  # перегенерируется при каждом запуске
TOKEN_SALT = "cloudpc-signaling-2024"

# Упрощённые токены для MVP (в production — JWT с БД)
# Формат:    sha256("room_id" + salt)[:12]
def generate_token(room_id: str) -> str:
    return hashlib.sha256(f"{room_id}{TOKEN_SALT}".encode()).hexdigest()[:12]


def validate_token(room_id: str, token: str) -> bool:
    return token == generate_token(room_id)


# ---------------------------------------------------------------------------
# Логирование
# ---------------------------------------------------------------------------

logging.basicConfig(
    level=logging.INFO,
    format="%(asctime)s  %(levelname)-8s  %(message)s",
)
log = logging.getLogger("signaling")


# ---------------------------------------------------------------------------
# Состояние комнат (в памяти; в production — Redis)
# ---------------------------------------------------------------------------

class Room:
    """Активная комната ожидания соединения."""
    def __init__(self, room_id: str):
        self.room_id = room_id
        self.host_ws = None       # WebSocket мощного ПК
        self.client_ws = None     # WebSocket ноутбука
        self.created_at = time.time()
        self.last_activity = time.time()

    @property
    def is_ready(self) -> bool:
        return self.host_ws is not None and self.client_ws is not None

    def get_other(self, ws):
        """Возвращает WebSocket собеседника."""
        if ws is self.host_ws:
            return self.client_ws
        elif ws is self.client_ws:
            return self.host_ws
        return None

    def touch(self):
        self.last_activity = time.time()


# Глобальное состояние (в production — Redis)
rooms: dict[str, Room] = {}              # room_id → Room
ws_to_room: dict[object, Room] = {}       # WebSocket → Room (быстрый lookup)


# ---------------------------------------------------------------------------
# FastAPI приложение
# ---------------------------------------------------------------------------

app = FastAPI(
    title="CloudPC Signaling Server",
    version="1.0.0",
    docs_url=None,       # скрываем docs в production
    redoc_url=None,
)

app.add_middleware(
    CORSMiddleware,
    allow_origins=["*"],
    allow_methods=["*"],
    allow_headers=["*"],
)


# ---------------------------------------------------------------------------
# REST-эндпоинты
# ---------------------------------------------------------------------------

@app.get("/api/health")
async def health():
    """Проверка работоспособности сервера."""
    return {
        "status": "ok",
        "rooms": len(rooms),
        "uptime": time.time(),
    }


@app.post("/api/rooms/create")
async def create_room(request: Request):
    """
    Создать новую комнату.
    Вызывается с Host-устройства (мощный ПК).

    Возвращает:
        room_id:  ID комнаты (8 символов)
        token:    токен авторизации для host
        host_url: URL для host-подключения
    """
    body = await request.json() if await request.body() else {}
    room_id = body.get("room_id") or uuid.uuid4().hex[:8]

    if room_id in rooms:
        # Комната уже существует — проверяем, не устарела ли
        room = rooms[room_id]
        if time.time() - room.last_activity > ROOM_CLEANUP_SEC:
            del rooms[room_id]
            if room.host_ws and room.host_ws in ws_to_room:
                del ws_to_room[room.host_ws]
            if room.client_ws and room.client_ws in ws_to_room:
                del ws_to_room[room.client_ws]
        else:
            raise HTTPException(status_code=409, detail="Комната уже активна")

    token = generate_token(room_id)
    rooms[room_id] = Room(room_id)

    log.info(f"[+] Комната создана: {room_id}")

    return {
        "room_id": room_id,
        "token": token,
        "ws_url": f"ws://{request.client.host}:{SIGNALING_PORT}/ws?room_id={room_id}&role=host&token={token}",
    }


@app.post("/api/rooms/join")
async def join_room(request: Request):
    """
    Подключиться к существующей комнате.
    Вызывается с Client-устройства (ноутбук).

    Возвращает статус комнаты и токен клиента.
    """
    body = await request.json()
    room_id = body.get("room_id")

    if not room_id:
        raise HTTPException(status_code=400, detail="room_id обязателен")

    if room_id not in rooms:
        raise HTTPException(status_code=404, detail="Комната не найдена")

    room = rooms[room_id]
    if time.time() - room.last_activity > ROOM_CLEANUP_SEC:
        del rooms[room_id]
        raise HTTPException(status_code=410, detail="Комната устарела")

    if not room.host_ws:
        raise HTTPException(status_code=503, detail="Host ещё не подключился")

    token = generate_token(room_id)

    return {
        "room_id": room_id,
        "token": token,
        "has_host": room.host_ws is not None,
        "ws_url": f"ws://{request.client.host}:{SIGNALING_PORT}/ws?room_id={room_id}&role=client&token={token}",
    }


@app.get("/api/rooms/{room_id}")
async def room_status(room_id: str):
    """Статус комнаты (для отладки)."""
    if room_id not in rooms:
        return {"room_id": room_id, "status": "not_found"}
    room = rooms[room_id]
    return {
        "room_id": room_id,
        "host_connected": room.host_ws is not None,
        "client_connected": room.client_ws is not None,
        "ready": room.is_ready,
        "age_sec": round(time.time() - room.created_at, 1),
    }


# ---------------------------------------------------------------------------
# WebSocket endpoint — ядро сигналинга
# ---------------------------------------------------------------------------

@app.websocket("/ws")
async def websocket_signaling(websocket: WebSocket):
    """
    WebSocket для обмена сигнальными сообщениями.

    Параметры URL:
        room_id  — ID комнаты
        role     — "host" или "client"
        token    — токен авторизации (sha256 префикс)
    """
    # Разбираем query-параметры
    qp = dict(websocket.query_params)
    room_id = qp.get("room_id")
    role = qp.get("role")
    token = qp.get("token")

    # Валидация
    if not room_id or not role or not token:
        await websocket.accept()
        await websocket.send_json({"type": "error", "message": "room_id, role и token обязательны"})
        await websocket.close(code=4000)
        return

    if role not in ("host", "client"):
        await websocket.accept()
        await websocket.send_json({"type": "error", "message": "role должен быть host или client"})
        await websocket.close(code=4000)
        return

    if not validate_token(room_id, token):
        await websocket.accept()
        await websocket.send_json({"type": "error", "message": "Неверный токен"})
        await websocket.close(code=4001)
        return

    # Создаём комнату, если host и её нет
    if role == "host" and room_id not in rooms:
        rooms[room_id] = Room(room_id)
        log.info(f"[+] Комната создана host'ом при WebSocket-подключении: {room_id}")

    if room_id not in rooms:
        await websocket.accept()
        await websocket.send_json({"type": "error", "message": "Комната не найдена. Сначала запустите host."})
        await websocket.close(code=4002)
        return

    room = rooms[room_id]
    room.touch()

    # Регистрируем WebSocket в комнате
    if role == "host":
        if room.host_ws is not None:
            await websocket.accept()
            await websocket.send_json({"type": "error", "message": "Host уже подключён к этой комнате"})
            await websocket.close(code=4003)
            return
        room.host_ws = websocket
        log.info(f"[H] Host подключился к комнате {room_id}")
    else:
        if room.client_ws is not None:
            await websocket.accept()
            await websocket.send_json({"type": "error", "message": "Client уже подключён к этой комнате"})
            await websocket.close(code=4003)
            return
        room.client_ws = websocket
        log.info(f"[C] Client подключился к комнате {room_id}")

    ws_to_room[websocket] = room

    await websocket.accept()
    await websocket.send_json({"type": "welcome", "role": role, "room_id": room_id})

    # Уведомляем вторую сторону
    if room.is_ready:
        other = room.get_other(websocket)
        if other:
            try:
                await other.send_json({"type": "peer_connected", "role": role})
            except Exception:
                pass
        await websocket.send_json({
            "type": "peer_connected",
            "role": "host" if role == "client" else "client",
        })
        log.info(f"[✓] Комната {room_id}: host + client соединены!")

    # --- Основной цикл пересылки сообщений ---
    try:
        async for raw in websocket.iter_text():
            room.touch()

            try:
                msg = json.loads(raw)
            except json.JSONDecodeError:
                await websocket.send_json({"type": "error", "message": "Невалидный JSON"})
                continue

            msg_type = msg.get("type", "")
            peer = room.get_other(websocket)

            if peer is None:
                await websocket.send_json({
                    "type": "system",
                    "message": "Ожидание подключения второй стороны...",
                })
                continue

            # Пересылаем сообщение второй стороне
            try:
                if msg_type == "sdp":
                    # SDP offer/answer
                    await peer.send_json({
                        "type": "sdp",
                        "sdp": msg["sdp"],
                        "sdp_type": msg.get("sdp_type", "offer"),
                    })
                elif msg_type == "ice":
                    # ICE candidate
                    await peer.send_json({
                        "type": "ice",
                        "candidate": msg["candidate"],
                        "sdp_mline_index": msg.get("sdp_mline_index", 0),
                    })
                elif msg_type == "ping":
                    await websocket.send_json({"type": "pong"})
                else:
                    # Любое другое сообщение пересылаем как data
                    await peer.send_json(msg)
            except ConnectionClosed:
                break
            except Exception as e:
                log.warning(f"Ошибка пересылки в комнате {room_id}: {e}")
                break

    except ConnectionClosed:
        pass
    except Exception as e:
        log.error(f"WebSocket ошибка в комнате {room_id}: {e}")
    finally:
        # Очистка при отключении
        if websocket in ws_to_room:
            peer = room.get_other(websocket)
            if peer:
                try:
                    await peer.send_json({"type": "peer_disconnected"})
                except Exception:
                    pass
            del ws_to_room[websocket]

        if role == "host" and room.host_ws is websocket:
            room.host_ws = None
            log.info(f"[-] Host отключился от комнаты {room_id}")
        elif role == "client" and room.client_ws is websocket:
            room.client_ws = None
            log.info(f"[-] Client отключился от комнаты {room_id}")

        # Удаляем пустую комнату
        if room.host_ws is None and room.client_ws is None:
            if room_id in rooms:
                del rooms[room_id]
                log.info(f"[×] Комната {room_id} удалена")


# ---------------------------------------------------------------------------
# Точка входа
# ---------------------------------------------------------------------------

if __name__ == "__main__":
    log.info("=" * 56)
    log.info("  CloudPC Signaling Server v2")
    log.info(f"  Порт: {SIGNALING_PORT}")
    log.info(f"  WebSocket: ws://0.0.0.0:{SIGNALING_PORT}/ws")
    log.info(f"  Здоровье:   http://0.0.0.0:{SIGNALING_PORT}/api/health")
    log.info("=" * 56)
    uvicorn.run(
        app,
        host=SIGNALING_HOST,
        port=SIGNALING_PORT,
        log_level="info",
    )