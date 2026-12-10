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
    c1, c2, c3, c4 = st.columns(4)
    c1.metric("Per second", f"${per_second:,.6f}")
    c2.metric("Per minute", money(per_second * 60))
    c3.metric("Per hour", money(per_second * 3600))
    c4.metric("Accrued today", money(accrued_today))
    st.metric("Total accrued since Sep 1, 2023 (to the second)", money(total_live))
    st.progress(min(secs_today / SECONDS_PER_DAY, 1.0), text=f"Today: {secs_today / SECONDS_PER_DAY:.2%} of the day")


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

with st.expander("Raw daily records"):
    st.dataframe(df.sort_values("day", ascending=False), use_container_width=True, hide_index=True)
