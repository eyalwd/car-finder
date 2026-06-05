import asyncio
import json
import random
import re
import logging
from pathlib import Path
from urllib.parse import urlencode

import nodriver as uc

from config import YAD2_BASE_URL, YAD2_ITEM_URL, SCRAPE_JITTER_MINUTES, DATA_DIR, get_scrape_interval, set_last_scrape_time
from db import (
    init_db,
    get_active_searches,
    get_listing_by_yad2_id,
    upsert_listing,
    create_alert,
    update_alert_analysis,
)
from analyzer import analyze_listing
from emailer import send_digest

LOG_DIR = DATA_DIR / "logs"
LOG_DIR.mkdir(exist_ok=True)
SCRAPER_PID_FILE = DATA_DIR / "scraper.pid"

logging.basicConfig(
    level=logging.INFO,
    format="%(asctime)s [%(levelname)s] %(message)s",
    handlers=[
        logging.StreamHandler(),
        logging.FileHandler(LOG_DIR / "scraper.log", encoding="utf-8"),
    ],
)
log = logging.getLogger(__name__)

BROWSER_PROFILE_DIR = "data/browser_profile"


def extract_next_data(html):
    match = re.search(
        r'<script\s+id="__NEXT_DATA__"\s+type="application/json">(.*?)</script>',
        html,
        re.DOTALL,
    )
    if not match:
        return None
    return json.loads(match.group(1))


def build_search_url(filters, page=1):
    params = dict(filters)
    if page > 1:
        params["page"] = str(page)
    # Yad2 expects literal commas (not %2C) in multi-value params like engineType
    return f"{YAD2_BASE_URL}?{urlencode(params, safe=',')}"


async def fetch_page(browser, tab, url, max_retries=2):
    for attempt in range(max_retries + 1):
        delay = random.uniform(2.0, 5.0)
        await asyncio.sleep(delay)

        try:
            await tab.get(url)
            await asyncio.sleep(3)
        except Exception as e:
            log.warning(f"  Tab navigation failed ({e}), opening new tab...")
            try:
                tab = await browser.get(url)
                await asyncio.sleep(3)
            except Exception as e2:
                log.error(f"  New tab also failed: {e2}")
                if attempt < max_retries:
                    continue
                raise

        try:
            for _ in range(10):
                source = await tab.get_content()
                if "__NEXT_DATA__" in source:
                    return source, tab
                title = await tab.evaluate("document.title")
                if "captcha" in title.lower() or "shield" in title.lower():
                    log.warning(f"  Bot validation detected, waiting...")
                    await asyncio.sleep(5)
                else:
                    await asyncio.sleep(2)
        except Exception as e:
            log.warning(f"  Page read failed ({e}), will retry...")
            if attempt < max_retries:
                # Get a fresh tab for retry
                try:
                    tab = await browser.get("about:blank")
                except Exception:
                    pass
                continue
            raise

        if attempt < max_retries:
            log.warning(f"  No data found, retrying (attempt {attempt + 1})...")

    raise Exception("Could not get page with __NEXT_DATA__ after retries")


def parse_feed_page(html):
    next_data = extract_next_data(html)
    if not next_data:
        log.error("Could not find __NEXT_DATA__ in page")
        return [], None

    queries = (
        next_data.get("props", {})
        .get("pageProps", {})
        .get("dehydratedState", {})
        .get("queries", [])
    )
    if not queries:
        log.error("No queries found in dehydratedState")
        return [], None

    data = queries[0].get("state", {}).get("data", {})
    pagination = data.get("pagination", {})

    listings = []
    if "ads" in data and data["ads"]:
        listings.extend(data["ads"])
    else:
        for category in ["private", "commercial", "platinum", "boost", "solo"]:
            if category in data and data[category]:
                listings.extend(data[category])

    return listings, pagination


def parse_detail_page(html):
    next_data = extract_next_data(html)
    if not next_data:
        return None

    queries = (
        next_data.get("props", {})
        .get("pageProps", {})
        .get("dehydratedState", {})
        .get("queries", [])
    )
    if not queries:
        return None

    return queries[0].get("state", {}).get("data", {})


