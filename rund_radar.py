import time
import math
import threading
import requests
from datetime import datetime

# ================= НАСТРОЙКИ =================
BOT_TOKEN = "API:9030874484:AAHrJKV4e33rAAs3axxAlp0ywbvIzcS66J4"
CHAT_ID = "1039163982"
SYMBOLS = [
    "BTC-USDT-SWAP",
    "BZ-USDT-SWAP",
    "ETH-USDT-SWAP",
    "SOL-USDT-SWAP",
    "SUI-USDT-SWAP",
    "OKB-USDT-SWAP",
    "ZEC-USDT-SWAP",
    "GRAM-USDT-SWAP",
    "INJ-USDT-SWAP",
    "SEI-USDT-SWAP",
    "DOOD-USDT"
]

TIMEFRAME = "15m"
CHECK_INTERVAL = 180
COOLDOWN_MINUTES = 30

RSI6_OVERSOLD = 26.0
RSI6_OVERBOUGHT = 76.0
IMPULSE_PCT = 1.6
# =============================================

TG_BASE = "".join(["https://", "api.", "telegram.org", "/bot", BOT_TOKEN])
OKX_URL = "".join(["https://", "www.", "okx.com", "/api/v5/market/candles"])
last_alerts = {}

def get_start_keyboard():
    return {
        "keyboard": [
            [{"text": "🚀 Начать анализ"}]
        ],
        "resize_keyboard": True
    }

def get_analysis_keyboard():
    return {
        "keyboard": [
            [{"text": "📊 Сводка рынка"}],
            [{"text": "SOL"}, {"text": "INJ"}, {"text": "SUI"}, {"text": "SEI"}],
            [{"text": "ETH"}, {"text": "ZEC"}, {"text": "GRAM"}, {"text": "OKB"}],
            [{"text": "BTC"}, {"text": "BZ"}, {"text": "DOOD"}],
            [{"text": "🔙 В начало"}]
        ],
        "resize_keyboard": True
    }

def send_telegram(text, kb_type=None):
    url = f"{TG_BASE}/sendMessage"
    payload = {"chat_id": CHAT_ID, "text": text, "parse_mode": "Markdown"}
    if kb_type == "start":
        payload["reply_markup"] = get_start_keyboard()
    elif kb_type == "analysis":
        payload["reply_markup"] = get_analysis_keyboard()
    try:
        r = requests.post(url, json=payload, timeout=10)
        return r.status_code == 200
    except Exception as e:
        print(f"Ошибка Telegram: {e}")
        return False

def fmt_price(val, ref_price):
    if ref_price >= 1000:
        return f"{val:.1f}"
    elif ref_price >= 10:
        return f"{val:.2f}"
    elif ref_price >= 1:
        return f"{val:.3f}"
    elif ref_price >= 0.01:
        return f"{val:.5f}"
    return f"{val:.6f}"

def get_candles(inst_id, bar="15m", limit=60):
    params = {"instId": inst_id, "bar": bar, "limit": limit}
    try:
        r = requests.get(OKX_URL, params=params, timeout=10)
        data = r.json()
        if data.get("code") != "0":
            return list()
        candles = list(reversed(data["data"]))
        parsed = list()
        for c in candles:
            parsed.append({
                "ts": int(c[0]),
                "open": float(c[1]),
                "high": float(c[2]),
                "low": float(c[3]),
                "close": float(c[4]),
                "vol": float(c[5])
            })
        return parsed
    except Exception as e:
        print(f"Ошибка OKX ({inst_id}): {e}")
        return list()

