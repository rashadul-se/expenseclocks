import math
import os
import sqlite3
from datetime import date, datetime, timedelta
from zoneinfo import ZoneInfo

import pandas as pd
import streamlit as st

# ---------------------------------------------------------------- config
DAILY_EXPENSE = 150.00
START_DATE = date(2023, 9, 1)
END_DATE = date(2028, 12, 31)
TZ = ZoneInfo(os.getenv("APP_TZ", "UTC"))
DB_PATH = os.getenv("DB_PATH", "expenses.db")  # on Render: /data/expenses.db
SECONDS_PER_DAY = 86_400

st.set_page_config(page_title="Daily Expense Tracker", page_icon="💵", layout="wide")


# ---------------------------------------------------------------- database
def get_conn():
    os.makedirs(os.path.dirname(DB_PATH) or ".", exist_ok=True)
    conn = sqlite3.connect(DB_PATH, check_same_thread=False)
    conn.execute(
        """CREATE TABLE IF NOT EXISTS daily_expenses (
               day TEXT PRIMARY KEY,
               amount REAL NOT NULL
           )"""
    )
    return conn


def today_local() -> date:
    return datetime.now(TZ).date()


def backfill(conn) -> None:
    """Insert $150 for every missing day from START_DATE to today (capped at END_DATE)."""
    last = conn.execute("SELECT MAX(day) FROM daily_expenses").fetchone()[0]
    first_missing = START_DATE if last is None else date.fromisoformat(last) + timedelta(days=1)
    stop = min(today_local(), END_DATE)
    if first_missing > stop:
        return
    n_days = (stop - first_missing).days + 1
    rows = [((first_missing + timedelta(days=i)).isoformat(), DAILY_EXPENSE) for i in range(n_days)]
    conn.executemany("INSERT OR IGNORE INTO daily_expenses(day, amount) VALUES (?, ?)", rows)
    conn.commit()


def load_df(conn) -> pd.DataFrame:
    df = pd.read_sql_query("SELECT day, amount FROM daily_expenses ORDER BY day", conn)
    df["day"] = pd.to_datetime(df["day"])
    return df


def money(x: float) -> str:
    return f"${x:,.2f}"


conn = get_conn()
backfill(conn)
df = load_df(conn)

st.title("💵 Daily Expense Tracker")
st.caption(
    f"{money(DAILY_EXPENSE)} per day · {START_DATE:%b %d, %Y} → {END_DATE:%b %d, %Y} · timezone {TZ.key}"
)


# ---------------------------------------------------------------- analog clock
def polar(cx, cy, r, deg):
    """Point at angle `deg` (0 = top, clockwise)."""
    rad = math.radians(deg)
    return cx + r * math.sin(rad), cy - r * math.cos(rad)


def clock_svg(secs_today: float, spent: float, limit: float) -> str:
    """24-hour analog dial: midnight at top, noon at bottom.
    The outer ring fills with the day's expense; the full circle = the daily limit."""
    cx = cy = 180
    r_ring = 150
    circ = 2 * math.pi * r_ring
    frac = min(max(secs_today / SECONDS_PER_DAY, 0), 1)
    color = "#2e9e5b" if frac < 0.5 else "#e8a020" if frac < 0.85 else "#d64545"

    parts = [f'<svg viewBox="0 0 360 360" width="100%" style="max-width:380px" xmlns="http://www.w3.org/2000/svg">']
    # face + track + progress ring
    parts.append(f'<circle cx="{cx}" cy="{cy}" r="176" fill="#fafafa"/>')
    parts.append(f'<circle cx="{cx}" cy="{cy}" r="172" fill="none" stroke="currentColor" stroke-opacity=".25" stroke-width="2"/>')
    parts.append(f'<circle cx="{cx}" cy="{cy}" r="{r_ring}" fill="none" stroke="currentColor" stroke-opacity=".12" stroke-width="16"/>')
    parts.append(
        f'<circle cx="{cx}" cy="{cy}" r="{r_ring}" fill="none" stroke="{color}" stroke-width="16" '
        f'stroke-linecap="butt" stroke-dasharray="{frac * circ:.2f} {circ:.2f}" '
        f'transform="rotate(-90 {cx} {cy})"/>'
    )
    # ticks (every hour) and labels (every 3 hours, with the $ reached at that time)
    for h in range(24):
        deg = h * 15
        major = h % 3 == 0
        x1, y1 = polar(cx, cy, 130, deg)
        x2, y2 = polar(cx, cy, 120 if major else 124, deg)
        parts.append(
            f'<line x1="{x1:.1f}" y1="{y1:.1f}" x2="{x2:.1f}" y2="{y2:.1f}" '
            f'stroke="currentColor" stroke-width="{3 if major else 1.5}" stroke-opacity=".7"/>'
        )
        if major:
            lx, ly = polar(cx, cy, 104, deg)
            parts.append(
                f'<text x="{lx:.1f}" y="{ly - 2:.1f}" text-anchor="middle" font-size="12" '
                f'font-weight="600" fill="currentColor">{h:02d}:00</text>'
                f'<text x="{lx:.1f}" y="{ly + 11:.1f}" text-anchor="middle" font-size="10" '
                f'fill="currentColor" fill-opacity=".65">${limit * h / 24:,.0f}</text>'
            )
    # limit marker at the top (24:00 = daily limit reached)
    parts.append(f'<polygon points="{cx - 7},{cy - 176} {cx + 7},{cy - 176} {cx},{cy - 164}" fill="#d64545"/>')

    # hands: hour hand = day progress (24h dial), minute hand, second hand
    hands = [
        (frac * 360, 70, 5, "currentColor", 1),
        ((secs_today % 3600) / 3600 * 360, 100, 3, "currentColor", 1),
        ((secs_today % 60) / 60 * 360, 112, 1.5, "#d64545", 1),
    ]
    for deg, length, width, col, _ in hands:
        x, y = polar(cx, cy, length, deg)
        parts.append(
            f'<line x1="{cx}" y1="{cy}" x2="{x:.1f}" y2="{y:.1f}" stroke="{col}" '
            f'stroke-width="{width}" stroke-linecap="round"/>'
        )
    parts.append(f'<circle cx="{cx}" cy="{cy}" r="6" fill="{color}" stroke="currentColor" stroke-width="2"/>')

    # readout
    parts.append(
        f'<text x="{cx}" y="{cy + 48}" text-anchor="middle" font-size="22" font-weight="700" '
        f'fill="{color}">${spent:,.2f}</text>'
        f'<text x="{cx}" y="{cy + 64}" text-anchor="middle" font-size="11" fill="currentColor" '
        f'fill-opacity=".7">spent of ${limit:,.2f} limit</text>'
        f'<text x="{cx}" y="{cy + 80}" text-anchor="middle" font-size="11" fill="currentColor" '
        f'fill-opacity=".7">${max(limit - spent, 0):,.2f} left</text>'
    )
    parts.append("</svg>")
    return "".join(parts).replace("currentColor", "#222")


