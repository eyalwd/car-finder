import smtplib
import logging
from datetime import datetime
from email.mime.multipart import MIMEMultipart
from email.mime.text import MIMEText

from config import GMAIL_ADDRESS, GMAIL_APP_PASSWORD, YAD2_ITEM_URL

log = logging.getLogger(__name__)

SCORE_ORDER = {"GREEN": 0, "YELLOW": 1, "RED": 2}

COLOR_MAP = {
    "לבן": "#f5f5f5",
    "שחור": "#1a1a1a",
    "אפור": "#9e9e9e",
    "כסף": "#c0c0c0",
    "כסף מטלי": "#c0c0c0",
    "כסוף מטלי": "#c0c0c0",
    "אדום": "#e53935",
    "כחול": "#1e88e5",
    "כחול כהה": "#1565c0",
    "כחול בהיר": "#42a5f5",
    "ירוק": "#43a047",
    "צהוב": "#fdd835",
    "כתום": "#fb8c00",
    "חום": "#795548",
    "בז'": "#d7ccc8",
    "בז׳": "#d7ccc8",
    "בורדו": "#880e4f",
    "זהב": "#c9a94e",
    "טורקיז": "#00acc1",
    "סגול": "#8e24aa",
    "ורוד": "#ec407a",
    "שמפניה": "#d4c5a9",
    "ברונזה": "#a0522d",
}


def detect_score(analysis):
    if not analysis:
        return "UNKNOWN"
    first_line = analysis.splitlines()[0]
    if "🟢" in first_line or "GREEN" in first_line:
        return "GREEN"
    if "🟡" in first_line or "YELLOW" in first_line:
        return "YELLOW"
    if "🔴" in first_line or "RED" in first_line:
        return "RED"
    return "UNKNOWN"


def format_price(price):
    if isinstance(price, (int, float)):
        return f"{price:,.0f}"
    return str(price) if price else "?"


def format_km(km):
    if isinstance(km, (int, float)):
        return f"{km:,.0f}"
    return str(km) if km else "?"


def build_card_html(alert):
    d = alert["detail"]
    analysis = alert.get("gemini_analysis", "")
    score = detect_score(analysis)

    mfr = d.get("manufacturer", {}).get("text", "?")
    mdl = d.get("model", {}).get("text", "?")
    sub = d.get("subModel", {}).get("text", "")
    year = d.get("year", "?")
    price = d.get("price", alert.get("price_after"))
    km = d.get("km", "?")
    hand = d.get("hand", {}).get("text", "?")
    engine = d.get("engineType", {}).get("text", "?")
    engine_vol = d.get("engineVolume", "?")
    hp = d.get("horsePower", "?")
    gear = d.get("gearBox", {}).get("text", "?")
    color = d.get("color", {}).get("text", "?")
    token = d.get("token", "")
    alert_type = alert.get("alert_type", "new")
    price_before = alert.get("price_before")

    link = f"{YAD2_ITEM_URL}/{token}"
    model_full = f"{mdl} {sub}".strip() if sub else mdl

    score_config = {
        "GREEN": {"emoji": "🟢", "bg": "#e8f5e9", "border": "#4caf50", "label": "מתאים"},
        "YELLOW": {"emoji": "🟡", "bg": "#fff8e1", "border": "#ffc107", "label": "לבדיקה"},
    }
    sc = score_config.get(score, {"emoji": "⚪", "bg": "#f5f5f5", "border": "#9e9e9e", "label": ""})

    price_html = ""
    if alert_type == "price_change" and price_before:
        price_html = f"""
            <span style="text-decoration: line-through; color: #999; font-size: 14px;">{format_price(price_before)} ₪</span>
            <span style="color: #d32f2f; font-weight: bold; margin: 0 4px;">←</span>
            <span style="font-size: 20px; font-weight: bold; color: #2e7d32;">{format_price(price)} ₪</span>
        """
    else:
        price_html = f'<span style="font-size: 20px; font-weight: bold; color: #1a1a1a;">{format_price(price)} ₪</span>'

    analysis_html = ""
    if analysis:
        analysis_lines = analysis.strip().splitlines()
        analysis_body = "<br>".join(line for line in analysis_lines[1:] if line.strip())
        analysis_html = f"""
        <div style="background: #fafafa; border-radius: 8px; padding: 12px 14px; margin-top: 12px; font-size: 13px; line-height: 1.7; color: #444;">
            {analysis_body}
        </div>
        """

    return f"""
    <div style="background: #fff; border-radius: 12px; border-right: 5px solid {sc['border']}; box-shadow: 0 2px 8px rgba(0,0,0,0.08); padding: 20px; margin-bottom: 16px;">
        <!-- Header -->
        <div style="display: flex; justify-content: space-between; align-items: center; margin-bottom: 12px;">
            <div>
                <span style="font-size: 22px; font-weight: bold; color: #1a1a1a;">{mfr} {model_full}</span>
                <span style="font-size: 16px; color: #666; margin-right: 8px;">{year}</span>
            </div>
            <div style="background: {sc['bg']}; border-radius: 20px; padding: 4px 14px; font-size: 14px; white-space: nowrap;">
                {sc['emoji']} {sc['label']}
            </div>
        </div>

        <!-- Price -->
        <div style="margin-bottom: 14px;">
            {price_html}
        </div>

        <!-- Specs grid -->
        <table style="width: 100%; font-size: 14px; color: #555; border-collapse: collapse;" dir="rtl">
            <tr>
                <td style="padding: 4px 0; width: 50%;">📍 {format_km(km)} ק״מ</td>
                <td style="padding: 4px 0; width: 50%;">✋ {hand}</td>
            </tr>
            <tr>
                <td style="padding: 4px 0;">⚙️ {gear}</td>
                <td style="padding: 4px 0;">⛽ {engine}</td>
            </tr>
            <tr>
                <td style="padding: 4px 0;">🔧 {engine_vol} סמ״ק · {hp} כ״ס</td>
                <td style="padding: 4px 0;"><span style="display: inline-block; width: 14px; height: 14px; border-radius: 50%; background: {COLOR_MAP.get(color, '#ccc')}; border: 1px solid #ddd; vertical-align: middle; margin-left: 4px;"></span> {color}</td>
            </tr>
        </table>

        <!-- Analysis -->
        {analysis_html}

        <!-- CTA -->
        <div style="margin-top: 14px;">
            <a href="{link}" style="display: inline-block; background: #1976d2; color: #fff; text-decoration: none; padding: 10px 24px; border-radius: 8px; font-size: 14px; font-weight: bold;">
                צפה במודעה ביד2 →
            </a>
        </div>
    </div>
    """


