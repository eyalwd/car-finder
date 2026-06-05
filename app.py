import json
import logging
import subprocess
import sys
import threading
import time
from functools import wraps
from pathlib import Path

from flask import (
    Flask,
    flash,
    redirect,
    render_template,
    request,
    session,
    url_for,
)

from datetime import datetime, timedelta
from config import (
    SECRET_KEY, UI_PASSWORD, DATA_DIR,
    SCRAPE_INTERVAL_OPTIONS, get_scrape_interval, set_scrape_interval,
    set_last_scrape_time, get_last_scrape_time,
)
from db import (
    init_db,
    get_all_searches,
    get_search_by_id,
    add_search,
    update_search,
    toggle_search,
    delete_search,
    get_alerts_with_details,
    get_alert_count,
    toggle_favorite,
    SORT_OPTIONS,
)
from emailer import detect_score

app = Flask(__name__)
app.secret_key = SECRET_KEY

LOG_FILE = DATA_DIR / "logs" / "scraper.log"
VEHICLE_DATA_FILE = DATA_DIR / "yad2_vehicles.json"
SCRAPER_PID_FILE = DATA_DIR / "scraper.pid"

ALERTS_PER_PAGE = 20


# ── Scheduler ──────────────────────────────────────────────
# Background thread that checks every 30s whether a scheduled
# scrape is due. Launches one-shot scrapes (no --loop).
# Survives scraper stop/crash — it will just launch the next one.

scheduler_logger = logging.getLogger("scheduler")


def _launch_scraper():
    """Launch a one-shot scraper subprocess (same as trigger_scrape but no Flask context)."""
    import shutil
    project_dir = Path(__file__).parent
    wrapper = project_dir / "run_scraper.sh"
    if wrapper.exists() and shutil.which("xvfb-run"):
        cmd = [str(wrapper)]
    else:
        cmd = [sys.executable, "scraper.py"]
    proc = subprocess.Popen(
        cmd,
        cwd=str(project_dir),
        start_new_session=True,
        stdout=subprocess.DEVNULL,
        stderr=subprocess.DEVNULL,
    )
    SCRAPER_PID_FILE.write_text(str(proc.pid))
    scheduler_logger.info(f"Scheduler launched scraper (pid={proc.pid})")


def _scheduler_loop():
    """Runs in a background thread. Checks every 30s if a scrape is due."""
    while True:
        try:
            time.sleep(30)
            interval = get_scrape_interval()
            if interval <= 0:
                continue  # manual only
            if is_scraper_running():
                continue  # already running

            last_scrape = get_last_scrape_time()
            if not last_scrape:
                continue  # never scraped, wait for manual first run

            last_dt = datetime.fromisoformat(last_scrape)
            next_dt = last_dt + timedelta(minutes=interval)
            if datetime.utcnow() >= next_dt:
                scheduler_logger.info(
                    f"Scheduled scrape due (interval={interval}m, "
                    f"last={last_scrape})"
                )
                set_last_scrape_time(datetime.utcnow().isoformat())
                _launch_scraper()
        except Exception:
            scheduler_logger.exception("Scheduler tick failed")


def is_scraper_running():
    if not SCRAPER_PID_FILE.exists():
        return False
    try:
        pid = int(SCRAPER_PID_FILE.read_text().strip())
        import os, signal
        os.kill(pid, 0)
        # Process exists — also check it's not a zombie
        try:
            result = subprocess.run(
                ["ps", "-p", str(pid), "-o", "state="],
                capture_output=True, text=True, timeout=2,
            )
            state = result.stdout.strip()
            if state.startswith("Z"):
                # Zombie process — reap it and clean up
                SCRAPER_PID_FILE.unlink(missing_ok=True)
                return False
        except Exception:
            pass
        return True
    except (ValueError, ProcessLookupError, PermissionError):
        SCRAPER_PID_FILE.unlink(missing_ok=True)
        return False


def load_vehicle_data():
    if VEHICLE_DATA_FILE.exists():
        return json.loads(VEHICLE_DATA_FILE.read_text(encoding="utf-8"))
    return {}


def get_manufacturers_list(vehicle_data):
    return sorted(
        [{"id": k, "text": v["text"]} for k, v in vehicle_data.items()],
        key=lambda x: x["text"],
    )


