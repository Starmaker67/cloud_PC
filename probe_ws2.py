import asyncio, requests, websockets

async def main():
    r = requests.post("http://127.0.0.1:8766/api/rooms/create", json={"room_id": "probe0002"}, timeout=5)
    print("REST:", r.status_code, r.json(), flush=True)
    ws_url = r.json()["ws_url"].replace(":8765", ":8766")
    print("WS URL:", ws_url, flush=True)
    try:
        async with websockets.connect(ws_url, ping_interval=20) as ws:
            print("CONNECTED OK", flush=True)
            try:
                msg = await asyncio.wait_for(ws.recv(), timeout=5)
                print("RECV:", msg, flush=True)
            except Exception as e:
                print("RECV ERR:", type(e).__name__, e, flush=True)
    except Exception as e:
        print("CONNECT ERR:", type(e).__name__, repr(e), flush=True)

asyncio.run(main())
