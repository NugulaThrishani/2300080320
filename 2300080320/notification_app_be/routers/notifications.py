import sys
import os
import uuid
import heapq
import json
from datetime import datetime

import requests
from fastapi import APIRouter, Depends, HTTPException, Query, Request
from sqlalchemy.orm import Session

sys.path.insert(0, os.path.dirname(os.path.dirname(os.path.dirname(os.path.abspath(__file__)))))
from database import get_db
from models import Notification
from schemas import NotificationCreate, NotificationResponse, BulkNotificationRequest
from logging_middleware.logger import Log, get_token

router = APIRouter()

ALLOWED_TYPES = {"Event", "Result", "Placement"}

TYPE_PRIORITY = {"Placement": 3, "Result": 2, "Event": 1}

EXTERNAL_NOTIF_URL = "http://4.224.186.213/evaluation-service/notifications"

def build_auth_header():
    token = get_token()
    return {"Authorization": f"Bearer {token}"}


@router.get("/", response_model=list[NotificationResponse])
def get_notifications(
    student_id: int,
    unread_only: bool = False,
    page: int = Query(default=1, ge=1),
    limit: int = Query(default=20, ge=1, le=100),
    db: Session = Depends(get_db)
):
    Log("backend", "info", "handler", f"fetching notifications for student {student_id}")

    query = db.query(Notification).filter(Notification.student_id == student_id)

    if unread_only:
        query = query.filter(Notification.is_read == False)

    results = query.order_by(Notification.created_at.desc()).offset((page - 1) * limit).limit(limit).all()
    return results


@router.get("/unread-count")
def get_unread_count(student_id: int, db: Session = Depends(get_db)):
    count = db.query(Notification).filter(
        Notification.student_id == student_id,
        Notification.is_read == False
    ).count()
    Log("backend", "info", "handler", f"unread count for {student_id}: {count}")
    return {"student_id": student_id, "unread_count": count}


@router.get("/priority", response_model=list[NotificationResponse])
def get_priority_inbox(
    student_id: int,
    top_n: int = Query(default=10, ge=1),
    db: Session = Depends(get_db)
):
    Log("backend", "info", "handler", f"priority inbox for student {student_id}, top {top_n}")

    unread_notifs = db.query(Notification).filter(
        Notification.student_id == student_id,
        Notification.is_read == False
    ).all()

    # multiply priority weight by a large factor so it always wins over timestamp
    heap = []
    for notif in unread_notifs:
        weight = TYPE_PRIORITY.get(notif.notification_type, 0)
        ts = notif.created_at.timestamp() if notif.created_at else 0
        score = weight * 1_000_000_000 + ts
        heapq.heappush(heap, (-score, notif.id, notif))

    top = []
    for _ in range(min(top_n, len(heap))):
        top.append(heapq.heappop(heap)[2])

    return top


@router.get("/external/priority")
def get_external_priority(top_n: int = Query(default=10, ge=1)):
    Log("backend", "info", "service", "fetching from external notifications API")

    try:
        resp = requests.get(EXTERNAL_NOTIF_URL, headers=build_auth_header(), timeout=10)
        resp.raise_for_status()
    except Exception as e:
        Log("backend", "error", "service", f"external API failed: {str(e)}")
        raise HTTPException(status_code=502, detail="external notifications API not reachable")

    notifs = resp.json().get("notifications", [])
    Log("backend", "info", "service", f"received {len(notifs)} notifications from external API")

    heap = []
    for item in notifs:
        weight = TYPE_PRIORITY.get(item.get("Type", ""), 0)
        ts = datetime.strptime(item["Timestamp"], "%Y-%m-%d %H:%M:%S").timestamp()
        score = weight * 1_000_000_000 + ts
        heapq.heappush(heap, (-score, item["ID"], item))

    top = []
    for _ in range(min(top_n, len(heap))):
        top.append(heapq.heappop(heap)[2])

    return {"top_notifications": top, "total": len(notifs), "returned": len(top)}


@router.get("/{notif_id}", response_model=NotificationResponse)
def get_one_notification(notif_id: str, db: Session = Depends(get_db)):
    notif = db.query(Notification).filter(Notification.id == notif_id).first()
    if not notif:
        Log("backend", "warn", "handler", f"notification {notif_id} not found")
        raise HTTPException(status_code=404, detail="notification not found")
    return notif


@router.post("/", response_model=NotificationResponse, status_code=201)
async def create_notification(data: NotificationCreate, request: Request, db: Session = Depends(get_db)):
    if data.notification_type not in ALLOWED_TYPES:
        raise HTTPException(status_code=400, detail="type must be Event, Result, or Placement")

    Log("backend", "info", "handler", f"creating notification for student {data.student_id}")

    new_notif = Notification(
        id=str(uuid.uuid4()),
        student_id=data.student_id,
        notification_type=data.notification_type,
        message=data.message
    )
    db.add(new_notif)
    db.commit()
    db.refresh(new_notif)

    # push to websocket if student is connected
    ws_clients = request.app.state.connected_clients.get(data.student_id, [])
    if ws_clients:
        msg = json.dumps({
            "id": new_notif.id,
            "type": new_notif.notification_type,
            "message": new_notif.message,
            "created_at": new_notif.created_at.isoformat()
        })
        for ws in ws_clients:
            try:
                await ws.send_text(msg)
            except Exception:
                pass

    Log("backend", "info", "db", f"saved notification {new_notif.id}")
    return new_notif


@router.post("/bulk")
def bulk_create_notifications(data: BulkNotificationRequest, db: Session = Depends(get_db)):
    if data.notification_type not in ALLOWED_TYPES:
        raise HTTPException(status_code=400, detail="type must be Event, Result, or Placement")

    Log("backend", "info", "handler", f"bulk sending to {len(data.student_ids)} students")

    for sid in data.student_ids:
        notif = Notification(
            id=str(uuid.uuid4()),
            student_id=sid,
            notification_type=data.notification_type,
            message=data.message
        )
        db.add(notif)

    db.commit()
    Log("backend", "info", "db", f"bulk insert done for {len(data.student_ids)} students")
    return {"message": f"sent to {len(data.student_ids)} students"}


@router.patch("/{notif_id}/read")
def mark_as_read(notif_id: str, db: Session = Depends(get_db)):
    notif = db.query(Notification).filter(Notification.id == notif_id).first()
    if not notif:
        raise HTTPException(status_code=404, detail="notification not found")
    notif.is_read = True
    db.commit()
    Log("backend", "info", "handler", f"marked {notif_id} as read")
    return {"message": "marked as read"}
