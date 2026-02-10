#!/usr/bin/env python3
"""
BTC ペーパートレードボット
- Binance公開APIでリアルタイム価格取得
- 移動平均クロス戦略（SMA）
- 口座不要・ローカル実行
"""

import requests
import pandas as pd
import time
import csv
import json
import os
import signal
import sys
from datetime import datetime
from typing import Optional, Dict, List, Tuple

# ============================
# 設定（ここで調整可能）
# ============================
SYMBOL = "BTCUSDT"
INITIAL_CAPITAL = 100000     # 初期資金（円）
USD_JPY_RATE = 150           # USD/JPYレート
SHORT_WINDOW = 5             # 短期SMA期間 ← 20→5 に短縮（超敏感）
LONG_WINDOW = 15             # 長期SMA期間 ← 50→15 に短縮
TIMEFRAME = "1m"             # 時間足（1m, 5m, 15m, 1h など）
TRADE_RATIO = 0.95           # 資金の使用率
CHECK_INTERVAL = 15          # チェック間隔（秒）← 30→15秒に短縮
LOG_FILE = "trade_log.csv"   # 取引ログファイル
EQUITY_FILE = "equity_log.csv"  # 資産推移ログ

# RSI設定（参考値として表示）
RSI_PERIOD = 14

# ============================
# グローバル変数
# ============================
running = True
portfolio = {
    "cash_usd": INITIAL_CAPITAL / USD_JPY_RATE,  # USD建て現金
    "btc_amount": 0.0,          # 保有BTC数量
    "entry_price": 0.0,         # エントリー価格
    "position": "none",         # none, long
    "trades": [],               # 取引履歴
    "equity_history": [],       # 資産推移
}


def signal_handler(sig, frame):
    """Ctrl+C で停止"""
    global running
    print("\n\n🛑 停止シグナルを受信しました...")
    running = False


signal.signal(signal.SIGINT, signal_handler)


# ============================
# API関連
# ============================
def get_current_price(symbol: str = SYMBOL) -> Optional[float]:
    """現在価格を取得（Binance API）"""
    url = f"https://api.binance.com/api/v3/ticker/price?symbol={symbol}"
    try:
        response = requests.get(url, timeout=10)
        response.raise_for_status()
        data = response.json()
        return float(data["price"])
    except requests.exceptions.RequestException as e:
        print(f"⚠️  価格取得エラー (Binance): {e}")
        # フォールバック: CoinGecko
        return get_price_coingecko()
    except (KeyError, ValueError) as e:
        print(f"⚠️  データパースエラー: {e}")
        return None


def get_price_coingecko() -> Optional[float]:
    """フォールバック: CoinGecko APIで価格取得"""
    url = "https://api.coingecko.com/api/v3/simple/price?ids=bitcoin&vs_currencies=usd"
    try:
        response = requests.get(url, timeout=10)
        response.raise_for_status()
        data = response.json()
        return float(data["bitcoin"]["usd"])
    except Exception as e:
        print(f"⚠️  CoinGecko APIエラー: {e}")
        return None


def get_klines(symbol: str = SYMBOL, interval: str = TIMEFRAME, limit: int = 100) -> Optional[pd.DataFrame]:
    """ローソク足データを取得（Binance API）"""
    url = f"https://api.binance.com/api/v3/klines?symbol={symbol}&interval={interval}&limit={limit}"
    try:
        response = requests.get(url, timeout=10)
        response.raise_for_status()
        data = response.json()

        df = pd.DataFrame(data, columns=[
            "open_time", "open", "high", "low", "close", "volume",
            "close_time", "quote_volume", "trades", "taker_buy_base",
            "taker_buy_quote", "ignore"
        ])

        # 数値型に変換
        df["close"] = df["close"].astype(float)
        df["high"] = df["high"].astype(float)
        df["low"] = df["low"].astype(float)
        df["open"] = df["open"].astype(float)
        df["open_time"] = pd.to_datetime(df["open_time"], unit="ms")

        return df
    except requests.exceptions.RequestException as e:
        print(f"⚠️  ローソク足取得エラー: {e}")
        return None
    except Exception as e:
        print(f"⚠️  データ処理エラー: {e}")
        return None


# ============================
# テクニカル指標
# ============================
def calculate_sma(prices: pd.Series, window: int) -> pd.Series:
    """単純移動平均を計算"""
    return prices.rolling(window=window).mean()


