from datetime import datetime
from pydantic import BaseModel


class NotificationCreate(BaseModel):
    student_id: int
    notification_type: str
    message: str


class NotificationResponse(BaseModel):
    id: str
    student_id: int
    notification_type: str
    message: str
    is_read: bool
    created_at: datetime

    model_config = {"from_attributes": True}


class BulkNotificationRequest(BaseModel):
    student_ids: list[int]
    notification_type: str
    message: str
