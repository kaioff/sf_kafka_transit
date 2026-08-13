import json
from typing import Optional
from models import VehicleEvent, OnwardCall


def _parse_onward_calls(raw_calls: list[dict]) -> list[OnwardCall]:
    return [
        OnwardCall(
            stop_point_ref=c["StopPointRef"],
            stop_point_name=c["StopPointName"],
            aimed_arrival=c.get("AimedArrivalTime") or None,
            expected_arrival=c.get("ExpectedArrivalTime") or None,
        )
        for c in raw_calls
    ]


def parse_vehicle_activity(activity: dict) -> Optional[VehicleEvent]:
    mvj = activity["MonitoredVehicleJourney"]
    call = mvj.get("MonitoredCall")
    if not call:
        # Vehicle isn't currently tracked against a specific stop — skip it
        return None
    onward_raw = mvj.get("OnwardCalls", {}).get("OnwardCall", [])
    loc = mvj.get("VehicleLocation", {})

    return VehicleEvent(
        recorded_at=activity["RecordedAtTime"],
        line_ref=mvj["LineRef"],
        line_name=mvj["PublishedLineName"],
        direction=mvj["DirectionRef"],
        vehicle_ref=mvj["VehicleRef"],
        origin_name=mvj["OriginName"],
        destination_name=mvj["DestinationName"],
        current_stop_name=call["StopPointName"],
        aimed_arrival=call.get("AimedArrivalTime") or None,
        expected_arrival=call.get("ExpectedArrivalTime") or None,
        onward_calls=_parse_onward_calls(onward_raw),
        latitude=float(loc["Latitude"]) if loc.get("Latitude") else None,
        longitude=float(loc["Longitude"]) if loc.get("Longitude") else None,
    )


def parse_response(raw_json: dict) -> list[VehicleEvent]:
    delivery = raw_json["Siri"]["ServiceDelivery"]["VehicleMonitoringDelivery"]
    if isinstance(delivery, list):
        delivery = delivery[0]
    activities = delivery["VehicleActivity"]
    parsed = [parse_vehicle_activity(a) for a in activities]
    skipped = sum(1 for p in parsed if p is None)
    if skipped:
        print(f"Skipped {skipped} vehicles with no MonitoredCall")
    return [p for p in parsed if p is not None]


if __name__ == "__main__":
    with open("../data/sample_response.json") as f:
        raw = json.load(f)

    events = parse_response(raw)
    print(f"Parsed {len(events)} vehicle events")

    delayed = [e for e in events if e.delay_seconds is not None and e.delay_seconds > 0]
    print(f"{len(delayed)} vehicles have a positive delay at their current stop")

    if delayed:
        worst = max(delayed, key=lambda e: e.delay_seconds)
        print(f"\nWorst delay: {worst.line_name} (vehicle {worst.vehicle_ref}) "
              f"— {worst.delay_seconds}s late at {worst.current_stop_name}")