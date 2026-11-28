import os
import pandas as pd
import requests
import yfinance as yf

# 監視したい銘柄リスト（日本株は末尾に .T をつける）
TICKERS = [
    "7203.T",  # トヨタ自動車
    "6758.T",  # ソニーグループ
    "9984.T",  # ソフトバンクグループ
]


def send_line_push(message: str):
  token = os.environ["LINE_CHANNEL_ACCESS_TOKEN"]
  user_id = os.environ["LINE_USER_ID"]

  url = "https://api.line.me/v2/bot/message/push"
  headers = {
      "Content-Type": "application/json",
      "Authorization": f"Bearer {token}",
  }
  payload = {
      "to": user_id,
      "messages": [{"type": "text", "text": message}],
  }
  res = requests.post(url, headers=headers, json=payload, timeout=15)
  res.raise_for_status()


def check_breakout(ticker: str):
  df = yf.download(ticker, period="2mo", interval="1d", progress=False)
  if df is None or len(df) < 22:
    return None

  close = df["Close"].squeeze()
  ma5 = close.rolling(window=5).mean()
  ma20 = close.rolling(window=20).mean()

  prev_close, today_close = float(close.iloc[-2]), float(close.iloc[-1])
  prev_ma5, today_ma5 = float(ma5.iloc[-2]), float(ma5.iloc[-1])
  prev_ma20, today_ma20 = float(ma20.iloc[-2]), float(ma20.iloc[-1])

  if any(pd.isna(x) for x in [prev_ma5, today_ma5, prev_ma20, today_ma20]):
    return None

  # 前日まで5MA以下 → 当日5MAを上抜け、かつ20MAが上向き
  crossed_ma5 = (prev_close <= prev_ma5) and (today_close > today_ma5)
  ma20_up = today_ma20 > prev_ma20

  if crossed_ma5 and ma20_up:
    return {
        "ticker": ticker,
        "close": today_close,
        "ma5": today_ma5,
        "ma20": today_ma20,
    }
  return None


def main():
  hits = []
  for ticker in TICKERS:
    try:
      result = check_breakout(ticker)
      if result:
        hits.append(result)
    except Exception as e:
      print(f"Error checking {ticker}: {e}")

  if not hits:
    send_line_push("該当なし")
    print("該当銘柄なしのため「該当なし」を通知しました")
    return

  lines = ["📈【5MA上抜けシグナル】"]
  for h in hits:
    lines.append(
        f"・{h['ticker']}\n"
        f"  終値: {h['close']:,.1f}円 (5MA: {h['ma5']:,.1f} / 20MA:"
        f" {h['ma20']:,.1f})"
    )
  send_line_push("\n".join(lines))
  print("LINE通知を送信しました")


if __name__ == "__main__":
  main()
