import asyncio, requests, websockets

async def try_connect(label, **kw):
    r = requests.post("http://127.0.0.1:8766/api/rooms/create", json={"room_id": label}, timeout=5)
    ws_url = r.json()["ws_url"].replace(":8765", ":8766")
    print(f"[{label}] {kw}", flush=True)
    try:
        async with websockets.connect(ws_url, **kw) as ws:
            print(f"[{label}] CONNECTED OK", flush=True)
            try:
                msg = await asyncio.wait_for(ws.recv(), timeout=5)
                print(f"[{label}] RECV: {msg}", flush=True)
            except Exception as e:
                print(f"[{label}] RECV ERR: {type(e).__name__}: {e}", flush=True)
    except Exception as e:
        print(f"[{label}] CONNECT ERR: {type(e).__name__}: {e}", flush=True)

async def main():
    await try_connect("p1_noext", ping_interval=20, extensions=[])
    await try_connect("p2_default", ping_interval=20)
    await try_connect("p3_noping", extensions=[])

asyncio.run(main())