def calc_rsi(closes, period=6):
    if len(closes) < period + 1:
        return 50.0
    gains, losses = list(), list()
    for i in range(1, period + 1):
        diff = closes[i] - closes[i - 1]
        gains.append(max(diff, 0.0))
        losses.append(abs(min(diff, 0.0)))
    avg_gain = sum(gains) / period
    avg_loss = sum(losses) / period
    for i in range(period + 1, len(closes)):
        diff = closes[i] - closes[i - 1]
        avg_gain = (avg_gain * (period - 1) + max(diff, 0.0)) / period
        avg_loss = (avg_loss * (period - 1) + abs(min(diff, 0.0))) / period
    if avg_loss == 0:
        return 100.0
    return 100.0 - (100.0 / (1.0 + (avg_gain / avg_loss)))
  def calc_bollinger(closes, period=20, mult=2.0):
    if len(closes) < period:
        return None, None, None
    window = closes[-period:]
    mid = sum(window) / period
    std = math.sqrt(sum((x - mid) ** 2 for x in window) / period)
    return mid + mult * std, mid, mid - mult * std

def calc_atr(candles, period=14):
    if len(candles) < period + 1:
        return candles[-1]["close"] * 0.01
    trs = [max(candles[i]["high"] - candles[i]["low"], abs(candles[i]["high"] - candles[i-1]["close"]), abs(candles[i]["low"] - candles[i-1]["close"])) for i in range(1, len(candles))]
    return sum(trs[-period:]) / period

def calc_roc_maroc(closes, roc_period=12, ma_period=6):
    if len(closes) < roc_period + ma_period + 2:
        return 0.0, 0.0, 0.0, 0.0
    roc_series = [((closes[i] - closes[i - roc_period]) / closes[i - roc_period]) * 100.0 for i in range(roc_period, len(closes))]
    return roc_series[-1], sum(roc_series[-ma_period:]) / ma_period, roc_series[-2], sum(roc_series[-ma_period - 1:-1]) / ma_period

def evaluate_coin(inst_id):
    candles = get_candles(inst_id, bar=TIMEFRAME, limit=60)
    if len(candles) < 30:
        return None
    closes = [c["close"] for c in candles]
    lows = [c["low"] for c in candles]
    highs = [c["high"] for c in candles]
    price, open_p = candles[-1]["close"], candles[-1]["open"]

    rsi6, rsi14 = calc_rsi(closes, 6), calc_rsi(closes, 14)
    ub, mb, lb = calc_bollinger(closes, 20, 2.0)
    atr = calc_atr(candles, 14)
    roc, maroc, prev_roc, prev_maroc = calc_roc_maroc(closes, 12, 6)
    move_pct = ((price - open_p) / open_p) * 100.0

    sup1 = min(min(lows[-12:]), price - atr * 0.8)
    if sup1 >= price * 0.997:
        sup1 = price * 0.992
    sup2 = min(min(lows[-36:]), sup1 - atr * 1.1)
    if sup2 >= sup1 * 0.994:
        sup2 = sup1 * 0.986
    sup3 = min(min(lows), sup2 - atr * 1.4)
    if sup3 >= sup2 * 0.992:
        sup3 = sup2 * 0.980

    overheated = (rsi6 >= 65.0) or (ub is not None and price >= ub * 0.998)
    falling_hard = (move_pct <= -1.2 and rsi6 < 25.0 and roc < prev_roc)
    is_futures = inst_id.endswith("-SWAP")

    dca_ok = is_futures and (not overheated) and (rsi6 <= 60.0)
    grid_ok = is_futures and (34.0 <= rsi6 <= 64.0) and (abs(move_pct) < 1.1) and (-1.3 <= roc <= 1.3)
    manual_ok = is_futures and (not overheated) and (not falling_hard) and ((rsi6 <= 32.0) or (roc > maroc and rsi6 <= 60.0))

    long_ok = dca_ok or grid_ok or manual_ok
    entry = price if long_ok else sup1

    raw_safe = max(mb if mb else entry * 1.01, entry + atr * 1.0)
    safe_tp = entry + (raw_safe - entry) * 0.82
    if safe_tp < entry * 1.008:
        safe_tp = entry * 1.009

    raw_opt = max(ub if ub else entry * 1.018, max(highs[-24:]))
    opt_tp = entry + (raw_opt - entry) * 0.85
    if opt_tp <= safe_tp * 1.004:
        opt_tp = safe_tp * 1.007

    return {
        "name": inst_id.replace("-USDT-SWAP", "").replace("-USDT", ""),
        "price": price, "rsi6": rsi6, "rsi14": rsi14,
        "roc": roc, "maroc": maroc, "prev_roc": prev_roc, "prev_maroc": prev_maroc,
        "ub": ub, "lb": lb, "move_pct": move_pct,
        "long_ok": long_ok, "dca_ok": dca_ok, "grid_ok": grid_ok, "manual_ok": manual_ok,
        "entry": entry, "safe_tp": safe_tp, "opt_tp": opt_tp,
        "sup1": sup1, "sup2": sup2, "sup3": sup3
    }

