from pydantic import BaseModel
from typing import Optional
from datetime import datetime


class OnwardCall(BaseModel):
    stop_point_ref: str
    stop_point_name: str
    aimed_arrival: Optional[datetime]
    expected_arrival: Optional[datetime]


class VehicleEvent(BaseModel):
    recorded_at: datetime
    line_ref: str
    line_name: str
    direction: str
    vehicle_ref: str
    origin_name: str
    destination_name: str
    current_stop_name: str
    aimed_arrival: Optional[datetime]
    expected_arrival: Optional[datetime]
    onward_calls: list[OnwardCall] = []
    latitude: Optional[float] = None
    longitude: Optional[float] = None

    @property
    def delay_seconds(self) -> Optional[int]:
        if self.aimed_arrival and self.expected_arrival:
            return int((self.expected_arrival - self.aimed_arrival).total_seconds())
        return None