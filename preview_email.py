"""Generate an HTML preview of the email digest using sample data."""

import json
import webbrowser
from pathlib import Path

from emailer import build_digest_html

SAMPLE_ALERTS = [
    {
        "alert_type": "new",
        "price_before": None,
        "price_after": 48000,
        "detail": {
            "token": "abc123",
            "price": 48000,
            "manufacturer": {"text": "טויוטה"},
            "model": {"text": "קורולה"},
            "subModel": {"text": "Comfort"},
            "year": 2020,
            "km": 87000,
            "hand": {"text": "יד שניה"},
            "engineType": {"text": "בנזין"},
            "engineVolume": 1598,
            "horsePower": 132,
            "gearBox": {"text": "CVT אוטומטי"},
            "color": {"text": "לבן"},
            "seats": 5,
            "numberOfDoors": 4,
            "bodyType": {"text": "סדאן"},
            "area": {"text": "אזור חיפה"},
            "owner": {"text": "פרטית"},
            "originalOwner": {"text": "פרטית"},
            "description": "רכב שמור מאוד, טיפולים בזמן בסוכנות, ללא תאונות.",
        },
        "gemini_analysis": """🟢 GREEN — טויוטה קורולה 2020, בחירה מצוינת
המחיר (48,000 ₪) בתוך התקציב, עם מרווח נוח.
אמינות טויוטה קורולה היא מהגבוהות בשוק — עלויות תחזוקה נמוכות מאוד.
מנוע 1.6 בנזין עם גיר CVT — שילוב אמין וחסכוני בדלק, מתאים לכביש מהיר.
87,000 ק"מ ביד שניה — סביר מאוד לרכב בן 6 שנים.
עם 24,000 ק"מ בשנה, הרכב יגיע ל-135,000 ק"מ בתוך שנתיים — עדיין רחוק מנקודות בלאי יקרות.
Apple CarPlay זמין בדגמי Comfort מ-2020 ומעלה.
סיכום: רכב אמין, חסכוני, במחיר טוב — שווה לבדוק.""",
    },
    {
        "alert_type": "price_change",
        "price_before": 55000,
        "price_after": 49500,
        "detail": {
            "token": "def456",
            "price": 49500,
            "manufacturer": {"text": "יונדאי"},
            "model": {"text": "איוניק"},
            "subModel": {"text": "Premium"},
            "year": 2019,
            "km": 103000,
            "hand": {"text": "יד שניה"},
            "engineType": {"text": "היברידי בנזין"},
            "engineVolume": 1580,
            "horsePower": 141,
            "gearBox": {"text": "DCT אוטומטי"},
            "color": {"text": "כסף מטלי"},
            "seats": 5,
            "numberOfDoors": 5,
            "bodyType": {"text": "ליפטבק"},
            "area": {"text": "אזור תל אביב"},
            "owner": {"text": "פרטית"},
            "originalOwner": {"text": "השכרה"},
            "description": "רכב היברידי חסכוני, מצב מכני מעולה.",
        },
        "gemini_analysis": """🟡 YELLOW — יונדאי איוניק היברידי, יש סייגים
המחיר ירד ל-49,500 ₪ — עכשיו בתוך התקציב.
היברידי חסכוני מאוד בדלק, מתאים לנסיעות בין-עירוניות.
⚠️ גיר DCT עם 103,000 ק"מ — עלול לדרוש טיפול/החלפת מצמד בתוך שנה-שנתיים.
בעלות מקורית השכרה — יש לבדוק היסטוריית תחזוקה.
עם 24,000 ק"מ נוספים בשנה, הגיר יגיע ל-150,000+ ק"מ — נקודה קריטית ל-DCT.
Apple CarPlay קיים בגרסת Premium.
סיכום: חסכוני ומאובזר, אבל סיכון הגיר הרובוטי דורש בדיקה מעמיקה של מצב המצמד.""",
    },
    {
        "alert_type": "new",
        "price_before": None,
        "price_after": 79000,
        "detail": {
            "token": "ghi789",
            "price": 79000,
            "manufacturer": {"text": "מאזדה"},
            "model": {"text": "3"},
            "subModel": {"text": ""},
            "year": 2021,
            "km": 45000,
            "hand": {"text": "יד ראשונה"},
            "engineType": {"text": "בנזין"},
            "engineVolume": 1998,
            "horsePower": 165,
            "gearBox": {"text": "אוטומטי"},
            "color": {"text": "אדום"},
            "seats": 5,
            "numberOfDoors": 4,
            "bodyType": {"text": "סדאן"},
            "area": {"text": "אזור חיפה"},
            "owner": {"text": "פרטית"},
            "originalOwner": {"text": "פרטית"},
            "description": "רכב כמו חדש, יד ראשונה מפרטי.",
        },
        "gemini_analysis": """🔴 RED — מאזדה 3, חורג מהתקציב
המחיר (79,000 ₪) חורג משמעותית מתקציב 55,000 ₪.
רכב מצוין מבחינת אמינות ונהיגה, אבל לא מתאים לתקציב.
סיכום: לא מומלץ — חריגת תקציב של 44%.""",
    },
]

if __name__ == "__main__":
    html = build_digest_html(SAMPLE_ALERTS)
    out = Path("data/email_preview.html")
    out.write_text(html, encoding="utf-8")
    print(f"Preview saved to {out}")
    webbrowser.open(f"file://{out.resolve()}")
