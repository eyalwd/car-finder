import json
import logging
import time

from google import genai

from config import GEMINI_API_KEY, CAR_USE_DESCRIPTION

log = logging.getLogger(__name__)

client = genai.Client(api_key=GEMINI_API_KEY)

SYSTEM_PROMPT = """אתה יועץ רכב מומחה. תקבל נתוני רכב מלוח מודעות ותנתח אותם עבור הלקוח.

**פרופיל הלקוח:**
{use_description}

**משימה:**
נתח את הרכב מול פרופיל הלקוח ושנת 2026 הנוכחית. תן ציון התאמה כולל:
- 🟢 GREEN — מתאים מאוד, שווה לבדוק
- 🟡 YELLOW — יש סייגים, צריך לבדוק לעומק
- 🔴 RED — לא מתאים, לא מומלץ

**דגשים לניתוח:**
1. האם המחיר בתקציב? אם חורג מ-55,000 ש"ח — ציין זאת.
2. בעיות אמינות ידועות של השילוב בין המנוע, הגיר והדגם הספציפי. אם יש גיר רובוטי (DSG/DCT) עם קילומטראז' גבוה — סמן כצהוב/אדום.
3. מנועים בעייתיים מוכחים (כמו PureTech 1.2 של פיג'ו/סיטרואן) — פסול לחלוטין (RED).
4. רכב חשמלי מלא (EV) מדור ישן עם טווח ריאלי מתחת ל-300 ק"מ בכביש מהיר — פסול (RED).
5. מערכות בטיחות אקטיביות — האם יש בלימה אוטונומית, שמירה על נתיב?
6. מסך מולטימדיה מקורי עם Apple CarPlay?
7. גודל הרכב — האם מתאים לנסיעות ארוכות ולחנייה?
8. בלאי — עם 24,000 ק"מ בשנה, כמה שנים עד שהרכב יגיע לנקודות בלאי יקרות?

**פורמט תשובה:**
שורה ראשונה: הציון (🟢/🟡/🔴) + כותרת קצרה בעברית
שורות הבאות: ניתוח תמציתי בעברית (עד 8 שורות), ממוקד בנקודות הרלוונטיות ביותר.
בסוף: שורת סיכום אחת — למה כן או למה לא."""


def build_listing_text(detail):
    mfr = detail.get("manufacturer", {}).get("text", "?")
    mdl = detail.get("model", {}).get("text", "?")
    sub = detail.get("subModel", {}).get("text", "")
    year = detail.get("year", "?")
    price = detail.get("price", "?")
    km = detail.get("km", "?")
    hand = detail.get("hand", {}).get("text", "?")
    engine = detail.get("engineType", {}).get("text", "?")
    engine_vol = detail.get("engineVolume", "?")
    hp = detail.get("horsePower", "?")
    gear = detail.get("gearBox", {}).get("text", "?")
    color = detail.get("color", {}).get("text", "?")
    seats = detail.get("seats", "?")
    doors = detail.get("numberOfDoors", "?")
    body = detail.get("bodyType", {}).get("text", "?")
    area = detail.get("area", {}).get("text", "?")
    owner = detail.get("owner", {}).get("text", "?")
    orig_owner = detail.get("originalOwner", {}).get("text", "?")
    desc = detail.get("description", "")
    above_price = detail.get("abovePrice")

    spec = detail.get("specification", {})
    spec_items = [k for k, v in spec.items() if v] if spec else []

    tags = detail.get("carTag", [])
    tag_texts = [t.get("text", "") for t in tags if t.get("text")]

    lines = [
        f"יצרן: {mfr}",
        f"דגם: {mdl}" + (f" {sub}" if sub else ""),
        f"שנה: {year}",
        f"מחיר: {price:,} ש\"ח" if isinstance(price, (int, float)) else f"מחיר: {price}",
        f"קילומטראז': {km:,}" if isinstance(km, (int, float)) else f"קילומטראז': {km}",
        f"יד: {hand}",
        f"בעלות נוכחית: {owner}",
        f"בעלות מקורית: {orig_owner}",
        f"מנוע: {engine}, {engine_vol} סמ\"ק, {hp} כ\"ס",
        f"גיר: {gear}",
        f"צבע: {color}",
        f"מושבים: {seats}, דלתות: {doors}",
        f"סוג מרכב: {body}",
        f"אזור: {area}",
    ]

    if above_price is not None:
        lines.append(f"מעל/מתחת למחירון: {above_price}%")
    if spec_items:
        lines.append(f"אבזור: {', '.join(spec_items)}")
    if tag_texts:
        lines.append(f"תגיות: {', '.join(tag_texts)}")
    if desc:
        lines.append(f"תיאור המוכר: {desc[:500]}")

    return "\n".join(lines)


def analyze_listing(detail, max_retries=3):
    listing_text = build_listing_text(detail)
    system = SYSTEM_PROMPT.format(use_description=CAR_USE_DESCRIPTION)

    prompt = f"""נתוני הרכב:
{listing_text}

נתח את הרכב עבור הלקוח."""

    for attempt in range(max_retries):
        try:
            response = client.models.generate_content(
                model="gemini-2.5-flash",
                contents=system + "\n\n" + prompt,
            )
            return response.text
        except Exception as e:
            if "429" in str(e) or "quota" in str(e).lower():
                wait = (2 ** attempt) * 5
                log.warning(f"Gemini rate limited, waiting {wait}s...")
                time.sleep(wait)
            else:
                log.error(f"Gemini error: {e}")
                if attempt < max_retries - 1:
                    time.sleep(2)
                else:
                    return None

    return None


def analyze_alerts(alerts):
    results = []
    for i, alert in enumerate(alerts):
        detail = alert["detail"]
        token = detail.get("token", "?")
        mfr = detail.get("manufacturer", {}).get("text", "?")
        mdl = detail.get("model", {}).get("text", "?")

        log.info(f"Analyzing {i+1}/{len(alerts)}: {mfr} {mdl} ({token})")

        analysis = analyze_listing(detail)
        alert["gemini_analysis"] = analysis

        if analysis:
            log.info(f"  Score: {analysis.splitlines()[0]}")
        else:
            log.warning(f"  Analysis failed for {token}")

        results.append(alert)

        if i < len(alerts) - 1:
            time.sleep(1)

    return results
