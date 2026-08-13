import argparse
import json
import logging
import os
from confluent_kafka import Consumer
from dotenv import load_dotenv
from datetime import datetime, timezone
# Load env variables
load_dotenv()

from explainer import explain_alert
from models import VehicleEvent

# Configure Logging
logging.basicConfig(
    level=logging.INFO,
    format="%(asctime)s - %(name)s - %(levelname)s - %(message)s"
)
logger = logging.getLogger(__name__)

# Configuration via environment variables with fallbacks
BOOTSTRAP_SERVERS = os.getenv("KAFKA_BOOTSTRAP_SERVERS", "localhost:9092")
TOPIC = os.getenv("KAFKA_TOPIC", "transit.arrivals")
GROUP_ID = "delay-alert-consumer"
ALERTS_PATH = os.getenv("ALERTS_PATH", "../data/alerts.jsonl")

MIN_ALERT_DELAY_SECONDS = 300
MAX_ALERT_DELAY_SECONDS = 1800
ALERT_COOLDOWN_SECONDS = 600
DELAY_CHANGE_THRESHOLD_SECONDS = 120


def make_consumer() -> Consumer:
    conf = {
        "bootstrap.servers": BOOTSTRAP_SERVERS,
        "group.id": GROUP_ID,
        "auto.offset.reset": "earliest",
    }
    consumer = Consumer(conf)
    consumer.subscribe([TOPIC])
    return consumer


def is_alertable(event: VehicleEvent) -> bool:
    delay = event.delay_seconds
    if delay is None:
        return False
    return MIN_ALERT_DELAY_SECONDS <= delay <= MAX_ALERT_DELAY_SECONDS


def build_alert(event: VehicleEvent) -> dict:
    next_stop = next(
        (c for c in event.onward_calls if c.expected_arrival is not None),
        None
    )
    next_stop_minutes = None
    if next_stop and next_stop.expected_arrival:
        delta = (next_stop.expected_arrival - event.recorded_at).total_seconds() / 60
        next_stop_minutes = round(delta, 1)

    return {
        "line_ref": event.line_ref,
        "alerted_at": datetime.now(timezone.utc).isoformat(),
        "line_name": event.line_name,
        "vehicle_ref": event.vehicle_ref,
        "current_stop_name": event.current_stop_name,
        "latitude": event.latitude,
        "longitude": event.longitude,
        "delay_seconds": event.delay_seconds,
        "delay_minutes": round(event.delay_seconds / 60, 1),
        "recorded_at": event.recorded_at.isoformat(),
        "next_stop_name": next_stop.stop_point_name if next_stop else None,
        "next_stop_expected_arrival": next_stop.expected_arrival.isoformat() if next_stop else None,
        "next_stop_minutes": next_stop_minutes,
    }


if __name__ == "__main__":
    arg_parser = argparse.ArgumentParser()
    arg_parser.add_argument(
        "--fresh", action="store_true",
        help="Clear alerts.jsonl before starting, so the file only reflects this run."
    )
    arg_parser.add_argument(
        "--demo", action="store_true",
        help="Bypass cooldown/dedup so every alertable event produces an alert. "
             "Useful for replay mode, where events replay with fixed timestamps "
             "and would otherwise all fall within a single cooldown window."
    )
    args = arg_parser.parse_args()

    # Ensure output directory exists before opening or clearing the file
    os.makedirs(os.path.dirname(ALERTS_PATH), exist_ok=True)

    if args.fresh and os.path.exists(ALERTS_PATH):
        os.remove(ALERTS_PATH)
        logger.info(f"--fresh: cleared '{ALERTS_PATH}'")

    consumer = make_consumer()
    alert_count = 0

    # vehicle_ref -> (last_alert_timestamp, last_delay_seconds)
    last_alerted: dict[str, tuple[float, int]] = {}

    logger.info(f"Consuming from '{TOPIC}' indefinitely, appending alerts to '{ALERTS_PATH}'...")
    logger.info("Press Ctrl+C to stop")

    try:
        with open(ALERTS_PATH, "a") as alerts_file:
            while True:
                msg = consumer.poll(timeout=1.0)
                if msg is None:
                    continue
                if msg.error():
                    logger.error(f"Consumer error: {msg.error()}")
                    continue

                event = VehicleEvent.model_validate_json(msg.value())

                if not is_alertable(event):
                    continue

                vehicle = event.vehicle_ref
                delay = event.delay_seconds

                # Use event time instead of processing time to handle historical backlogs correctly
                event_time = event.recorded_at.timestamp()

                prev = last_alerted.get(vehicle)
                should_alert = True

                if not args.demo and prev is not None:
                    prev_time, prev_delay = prev
                    within_cooldown = (event_time - prev_time) < ALERT_COOLDOWN_SECONDS
                    delay_stable = abs(delay - prev_delay) < DELAY_CHANGE_THRESHOLD_SECONDS

                    if within_cooldown and delay_stable:
                        should_alert = False

                if not should_alert:
                    continue

                last_alerted[vehicle] = (event_time, delay)

                alert = build_alert(event)
                alert = explain_alert(alert)
                alert_count += 1

                alerts_file.write(json.dumps(alert) + "\n")
                alerts_file.flush()

                logger.info(
                    f"ALERT: {alert['line_name']} (vehicle {alert['vehicle_ref']}) "
                    f"— {alert['delay_minutes']} min late at {alert['current_stop_name']}"
                )

    except KeyboardInterrupt:
        logger.info(f"Shutdown signal received. {alert_count} alerts appended this run.")
    finally:
        consumer.close()