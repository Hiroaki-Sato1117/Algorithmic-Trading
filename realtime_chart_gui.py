#!/usr/bin/env python3
"""
リアルタイム仮想通貨チャート（GUI版）
matplotlibで複数クリプトの折れ線グラフを表示
"""

import requests
import matplotlib.pyplot as plt
import matplotlib.animation as animation
from matplotlib.ticker import FuncFormatter
from datetime import datetime
from collections import deque
import numpy as np

# ============================
# 設定
# ============================
SYMBOLS = [
    ("BTCUSDT", "BTC", "#F7931A"),    # ビットコイン（オレンジ）
    ("ETHUSDT", "ETH", "#627EEA"),    # イーサリアム（青紫）
    ("SOLUSDT", "SOL", "#00FFA3"),    # ソラナ（緑）
    ("XRPUSDT", "XRP", "#23292F"),    # リップル（黒）
]

UPDATE_INTERVAL = 60000  # 更新間隔（ミリ秒）= 1分
MAX_POINTS = 60          # 最大データ点数（60分 = 1時間分）
USD_JPY_RATE = 150

# データ保存用
price_data = {symbol: deque(maxlen=MAX_POINTS) for symbol, _, _ in SYMBOLS}
time_data = deque(maxlen=MAX_POINTS)


def get_all_prices() -> dict:
    """全通貨の価格を取得"""
    url = "https://api.binance.com/api/v3/ticker/price"
    try:
        response = requests.get(url, timeout=10)
        data = response.json()
        return {item["symbol"]: float(item["price"]) for item in data}
    except Exception as e:
        print(f"価格取得エラー: {e}")
        return {}


def format_price(x, pos):
    """価格フォーマッター"""
    if x >= 1000:
        return f'${x:,.0f}'
    else:
        return f'${x:.2f}'


def update(frame):
    """アニメーション更新関数"""
    prices = get_all_prices()
    if not prices:
        return

    now = datetime.now()
    time_data.append(now)

    for symbol, _, _ in SYMBOLS:
        if symbol in prices:
            price_data[symbol].append(prices[symbol])

    # グラフ更新
    for i, (symbol, name, color) in enumerate(SYMBOLS):
        ax = axes[i]
        ax.clear()

        data = list(price_data[symbol])
        times = list(time_data)[-len(data):]

        if len(data) >= 2:
            ax.plot(times, data, color=color, linewidth=2, marker='o', markersize=3)
            ax.fill_between(times, data, alpha=0.1, color=color)

            # 最新価格を強調
            ax.scatter([times[-1]], [data[-1]], color=color, s=100, zorder=5)

            # 変動率を計算
            change = ((data[-1] - data[0]) / data[0] * 100) if data[0] > 0 else 0
            arrow = "↑" if change >= 0 else "↓"
            change_color = "green" if change >= 0 else "red"

            # タイトル
            current_price = data[-1]
            ax.set_title(
                f'{name} ${current_price:,.2f} (¥{current_price * USD_JPY_RATE:,.0f}) {arrow}{abs(change):.2f}%',
                fontsize=12,
                fontweight='bold',
                color=change_color if abs(change) > 0.1 else 'black'
            )

            # Y軸の範囲を調整（少し余裕を持たせる）
            min_p, max_p = min(data), max(data)
            margin = (max_p - min_p) * 0.1 if max_p != min_p else max_p * 0.01
            ax.set_ylim(min_p - margin, max_p + margin)

        else:
            ax.set_title(f'{name} - データ収集中...', fontsize=12)

        ax.yaxis.set_major_formatter(FuncFormatter(format_price))
        ax.grid(True, alpha=0.3)
        ax.set_xlabel('')

        # X軸のフォーマット
        ax.tick_params(axis='x', rotation=45)
        if times:
            ax.set_xlim(times[0], times[-1] if len(times) > 1 else times[0])

    # 全体タイトル更新
    fig.suptitle(
        f'📊 リアルタイム仮想通貨チャート - {now.strftime("%Y-%m-%d %H:%M:%S")}',
        fontsize=14,
        fontweight='bold'
    )

    plt.tight_layout()


# グラフ初期化
fig, axes = plt.subplots(2, 2, figsize=(14, 10))
axes = axes.flatten()

# 日本語フォント設定（macOS）
plt.rcParams['font.family'] = ['Hiragino Sans', 'Arial Unicode MS', 'sans-serif']

# 初期描画
for i, (symbol, name, color) in enumerate(SYMBOLS):
    axes[i].set_title(f'{name} - 起動中...', fontsize=12)
    axes[i].grid(True, alpha=0.3)

fig.suptitle('📊 リアルタイム仮想通貨チャート - 起動中...', fontsize=14, fontweight='bold')
plt.tight_layout()

print("🚀 リアルタイムチャート起動中...")
print(f"   監視通貨: {', '.join([name for _, name, _ in SYMBOLS])}")
print(f"   更新間隔: {UPDATE_INTERVAL // 1000}秒")
print("   ウィンドウを閉じるか Ctrl+C で終了")

# アニメーション開始
ani = animation.FuncAnimation(fig, update, interval=UPDATE_INTERVAL, cache_frame_data=False)

# 初回即時更新
update(0)

plt.show()