def calculate_rsi(prices: pd.Series, period: int = RSI_PERIOD) -> float:
    """RSI（相対力指数）を計算"""
    if len(prices) < period + 1:
        return 50.0  # データ不足時はニュートラル

    delta = prices.diff()
    gain = (delta.where(delta > 0, 0)).rolling(window=period).mean()
    loss = (-delta.where(delta < 0, 0)).rolling(window=period).mean()

    rs = gain / loss
    rsi = 100 - (100 / (1 + rs))

    return rsi.iloc[-1] if not pd.isna(rsi.iloc[-1]) else 50.0


def get_signal(df: pd.DataFrame) -> Tuple[str, float, float]:
    """
    SMAクロスでシグナルを判定
    Returns: (signal, short_sma, long_sma)
    """
    if df is None or len(df) < LONG_WINDOW:
        return "wait", 0, 0

    closes = df["close"]
    short_sma = calculate_sma(closes, SHORT_WINDOW)
    long_sma = calculate_sma(closes, LONG_WINDOW)

    current_short = short_sma.iloc[-1]
    current_long = long_sma.iloc[-1]
    prev_short = short_sma.iloc[-2]
    prev_long = long_sma.iloc[-2]

    # クロス判定
    if prev_short <= prev_long and current_short > current_long:
        return "buy", current_short, current_long  # ゴールデンクロス
    elif prev_short >= prev_long and current_short < current_long:
        return "sell", current_short, current_long  # デッドクロス
    else:
        return "hold", current_short, current_long


# ============================
# 取引ロジック
# ============================
def execute_buy(price: float) -> bool:
    """買い注文を実行（シミュレーション）"""
    global portfolio

    if portfolio["position"] != "none":
        return False

    # 資金の95%でBTCを購入
    available_usd = portfolio["cash_usd"] * TRADE_RATIO
    btc_amount = available_usd / price

    portfolio["cash_usd"] -= available_usd
    portfolio["btc_amount"] = btc_amount
    portfolio["entry_price"] = price
    portfolio["position"] = "long"

    # 取引記録
    trade = {
        "timestamp": datetime.now().isoformat(),
        "type": "BUY",
        "price": price,
        "amount": btc_amount,
        "value_usd": available_usd,
        "value_jpy": available_usd * USD_JPY_RATE,
        "pnl_usd": 0,
        "pnl_jpy": 0,
    }
    portfolio["trades"].append(trade)
    save_trade_log(trade)

    return True


def execute_sell(price: float) -> Tuple[bool, float, float]:
    """売り注文を実行（シミュレーション）"""
    global portfolio

    if portfolio["position"] != "long":
        return False, 0, 0

    # 全量売却
    btc_amount = portfolio["btc_amount"]
    sale_value = btc_amount * price
    entry_value = btc_amount * portfolio["entry_price"]
    pnl_usd = sale_value - entry_value
    pnl_jpy = pnl_usd * USD_JPY_RATE

    portfolio["cash_usd"] += sale_value
    portfolio["btc_amount"] = 0
    portfolio["entry_price"] = 0
    portfolio["position"] = "none"

    # 取引記録
    trade = {
        "timestamp": datetime.now().isoformat(),
        "type": "SELL",
        "price": price,
        "amount": btc_amount,
        "value_usd": sale_value,
        "value_jpy": sale_value * USD_JPY_RATE,
        "pnl_usd": pnl_usd,
        "pnl_jpy": pnl_jpy,
    }
    portfolio["trades"].append(trade)
    save_trade_log(trade)

    return True, pnl_usd, pnl_jpy


def calculate_total_equity(current_price: float) -> Tuple[float, float]:
    """総資産を計算（USD, JPY）"""
    btc_value = portfolio["btc_amount"] * current_price
    total_usd = portfolio["cash_usd"] + btc_value
    total_jpy = total_usd * USD_JPY_RATE
    return total_usd, total_jpy


def calculate_unrealized_pnl(current_price: float) -> Tuple[float, float]:
    """含み損益を計算"""
    if portfolio["position"] != "long":
        return 0, 0

    current_value = portfolio["btc_amount"] * current_price
    entry_value = portfolio["btc_amount"] * portfolio["entry_price"]
    pnl_usd = current_value - entry_value
    pnl_jpy = pnl_usd * USD_JPY_RATE
    return pnl_usd, pnl_jpy


# ============================
# ログ・記録
# ============================
def save_trade_log(trade: dict):
    """取引をCSVに保存"""
    file_exists = os.path.exists(LOG_FILE)

    with open(LOG_FILE, "a", newline="", encoding="utf-8") as f:
        writer = csv.DictWriter(f, fieldnames=trade.keys())
        if not file_exists:
            writer.writeheader()
        writer.writerow(trade)