def extract_detail_info(detail):
    meta = detail.get("metaData", {})
    dates = detail.get("dates", {})
    spec = detail.get("specification", {})

    return {
        "token": detail.get("token"),
        "price": detail.get("price"),
        "manufacturer": detail.get("manufacturer", {}),
        "model": detail.get("model", {}),
        "subModel": detail.get("subModel", {}),
        "year": detail.get("vehicleDates", {}).get("yearOfProduction"),
        "hand": detail.get("hand", {}),
        "engineType": detail.get("engineType", {}),
        "engineVolume": detail.get("engineVolume"),
        "horsePower": detail.get("horsePower"),
        "km": detail.get("km"),
        "gearBox": detail.get("gearBox", {}),
        "color": detail.get("color", {}),
        "seats": detail.get("seats"),
        "numberOfDoors": detail.get("numberOfDoors"),
        "bodyType": detail.get("bodyType", {}),
        "carFamilyType": detail.get("carFamilyType", []),
        "area": detail.get("address", {}).get("area", {}),
        "owner": detail.get("owner", {}),
        "originalOwner": detail.get("originalOwner", {}),
        "description": meta.get("description", ""),
        "coverImage": meta.get("coverImage"),
        "images": meta.get("images", []),
        "tags": detail.get("tags", []),
        "carTag": detail.get("carTag", []),
        "adType": detail.get("adType"),
        "createdAt": dates.get("createdAt"),
        "updatedAt": dates.get("updatedAt"),
        "specification": spec,
        "abovePrice": detail.get("abovePrice"),
    }


async def scrape_search(search, browser, tab):
    search_id = search["id"]
    search_name = search["name"]
    filters = json.loads(search["filters"])

    log.info(f"Scraping search: {search_name} (id={search_id})")

    flagged = []
    page_num = 1

    while True:
        url = build_search_url(filters, page_num)
        log.info(f"  Fetching page {page_num}: {url}")

        try:
            html, tab = await fetch_page(browser, tab, url)
        except Exception as e:
            log.error(f"  Failed to fetch page {page_num}: {e}")
            break

        listings, pagination = parse_feed_page(html)

        if not listings:
            log.info(f"  No listings found on page {page_num}")
            break

        log.info(f"  Found {len(listings)} listings on page {page_num}")

        seen_tokens = {item["token"] for item in flagged}

        for listing in listings:
            token = listing.get("token")
            price = listing.get("price")

            if not token or token in seen_tokens:
                continue
            seen_tokens.add(token)

            log.info(f"    Scanning listing: {token}")
            existing = get_listing_by_yad2_id(token, search_id)

            if existing is None:
                flagged.append({
                    "token": token,
                    "price": price,
                    "alert_type": "new",
                    "price_before": None,
                })
                log.info(f"    NEW: {token} — {price} NIS")
            elif existing["price"] != price:
                flagged.append({
                    "token": token,
                    "price": price,
                    "alert_type": "price_change",
                    "price_before": existing["price"],
                })
                log.info(f"    PRICE CHANGE: {token} — {existing['price']} → {price} NIS")

        total_pages = pagination.get("totalPages", 1) if pagination else 1
        if page_num >= total_pages:
            break
        page_num += 1

    return flagged, tab


async def fetch_detail(token, browser, tab):
    url = f"{YAD2_ITEM_URL}/{token}"
    log.info(f"  Fetching detail: {url}")

    try:
        html, tab = await fetch_page(browser, tab, url)
    except Exception as e:
        log.error(f"  Failed to fetch detail for {token}: {e}")
        return None, tab

    detail = parse_detail_page(html)
    if not detail:
        log.error(f"  Could not parse detail page for {token}")
        return None, tab

    return extract_detail_info(detail), tab


def cleanup_chrome():
    """Remove stale locks so Chrome and Xvfb can start cleanly."""
    import glob
    # Remove Chrome profile lock
    profile_lock = Path(BROWSER_PROFILE_DIR) / "SingletonLock"
    if profile_lock.exists() or profile_lock.is_symlink():
        log.info("Removing stale Chrome profile lock")
        try:
            profile_lock.unlink()
        except OSError:
            pass
    # Remove stale X server lock files that prevent xvfb-run from finding a display
    for lock in glob.glob("/tmp/.X*-lock"):
        log.info(f"Removing stale X lock: {lock}")
        try:
            Path(lock).unlink()
        except OSError:
            pass


