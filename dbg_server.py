import traceback
from fastapi.exceptions import WebSocketRequestValidationError
import signaling_server as S
from fastapi import WebSocket

app = S.app

@app.exception_handler(WebSocketRequestValidationError)
async def debug_ws_validation(websocket: WebSocket, exc):
    print("WS VALIDATION ERRORS:", exc.errors(), flush=True)
    await websocket.close(code=1008)

@app.exception_handler(Exception)
async def debug_ws_exc(websocket: WebSocket, exc):
    print("WS EXC:", type(exc).__name__, repr(exc), flush=True)
    traceback.print_exc()
    await websocket.close(code=1011)

if __name__ == "__main__":
    import uvicorn
    uvicorn.run(app, host="127.0.0.1", port=8766, log_level="debug")