def save_equity_log(timestamp: str, equity_usd: float, equity_jpy: float, price: float):
    """資産推移をCSVに保存"""
    file_exists = os.path.exists(EQUITY_FILE)

    with open(EQUITY_FILE, "a", newline="", encoding="utf-8") as f:
        writer = csv.writer(f)
        if not file_exists:
            writer.writerow(["timestamp", "equity_usd", "equity_jpy", "btc_price"])
        writer.writerow([timestamp, equity_usd, equity_jpy, price])

    portfolio["equity_history"].append({
        "timestamp": timestamp,
        "equity_usd": equity_usd,
        "equity_jpy": equity_jpy,
        "price": price,
    })


# ============================
# 表示
# ============================
def clear_screen():
    """画面クリア"""
    os.system("cls" if os.name == "nt" else "clear")


def display_status(price: float, short_sma: float, long_sma: float, signal: str, rsi: float):
    """ステータスを表示"""
    clear_screen()

    total_usd, total_jpy = calculate_total_equity(price)
    unrealized_usd, unrealized_jpy = calculate_unrealized_pnl(price)
    initial_usd = INITIAL_CAPITAL / USD_JPY_RATE
    total_pnl_usd = total_usd - initial_usd
    total_pnl_jpy = total_pnl_usd * USD_JPY_RATE
    return_pct = (total_usd / initial_usd - 1) * 100

    # シグナルの表示色
    signal_display = {
        "buy": "🟢 買いシグナル",
        "sell": "🔴 売りシグナル",
        "hold": "⚪ 待機",
        "wait": "⏳ データ収集中",
    }

    # RSIの状態
    if rsi >= 70:
        rsi_status = "（買われすぎ）"
    elif rsi <= 30:
        rsi_status = "（売られすぎ）"
    else:
        rsi_status = ""

    print("=" * 60)
    print("       📈 BTC ペーパートレード ボット 📉")
    print("=" * 60)
    print(f"  🕐 時刻: {datetime.now().strftime('%Y-%m-%d %H:%M:%S')}")
    print(f"  ⏱️  時間足: {TIMEFRAME} | チェック間隔: {CHECK_INTERVAL}秒")
    print("-" * 60)
    print(f"  💰 BTC価格: ${price:,.2f} (¥{price * USD_JPY_RATE:,.0f})")
    print(f"  📊 SMA{SHORT_WINDOW}: ${short_sma:,.2f}")
    print(f"  📊 SMA{LONG_WINDOW}: ${long_sma:,.2f}")
    print(f"  📐 SMA差分: ${short_sma - long_sma:+,.2f}")
    print(f"  📈 RSI({RSI_PERIOD}): {rsi:.1f} {rsi_status}")
    print("-" * 60)
    print(f"  🚦 シグナル: {signal_display.get(signal, signal)}")
    print("-" * 60)

    if portfolio["position"] == "long":
        print(f"  📦 ポジション: ロング（{portfolio['btc_amount']:.6f} BTC）")
        print(f"  💵 エントリー価格: ${portfolio['entry_price']:,.2f}")
        pnl_color = "🟢" if unrealized_usd >= 0 else "🔴"
        print(f"  {pnl_color} 含み損益: ${unrealized_usd:+,.2f} (¥{unrealized_jpy:+,.0f})")
    else:
        print(f"  📦 ポジション: ノーポジション")
        print(f"  💵 待機資金: ${portfolio['cash_usd']:,.2f}")

    print("-" * 60)
    print(f"  💎 総資産: ${total_usd:,.2f} (¥{total_jpy:,.0f})")
    pnl_color = "🟢" if total_pnl_usd >= 0 else "🔴"
    print(f"  {pnl_color} 累計損益: ${total_pnl_usd:+,.2f} (¥{total_pnl_jpy:+,.0f})")
    print(f"  📈 リターン: {return_pct:+.2f}%")
    print("-" * 60)
    print(f"  📝 取引回数: {len(portfolio['trades'])}回")
    print("=" * 60)
    print("  Ctrl+C で停止してサマリーを表示")
    print("=" * 60)


