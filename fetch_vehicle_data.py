"""
One-time script to fetch all Yad2 manufacturer/model data.
Saves to data/yad2_vehicles.json.

Usage: python fetch_vehicle_data.py
"""

import asyncio
import json
import logging
import re
from pathlib import Path

import nodriver as uc

logging.basicConfig(level=logging.INFO, format="%(asctime)s [%(levelname)s] %(message)s")
log = logging.getLogger(__name__)

OUTPUT = Path("data/yad2_vehicles.json")
URL = "https://www.yad2.co.il/vehicles/cars"

JS_GET_MANUFACTURERS = """
(() => {
    const box = document.querySelector('[class*="image-select-box"]');
    if (!box) return JSON.stringify({error: 'no manufacturer box'});
    const labels = box.querySelectorAll('label[data-testid="check-button"]');
    const items = Array.from(labels).map(l => {
        const cb = l.querySelector('input[type="checkbox"]');
        return {id: cb.value, text: l.textContent.trim()};
    }).filter(m => m.text);
    return JSON.stringify(items);
})()
"""

JS_SELECT_MANUFACTURER = """
((mfrId) => {
    const box = document.querySelector('[class*="image-select-box"]');
    const labels = box.querySelectorAll('label[data-testid="check-button"]');
    for (const l of labels) {
        const cb = l.querySelector('input[type="checkbox"]');
        if (cb.value === mfrId) {
            cb.click();
            return 'selected';
        }
    }
    return 'not_found';
})('%s')
"""

JS_DESELECT_MANUFACTURER = """
((mfrId) => {
    const box = document.querySelector('[class*="image-select-box"]');
    const labels = box.querySelectorAll('label[data-testid="check-button"]');
    for (const l of labels) {
        const cb = l.querySelector('input[type="checkbox"]');
        if (cb.value === mfrId && cb.checked) {
            cb.click();
            return 'deselected';
        }
    }
    return 'not_found';
})('%s')
"""

JS_GET_MODELS = """
(() => {
    const box = document.querySelector('[class*="vehicle-model"]');
    if (!box) return JSON.stringify({error: 'no model box'});
    const labels = box.querySelectorAll('label[data-testid="check-button"]');
    const items = Array.from(labels).map(l => {
        const cb = l.querySelector('input[type="checkbox"]');
        return {id: cb.value, text: l.textContent.trim()};
    }).filter(m => m.text);
    return JSON.stringify(items);
})()
"""

JS_OPEN_MFR_DROPDOWN = """
(() => {
    const box = document.querySelector('[class*="image-select-box"]');
    const toggle = box.querySelector('[class*="toggleButton"]');
    if (toggle) { toggle.click(); return 'opened'; }
    return 'no toggle';
})()
"""

JS_CLOSE_DROPDOWNS = """
(() => {
    const resets = document.querySelectorAll('[class*="toggleButton"][class*="collapsed"]');
    document.body.click();
    return 'closed';
})()
"""


async def main():
    log.info("Starting browser...")
    browser = await uc.start(headless=False, user_data_dir="data/browser_profile")
    tab = await browser.get(URL)
    await asyncio.sleep(5)

    log.info("Opening manufacturer dropdown...")
    await tab.evaluate(JS_OPEN_MFR_DROPDOWN)
    await asyncio.sleep(1)

    mfr_json = await tab.evaluate(JS_GET_MANUFACTURERS)
    manufacturers = json.loads(mfr_json)
    log.info(f"Found {len(manufacturers)} manufacturers")

    result = {}

    for i, mfr in enumerate(manufacturers):
        mfr_id = mfr["id"]
        mfr_text = mfr["text"]

        log.info(f"[{i+1}/{len(manufacturers)}] {mfr_text} (id={mfr_id})")

        await tab.evaluate(JS_SELECT_MANUFACTURER % mfr_id)
        await asyncio.sleep(0.3)

        models_json = await tab.evaluate(JS_GET_MODELS)
        models = json.loads(models_json)

        if isinstance(models, dict) and "error" in models:
            log.warning(f"  Error getting models: {models['error']}")
            models = []

        result[mfr_id] = {
            "text": mfr_text,
            "models": {m["id"]: m["text"] for m in models},
        }
        log.info(f"  {len(models)} models")

        await tab.evaluate(JS_DESELECT_MANUFACTURER % mfr_id)
        await asyncio.sleep(0.2)

    OUTPUT.parent.mkdir(exist_ok=True)
    OUTPUT.write_text(json.dumps(result, ensure_ascii=False, indent=2), encoding="utf-8")
    log.info(f"Saved {len(result)} manufacturers to {OUTPUT}")

    total_models = sum(len(v["models"]) for v in result.values())
    log.info(f"Total: {len(result)} manufacturers, {total_models} models")

    browser.stop()


if __name__ == "__main__":
    asyncio.run(main())
