#!/usr/bin/env python3
"""
リアルタイム仮想通貨チャート
複数のクリプトの値動きを1分ごとに更新して表示
"""

import requests
import time
import os
from datetime import datetime
from collections import deque
import sys

# ============================
# 設定
# ============================
# 監視する通貨ペア（Binanceのシンボル）
SYMBOLS = [
    "BTCUSDT",   # ビットコイン
    "ETHUSDT",   # イーサリアム
    "SOLUSDT",   # ソラナ
    "XRPUSDT",   # リップル
]

UPDATE_INTERVAL = 60  # 更新間隔（秒）
CHART_WIDTH = 60      # チャートの横幅（データ点数）
CHART_HEIGHT = 15     # チャートの縦幅
USD_JPY_RATE = 150    # 円換算用

# 価格履歴を保存（通貨ごと）
price_history = {symbol: deque(maxlen=CHART_WIDTH) for symbol in SYMBOLS}


def get_prices() -> dict:
    """全通貨の現在価格を取得"""
    url = "https://api.binance.com/api/v3/ticker/price"
    try:
        response = requests.get(url, timeout=10)
        response.raise_for_status()
        data = response.json()
        prices = {item["symbol"]: float(item["price"]) for item in data}
        return {s: prices.get(s, 0) for s in SYMBOLS}
    except Exception as e:
        print(f"⚠️  価格取得エラー: {e}")
        return {}


def normalize_prices(prices: list) -> list:
    """価格を0-1の範囲に正規化（チャート描画用）"""
    if not prices or len(prices) < 2:
        return [0.5] * len(prices) if prices else []

    min_p = min(prices)
    max_p = max(prices)

    if max_p == min_p:
        return [0.5] * len(prices)

    return [(p - min_p) / (max_p - min_p) for p in prices]


def draw_chart(symbol: str, prices: list, current_price: float) -> list:
    """ASCIIチャートを描画"""
    if len(prices) < 2:
        return [f"  {symbol}: データ収集中... (現在 ${current_price:,.2f})"]

    normalized = normalize_prices(list(prices))
    lines = []

    # 価格の変動幅
    min_p = min(prices)
    max_p = max(prices)
    change = ((current_price - prices[0]) / prices[0] * 100) if prices[0] > 0 else 0
    change_symbol = "📈" if change >= 0 else "📉"

    # ヘッダー
    symbol_name = {
        "BTCUSDT": "BTC (ビットコイン)",
        "ETHUSDT": "ETH (イーサリアム)",
        "SOLUSDT": "SOL (ソラナ)",
        "XRPUSDT": "XRP (リップル)",
    }.get(symbol, symbol)

    lines.append(f"┌─ {symbol_name} ─────────────────────────────────────────────")
    lines.append(f"│ 現在: ${current_price:,.2f} (¥{current_price * USD_JPY_RATE:,.0f}) {change_symbol} {change:+.2f}%")
    lines.append(f"│ 範囲: ${min_p:,.2f} ~ ${max_p:,.2f}")
    lines.append("│")

    # チャート本体
    for row in range(CHART_HEIGHT - 1, -1, -1):
        threshold = row / (CHART_HEIGHT - 1)
        line = "│ "

        for i, val in enumerate(normalized):
            if val >= threshold:
                # 最新のポイントは目立たせる
                if i == len(normalized) - 1:
                    line += "●"
                else:
                    line += "█"
            else:
                line += " "

        # 右端に価格ラベル
        if row == CHART_HEIGHT - 1:
            line += f" ${max_p:,.0f}"
        elif row == 0:
            line += f" ${min_p:,.0f}"

        lines.append(line)

    # 時間軸
    lines.append("│ " + "─" * len(normalized))
    lines.append(f"└─ 過去{len(prices)}分間 ─────────────────────────────────────────────")

    return lines


def clear_screen():
    """画面クリア"""
    os.system("cls" if os.name == "nt" else "clear")


def display_all_charts():
    """全通貨のチャートを表示"""
    clear_screen()

    print("=" * 70)
    print("       📊 リアルタイム仮想通貨チャート 📊")
    print(f"       🕐 {datetime.now().strftime('%Y-%m-%d %H:%M:%S')} | 更新: {UPDATE_INTERVAL}秒")
    print("=" * 70)

    prices = get_prices()

    if not prices:
        print("⚠️  価格データを取得できません")
        return

    # 価格履歴を更新
    for symbol in SYMBOLS:
        if symbol in prices and prices[symbol] > 0:
            price_history[symbol].append(prices[symbol])

    # 各通貨のチャートを描画
    for symbol in SYMBOLS:
        history = list(price_history[symbol])
        current = prices.get(symbol, 0)

        chart_lines = draw_chart(symbol, history, current)
        for line in chart_lines:
            print(line)
        print()

    # サマリーテーブル
    print("=" * 70)
    print("  通貨          価格(USD)         価格(JPY)      変動(1h)")
    print("-" * 70)

    for symbol in SYMBOLS:
        price = prices.get(symbol, 0)
        history = list(price_history[symbol])

        if len(history) >= 2:
            change = ((price - history[0]) / history[0] * 100) if history[0] > 0 else 0
            arrow = "↑" if change >= 0 else "↓"
        else:
            change = 0
            arrow = "-"

        name = symbol.replace("USDT", "").ljust(6)
        print(f"  {name}      ${price:>12,.2f}    ¥{price * USD_JPY_RATE:>14,.0f}    {arrow} {change:+.2f}%")

    print("=" * 70)
    print("  Ctrl+C で終了")
    print("=" * 70)


def main():
    print("\n🚀 リアルタイムチャート起動中...")
    print(f"   監視通貨: {', '.join(SYMBOLS)}")
    print(f"   更新間隔: {UPDATE_INTERVAL}秒")
    print("\n   データ収集中（数分お待ちください）...\n")

    try:
        while True:
            display_all_charts()
            time.sleep(UPDATE_INTERVAL)
    except KeyboardInterrupt:
        print("\n\n👋 チャートを終了しました")


if __name__ == "__main__":
    main()