def display_trade_alert(trade_type: str, price: float, amount: float, pnl_usd: float = 0, pnl_jpy: float = 0):
    """取引発生時のアラート表示"""
    print("\n" + "🔔" * 20)
    if trade_type == "BUY":
        print(f"  🟢 【買い注文執行】")
        print(f"  価格: ${price:,.2f} | 数量: {amount:.6f} BTC")
    else:
        print(f"  🔴 【売り注文執行】")
        print(f"  価格: ${price:,.2f} | 数量: {amount:.6f} BTC")
        pnl_color = "利益" if pnl_usd >= 0 else "損失"
        print(f"  確定{pnl_color}: ${pnl_usd:+,.2f} (¥{pnl_jpy:+,.0f})")
    print("🔔" * 20 + "\n")
    time.sleep(3)  # アラートを見せるために少し待つ


# ============================
# 最終サマリー
# ============================
def display_final_summary(last_price: float):
    """最終結果サマリーを表示"""
    clear_screen()

    initial_usd = INITIAL_CAPITAL / USD_JPY_RATE
    total_usd, total_jpy = calculate_total_equity(last_price)
    total_pnl_usd = total_usd - initial_usd
    total_pnl_jpy = total_pnl_usd * USD_JPY_RATE
    return_pct = (total_usd / initial_usd - 1) * 100

    # 取引統計
    trades = portfolio["trades"]
    sell_trades = [t for t in trades if t["type"] == "SELL"]
    wins = [t for t in sell_trades if t["pnl_usd"] > 0]
    losses = [t for t in sell_trades if t["pnl_usd"] <= 0]
    win_rate = (len(wins) / len(sell_trades) * 100) if sell_trades else 0

    # 最大ドローダウン計算
    max_drawdown = calculate_max_drawdown()

    print("\n" + "=" * 60)
    print("       📊 ペーパートレード 最終結果サマリー 📊")
    print("=" * 60)
    print(f"\n  ⏱️  実行期間:")
    if portfolio["equity_history"]:
        start_time = portfolio["equity_history"][0]["timestamp"]
        end_time = portfolio["equity_history"][-1]["timestamp"]
        print(f"     開始: {start_time}")
        print(f"     終了: {end_time}")

    print(f"\n  💰 資金推移:")
    print(f"     初期資金: ¥{INITIAL_CAPITAL:,.0f} (${initial_usd:,.2f})")
    print(f"     最終資産: ¥{total_jpy:,.0f} (${total_usd:,.2f})")

    pnl_label = "利益" if total_pnl_usd >= 0 else "損失"
    print(f"\n  📈 パフォーマンス:")
    print(f"     損益: ¥{total_pnl_jpy:+,.0f} (${total_pnl_usd:+,.2f})")
    print(f"     リターン: {return_pct:+.2f}%")
    print(f"     最大ドローダウン: {max_drawdown:.2f}%")

    print(f"\n  📝 取引統計:")
    print(f"     総取引回数: {len(trades)}回")
    print(f"     売買完了: {len(sell_trades)}回")
    print(f"     勝ち: {len(wins)}回 / 負け: {len(losses)}回")
    print(f"     勝率: {win_rate:.1f}%")

    if portfolio["position"] == "long":
        unrealized_usd, unrealized_jpy = calculate_unrealized_pnl(last_price)
        print(f"\n  ⚠️  未決済ポジション:")
        print(f"     {portfolio['btc_amount']:.6f} BTC @ ${portfolio['entry_price']:,.2f}")
        print(f"     含み損益: ¥{unrealized_jpy:+,.0f} (${unrealized_usd:+,.2f})")

    print("\n" + "=" * 60)
    print(f"  📁 取引ログ: {LOG_FILE}")
    print(f"  📁 資産推移: {EQUITY_FILE}")
    print("=" * 60)

    # グラフ保存を試みる
    try:
        save_equity_chart()
        print(f"  📈 グラフ保存: equity_chart.png")
    except Exception as e:
        print(f"  ⚠️  グラフ保存スキップ（matplotlib未インストール）")

    print("=" * 60 + "\n")


def calculate_max_drawdown() -> float:
    """最大ドローダウンを計算"""
    if not portfolio["equity_history"]:
        return 0.0

    equities = [e["equity_usd"] for e in portfolio["equity_history"]]
    peak = equities[0]
    max_dd = 0.0

    for equity in equities:
        if equity > peak:
            peak = equity
        dd = (peak - equity) / peak * 100
        if dd > max_dd:
            max_dd = dd

    return max_dd


