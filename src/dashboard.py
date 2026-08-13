"""
Streamlit dashboard for transit delay alerts.
Reads alerts.jsonl (produced by consumer.py) and shows delayed vehicles
on a map plus a sortable table.

Auto-refreshes on a timer so it stays live while consumer.py keeps
appending new alerts in the background — no manual browser refresh needed.

Run with: streamlit run dashboard.py
"""
import json
import pandas as pd
import streamlit as st
import pydeck as pdk

st.set_page_config(page_title="SF Transit Delay Monitor", layout="wide")

st.title("SF Transit Delay Monitor")
st.caption("Live delay alerts from 511.org SF Muni real-time feed")

REFRESH_INTERVAL_SECONDS = 15
ALERTS_PATH = "../data/alerts.jsonl"


@st.cache_data(ttl=REFRESH_INTERVAL_SECONDS)
def load_alerts(path: str = ALERTS_PATH) -> pd.DataFrame:
    rows = []
    with open(path) as f:
        for line in f:
            line = line.strip()
            if line:
                rows.append(json.loads(line))
    df = pd.DataFrame(rows)
    if df.empty:
        return df

    df["recorded_at"] = pd.to_datetime(df["recorded_at"]).dt.tz_convert("America/Los_Angeles")
    df["alerted_at"] = pd.to_datetime(df["alerted_at"])

    # Keep only the latest alert per vehicle, by when our pipeline saw it
    df = df.sort_values("alerted_at").drop_duplicates(subset="vehicle_ref", keep="last")

    # Drop alerts our pipeline hasn't reconfirmed recently — works for both
    # live mode (recorded_at is fresh) and replay mode (recorded_at is fixed
    # but alerted_at reflects real processing time)
    cutoff = pd.Timestamp.now(tz="UTC") - pd.Timedelta(minutes=20)
    df = df[df["alerted_at"] >= cutoff]

    return df


@st.fragment(run_every=f"{REFRESH_INTERVAL_SECONDS}s")
def render_dashboard():
    try:
        df = load_alerts()
    except FileNotFoundError:
        st.error("No alerts.jsonl found yet. Run consumer.py first to generate alerts.")
        return

    if df.empty:
        st.info("No delay alerts currently recorded.")
        return

    # --- Top-line metrics ---
    col1, col2, col3 = st.columns(3)
    col1.metric("Active Alerts", len(df))
    col2.metric("Avg Delay (min)", round(df["delay_minutes"].mean(), 1))
    col3.metric("Worst Delay (min)", round(df["delay_minutes"].max(), 1))

    st.divider()

    # --- Map (only if lat/lon columns are present) ---
    if {"latitude", "longitude"}.issubset(df.columns):
        map_df = df.dropna(subset=["latitude", "longitude"])
        if not map_df.empty:
            st.subheader("Delayed Vehicles Map")

            layer = pdk.Layer(
                "ScatterplotLayer",
                data=map_df,
                get_position="[longitude, latitude]",
                get_radius=120,
                get_fill_color="[255, 99 - delay_minutes, 0, 180]",
                pickable=True,
            )
            view_state = pdk.ViewState(
                latitude=map_df["latitude"].mean(),
                longitude=map_df["longitude"].mean(),
                zoom=12,
            )
            st.pydeck_chart(pdk.Deck(
                layers=[layer],
                initial_view_state=view_state,
                tooltip={"text": "{line_name}\n{delay_minutes} min late\n{current_stop_name}"},
            ))
        else:
            st.info("No coordinate data in current alerts — map will appear once lat/lon are included.")
    else:
        st.info("No coordinate data in alerts.jsonl yet — map will appear once lat/lon are included.")

    st.divider()

    # --- Table ---
    st.subheader("Current Alerts")
    display_cols = [c for c in [
        "line_name", "vehicle_ref", "current_stop_name", "delay_minutes", "recorded_at", "explanation"
    ] if c in df.columns]

    table_df = df[display_cols].sort_values("delay_minutes", ascending=False).copy()
    table_df["recorded_at"] = table_df["recorded_at"].dt.strftime("%-I:%M:%S %p")

    table_df = table_df.rename(columns={
        "line_name": "Route",
        "vehicle_ref": "Vehicle #",
        "current_stop_name": "Current Stop",
        "delay_minutes": "Delay (min)",
        "recorded_at": "Last Updated",
        "explanation": "Explanation",
    })

    st.subheader("Current Alerts")

    st.dataframe(
        table_df,
        use_container_width=True,
        hide_index=True,
        column_config={
            "Explanation": st.column_config.TextColumn(
                "Explanation",
                width="large",
            ),
        },
        row_height=60,
    )

    st.caption(f"Auto-refreshing every {REFRESH_INTERVAL_SECONDS}s")


render_dashboard()