import sys
import os

sys.path.insert(0, os.path.dirname(os.path.dirname(os.path.abspath(__file__))))

from dotenv import load_dotenv, find_dotenv
load_dotenv(find_dotenv())

from fastapi import FastAPI, WebSocket, WebSocketDisconnect
from contextlib import asynccontextmanager

from database import engine, Base
from routers import notifications
from logging_middleware.logger import Log


# student_id -> list of active websockets
connected_clients = {}


@asynccontextmanager
async def lifespan(app: FastAPI):
    Base.metadata.create_all(bind=engine)
    Log("backend", "info", "config", "server started, DB tables ready")
    yield
    Log("backend", "info", "config", "server shutting down")


app = FastAPI(title="Campus Notifications", lifespan=lifespan)
app.state.connected_clients = connected_clients

app.include_router(notifications.router, prefix="/notifications", tags=["notifications"])


@app.get("/health")
def health_check():
    return {"status": "ok"}


@app.websocket("/ws/notifications/{student_id}")
async def websocket_endpoint(websocket: WebSocket, student_id: int):
    await websocket.accept()
    Log("backend", "info", "handler", f"ws connected for student {student_id}")

    if student_id not in connected_clients:
        connected_clients[student_id] = []
    connected_clients[student_id].append(websocket)

    try:
        while True:
            # keep connection alive, we only push from server side
            await websocket.receive_text()
    except WebSocketDisconnect:
        connected_clients[student_id].remove(websocket)
        Log("backend", "info", "handler", f"ws disconnected for student {student_id}")