def get_models_list(vehicle_data, manufacturer_id):
    mfr = vehicle_data.get(manufacturer_id, {})
    models = mfr.get("models", {})
    return sorted(
        [{"id": k, "text": v} for k, v in models.items()],
        key=lambda x: x["text"],
    )


def build_filters_display(filters, vehicle_data):
    parts = []
    if filters.get("manufacturer"):
        mfr = vehicle_data.get(filters["manufacturer"], {})
        parts.append(mfr.get("text", filters["manufacturer"]))
    if filters.get("model"):
        mfr_data = vehicle_data.get(filters.get("manufacturer", ""), {})
        model_name = mfr_data.get("models", {}).get(filters["model"], filters["model"])
        parts.append(model_name)
    if filters.get("year"):
        parts.append(f"שנה: {filters['year']}")
    elif filters.get("yearFrom") or filters.get("yearTo"):
        y = f"{filters.get('yearFrom', '')}-{filters.get('yearTo', '')}"
        parts.append(f"שנה: {y}")
    if filters.get("price"):
        parts.append(f"מחיר: {filters['price']}")
    if filters.get("km"):
        parts.append(f"ק\"מ: {filters['km']}")
    if filters.get("hand"):
        hand_labels = {"0-1": "עד יד 1", "0-2": "עד יד 2", "0-3": "עד יד 3", "0-4": "עד יד 4"}
        parts.append(hand_labels.get(filters["hand"], f"יד: {filters['hand']}"))
    if filters.get("engineType"):
        engine_map = {"1101": "בנזין", "1102": "דיזל", "2101": "היברידי", "1103": "חשמלי", "2102": "היברידי דיזל"}
        ids = filters["engineType"].split(",")
        names = [engine_map.get(eid, eid) for eid in ids]
        parts.append("+".join(names))
    if filters.get("gearBox"):
        gear_names = {"102": "אוטומטי", "101": "ידני"}
        parts.append(gear_names.get(filters["gearBox"], ""))
    return " · ".join(parts) if parts else "ללא פילטרים"


def login_required(f):
    @wraps(f)
    def decorated(*args, **kwargs):
        if not session.get("authenticated"):
            return redirect(url_for("login"))
        return f(*args, **kwargs)
    return decorated


@app.route("/login", methods=["GET", "POST"])
def login():
    if session.get("authenticated"):
        return redirect(url_for("dashboard"))
    error = None
    if request.method == "POST":
        if request.form.get("password") == UI_PASSWORD:
            session["authenticated"] = True
            return redirect(url_for("dashboard"))
        error = "סיסמה שגויה"
    return render_template("login.html", error=error)


@app.route("/logout")
def logout():
    session.clear()
    return redirect(url_for("login"))


@app.route("/")
@login_required
def dashboard():
    vehicle_data = load_vehicle_data()
    searches = get_all_searches()
    for s in searches:
        filters = json.loads(s["filters"])
        s["filters_display"] = build_filters_display(filters, vehicle_data)

    last_scrape = get_last_scrape_time()
    interval = get_scrape_interval()
    next_scrape = None
    if last_scrape and interval > 0:
        try:
            last_dt = datetime.fromisoformat(last_scrape)
            from datetime import timedelta
            next_dt = last_dt + timedelta(minutes=interval)
            next_scrape = next_dt.isoformat()
        except ValueError:
            pass

    return render_template(
        "dashboard.html",
        searches=searches,
        scraper_running=is_scraper_running(),
        interval_options=SCRAPE_INTERVAL_OPTIONS,
        current_interval=interval,
        last_scrape=last_scrape,
        next_scrape=next_scrape,
    )


@app.route("/search/add", methods=["GET", "POST"])
@login_required
def add_search_page():
    vehicle_data = load_vehicle_data()

    if request.method == "POST":
        name = request.form["name"].strip()
        filters = build_filters_from_form(request.form)
        add_search(name, filters)
        flash("חיפוש נוצר בהצלחה", "success")
        return redirect(url_for("dashboard"))

    return render_template(
        "search_form.html",
        search=None,
        filters={},
        manufacturers=get_manufacturers_list(vehicle_data),
        models=[],
        vehicle_data_json=json.dumps(vehicle_data, ensure_ascii=False),
    )


