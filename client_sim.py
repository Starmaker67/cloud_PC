import asyncio, json, requests, websockets, sys

ROOM = sys.argv[1]

async def main():
    rest_url = "http://127.0.0.1:8765"
    print("STEP join:", flush=True)
    try:
        resp = requests.post(f"{rest_url}/api/rooms/join", json={"room_id": ROOM}, timeout=5)
        print("  status:", resp.status_code, flush=True)
        print("  body:", resp.text[:300], flush=True)
        if resp.status_code != 200:
            return
        data = resp.json()
        ws_url = data["ws_url"]
        print("  ws_url:", ws_url, flush=True)
    except Exception as e:
        print("  REST ERR:", type(e).__name__, repr(e), flush=True)
        return

    print("STEP websocket:", flush=True)
    try:
        async with websockets.connect(ws_url, ping_interval=20) as ws:
            print("  WS CONNECTED", flush=True)
            for i in range(20):
                try:
                    msg = await asyncio.wait_for(ws.recv(), timeout=10)
                    print(f"  SVR->: {msg[:250]}", flush=True)
                except asyncio.TimeoutError:
                    print("  (timeout, no more messages)", flush=True)
                    break
    except Exception as e:
        print("  WS ERR:", type(e).__name__, repr(e), flush=True)

asyncio.run(main())
