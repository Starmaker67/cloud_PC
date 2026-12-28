# CloudPC v2 — Быстрый старт
# ============================================================================
# Запуск из корня проекта:  my_cloud_sync/
# ============================================================================

import os
import sys
import subprocess
import time
import uuid

def print_banner():
    print("""
  ╔══════════════════════════════════════════════════╗
  ║          ☁️  CloudPC v2.0  ☁️                     ║
  ║     Удалённый доступ к мощному ПК + Облако       ║
  ╚══════════════════════════════════════════════════╝
    """)

def check_dependencies():
    """Проверка и установка зависимостей."""
    print("[~] Проверка зависимостей...")
    try:
        import flask, cv2, numpy, mss, pynput, requests
        print("    ✓ Базовые зависимости OK")
    except ImportError:
        print("    [!] Установка базовых зависимостей...")
        subprocess.check_call([sys.executable, "-m", "pip", "install",
            "flask", "opencv-python", "numpy", "mss", "pynput", "requests"])

    # Опциональные
    for mod, pkg in [
        ("fastapi", "fastapi"),
        ("uvicorn", "uvicorn[standard]"),
        ("websockets", "websockets"),
        ("aiortc", "aiortc"),
        ("av", "av"),
        ("customtkinter", "customtkinter"),
    ]:
        try:
            __import__(mod)
            print(f"    ✓ {mod}")
        except ImportError:
            print(f"    ○ {mod} (опционально — pip install {pkg})")


def start_signaling_server():
    """Запуск сигнального сервера."""
    print("\n[+] Запуск сигнального сервера на localhost:8765...")
    subprocess.Popen(
        [sys.executable, "signaling_server.py"],
        creationflags=subprocess.CREATE_NEW_CONSOLE if sys.platform == "win32" else 0,
    )
    time.sleep(2)
    print("    Сервер запущен: ws://localhost:8765")


def start_host():
    """Запуск host (мощный ПК)."""
    room_id = uuid.uuid4().hex[:8]
    print(f"\n[+] Запуск HOST (мощный ПК)")
    print(f"    Комната: {room_id}")
    print(f"    MJPEG API: http://0.0.0.0:5000/video_feed")
    print(f"    Облако: ./cloud_storage/")
    print()
    os.environ["ROOM_ID"] = room_id
    subprocess.run([sys.executable, "host_v2.py"])


def start_client():
    """Запуск client (ноутбук)."""
    room_id = input("Введите ID комнаты: ").strip()
    if not room_id:
        room_id = "demo-room"
    print(f"\n[+] Запуск CLIENT (ноутбук)")
    print(f"    Комната: {room_id}")
    print(f"    Локальная папка: ./my_cloud_sync/")
    os.environ["ROOM_ID"] = room_id
    subprocess.run([sys.executable, "client_v2.py"])


def start_both():
    """Запуск всего на одном ПК (для тестирования)."""
    print("\n[+] Режим тестирования: host + client на одном ПК")
    room_id = uuid.uuid4().hex[:8]
    os.environ["ROOM_ID"] = room_id

    print(f"    Комната: {room_id}")

    # Сигнальный сервер
    print("    Запуск сигнального сервера...")
    server_proc = subprocess.Popen(
        [sys.executable, "signaling_server.py"],
        creationflags=subprocess.CREATE_NEW_CONSOLE if sys.platform == "win32" else 0,
    )
    time.sleep(2)

    # Host
    print("    Запуск host...")
    host_proc = subprocess.Popen(
        [sys.executable, "host_v2.py"],
        creationflags=subprocess.CREATE_NEW_CONSOLE if sys.platform == "win32" else 0,
    )
    time.sleep(3)

    # Client
    print("    Запуск client...")
    subprocess.run([sys.executable, "client_v2.py"])

    # Очистка
    host_proc.terminate()
    server_proc.terminate()
    print("[✓] Завершено")


def main():
    print_banner()

    print("Выберите режим:")
    print("  1. Запустить ВСЁ на одном ПК (тест)")
    print("  2. Запустить HOST (мощный ПК)")
    print("  3. Запустить CLIENT (ноутбук)")
    print("  4. Запустить СИГНАЛЬНЫЙ СЕРВЕР")
    print("  5. Проверить зависимости")
    print()

    choice = input("Ваш выбор [1]: ").strip() or "1"

    if choice == "1":
        start_both()
    elif choice == "2":
        start_signaling_server()
        start_host()
    elif choice == "3":
        start_client()
    elif choice == "4":
        start_signaling_server()
        print("\nСервер работает. Нажмите Ctrl+C для остановки.")
        try:
            while True:
                time.sleep(1)
        except KeyboardInterrupt:
            print("\n[✓] Сервер остановлен")
    elif choice == "5":
        check_dependencies()
    else:
        print("Неизвестный выбор :(")


if __name__ == "__main__":
    main()