@app.route("/search/<int:search_id>/edit", methods=["GET", "POST"])
@login_required
def edit_search_page(search_id):
    vehicle_data = load_vehicle_data()
    search = get_search_by_id(search_id)
    if not search:
        flash("חיפוש לא נמצא", "error")
        return redirect(url_for("dashboard"))

    filters = json.loads(search["filters"])

    if request.method == "POST":
        name = request.form["name"].strip()
        new_filters = build_filters_from_form(request.form)
        update_search(search_id, name, new_filters)
        flash("חיפוש עודכן בהצלחה", "success")
        return redirect(url_for("dashboard"))

    models = []
    if filters.get("manufacturer"):
        models = get_models_list(vehicle_data, filters["manufacturer"])

    return render_template(
        "search_form.html",
        search=search,
        filters=filters,
        manufacturers=get_manufacturers_list(vehicle_data),
        models=models,
        vehicle_data_json=json.dumps(vehicle_data, ensure_ascii=False),
    )


@app.route("/search/<int:search_id>/toggle", methods=["POST"])
@login_required
def toggle_search_route(search_id):
    toggle_search(search_id)
    flash("סטטוס החיפוש עודכן", "success")
    return redirect(url_for("dashboard"))


@app.route("/search/<int:search_id>/delete", methods=["POST"])
@login_required
def delete_search_route(search_id):
    delete_search(search_id)
    flash("חיפוש נמחק", "success")
    return redirect(url_for("dashboard"))


