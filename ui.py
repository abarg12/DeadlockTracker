"""Filter controls and loading status shared by the stats pages."""

import datetime as dt
import math

import altair as alt
import pandas as pd
import streamlit as st
from db.queries import data_version, ingest_status, last_ingest_time, match_modes, newest_match_time, window_start

WINDOWS = {1: "Last day", 3: "Last 3 days", 7: "Last 7 days"}


def _load_progress(status: dict | None) -> float | None:
    """Share of the week loaded during a backfill (0 before it starts), or None when not loading."""
    if status is None:
        return 0.0
    done, total = status.get("backfill_done"), status.get("backfill_total")
    if pd.isna(total):
        # done without a total: a backfill is being prepared. Neither: loading only if no run has finished
        return 0.0 if not pd.isna(done) or pd.isna(status.get("last_run_at")) else None
    return None if done >= total else float(done) / float(total)


@st.fragment(run_every="10s")
def _loading_banner(version: int) -> None:
    """Reruns the page whenever the ingest commits new data; shows progress during a backfill."""
    if data_version() != version:
        st.rerun(scope="app")
    progress = _load_progress(ingest_status())
    if progress is not None:
        st.progress(progress, text=f"Loading the past week of matches: {int(progress * 100)}%. "
                                   "This page updates on its own as data arrives.")


def require_data() -> None:
    """Shows load progress while the first ingest runs, and stops the page until some matches exist."""
    # always poll: after time off, the page can load before the ingest has started a backfill
    _loading_banner(data_version())
    if newest_match_time() is None:
        st.info("The first matches will appear here within a minute or two.", icon=":material/hourglass_top:")
        st.stop()


def window_filter() -> dt.datetime:
    """Time window control (kept across pages); returns the window's start."""
    days = st.segmented_control(
        "Time window",
        list(WINDOWS),
        format_func=WINDOWS.get,
        default=7,
        required=True,
        key="window_days",
        persist_state="session",
    )
    return window_start(days)


def match_mode_filter() -> str:
    """Match mode control, kept across pages."""
    modes = match_modes()
    return st.segmented_control(
        "Match mode",
        modes,
        default="Ranked" if "Ranked" in modes else modes[0],
        required=True,
        key="match_mode",
        persist_state="session",
    )


def data_through_caption() -> None:
    newest = newest_match_time().astimezone(dt.timezone.utc)
    updated = last_ingest_time()
    note = f", updated {updated.astimezone(dt.timezone.utc):%b %d %H:%M} UTC" if updated else ", first load in progress"
    st.caption(f"Data through {newest:%b %d, %Y %H:%M} UTC{note}. New matches are added automatically.")


def win_rate_chart(df: pd.DataFrame, label: str, height: int | None = None) -> None:
    """Horizontal bars drawn out from 50%, on an axis zoomed to the data (at least 40-60%)."""
    # widen in 5-point steps past the default ±10 points so outliers still fit
    spread = max(0.10, math.ceil((df["win_rate"] - 0.5).abs().max() / 0.05) * 0.05)
    x = alt.X("win_rate:Q", title="Win rate", scale=alt.Scale(domain=[0.5 - spread, 0.5 + spread]),
              axis=alt.Axis(format=".0%"))
    bars = alt.Chart(df).mark_bar().encode(
        x=x,
        x2=alt.datum(0.5),
        y=alt.Y("name:N", title=None, sort=alt.EncodingSortField("win_rate", order="descending")),
        color=alt.condition(alt.datum.win_rate >= 0.5, alt.value("#3fa66b"), alt.value("#d9534f")),
        tooltip=[alt.Tooltip("name:N", title=label), alt.Tooltip("win_rate:Q", title="Win rate", format=".1%"),
                 alt.Tooltip("games:Q", title="Games", format=",")],
    )
    even = alt.Chart().mark_rule(strokeDash=[4, 4], opacity=0.6).encode(x=alt.datum(0.5))
    st.altair_chart(bars + even, height=height or "content")
