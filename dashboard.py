#!/usr/bin/env python3
"""
仮想通貨ペーパートレード ダッシュボード
Streamlit + TradingView + リアルタイム更新
"""

import streamlit as st
import pandas as pd
import plotly.graph_objects as go
from plotly.subplots import make_subplots
import requests
from datetime import datetime, timedelta, timezone
import os
import json

# 日本時間 (JST = UTC+9)
JST = timezone(timedelta(hours=9))

# ============================
# ページ設定
# ============================
st.set_page_config(
    page_title="BTC ペーパートレード",
    page_icon="📈",
    layout="wide",
    initial_sidebar_state="expanded"
)

# ============================
# 設定
# ============================
SYMBOLS = {
    "BTCUSDT": {"name": "Bitcoin", "icon": "₿"},
    "ETHUSDT": {"name": "Ethereum", "icon": "Ξ"},
    "SOLUSDT": {"name": "Solana", "icon": "◎"},
    "XRPUSDT": {"name": "XRP", "icon": "✕"},
}

USD_JPY_RATE = 150

# 戦略設定（paper_trade_sim.pyと同じ）
STRATEGIES = {
    "SMAクロス（高速版）": {
        "description": "短期SMAが長期SMAを上抜けで買い、下抜けで売り",
        "params": {"短期SMA": 5, "長期SMA": 15, "時間足": "1分", "チェック間隔": "15秒"},
        "buy_condition": "SMA5 > SMA15 （ゴールデンクロス）",
        "sell_condition": "SMA5 < SMA15 （デッドクロス）",
        "status": "🟢 稼働中",
    }
}

# ============================
# データ取得関数
# ============================
@st.cache_data(ttl=60)
def get_current_prices():
    """全通貨の現在価格を取得"""
    url = "https://api.binance.com/api/v3/ticker/24hr"
    try:
        response = requests.get(url, timeout=10)
        data = response.json()
        prices = {}
        for item in data:
            if item["symbol"] in SYMBOLS:
                prices[item["symbol"]] = {
                    "price": float(item["lastPrice"]),
                    "change_24h": float(item["priceChangePercent"]),
                    "high_24h": float(item["highPrice"]),
                    "low_24h": float(item["lowPrice"]),
                    "volume": float(item["volume"]),
                }
        return prices
    except Exception as e:
        st.error(f"価格取得エラー: {e}")
        return {}


@st.cache_data(ttl=60)
def get_klines(symbol: str, interval: str = "1h", limit: int = 100):
    """ローソク足データを取得"""
    url = f"https://api.binance.com/api/v3/klines?symbol={symbol}&interval={interval}&limit={limit}"
    try:
        response = requests.get(url, timeout=10)
        data = response.json()
        df = pd.DataFrame(data, columns=[
            "open_time", "open", "high", "low", "close", "volume",
            "close_time", "quote_volume", "trades", "taker_buy_base",
            "taker_buy_quote", "ignore"
        ])
        df["open_time"] = pd.to_datetime(df["open_time"], unit="ms") + timedelta(hours=9)  # UTC→JST
        df["close"] = df["close"].astype(float)
        df["open"] = df["open"].astype(float)
        df["high"] = df["high"].astype(float)
        df["low"] = df["low"].astype(float)
        df["volume"] = df["volume"].astype(float)
        return df
    except Exception as e:
        st.error(f"データ取得エラー: {e}")
        return None


def calculate_sma(prices, window):
    """SMA計算"""
    return prices.rolling(window=window).mean()


def load_trade_log():
    """取引ログを読み込み"""
    log_file = "trade_log.csv"
    if os.path.exists(log_file):
        df = pd.read_csv(log_file)
        return df
    return pd.DataFrame()


def load_equity_log():
    """資産推移ログを読み込み"""
    equity_file = "equity_log.csv"
    if os.path.exists(equity_file):
        df = pd.read_csv(equity_file)
        df["timestamp"] = pd.to_datetime(df["timestamp"])
        return df
    return pd.DataFrame()


