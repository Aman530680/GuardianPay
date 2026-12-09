import asyncio
import json
from typing import Set

from fastapi import APIRouter, WebSocket, WebSocketDisconnect
from app.core.metrics import active_websocket_connections
from app.core.logging import get_logger

router = APIRouter(tags=["websocket"])
logger = get_logger(__name__)

# In-memory connection manager; in production use Redis pub/sub
_connections: Set[WebSocket] = set()


class ConnectionManager:
    def __init__(self):
        self.active: Set[WebSocket] = set()

    async def connect(self, ws: WebSocket):
        await ws.accept()
        self.active.add(ws)
        active_websocket_connections.inc()

    def disconnect(self, ws: WebSocket):
        self.active.discard(ws)
        active_websocket_connections.dec()

    async def broadcast(self, message: dict):
        dead = set()
        for ws in self.active:
            try:
                await ws.send_json(message)
            except Exception:
                dead.add(ws)
        for ws in dead:
            self.disconnect(ws)


manager = ConnectionManager()


@router.websocket("/ws/live-transactions")
async def live_transactions(websocket: WebSocket):
    await manager.connect(websocket)
    logger.info("websocket_connected", client=str(websocket.client))
    try:
        while True:
            # Keep connection alive; server pushes via manager.broadcast()
            await asyncio.sleep(30)
            await websocket.send_json({"type": "ping"})
    except WebSocketDisconnect:
        manager.disconnect(websocket)
        logger.info("websocket_disconnected", client=str(websocket.client))
    except Exception as e:
        manager.disconnect(websocket)
        logger.warning("websocket_error", error=str(e))
