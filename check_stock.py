import io
import os
import re
import pandas as pd
import requests
import yfinance as yf

# スプレッドシートのCSV URL
SHEET_CSV_URL = "https://docs.google.com/spreadsheets/d/1HH5to0n79zB4hPLTVZzeAUzSFPooefoJEOj7jxOvocA/export?format=csv&gid=2072896065"


def load_tickers_from_sheet(csv_url: str) -> list[dict]:
  """スプレッドシートのCSVから証券コードと銘柄名を読み込む"""
  res = requests.get(csv_url, timeout=15)
  res.raise_for_status()
  res.encoding = "utf-8"

  raw_df = pd.read_csv(io.StringIO(res.text), header=None)

  header_row_idx = None
  code_col_idx = None
  name_col_idx = None

  for r_idx, row in raw_df.iterrows():
    values = [str(v).strip() for v in row.tolist()]
    if "証券コード" in values:
      header_row_idx = r_idx
      code_col_idx = values.index("証券コード")
      if "銘柄名" in values:
        name_col_idx = values.index("銘柄名")
      break

  if header_row_idx is None or code_col_idx is None:
    raise ValueError("スプレッドシート内に「証券コード」列が見つかりません。")

  stocks = []
  seen = set()

  for _, row in raw_df.iloc[header_row_idx + 1 :].iterrows():
    raw_code = str(row.iloc[code_col_idx]).strip()
    if raw_code.endswith(".0"):
      raw_code = raw_code[:-2]

    if not re.fullmatch(r"\d{4}|\d{3}[A-Za-z]", raw_code):
      continue

    ticker = f"{raw_code.upper()}.T"
    if ticker in seen:
      continue
    seen.add(ticker)

    name = ""
    if name_col_idx is not None and pd.notna(row.iloc[name_col_idx]):
      name = str(row.iloc[name_col_idx]).strip()

    stocks.append({"ticker": ticker, "name": name})

  return stocks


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


def check_breakout(stock: dict):
  ticker = stock["ticker"]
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

  crossed_ma5 = (prev_close <= prev_ma5) and (today_close > today_ma5)
  ma20_up = today_ma20 > prev_ma20

  if crossed_ma5 and ma20_up:
    return {
        "ticker": ticker,
        "name": stock["name"],
        "close": today_close,
        "ma5": today_ma5,
        "ma20": today_ma20,
    }
  return None


def main():
  stocks = load_tickers_from_sheet(SHEET_CSV_URL)
  print(f"スプレッドシートから {len(stocks)} 銘柄を読み込みました")

  hits = []
  for stock in stocks:
    try:
      result = check_breakout(stock)
      if result:
        hits.append(result)
    except Exception as e:
      print(f"Error checking {stock['ticker']}: {e}")

  if not hits:
    send_line_push("該当なし")
    print("該当銘柄なしのため「該当なし」を通知しました")
    return

  lines = ["📈【5MA上抜けシグナル】"]
  for h in hits:
    label = f"{h['ticker']} {h['name']}".strip()
    lines.append(
        f"・{label}\n"
        f"  終値: {h['close']:,.1f}円 (5MA: {h['ma5']:,.1f} / 20MA:"
        f" {h['ma20']:,.1f})"
    )
  send_line_push("\n".join(lines))
  print("LINE通知を送信しました")


if __name__ == "__main__":
  main()