def save_equity_chart():
    """資産推移グラフを保存"""
    import matplotlib.pyplot as plt
    import matplotlib.dates as mdates

    if not portfolio["equity_history"]:
        return

    timestamps = [datetime.fromisoformat(e["timestamp"]) for e in portfolio["equity_history"]]
    equities_jpy = [e["equity_jpy"] for e in portfolio["equity_history"]]
    prices = [e["price"] for e in portfolio["equity_history"]]

    fig, (ax1, ax2) = plt.subplots(2, 1, figsize=(12, 8), sharex=True)

    # 資産推移
    ax1.plot(timestamps, equities_jpy, "b-", linewidth=2, label="総資産（円）")
    ax1.axhline(y=INITIAL_CAPITAL, color="gray", linestyle="--", label="初期資金")
    ax1.set_ylabel("資産（円）")
    ax1.set_title("BTC ペーパートレード - 資産推移")
    ax1.legend()
    ax1.grid(True, alpha=0.3)

    # BTC価格
    ax2.plot(timestamps, prices, "orange", linewidth=1.5, label="BTC価格（USD）")
    ax2.set_ylabel("BTC価格（USD）")
    ax2.set_xlabel("時刻")
    ax2.legend()
    ax2.grid(True, alpha=0.3)

    # 取引ポイントをマーク
    for trade in portfolio["trades"]:
        trade_time = datetime.fromisoformat(trade["timestamp"])
        if trade["type"] == "BUY":
            ax2.axvline(x=trade_time, color="green", alpha=0.5, linestyle="--")
        else:
            ax2.axvline(x=trade_time, color="red", alpha=0.5, linestyle="--")

    plt.tight_layout()
    plt.savefig("equity_chart.png", dpi=150)
    plt.close()


# ============================
# メインループ
# ============================
def main():
    global running

    print("\n" + "=" * 60)
    print("  🚀 BTC ペーパートレードボット 起動中...")
    print("=" * 60)
    print(f"\n  設定:")
    print(f"    通貨ペア: {SYMBOL}")
    print(f"    初期資金: ¥{INITIAL_CAPITAL:,} (${INITIAL_CAPITAL/USD_JPY_RATE:,.2f})")
    print(f"    時間足: {TIMEFRAME}")
    print(f"    SMA期間: {SHORT_WINDOW} / {LONG_WINDOW}")
    print(f"    チェック間隔: {CHECK_INTERVAL}秒")
    print(f"\n  💡 ヒント: 1分足のSMAクロスはシグナルが少ないです。")
    print(f"     シグナルが発生しない場合は、TIMEFRAME を '5m' や '15m' に")
    print(f"     変更するか、SHORT_WINDOW/LONG_WINDOW を小さくしてください。")
    print("\n  データ取得中...")

    # 初期データ取得テスト
    test_price = get_current_price()
    if test_price is None:
        print("❌ 価格データを取得できません。ネットワークを確認してください。")
        return

    print(f"  ✅ 接続成功！ 現在のBTC価格: ${test_price:,.2f}")
    print(f"\n  ▶️  ボット開始！ (Ctrl+C で停止)\n")
    time.sleep(2)

    last_price = test_price

    while running:
        try:
            # 価格とローソク足を取得
            current_price = get_current_price()
            if current_price is None:
                print("⚠️  価格取得失敗、リトライします...")
                time.sleep(5)
                continue

            last_price = current_price

            df = get_klines()
            if df is None or len(df) < LONG_WINDOW:
                print(f"⚠️  データ不足（{len(df) if df is not None else 0}/{LONG_WINDOW}必要）、待機中...")
                time.sleep(CHECK_INTERVAL)
                continue

            # テクニカル分析
            signal, short_sma, long_sma = get_signal(df)
            rsi = calculate_rsi(df["close"])

            # 表示更新
            display_status(current_price, short_sma, long_sma, signal, rsi)

            # 取引判定
            if signal == "buy" and portfolio["position"] == "none":
                if execute_buy(current_price):
                    display_trade_alert("BUY", current_price, portfolio["btc_amount"])

            elif signal == "sell" and portfolio["position"] == "long":
                success, pnl_usd, pnl_jpy = execute_sell(current_price)
                if success:
                    display_trade_alert("SELL", current_price, portfolio["trades"][-1]["amount"], pnl_usd, pnl_jpy)

            # 資産推移を記録
            equity_usd, equity_jpy = calculate_total_equity(current_price)
            save_equity_log(datetime.now().isoformat(), equity_usd, equity_jpy, current_price)

            # 次のチェックまで待機
            time.sleep(CHECK_INTERVAL)

        except Exception as e:
            print(f"⚠️  エラー発生: {e}")
            time.sleep(5)

    # 終了処理
    display_final_summary(last_price)


if __name__ == "__main__":
    main()
