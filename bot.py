import html
import io
import json
import os
import re
import threading
from http.server import BaseHTTPRequestHandler, HTTPServer

import matplotlib
matplotlib.use("Agg")
import matplotlib.patches as patches
import matplotlib.pyplot as plt
from PIL import Image
from telegram import Update
from telegram.ext import Application, CommandHandler, ContextTypes, MessageHandler, filters
from google import genai
from google.genai import types

# Tokens Render ke Environment Variables se aayenge
TELEGRAM_TOKEN = os.environ.get("TELEGRAM_TOKEN")
GEMINI_API_KEY = os.environ.get("GEMINI_API_KEY")

client = genai.Client(api_key=GEMINI_API_KEY)


# Render Web Service ko active rakhne ke liye chhota HTTP server
class HealthHandler(BaseHTTPRequestHandler):
    def do_GET(self):
        self.send_response(200)
        self.end_headers()
        self.wfile.write(b"Ansh TradingView Bot is running!")

    def log_message(self, format, *args):
        return


def run_health_server():
    port = int(os.environ.get("PORT", 10000))
    server = HTTPServer(("0.0.0.0", port), HealthHandler)
    server.serve_forever()


def generate_projection_chart(candles):
    fig, ax = plt.subplots(figsize=(8, 4.5), facecolor="#0d1117")
    ax.set_facecolor("#0d1117")

    for i, c in enumerate(candles):
        o = float(c["open"])
        h = float(c["high"])
        l = float(c["low"])
        cl = float(c["close"])
        color = "#26a69a" if cl >= o else "#ef5350"
        ax.plot([i, i], [l, h], color=color, linewidth=1.8)
        lower = min(o, cl)
        height = max(abs(cl - o), 0.01)
        rect = patches.Rectangle((i - 0.3, lower), 0.6, height, facecolor=color, edgecolor=color)
        ax.add_patch(rect)

    labels = [str(c.get("time", f"+{(i+1)*2}m")) for i, c in enumerate(candles)]
    ax.set_xticks(range(len(candles)))
    ax.set_xticklabels(labels, color="#c9d1d9", fontsize=9)
    ax.tick_params(axis="y", colors="#c9d1d9")
    ax.grid(color="#30363d", linestyle="--", linewidth=0.5, alpha=0.6)

    for spine in ax.spines.values():
        spine.set_color("#30363d")

    ax.set_title("Ansh TradingView - Agle 10 Min Ka Anumanit Chart (Educational)", color="#f0f6fc", fontsize=11, pad=12)
    plt.tight_layout()

    buf = io.BytesIO()
    plt.savefig(buf, format="png", facecolor="#0d1117", dpi=150)
    buf.seek(0)
    plt.close(fig)
    return buf


async def start(update: Update, context: ContextTypes.DEFAULT_TYPE):
    await update.message.reply_text(
        "📊 <b>Ansh TradingView Bot</b> mein swagat hai!\n\n"
        "Kisi bhi trading app ka chart screenshot bhejein. Main aapko bataunga:\n"
        "• Kaun sa Candlestick Pattern ban raha hai\n"
        "• Buy / Sell / Wait guidance\n"
        "• Agle 10 minute ka anumanit chart photo\n\n"
        "⚠️ <i>Note: Yeh sirf educational anuman hai, financial advice nahi.</i>",
        parse_mode="HTML"
    )


async def analyze_chart(update: Update, context: ContextTypes.DEFAULT_TYPE):
    msg = await update.message.reply_text("🔍 Chart scan ho raha hai aur 10-min ka projection ban raha hai... thoda rukhein.")

    photo = update.message.photo[-1]
    file = await photo.get_file()
    photo_bytes = await file.download_as_bytearray()
    image = Image.open(io.BytesIO(photo_bytes)).convert("RGB")

    prompt = """
    You are an expert technical analyst for 'Ansh TradingView'. Analyze this trading chart screenshot.
    Return ONLY a valid JSON object (no markdown fences, no extra text) with this exact structure:
    {
      "pattern": "Detected candlestick or chart pattern name",
      "bullish_prob": 60,
      "bearish_prob": 40,
      "action": "BUY / SELL / WAIT",
      "reason": "Hinglish mein 2-3 line ka clear explanation (support/resistance, trend aur risk samjhaate hue).",
      "next_10m_candles": [
        {"time": "+2m", "open": 100.0, "high": 101.2, "low": 99.5, "close": 100.8},
        {"time": "+4m", "open": 100.8, "high": 102.0, "low": 100.2, "close": 101.5},
        {"time": "+6m", "open": 101.5, "high": 101.8, "low": 100.4, "close": 100.9},
        {"time": "+8m", "open": 100.9, "high": 102.5, "low": 100.6, "close": 102.2},
        {"time": "+10m", "open": 102.2, "high": 103.0, "low": 101.7, "close": 102.6}
      ]
    }
    Estimate the 'next_10m_candles' prices relative to the latest visible price level on the screenshot (if exact price is unreadable, use realistic relative numbers like 100.0).
    """

    try:
        response = client.models.generate_content(
            model="gemini-3.5-flash-lite",
            contents=[prompt, image],
            config=types.GenerateContentConfig(response_mime_type="application/json")
        )
        raw_text = response.text.strip()
        raw_text = re.sub(r"^```json\s*|\s*```$", "", raw_text, flags=re.IGNORECASE).strip()
        data = json.loads(raw_text)

        pattern = html.escape(str(data.get("pattern", "N/A")))
        bullish = html.escape(str(data.get("bullish_prob", 50)))
        bearish = html.escape(str(data.get("bearish_prob", 50)))
        action = html.escape(str(data.get("action", "WAIT")))
        reason = html.escape(str(data.get("reason", "")))

        caption = (
            f"📊 <b>Ansh TradingView Analysis</b>\n\n"
            f"🕯 <b>Pattern:</b> {pattern}\n"
            f"📈 <b>Upar jaane ki ummid:</b> {bullish}%\n"
            f"📉 <b>Neeche jaane ki ummid:</b> {bearish}%\n"
            f"🎯 <b>Suggestion:</b> <b>{action}</b>\n\n"
            f"💡 <b>Guidance:</b> {reason}\n\n"
            f"⚠️ <i>Yeh AI dwara banaya gaya anumanit chart (educational) hai, live guarantee nahi.</i>"
        )

        candles = data.get("next_10m_candles", [])
        if candles:
            chart_img = generate_projection_chart(candles)
            await update.message.reply_photo(photo=chart_img, caption=caption, parse_mode="HTML")
        else:
            await update.message.reply_text(caption, parse_mode="HTML")

        await msg.delete()

    except Exception as e:
        await msg.edit_text(f"❌ Error aaya: {str(e)}\nKripya ek saaf chart screenshot bhejein.")


def main():
    if not TELEGRAM_TOKEN or not GEMINI_API_KEY:
        raise ValueError("TELEGRAM_TOKEN ya GEMINI_API_KEY Render Environment Variables mein missing hai!")

    threading.Thread(target=run_health_server, daemon=True).start()

    app = Application.builder().token(TELEGRAM_TOKEN).build()
    app.add_handler(CommandHandler("start", start))
    app.add_handler(MessageHandler(filters.PHOTO, analyze_chart))
    print("Ansh TradingView Bot chal raha hai...")
    app.run_polling(drop_pending_updates=True)


if __name__ == "__main__":
    main()