def format_card(d, tag=""):
    p = d["price"]
    modes = list()
    if d["dca_ok"]:
        modes.append("Futures DCA Bot / Long")
    if d["grid_ok"]:
        modes.append("Futures Grid Bot / Long")
    if d["manual_ok"]:
        modes.append("Ручная торговля Futures / Long")

    if modes:
        st = "🟢 *LONG РАЗРЕШЁН*\nРежимы: *" + ", ".join(modes) + "*"
    else:
        st = "⛔ *LONG ЗАПРЕЩЁН* (перегрев / ждём откат)"

    sp = ((d["safe_tp"] - d["entry"]) / d["entry"]) * 100.0
    op = ((d["opt_tp"] - d["entry"]) / d["entry"]) * 100.0
    s1p, s2p, s3p = ((d["sup1"] - p) / p) * 100.0, ((d["sup2"] - p) / p) * 100.0, ((d["sup3"] - p) / p) * 100.0
    tb = f"{tag}\n" if tag else ""
    return (
        f"🔔 *{d['name']}/USDT* | Цена: *{fmt_price(p, p)}*\n"
        f"📊 RSI(6/14): {d['rsi6']:.1f} / {d['rsi14']:.1f} | ROC: {d['roc']:.2f} / MAROC: {d['maroc']:.2f}\n"
        f"{tb}\n{st}\nЦена входа: *{fmt_price(d['entry'], p)}*\n\n"
        f"1. Безопасный ТП (вероятность ~90–95%): *{fmt_price(d['safe_tp'], p)}* (+{sp:.2f}%)\n"
        f"2. Оптимальный ТП (основная цель цикла): *{fmt_price(d['opt_tp'], p)}* (+{op:.2f}%)\n\n"
        f"Поддержка 1: *{fmt_price(d['sup1'], p)}* ({s1p:.2f}%)\n"
        f"Поддержка 2: *{fmt_price(d['sup2'], p)}* ({s2p:.2f}%)\n"
        f"Поддержка 3: *{fmt_price(d['sup3'], p)}* ({s3p:.2f}%)"
    )

def build_summary():
    lines = ["📊 *СВОДКА РЫНКА OKX (15m)*\n"]
    dca_list, grid_list, manual_list = list(), list(), list()
    for sym in SYMBOLS:
        d = evaluate_coin(sym)
        if not d:
            continue
        p = d["price"]
        ic = "🟢" if d["long_ok"] else "⛔"
        tr = "Быки" if d["roc"] > d["maroc"] else "Медведи"
        lines.append(f"{ic} *{d['name']}*: {fmt_price(p, p)} | RSI6: {d['rsi6']:.0f} | {tr} ({d['roc']:+.2f})")
        if d["dca_ok"]:
            dca_list.append(d["name"])
        if d["grid_ok"]:
            grid_list.append(d["name"])
        if d["manual_ok"]:
            manual_list.append(d["name"])
        time.sleep(0.15)

    lines.append("\n✅ *Разрешено для создания Futures DCA Bot/Long:* " + (", ".join(dca_list) if dca_list else "пока нет"))
    lines.append("✅ *Разрешено для создания Futures Grid Bot/Long:* " + (", ".join(grid_list) if grid_list else "пока нет"))
    lines.append("✅ *Разрешено для Ручной торговли Futures бессрочные/Long:* " + (", ".join(manual_list) if manual_list else "пока нет"))
    return "\n".join(lines)

