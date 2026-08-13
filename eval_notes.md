# Evaluation Notes

## Automated Tests

The test suite (`evaluation/test_pipeline.py`) contains 16 tests covering four core pipeline components, specifically targeting edge cases identified in payload data.

| Component | Coverage Scope | Technical Rationale |
|---|---|---|
| **Parser** | Missing `MonitoredCall`, missing `OnwardCalls`, null `ExpectedArrivalTime` | 64% (346/536) of vehicles in sample responses lack `MonitoredCall` data; tests verify silent bypass without raising exceptions. |
| **Delay Calculation** | Accurate second computation, handling missing timestamps, zero-delay cases | Validates foundational system arithmetic. |
| **Alert Threshold** | Below minimum, within band, above maximum, boundary inclusivity (300s and 1800s) | Ensures boundary precision to prevent false positives or silent alert drops. |
| **AI Verification** | Valid explanations, plain-status fallback triggers, rejection of invented numbers, rejection of hallucinated routes | Validates the deterministic hallucination-prevention logic that controls the fallback template mechanism. |

*Run suite: `pytest evaluation/test_pipeline.py -v`*

## Data Coverage 
*(Measured against `data/sample_response.json`)*

*   **Usable Vehicles:** **35%** (190/536) contain the `MonitoredCall` data required for delay detection. Unassigned or out-of-service vehicles are successfully filtered by the parser.
*   **Predictive Routing:** **89%** (170/190) of usable vehicles include a predicted `ExpectedArrivalTime` for onward stops, enabling AI recommendations. The remaining 11% rely solely on scheduled `AimedArrivalTime`, which correctly triggers the baseline status fallback.

## AI Explanation Behavior

The AI explainer (`explainer.py`) generates recommendations grounded strictly in the alert's payload (route, vehicle, current stop, delay, next stop name, and minutes-until-arrival). Outputs undergo two deterministic validation checks before acceptance:

1.  **Numeric Fidelity:** Every number in the generated explanation must exactly match a numerical value present in the alert's source payload.
2.  **Entity Verification:** The explanation must reference at least one verified location entity (route name, current stop, or next stop).

Validation failures or API timeouts default to a static fallback template (`"{line} is running {X} min late at {stop}."`), guaranteeing an output for every alert.

**Live Testing Observations (Aug 9–12):**
*   **Acceptance Rate:** ~50% of alerts containing `next_stop` data passed strict validation to output an AI recommendation. 
*   **Rejection Analysis:** The primary cause for fallback was numeric rounding by the model (e.g., generating "2 minutes" instead of the exact payload value "2.1"), which triggered validation rejection.
*   **Output Integrity:** Zero hallucinated claims reached the final output. The validation layer successfully prioritized data accuracy over narrative output, treating minor deviations (like rounding) as critical failures.

## Known Limitations

*   **Time Tracking:** The 20-minute dashboard TTL (Time-To-Live) and deduplication logic use `alerted_at` (processing time) rather than `recorded_at` (event time). This ensures replay mode functions without time-sync anomalies.
*   **Static Replay:** Replay mode (`replay_producer.py`) loops a static 190-vehicle snapshot. It validates pipeline mechanics but does not simulate temporal changes (e.g., a delay increasing or resolving over time).
*   **Threshold Caps:** The alert threshold is capped at 30 minutes (1800s). Data analysis indicates delays exceeding this threshold could represent data artifacts (e.g., parked vehicles with active transponders) rather than actionable transit delays.