def build_digest_html(alerts):
    now = datetime.now().strftime("%d/%m/%Y · %H:%M")

    scoreable = []
    for alert in alerts:
        score = detect_score(alert.get("gemini_analysis"))
        if score == "RED":
            continue
        scoreable.append((alert, score))

    scoreable.sort(key=lambda x: SCORE_ORDER.get(x[1], 99))

    if not scoreable:
        return None

    green_count = sum(1 for _, s in scoreable if s == "GREEN")
    yellow_count = sum(1 for _, s in scoreable if s == "YELLOW")

    count_parts = []
    if green_count:
        count_parts.append(f"{green_count} 🟢")
    if yellow_count:
        count_parts.append(f"{yellow_count} 🟡")
    count_summary = " · ".join(count_parts)

    cards_html = "\n".join(build_card_html(a) for a, _ in scoreable)

    return f"""<!DOCTYPE html>
<html lang="he" dir="rtl">
<head>
    <meta charset="utf-8">
    <meta name="viewport" content="width=device-width, initial-scale=1.0">
</head>
<body style="margin: 0; padding: 0; background: #f0f2f5; font-family: -apple-system, BlinkMacSystemFont, 'Segoe UI', Roboto, Arial, sans-serif;">
    <div style="max-width: 600px; margin: 0 auto; padding: 20px;">

        <!-- Header -->
        <div style="background: linear-gradient(135deg, #1a237e, #283593); border-radius: 16px; padding: 28px 24px; margin-bottom: 20px; text-align: center;">
            <div style="font-size: 28px; font-weight: bold; color: #fff; margin-bottom: 6px;">🚗 Car Finder</div>
            <div style="font-size: 15px; color: rgba(255,255,255,0.8);">
                נמצאו {len(scoreable)} רכבים רלוונטיים · {count_summary}
            </div>
            <div style="font-size: 12px; color: rgba(255,255,255,0.5); margin-top: 8px;">{now}</div>
        </div>

        <!-- Cards -->
        {cards_html}

        <!-- Footer -->
        <div style="text-align: center; padding: 20px; font-size: 12px; color: #999;">
            Car Finder · Powered by Gemini
        </div>

    </div>
</body>
</html>"""


def build_subject(alerts):
    scoreable = []
    for alert in alerts:
        score = detect_score(alert.get("gemini_analysis"))
        if score != "RED":
            scoreable.append(score)

    if not scoreable:
        return None

    green = scoreable.count("GREEN")
    yellow = scoreable.count("YELLOW")
    total = len(scoreable)

    parts = []
    if green:
        parts.append(f"{green} 🟢")
    if yellow:
        parts.append(f"{yellow} 🟡")

    return f"🚗 Car Finder — {total} רכבים חדשים ({', '.join(parts)})"


def send_digest(alerts, recipient=None):
    recipient = recipient or GMAIL_ADDRESS

    html = build_digest_html(alerts)
    if not html:
        log.info("No relevant alerts to send (all RED or no analysis)")
        return False

    subject = build_subject(alerts)

    msg = MIMEMultipart("alternative")
    msg["Subject"] = subject
    msg["From"] = f"Car Finder <{GMAIL_ADDRESS}>"
    msg["To"] = recipient
    msg.attach(MIMEText(html, "html", "utf-8"))

    try:
        with smtplib.SMTP_SSL("smtp.gmail.com", 465) as server:
            server.login(GMAIL_ADDRESS, GMAIL_APP_PASSWORD)
            server.sendmail(GMAIL_ADDRESS, recipient, msg.as_string())
        log.info(f"Digest sent to {recipient} ({subject})")
        return True
    except Exception as e:
        log.error(f"Failed to send email: {e}")
        return False