def can_alert(key):
    now = time.time()
    if now - last_alerts.get(key, 0) >= COOLDOWN_MINUTES * 60:
        last_alerts[key] = now
        return True
    return False

def scanner_loop():
    while True:
        try:
            print(f"[{datetime.now().strftime('%H:%M:%S')}] Автосканирование...")
            for sym in SYMBOLS:
                d = evaluate_coin(sym)
                if not d:
                    continue
                notes = list()
                if d["rsi6"] <= RSI6_OVERSOLD and d["lb"] is not None and d["price"] <= d["lb"] and can_alert(f"{sym}_os"):
                    notes.append("🟢 *Сигнал: Перепроданность у нижней BOLL*")
                if d["prev_roc"] <= d["prev_maroc"] and d["roc"] > d["maroc"] and d["roc"] < 0 and can_alert(f"{sym}_roc"):
                    notes.append("📈 *Сигнал: Разворот ROC/MAROC снизу вверх*")
                if abs(d["move_pct"]) >= IMPULSE_PCT and can_alert(f"{sym}_imp"):
                    notes.append(f"⚠️ *Импульс 15м: {d['move_pct']:+.2f}%*")
                if d["rsi6"] >= RSI6_OVERBOUGHT and d["ub"] is not None and d["price"] >= d["ub"] and can_alert(f"{sym}_ob"):
                    notes.append("🔥 *Внимание: Сильный перегрев (зона фиксации ТП)*")
                if notes:
                    send_telegram(format_card(d, "\n".join(notes)))
                time.sleep(0.25)
        except Exception as e:
            print(f"Ошибка сканера: {e}")
        time.sleep(CHECK_INTERVAL)

def commands_loop():
    offset = 0
    cmap = {s.replace("-USDT-SWAP", "").replace("-USDT", ""): s for s in SYMBOLS}
    while True:
        try:
            r = requests.get(f"{TG_BASE}/getUpdates", params={"offset": offset, "timeout": 20}, timeout=25)
            data = r.json()
            if not data.get("ok"):
                time.sleep(2)
                continue
            for upd in data.get("result", list()):
                offset = upd["update_id"] + 1
                msg = upd.get("message", {})
                if str(msg.get("chat", {}).get("id", "")) != str(CHAT_ID):
                    continue
                txt = msg.get("text", "").strip()
                if txt in ["/start", "/menu", "🔙 В начало"]:
                    send_telegram("🤖 *Rund-M-SERadar готов к работе.*\nНажми кнопку ниже:", kb_type="start")
                elif txt == "🚀 Начать анализ":
                    send_telegram("Выбери нужную тебе категорию из списка для анализа:", kb_type="analysis")
                elif txt == "📊 Сводка рынка":
                    send_telegram("⏳ Собираю сводку по 11 монетам...")
                    send_telegram(build_summary(), kb_type="analysis")
                elif txt.upper() in cmap:
                    d = evaluate_coin(cmap[txt.upper()])
                    if d:
                        send_telegram(format_card(d), kb_type="analysis")
        except Exception as e:
            print(f"Ошибка команд: {e}")
            time.sleep(3)

def main():
    print("Запуск Rund-M-SERadar v2.2...")
    if send_telegram("✅ *Rund-M-SERadar v2.2 запущен!*\nНажми кнопку ниже, чтобы открыть список категорий:", kb_type="start"):
        threading.Thread(target=scanner_loop, daemon=True).start()
        commands_loop()
    else:
        print("Ошибка связи с Telegram!")

main()