async def run_scraper():
    from datetime import datetime
    init_db()
    set_last_scrape_time(datetime.utcnow().isoformat())

    searches = get_active_searches()

    if not searches:
        log.info("No active searches found")
        return []

    log.info(f"Running scraper for {len(searches)} active search(es)")

    cleanup_chrome()

    # Use Playwright's Chromium (non-snap) to avoid AppArmor issues when
    # launched from systemd. Falls back to system chromium if not found.
    pw_chrome = Path.home() / ".cache/ms-playwright/chromium-1223/chrome-linux/chrome"
    browser_path = str(pw_chrome) if pw_chrome.exists() else None

    browser = await uc.start(
        headless=False,
        user_data_dir=BROWSER_PROFILE_DIR,
        browser_executable_path=browser_path,
        browser_args=[
            "--no-sandbox",
            "--disable-gpu",
        ],
    )
    tab = await browser.get("about:blank")
    all_alerts = []

    try:
        for search in searches:
            search_id = search["id"]
            flagged, tab = await scrape_search(search, browser, tab)

            for item in flagged:
                detail, tab = await fetch_detail(item["token"], browser, tab)
                if not detail:
                    continue

                listing_id = upsert_listing(
                    yad2_id=item["token"],
                    search_id=search_id,
                    data=detail,
                    price=item["price"],
                )
                alert_id = create_alert(
                    listing_id=listing_id,
                    alert_type=item["alert_type"],
                    price_before=item["price_before"],
                    price_after=item["price"],
                )

                analysis = analyze_listing(detail)
                if analysis:
                    update_alert_analysis(alert_id, analysis)

                all_alerts.append({
                    "listing_id": listing_id,
                    "alert_id": alert_id,
                    "alert_type": item["alert_type"],
                    "price_before": item["price_before"],
                    "price_after": item["price"],
                    "detail": detail,
                    "search_name": search["name"],
                    "gemini_analysis": analysis,
                })
    finally:
        browser.stop()

    log.info(f"Scraper complete. {len(all_alerts)} new alert(s) found.")

    if all_alerts:
        send_digest(all_alerts)

    return all_alerts


def print_alerts(alerts):
    if not alerts:
        print("No new alerts.")
        return

    print(f"\n{'='*60}")
    print(f"ALERTS SUMMARY: {len(alerts)} listing(s)")
    print(f"{'='*60}")
    for alert in alerts:
        d = alert["detail"]
        mfr = d.get("manufacturer", {}).get("text", "?")
        model = d.get("model", {}).get("text", "?")
        year = d.get("year", "?")
        price = alert["price_after"]
        km = d.get("km", "?")
        gear = d.get("gearBox", {}).get("text", "?")
        color = d.get("color", {}).get("text", "?")
        hand = d.get("hand", {}).get("text", "?")
        engine = d.get("engineType", {}).get("text", "?")
        desc = d.get("description", "")[:150]
        token = d.get("token", "?")
        alert_type = alert["alert_type"]

        print(f"\n[{alert_type.upper()}] {mfr} {model} {year}")
        print(f"  Price: {price:,} NIS")
        if alert_type == "price_change":
            print(f"  Was: {alert['price_before']:,} NIS")
        print(f"  KM: {km:,}" if isinstance(km, int) else f"  KM: {km}")
        current_owner = d.get("owner", {}).get("text", "?")
        original_owner = d.get("originalOwner", {}).get("text", "")

        print(f"  Hand: {hand}")
        print(f"  Current ownership: {current_owner}")
        if original_owner and original_owner != current_owner:
            print(f"  Original ownership: {original_owner}")
        print(f"  Gear: {gear}")
        print(f"  Engine: {engine}")
        print(f"  Color: {color}")
        print(f"  Description: {desc}...")
        print(f"  Link: https://www.yad2.co.il/vehicles/item/{token}")
        print(f"  Search: {alert['search_name']}")
        analysis = alert.get("gemini_analysis")
        if analysis:
            print(f"\n  AI Analysis:\n  {analysis.replace(chr(10), chr(10) + '  ')}")


async def run_loop():
    """Run the scraper in a loop, re-reading the interval each cycle."""
    import os, signal

    SCRAPER_PID_FILE.write_text(str(os.getpid()))

    def _cleanup(signum, frame):
        log.info(f"Received signal {signum}, shutting down loop")
        SCRAPER_PID_FILE.unlink(missing_ok=True)
        raise SystemExit(0)

    signal.signal(signal.SIGTERM, _cleanup)
    signal.signal(signal.SIGINT, _cleanup)

    try:
        while True:
            try:
                alerts = await run_scraper()
                print_alerts(alerts)
            except Exception:
                log.exception("Scraper cycle failed")

            interval = get_scrape_interval()
            if interval == 0:
                log.info("Interval set to manual — exiting loop")
                break
            jitter = random.uniform(-SCRAPE_JITTER_MINUTES, SCRAPE_JITTER_MINUTES)
            sleep_minutes = max(1, interval + jitter)
            log.info(f"Next scrape in {sleep_minutes:.0f} minutes (interval={interval}m, jitter={jitter:+.1f}m)")
            await asyncio.sleep(sleep_minutes * 60)
    finally:
        SCRAPER_PID_FILE.unlink(missing_ok=True)


if __name__ == "__main__":
    import os as _os
    import sys as _sys

    if "--loop" in _sys.argv:
        log.info("Starting scraper in loop mode")
        asyncio.run(run_loop())
    else:
        SCRAPER_PID_FILE.write_text(str(_os.getpid()))
        try:
            alerts = asyncio.run(run_scraper())
            print_alerts(alerts)
        finally:
            SCRAPER_PID_FILE.unlink(missing_ok=True)
