from datetime import datetime, timedelta, timezone
import io
import os
import re
import pandas as pd
import requests
import yfinance as yf

# スプレッドシートのCSV URL
SHEET_CSV_URL = "https://docs.google.com/spreadsheets/d/1HH5to0n79zB4hPLTVZzeAUzSFPooefoJEOj7jxOvocA/export?format=csv&gid=2072896065"
JST = timezone(timedelta(hours=9))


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

  data_date = pd.Timestamp(df.index[-1]).strftime("%Y/%m/%d")
  short_date = pd.Timestamp(df.index[-1]).strftime("%m/%d")

  close = df["Close"].squeeze()
  ma5 = close.rolling(window=5).mean()

  prev_close, today_close = float(close.iloc[-2]), float(close.iloc[-1])
  prev_ma5, today_ma5 = float(ma5.iloc[-2]), float(ma5.iloc[-1])

  if any(pd.isna(x) for x in [prev_ma5, today_ma5]):
    return None

  # 昨日は5MAより下、今日は5MAを上回った
  crossed_ma5 = (prev_close < prev_ma5) and (today_close > today_ma5)

  if crossed_ma5:
    return {
        "ticker": ticker,
        "name": stock["name"],
        "date": data_date,
        "short_date": short_date,
    }
  return None


def main():
  stocks = load_tickers_from_sheet(SHEET_CSV_URL)
  print(f"スプレッドシートから {len(stocks)} 銘柄を読み込みました")

  hits = []
  latest_date = None
  latest_short_date = None

  for stock in stocks:
    try:
      result = check_breakout(stock)
      if result:
        hits.append(result)
        latest_date = result["date"]
        latest_short_date = result["short_date"]
    except Exception as e:
      print(f"Error checking {stock['ticker']}: {e}")

  if not latest_date:
    now_jst = datetime.now(JST)
    latest_date = now_jst.strftime("%Y/%m/%d")
    latest_short_date = now_jst.strftime("%m/%d")

  header = f"◆{latest_date}（{latest_short_date}分）"

  if not hits:
    send_line_push(f"{header}\n該当なし")
    print("該当銘柄なしのため「該当なし」を通知しました")
    return

  lines = [header]
  for h in hits:
    label = f"{h['ticker']} {h['name']}".strip()
    lines.append(f"・{label}")

  send_line_push("\n".join(lines))
  print("LINE通知を送信しました")


if __name__ == "__main__":
  main()