@app.route("/alerts")
@login_required
def alerts_page():
    page = request.args.get("page", 1, type=int)
    sort = request.args.get("sort", "date_desc")
    if sort not in SORT_OPTIONS:
        sort = "date_desc"

    total = get_alert_count()
    total_pages = max(1, (total + ALERTS_PER_PAGE - 1) // ALERTS_PER_PAGE)
    page = max(1, min(page, total_pages))

    raw_alerts = get_alerts_with_details(
        limit=ALERTS_PER_PAGE,
        offset=(page - 1) * ALERTS_PER_PAGE,
        sort=sort,
    )

    SCORE_ORDER = {"GREEN": 0, "YELLOW": 1, "UNKNOWN": 2, "RED": 3}
    alerts = []
    for a in raw_alerts:
        a["detail"] = json.loads(a["data"]) if a["data"] else {}
        a["score"] = detect_score(a.get("gemini_analysis"))
        a["created_at"] = a.get("sent_at") or ""
        alerts.append(a)

    if sort == "compatibility":
        alerts.sort(key=lambda a: SCORE_ORDER.get(a["score"], 99))
    elif sort == "favorites":
        alerts.sort(key=lambda a: (not a.get("favorited", 0), a["id"]))

    # Build sort options for template
    sort_labels = {"favorites": "מועדפים", "compatibility": "התאמה"}
    sort_options = [
        {"value": key, "label": val[0] if val else sort_labels.get(key, key)}
        for key, val in SORT_OPTIONS.items()
    ]

    return render_template(
        "alerts.html",
        alerts=alerts,
        page=page,
        total_pages=total_pages,
        sort=sort,
        sort_options=sort_options,
    )


@app.route("/listing/<int:listing_id>/favorite", methods=["POST"])
@login_required
def toggle_favorite_route(listing_id):
    favorited = toggle_favorite(listing_id)
    if request.headers.get("X-Requested-With") == "XMLHttpRequest":
        return {"favorited": favorited}
    return redirect(request.referrer or url_for("alerts_page"))


@app.route("/logs")
@login_required
def logs_page():
    log_lines = []
    if LOG_FILE.exists():
        lines = LOG_FILE.read_text(encoding="utf-8", errors="replace").splitlines()
        log_lines = lines[-200:]

    last_scrape = get_last_scrape_time()
    interval = get_scrape_interval()
    scraper_status = {
        "running": is_scraper_running(),
        "last_run": last_scrape,
        "interval": interval,
    }

    return render_template(
        "logs.html",
        log_lines=log_lines,
        scraper_status=scraper_status,
    )


@app.route("/logs/clear", methods=["POST"])
@login_required
def clear_logs():
    if LOG_FILE.exists():
        LOG_FILE.write_text("")
    flash("לוגים נוקו", "success")
    return redirect(url_for("logs_page"))


@app.route("/settings/interval", methods=["POST"])
@login_required
def update_interval():
    try:
        minutes = int(request.form.get("interval", 30))
        set_scrape_interval(minutes)
        flash("תדירות הסריקה עודכנה", "success")
    except (ValueError, TypeError):
        flash("ערך לא תקין", "error")
    return redirect(url_for("dashboard"))


@app.route("/scrape", methods=["POST"])
@login_required
def trigger_scrape():
    if is_scraper_running():
        flash("סריקה כבר רצה", "error")
        return redirect(url_for("dashboard"))
    # Reset the timer so the scheduler counts from now
    set_last_scrape_time(datetime.utcnow().isoformat())
    _launch_scraper()
    flash("סריקה הופעלה ברקע", "info")
    return redirect(url_for("dashboard"))


@app.route("/scrape/stop", methods=["POST"])
@login_required
def stop_scrape():
    import os, signal
    if not SCRAPER_PID_FILE.exists():
        flash("אין סריקה פעילה", "error")
        return redirect(url_for("dashboard"))
    try:
        pid = int(SCRAPER_PID_FILE.read_text().strip())
        # Scraper runs in its own session (start_new_session=True),
        # so killpg safely kills xvfb-run + python + chrome without touching Flask.
        pgid = os.getpgid(pid)
        os.killpg(pgid, signal.SIGTERM)
        SCRAPER_PID_FILE.unlink(missing_ok=True)
        flash("סריקה הופסקה", "success")
    except (ValueError, ProcessLookupError, PermissionError):
        SCRAPER_PID_FILE.unlink(missing_ok=True)
        flash("הסריקה כבר הסתיימה", "info")
    return redirect(url_for("dashboard"))


@app.route("/scrape/reset", methods=["POST"])
@login_required
def reset_scraper():
    """Kill all scraper-related processes, clean up locks, and reset state."""
    import os, signal
    # 1. Kill by PID if we have one
    if SCRAPER_PID_FILE.exists():
        try:
            pid = int(SCRAPER_PID_FILE.read_text().strip())
            pgid = os.getpgid(pid)
            os.killpg(pgid, signal.SIGKILL)
        except Exception:
            pass
        SCRAPER_PID_FILE.unlink(missing_ok=True)
    # 2. Kill any orphaned chromium/Xvfb processes
    for proc_name in ["chromium", "Xvfb"]:
        subprocess.run(
            ["pkill", "-9", proc_name],
            stdout=subprocess.DEVNULL, stderr=subprocess.DEVNULL,
        )
    # 3. Remove browser profile lock
    lock_file = DATA_DIR / "browser_profile" / "SingletonLock"
    if lock_file.exists() or lock_file.is_symlink():
        try:
            lock_file.unlink()
        except OSError:
            pass
    # 4. Remove stale X server lock files
    import glob
    for xlock in glob.glob("/tmp/.X*-lock"):
        try:
            Path(xlock).unlink()
        except OSError:
            pass
    flash("כל התהליכים אופסו בהצלחה", "success")
    return redirect(url_for("dashboard"))


def build_filters_from_form(form):
    filters = {}
    if form.get("manufacturer"):
        filters["manufacturer"] = form["manufacturer"]
    if form.get("model"):
        filters["model"] = form["model"]

    year_from = form.get("yearFrom", "")
    year_to = form.get("yearTo", "")
    if year_from or year_to:
        filters["year"] = f"{year_from}-{year_to}"

    price_from = form.get("priceFrom", "").strip() or "0"
    price_to = form.get("priceTo", "").strip() or "1000000"
    # Only store the filter if user changed at least one side from the default
    if not (price_from == "0" and price_to == "1000000"):
        filters["price"] = f"{price_from}-{price_to}"

    km_from = form.get("kmFrom", "").strip() or "0"
    km_to = form.get("kmTo", "").strip() or "500000"
    if not (km_from == "0" and km_to == "500000"):
        filters["km"] = f"{km_from}-{km_to}"

    if form.get("hand"):
        filters["hand"] = form["hand"]
    if form.get("gearBox"):
        filters["gearBox"] = form["gearBox"]
    engine_types = form.getlist("engineType")
    if engine_types:
        filters["engineType"] = ",".join(engine_types)
    if form.get("area"):
        filters["area"] = form["area"]

    return filters


if __name__ == "__main__":
    init_db()
    import os
    debug = os.getenv("FLASK_ENV") != "production"
    # Start the scheduler thread (daemon=True so it dies with the app)
    t = threading.Thread(target=_scheduler_loop, daemon=True)
    t.start()
    scheduler_logger.info("Scheduler thread started")
    app.run(debug=debug, host="0.0.0.0", port=5000)