# ============================
# メイン
# ============================
def main():
    # ヘッダー
    st.title("📈 仮想通貨ペーパートレード ダッシュボード")
    st.caption(f"最終更新: {datetime.now().strftime('%Y-%m-%d %H:%M:%S')} JST | 自動更新: 60秒")

    # 自動更新ボタン
    col_refresh, col_auto = st.columns([1, 5])
    with col_refresh:
        if st.button("🔄 更新"):
            st.cache_data.clear()
            st.rerun()

    st.divider()

    # ============================
    # 1. 戦略一覧
    # ============================
    st.header("1️⃣ 戦略一覧")

    for name, strategy in STRATEGIES.items():
        with st.expander(f"{strategy['status']} **{name}**", expanded=True):
            col1, col2 = st.columns(2)
            with col1:
                st.markdown(f"**説明:** {strategy['description']}")
                st.markdown("**パラメータ:**")
                for k, v in strategy["params"].items():
                    st.markdown(f"- {k}: `{v}`")
            with col2:
                st.markdown(f"🟢 **買い条件:** {strategy['buy_condition']}")
                st.markdown(f"🔴 **売り条件:** {strategy['sell_condition']}")

    st.divider()

    # ============================
    # 2. クリプト値動き
    # ============================
    st.header("2️⃣ クリプト値動き")

    # 期間選択
    timeframe = st.selectbox(
        "表示期間",
        options=["1m (1分足)", "5m (5分足)", "15m (15分足)", "1h (1時間足)", "4h (4時間足)", "1d (日足)"],
        index=0  # デフォルト: 1分足（ボットと同じ）
    )
    interval_map = {"1m (1分足)": "1m", "5m (5分足)": "5m", "15m (15分足)": "15m", "1h (1時間足)": "1h", "4h (4時間足)": "4h", "1d (日足)": "1d"}
    interval = interval_map[timeframe]

    # 現在価格取得
    prices = get_current_prices()

    # 価格カード
    cols = st.columns(len(SYMBOLS))
    for i, (symbol, info) in enumerate(SYMBOLS.items()):
        with cols[i]:
            if symbol in prices:
                p = prices[symbol]
                change_color = "green" if p["change_24h"] >= 0 else "red"
                arrow = "↑" if p["change_24h"] >= 0 else "↓"

                st.metric(
                    label=f"{info['icon']} {info['name']}",
                    value=f"¥{p['price'] * USD_JPY_RATE:,.0f}",
                    delta=f"{p['change_24h']:+.2f}% (24h)"
                )
                st.caption(f"${p['price']:,.2f}")

                # 24h高値安値バー
                range_24h = p["high_24h"] - p["low_24h"]
                if range_24h > 0:
                    position = (p["price"] - p["low_24h"]) / range_24h
                    st.progress(position)
                    st.caption(f"安値 ${p['low_24h']:,.0f} ← → 高値 ${p['high_24h']:,.0f}")

    # チャート表示
    st.subheader("📊 価格チャート")

    selected_symbol = st.selectbox("通貨を選択", list(SYMBOLS.keys()), format_func=lambda x: f"{SYMBOLS[x]['name']} ({x})")

    df = get_klines(selected_symbol, interval, 100)

    if df is not None and len(df) > 0:
        # SMA計算
        df["SMA5"] = calculate_sma(df["close"], 5)
        df["SMA15"] = calculate_sma(df["close"], 15)

        # Plotlyチャート
        fig = make_subplots(
            rows=2, cols=1,
            shared_xaxes=True,
            vertical_spacing=0.1,
            row_heights=[0.7, 0.3],
            subplot_titles=(f"{SYMBOLS[selected_symbol]['name']} 価格 (JST)", "出来高")
        )

        # ローソク足
        fig.add_trace(
            go.Candlestick(
                x=df["open_time"],
                open=df["open"],
                high=df["high"],
                low=df["low"],
                close=df["close"],
                name="価格"
            ),
            row=1, col=1
        )

        # SMA
        fig.add_trace(
            go.Scatter(x=df["open_time"], y=df["SMA5"], name="SMA5", line=dict(color="orange", width=1)),
            row=1, col=1
        )
        fig.add_trace(
            go.Scatter(x=df["open_time"], y=df["SMA15"], name="SMA15", line=dict(color="blue", width=1)),
            row=1, col=1
        )

        # 出来高
        colors = ["green" if df["close"].iloc[i] >= df["open"].iloc[i] else "red" for i in range(len(df))]
        fig.add_trace(
            go.Bar(x=df["open_time"], y=df["volume"], name="出来高", marker_color=colors),
            row=2, col=1
        )

        fig.update_layout(
            height=600,
            xaxis_rangeslider_visible=False,
            template="plotly_white"
        )

        st.plotly_chart(fig, use_container_width=True)

        # 現在のシグナル判定
        if len(df) >= 15:
            current_sma5 = df["SMA5"].iloc[-1]
            current_sma15 = df["SMA15"].iloc[-1]
            prev_sma5 = df["SMA5"].iloc[-2]
            prev_sma15 = df["SMA15"].iloc[-2]

            if prev_sma5 <= prev_sma15 and current_sma5 > current_sma15:
                st.success("🟢 **ゴールデンクロス発生！** → 買いシグナル")
            elif prev_sma5 >= prev_sma15 and current_sma5 < current_sma15:
                st.error("🔴 **デッドクロス発生！** → 売りシグナル")
            elif current_sma5 > current_sma15:
                st.info(f"📈 上昇トレンド中 (SMA5: ${current_sma5:,.0f} > SMA15: ${current_sma15:,.0f})")
            else:
                st.warning(f"📉 下降トレンド中 (SMA5: ${current_sma5:,.0f} < SMA15: ${current_sma15:,.0f})")

    st.divider()

    # ============================
    # 3. 取引ログ
    # ============================
    st.header("3️⃣ 取引ログ")

    trade_log = load_trade_log()

    if not trade_log.empty:
        # 条件カラムを追加
        trade_log["取引理由"] = trade_log["type"].apply(
            lambda x: "SMA5 > SMA15（ゴールデンクロス）" if x == "BUY" else "SMA5 < SMA15（デッドクロス）"
        )

        # 表示用に整形
        display_df = trade_log[["timestamp", "type", "price", "amount", "value_jpy", "pnl_jpy", "取引理由"]].copy()
        display_df.columns = ["日時", "売買", "価格(USD)", "数量(BTC)", "取引額(円)", "損益(円)", "取引理由"]

        # 色付け
        def highlight_trade(row):
            if row["売買"] == "BUY":
                return ["background-color: #d4edda"] * len(row)
            else:
                color = "#d4edda" if row["損益(円)"] > 0 else "#f8d7da"
                return [f"background-color: {color}"] * len(row)

        st.dataframe(
            display_df.style.apply(highlight_trade, axis=1),
            use_container_width=True,
            hide_index=True
        )

        # CSV出力
        csv = trade_log.to_csv(index=False).encode('utf-8')
        st.download_button("📥 CSVダウンロード", csv, "trade_log.csv", "text/csv")
    else:
        st.info("📝 まだ取引がありません。ボットを起動すると取引ログがここに表示されます。")

    st.divider()

    # ============================
    # 4. 損益サマリー
    # ============================
    st.header("4️⃣ 損益サマリー")

    equity_log = load_equity_log()

    col1, col2, col3, col4 = st.columns(4)

    INITIAL_CAPITAL = 100000  # 初期資金（円）

    if not equity_log.empty:
        latest = equity_log.iloc[-1]
        current_equity = latest["equity_jpy"]
        total_pnl = current_equity - INITIAL_CAPITAL
        return_pct = (current_equity / INITIAL_CAPITAL - 1) * 100

        # 取引統計
        if not trade_log.empty:
            sell_trades = trade_log[trade_log["type"] == "SELL"]
            wins = len(sell_trades[sell_trades["pnl_jpy"] > 0])
            losses = len(sell_trades[sell_trades["pnl_jpy"] <= 0])
            win_rate = (wins / len(sell_trades) * 100) if len(sell_trades) > 0 else 0
        else:
            wins, losses, win_rate = 0, 0, 0

        with col1:
            st.metric("💰 初期資金", f"¥{INITIAL_CAPITAL:,}")
        with col2:
            st.metric("💎 現在資産", f"¥{current_equity:,.0f}", f"{total_pnl:+,.0f}円")
        with col3:
            st.metric("📈 リターン", f"{return_pct:+.2f}%")
        with col4:
            st.metric("🎯 勝率", f"{win_rate:.1f}%", f"{wins}勝 {losses}敗")

        # 資産推移グラフ
        st.subheader("📈 資産推移")

        fig_equity = go.Figure()
        fig_equity.add_trace(
            go.Scatter(
                x=equity_log["timestamp"],
                y=equity_log["equity_jpy"],
                mode="lines",
                name="総資産",
                fill="tozeroy",
                line=dict(color="blue", width=2)
            )
        )
        fig_equity.add_hline(y=INITIAL_CAPITAL, line_dash="dash", line_color="gray", annotation_text="初期資金")
        fig_equity.update_layout(
            height=300,
            template="plotly_white",
            yaxis_title="資産（円）"
        )
        st.plotly_chart(fig_equity, use_container_width=True)

        # 各取引の損益
        if not trade_log.empty and "pnl_jpy" in trade_log.columns:
            sell_trades = trade_log[trade_log["type"] == "SELL"].copy()
            if not sell_trades.empty:
                st.subheader("📊 各取引の損益")

                fig_pnl = go.Figure()
                colors = ["green" if x > 0 else "red" for x in sell_trades["pnl_jpy"]]
                fig_pnl.add_trace(
                    go.Bar(
                        x=list(range(1, len(sell_trades) + 1)),
                        y=sell_trades["pnl_jpy"],
                        marker_color=colors,
                        text=[f"¥{x:+,.0f}" for x in sell_trades["pnl_jpy"]],
                        textposition="outside"
                    )
                )
                fig_pnl.update_layout(
                    height=300,
                    template="plotly_white",
                    xaxis_title="取引番号",
                    yaxis_title="損益（円）"
                )
                st.plotly_chart(fig_pnl, use_container_width=True)
    else:
        with col1:
            st.metric("💰 初期資金", f"¥{INITIAL_CAPITAL:,}")
        with col2:
            st.metric("💎 現在資産", "—")
        with col3:
            st.metric("📈 リターン", "—")
        with col4:
            st.metric("🎯 勝率", "—")

        st.info("📊 ボットを起動すると資産推移がここに表示されます。")

    st.divider()

    # ============================
    # 5. 基本情報
    # ============================
    st.header("5️⃣ 基本情報")

    col1, col2 = st.columns(2)

    with col1:
        st.subheader("💵 資金状況")
        if not equity_log.empty:
            latest = equity_log.iloc[-1]
            st.markdown(f"""
            | 項目 | 金額 |
            |------|------|
            | 初期資金 | ¥{INITIAL_CAPITAL:,} |
            | 現在資産 | ¥{latest['equity_jpy']:,.0f} |
            | USD換算 | ${latest['equity_usd']:,.2f} |
            | 待機資金 | — (ボット稼働時に表示) |
            """)
        else:
            st.markdown(f"""
            | 項目 | 金額 |
            |------|------|
            | 初期資金 | ¥{INITIAL_CAPITAL:,} |
            | 現在資産 | — |
            | 待機資金 | — |
            """)

    with col2:
        st.subheader("⚙️ ボット設定")
        st.markdown(f"""
        | 項目 | 設定値 |
        |------|--------|
        | 通貨ペア | BTCUSDT |
        | 時間足 | 1分足 |
        | 短期SMA | 5 |
        | 長期SMA | 15 |
        | 資金使用率 | 95% |
        | チェック間隔 | 15秒 |
        | USD/JPYレート | {USD_JPY_RATE} |
        """)

    # ============================
    # サイドバー
    # ============================
    with st.sidebar:
        st.header("🚀 クイックアクション")

        st.markdown("### ボット操作")
        st.code("python paper_trade_sim.py", language="bash")
        st.caption("↑ 別ターミナルで実行してください")

        st.markdown("---")

        st.markdown("### 📁 ファイル")
        st.markdown("""
        - `paper_trade_sim.py` - ボット本体
        - `trade_log.csv` - 取引履歴
        - `equity_log.csv` - 資産推移
        - `dashboard.py` - このダッシュボード
        """)

        st.markdown("---")

        st.markdown("### ℹ️ ヘルプ")
        with st.expander("用語解説"):
            st.markdown("""
            - **SMA**: 単純移動平均
            - **ゴールデンクロス**: 短期SMAが長期SMAを上抜け（買いサイン）
            - **デッドクロス**: 短期SMAが長期SMAを下抜け（売りサイン）
            - **RSI**: 0-100の買われすぎ/売られすぎ指標
            """)


if __name__ == "__main__":
    main()
