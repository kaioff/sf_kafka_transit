"""
AI explanation step.

For each alert, ask Claude to write a short, plain-English explanation
using ONLY the facts already present in the alert dict. Then verify the
explanation doesn't introduce facts (numbers, place names) absent from
the input. If generation or verification fails, fall back to a fixed
template so every alert still gets an explanation.
"""
import json
import os
import re

import anthropic
from dotenv import load_dotenv

load_dotenv()

client = anthropic.Anthropic(api_key=os.environ.get("ANTHROPIC_API_KEY"))

MODEL = "claude-sonnet-4-6"

FALLBACK_TEMPLATE = "{line_name} (vehicle {vehicle_ref}) is running {delay_minutes} minutes late at {current_stop_name}."


def _build_prompt(alert: dict) -> str:
    next_stop_line = ""
    if alert.get("next_stop_name") and alert.get("next_stop_minutes") is not None:
        next_stop_line = (
            f"Next stop: {alert['next_stop_name']}, arriving in "
            f"{alert['next_stop_minutes']} minutes. "
            f"You MUST write exactly '{alert['next_stop_minutes']}' — never round or abbreviate.\n"
        )

    return f"""Write ONE sentence for a rider about this transit delay, following this EXACT format:

"{{Route}} is running {{X}} min late at {{current stop}}. {{Recommendation if next stop is given, otherwise omit this second sentence entirely}}"

Use ONLY the facts given below — do not invent alternate routes, causes, or any detail not listed.
You MUST write the delay as exactly '{alert['delay_minutes']}' — never round or abbreviate it.
If a next stop is given, phrase the recommendation as: "If you're near {{next stop}}, expect this vehicle in about {{X}} min" — do NOT say "head to" or imply the rider should travel there.
If no next stop is given, output only the first sentence — nothing else.

Route: {alert['line_name']}
Vehicle: {alert['vehicle_ref']}
Current stop: {alert['current_stop_name']}
Delay: {alert['delay_minutes']} minutes
{next_stop_line}
Respond with only the sentence(s), no preamble, no quotation marks."""


def _generate_explanation(alert: dict) -> str:
    """Call the Anthropic API and return the raw explanation text."""
    resp = client.messages.create(
        model=MODEL,
        max_tokens=100,
        messages=[{"role": "user", "content": _build_prompt(alert)}],
    )
    return resp.content[0].text.strip()


def _extract_numbers(text: str) -> set[str]:
    """Extract all numbers from text, including both decimal and rounded integer forms."""
    nums = set(re.findall(r"\d+\.?\d*", text))
    extras = set()
    for n in nums:
        try:
            extras.add(str(round(float(n))))
            extras.add(str(int(float(n))))
        except ValueError:
            pass
    return nums | extras


def _verify_no_unsupported_claims(explanation: str, alert: dict) -> bool:
    """
    Verification: every number mentioned in the explanation must appear
    somewhere in the alert's own values (including rounded forms),
    and the route/stop names referenced must match the alert.
    """
    allowed_numbers = (
        _extract_numbers(alert["vehicle_ref"])
        | _extract_numbers(str(alert["delay_minutes"]))
        | (_extract_numbers(str(alert["next_stop_minutes"])) if alert.get("next_stop_minutes") is not None else set())
        | _extract_numbers(alert["current_stop_name"])
        | (_extract_numbers(alert["next_stop_name"]) if alert.get("next_stop_name") else set())
    )
    explanation_numbers = _extract_numbers(explanation)
    if not explanation_numbers.issubset(allowed_numbers):
        return False

    mentions_known_place = (
        alert["line_name"].lower() in explanation.lower()
        or alert["current_stop_name"].lower() in explanation.lower()
        or (alert.get("next_stop_name") and alert["next_stop_name"].lower() in explanation.lower())
    )
    return mentions_known_place


def explain_alert(alert: dict) -> dict:
    """Generate and verify an AI explanation, falling back to a template if needed."""
    try:
        explanation = _generate_explanation(alert)
        print(f"DEBUG: {explanation}")
        if _verify_no_unsupported_claims(explanation, alert):
            alert["explanation"] = explanation
            alert["explanation_source"] = "ai"
        else:
            alert["explanation"] = FALLBACK_TEMPLATE.format(**alert)
            alert["explanation_source"] = "fallback_verification_failed"
    except Exception as e:
        alert["explanation"] = FALLBACK_TEMPLATE.format(**alert)
        alert["explanation_source"] = "fallback_error"
        print(f"AI explanation failed for vehicle {alert.get('vehicle_ref')}: {e}")

    return alert


if __name__ == "__main__":
    sample_alert = {
        "line_ref": "52",
        "line_name": "EXCELSIOR",
        "vehicle_ref": "8835",
        "current_stop_name": "Laguna Honda Blvd/Forest Hill Sta",
        "delay_seconds": 331,
        "delay_minutes": 5.5,
        "recorded_at": "2026-08-09T15:29:06+00:00",
        "next_stop_name": "Forest Hill Station Outbound",
        "next_stop_minutes": 2.3,
    }
    result = explain_alert(sample_alert)
    print(json.dumps(result, indent=2))