# ---------------------------------------------------------------- live clock (updates every second)
@st.fragment(run_every=1)
def live_clock():
    now = datetime.now(TZ)
    today = now.date()
    midnight = datetime.combine(today, datetime.min.time(), tzinfo=TZ)
    secs_today = (now - midnight).total_seconds()
    per_second = DAILY_EXPENSE / SECONDS_PER_DAY

    if today > END_DATE:
        completed_days = (END_DATE - START_DATE).days + 1
        accrued_today = 0.0
    elif today < START_DATE:
        completed_days, accrued_today = 0, 0.0
    else:
        completed_days = (today - START_DATE).days
        accrued_today = secs_today * per_second

    total_live = completed_days * DAILY_EXPENSE + accrued_today

    st.subheader(f"⏱ Live clock — {now:%Y-%m-%d %H:%M:%S}")
    left, right = st.columns([1, 1], vertical_alignment="center")
    with left:
        st.image(clock_svg(secs_today, accrued_today, DAILY_EXPENSE), width=380)
    with right:
        st.metric("Daily limit", money(DAILY_EXPENSE))
        st.metric("Expensed today", money(accrued_today), f"{accrued_today / DAILY_EXPENSE:.1%} of limit", delta_color="off")
        st.metric("Remaining today", money(max(DAILY_EXPENSE - accrued_today, 0)))
        st.metric("Per second / minute / hour",
                  f"${per_second:,.6f} / {money(per_second * 60)} / {money(per_second * 3600)}")
        st.metric("Total accrued since Sep 1, 2023 (to the second)", money(total_live))


live_clock()

# ---------------------------------------------------------------- summary
total_days = (END_DATE - START_DATE).days + 1
days_booked = len(df)
days_left = max((END_DATE - today_local()).days, 0)

st.divider()
a, b, c, d = st.columns(4)
a.metric("Days booked", f"{days_booked:,}")
b.metric("Booked total", money(df["amount"].sum()))
c.metric("Days left until Dec 31, 2028", f"{days_left:,}")
d.metric("Projected total at end", money(total_days * DAILY_EXPENSE))

# ---------------------------------------------------------------- monthly / quarterly / annual
def summarize(freq: str) -> pd.DataFrame:
    out = df.groupby(df["day"].dt.to_period(freq))["amount"].agg(total="sum", days="count")
    out["cumulative"] = out["total"].cumsum()
    out.index = out.index.astype(str)
    out.index.name = "period"
    return out


tab_m, tab_q, tab_y = st.tabs(["📅 Monthly", "📆 Quarterly", "🗓 Annual"])
for tab, freq in ((tab_m, "M"), (tab_q, "Q"), (tab_y, "Y")):
    with tab:
        s = summarize(freq)
        st.bar_chart(s["total"])
        st.dataframe(
            s.style.format({"total": "${:,.2f}", "cumulative": "${:,.2f}"}),
            use_container_width=True,
        )

with st.expander("Daily records", expanded=True):
    rec = pd.DataFrame(
        {
            "Day": df["day"].dt.day_name(),
            "Date": df["day"].dt.strftime("%Y-%m-%d"),
            "Week No": df["day"].dt.isocalendar().week.astype(int),
            "Month": df["day"].dt.month_name(),
            "Year": df["day"].dt.year,
            "Amount": df["amount"],
        }
    ).iloc[::-1]  # newest first
    st.dataframe(
        rec.style.format({"Amount": "${:,.2f}", "Year": "{:d}"}),
        use_container_width=True,
        hide_index=True,
    )
