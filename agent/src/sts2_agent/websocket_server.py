from __future__ import annotations

import asyncio
import json
import logging
from typing import Any, Callable, Coroutine

from fastapi import FastAPI, WebSocket, WebSocketDisconnect
from fastapi.middleware.cors import CORSMiddleware

logger = logging.getLogger(__name__)

app = FastAPI(title="STS2 Agent")
app.add_middleware(
    CORSMiddleware,
    allow_origins=["*"],
    allow_methods=["*"],
    allow_headers=["*"],
)


class ConnectionManager:
    def __init__(self) -> None:
        self._connections: list[WebSocket] = []
        self._command_handler: Callable[[dict], Coroutine[Any, Any, None]] | None = None

    def set_command_handler(
        self, handler: Callable[[dict], Coroutine[Any, Any, None]]
    ) -> None:
        self._command_handler = handler

    async def connect(self, ws: WebSocket) -> None:
        await ws.accept()
        self._connections.append(ws)
        logger.info("UI client connected (%d total)", len(self._connections))

    def disconnect(self, ws: WebSocket) -> None:
        self._connections.remove(ws)
        logger.info("UI client disconnected (%d total)", len(self._connections))

    async def broadcast(self, message: dict) -> None:
        data = json.dumps(message, ensure_ascii=False)
        dead: list[WebSocket] = []
        for ws in self._connections:
            try:
                await ws.send_text(data)
            except Exception:
                dead.append(ws)
        for ws in dead:
            self._connections.remove(ws)

    async def handle_messages(self, ws: WebSocket) -> None:
        try:
            while True:
                text = await ws.receive_text()
                try:
                    command = json.loads(text)
                    if self._command_handler:
                        await self._command_handler(command)
                except json.JSONDecodeError:
                    logger.warning("Invalid JSON from UI: %s", text[:100])
        except WebSocketDisconnect:
            self.disconnect(ws)


manager = ConnectionManager()


@app.websocket("/ws")
async def websocket_endpoint(ws: WebSocket) -> None:
    await manager.connect(ws)
    await manager.handle_messages(ws)


async def run_server(host: str, port: int) -> None:
    import uvicorn

    config = uvicorn.Config(app, host=host, port=port, log_level="warning")
    server = uvicorn.Server(config)
    await server.serve()
