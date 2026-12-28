import traceback
try:
    from fastapi.testclient import TestClient
    from signaling_server import app
    client = TestClient(app)
    try:
        with client.websocket_connect("/ws?room_id=probeT1&role=host&token=abc123"):
            print("CONNECTED (unexpected)")
    except Exception as e:
        print("WS ERROR:", type(e).__name__)
        print(repr(e))
except Exception as e:
    print("SETUP ERROR:", type(e).__name__)
    traceback.print_exc()
