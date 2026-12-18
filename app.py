import pandas as pd
import plotly.express as px
import streamlit as st
import yfinance as yf

st.set_page_config(page_title="Portfolio Tracker", layout="wide")
st.title("Portfolio Holdings Tracker")


# --- Data Loading & Price Fetching ---
@st.cache_data
def load_transactions(file_source) -> pd.DataFrame:
    df = pd.read_csv(file_source, parse_dates=["date"])
    df["ticker"] = df["ticker"].str.upper().str.strip()
    df["action"] = df["action"].str.upper().str.strip()
    df["fees"] = df["fees"].fillna(0.0)
    return df.sort_values("date")


@st.cache_data(ttl=300)  # Cache live prices for 5 minutes
def fetch_live_prices(tickers: list[str]) -> dict[str, float]:
    prices = {}
    if not tickers:
        return prices
    data = yf.download(tickers, period="5d", progress=False)["Close"]
    # yfinance returns a Series for a single ticker and a DataFrame for multiple
    if isinstance(data, pd.Series):
        prices[tickers[0]] = float(data.dropna().iloc[-1])
    else:
        for ticker in tickers:
            if ticker in data.columns and not data[ticker].dropna().empty:
                prices[ticker] = float(data[ticker].dropna().iloc[-1])
            else:
                prices[ticker] = 0.0
    return prices


def calculate_holdings(tx_df: pd.DataFrame) -> pd.DataFrame:
    """Computes open positions and weighted-average cost basis from transactions."""
    positions = {}
    for _, row in tx_df.iterrows():
        t = row["ticker"]
        qty = float(row["quantity"])
        price = float(row["price"])
        fees = float(row["fees"])

        if t not in positions:
            positions[t] = {"shares": 0.0, "cost_basis": 0.0}

        if row["action"] == "BUY":
            positions[t]["shares"] += qty
            positions[t]["cost_basis"] += (qty * price) + fees
        elif row["action"] == "SELL":
            if positions[t]["shares"] > 0:
                avg_cost = positions[t]["cost_basis"] / positions[t]["shares"]
                positions[t]["shares"] -= qty
                positions[t]["cost_basis"] -= qty * avg_cost

    rows = []
    for ticker, pos in positions.items():
        if pos["shares"] > 1e-6:  # Exclude fully closed positions
            rows.append(
                {
                    "Ticker": ticker,
                    "Shares": round(pos["shares"], 4),
                    "Cost Basis": pos["cost_basis"],
                    "Avg Cost": pos["cost_basis"] / pos["shares"],
                }
            )
    return pd.DataFrame(rows)


# --- Sidebar Controls ---
st.sidebar.header("Data Source")
uploaded_file = st.sidebar.file_uploader("Upload transactions CSV", type=["csv"])
if st.sidebar.button("🔄 Refresh Live Prices"):
    st.cache_data.clear()
    st.rerun()

data_source = uploaded_file if uploaded_file is not None else "transactions.csv"

try:
    tx_df = load_transactions(data_source)
except FileNotFoundError:
    st.error("No `transactions.csv` found. Upload a CSV in the sidebar to begin.")
    st.stop()

holdings = calculate_holdings(tx_df)

if holdings.empty:
    st.info("No open positions found in your transaction log.")
    st.stop()

# Fetch live prices and compute P&L
tickers = holdings["Ticker"].tolist()
with st.spinner("Fetching latest market prices..."):
    live_prices = fetch_live_prices(tickers)

holdings["Current Price"] = holdings["Ticker"].map(live_prices)
holdings["Market Value"] = holdings["Shares"] * holdings["Current Price"]
holdings["Unrealized P&L (₹)"] = holdings["Market Value"] - holdings["Cost Basis"]
holdings["Unrealized P&L (%)"] = (
    holdings["Unrealized P&L (₹)"] / holdings["Cost Basis"]
) * 100
holdings["Weight (%)"] = (
    holdings["Market Value"] / holdings["Market Value"].sum()
) * 100

# --- Top KPI Metrics ---
total_value = holdings["Market Value"].sum()
total_cost = holdings["Cost Basis"].sum()
total_pnl = total_value - total_cost
total_pnl_pct = (total_pnl / total_cost) * 100 if total_cost > 0 else 0.0

col1, col2, col3 = st.columns(3)
col1.metric("Total Market Value", f"₹{total_value:,.2f}")
col2.metric("Total Cost Basis", f"₹{total_cost:,.2f}")
col3.metric(
    "Total Unrealized P&L",
    f"₹{total_pnl:,.2f}",
    f"{total_pnl_pct:+.2f}%",
)

st.divider()

# --- Charts ---
chart_col1, chart_col2 = st.columns(2)

with chart_col1:
    st.subheader("Portfolio Allocation")
    fig_pie = px.pie(
        holdings,
        values="Market Value",
        names="Ticker",
        hole=0.45,
    )
    fig_pie.update_traces(textposition="inside", textinfo="percent+label")
    st.plotly_chart(fig_pie, use_container_width=True)

with chart_col2:
    st.subheader("Unrealized P&L (₹) by Holding")
    fig_bar = px.bar(
        holdings.sort_values("Unrealized P&L (₹)", ascending=True),
        x="Unrealized P&L (₹)",
        y="Ticker",
        orientation="h",
        color="Unrealized P&L (₹)",
        color_continuous_scale=["#d9534f", "#f0ad4e", "#5cb85c"],
    )
    st.plotly_chart(fig_bar, use_container_width=True)

# --- Holdings Table ---
st.subheader("Current Holdings")
st.dataframe(
    holdings.sort_values("Market Value", ascending=False).style.format(
        {
            "Shares": "{:,.4f}",
            "Avg Cost": "₹{:,.2f}",
            "Cost Basis": "₹{:,.2f}",
            "Current Price": "₹{:,.2f}",
            "Market Value": "₹{:,.2f}",
            "Unrealized P&L (₹)": lambda x: f"{'-' if x < 0 else '+'}₹{abs(x):,.2f}",

            "Unrealized P&L (%)": "{:+.2f}%",
            "Weight (%)": "{:.1f}%",
        }
    ),
    use_container_width=True,
    hide_index=True,
)

# --- Raw Transaction Log ---
with st.expander("View Transaction Log"):
    st.dataframe(tx_df, use_container_width=True, hide_index=True)