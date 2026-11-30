"""Vehicle Management (Phase 1) screens, EN and AR. Synthetic data only; nothing is confirmed.

Usage: .local\\venv\\Scripts\\python.exe tools\\screens\\vm_shots.py [en_US,ar_001] [P01 P02 ...]
Reads the synthetic screenshot user's password from .local\\screens_secret.txt (not in git).
"""
import io
import os
import sys
import time

from PIL import Image
from playwright.sync_api import sync_playwright

ROOT = os.path.dirname(os.path.dirname(os.path.dirname(os.path.abspath(__file__))))
PW = open(os.path.join(ROOT, '.local', 'screens_secret.txt')).read().strip()
BASE = 'http://127.0.0.1:8069'
OUT = os.path.join(ROOT, 'docs', 'manual', 'screens_vm')
os.makedirs(OUT, exist_ok=True)
LOT, LOT_HOLD, RECEIPT = 22, 25, 11
LANGS = sys.argv[1].split(',') if len(sys.argv) > 1 else ['en_US', 'ar_001']
ONLY = set(sys.argv[2:])
manifest = {}


def want(sid):
    return not ONLY or sid in ONLY


def rpc(pg, model, method, args, kwargs=None):
    return pg.evaluate(
        """async ([m, f, a, k]) => { const r = await fetch('/web/dataset/call_kw/' + m + '/' + f, {method: 'POST',
        headers: {'Content-Type': 'application/json'}, body: JSON.stringify({jsonrpc: '2.0', method: 'call',
        params: {model: m, method: f, args: a, kwargs: k}})}); const j = await r.json();
        if (j.error) { throw new Error(JSON.stringify(j.error.data.message)); } return j.result; }""",
        [model, method, args, kwargs or {}])


def settle(pg, ms=1500):
    try:
        pg.wait_for_load_state('networkidle', timeout=15000)
    except Exception:
        pass
    pg.wait_for_timeout(ms)


def snap(pg, sid, lang, what, path, sel=None):
    if not want(sid):
        return
    if sel:
        pg.evaluate("""(s) => { const e = document.querySelector(s); if (e) {
            e.style.outline = '3px solid red'; e.style.outlineOffset = '2px'; } }""", sel)
    pg.wait_for_timeout(300)
    sfx = 'en' if lang == 'en_US' else 'ar'
    pg.screenshot(path=os.path.join(OUT, f'{sid}_{sfx}.png'), timeout=90000)
    pg.screenshot(path=os.path.join(OUT, f'{sid}_{sfx}.jpg'), type='jpeg', quality=80, timeout=90000)
    manifest[sid] = (what, path)


def go(pg, url):
    pg.goto(BASE + url, timeout=90000)
    settle(pg)


with sync_playwright() as p:
    browser = p.chromium.launch(channel='chrome', headless=True)
    for lang in LANGS:
        ctx = browser.new_context(viewport={'width': 1440, 'height': 900})
        pg = ctx.new_page()
        pg.goto(BASE + '/web/login?db=tasneem_dev', timeout=90000)
        pg.fill('input[name="login"]', 'uat_screens')
        pg.fill('input[name="password"]', PW)
        pg.press('input[name="password"]', 'Enter', no_wait_after=True)
        time.sleep(4)
        ctx.add_cookies([{'name': 'cids', 'value': '1-2-3', 'url': BASE}])
        go(pg, '/odoo')
        uid = rpc(pg, 'res.users', 'search', [[['login', '=', 'uat_screens']]])[0]
        rpc(pg, 'res.users', 'write', [[uid], {'lang': lang}])
        for _ in range(2):  # the first page after a language switch can keep the old direction
            go(pg, '/odoo')
        T = (lambda en, ar: en if lang == 'en_US' else ar)

        go(pg, '/odoo')
        snap(pg, 'P01', lang, 'Home screen with the Vehicle Management app icon', 'Home',
             'a.o_app[data-menu-xmlid="industry360_vehicle_management.menu_vm_root"]')

        go(pg, '/odoo/vehicle-management')
        pg.wait_for_selector('.o_kanban_record', timeout=30000)
        settle(pg)
        if want('P02'):
            pg.click('[data-menu-xmlid="industry360_vehicle_management.menu_vm_vehicles_root"]')
            settle(pg, 800)
            snap(pg, 'P02', lang, 'The app menu: Vehicles (All Vehicles, Reservations, Inspections, Handovers, '
                 'VIN Corrections), Sales, Reporting, Configuration', 'Vehicle Management > Vehicles menu',
                 '.o-dropdown--menu')
            pg.keyboard.press('Escape')
            settle(pg, 500)
        snap(pg, 'P03', lang, 'Vehicles kanban: photo, specification, colour, VIN, branch, location, price, '
             'days in stock and stage (On Hold in red)', 'Vehicle Management > Vehicles > All Vehicles')

        if want('P04') or want('P05') or want('P06'):
            go(pg, f'/odoo/vehicle-management/{LOT}')
            settle(pg, 2500)
            snap(pg, 'P04', lang, 'Vehicle form: stage bar, header buttons, smart buttons, main photo with the '
                 'gallery strip', 'All Vehicles > open a vehicle', '.o_form_statusbar')
            pg.click('.o_notebook a[name="photos"]')
            settle(pg)
            pg.evaluate("document.querySelector('.o_i360_vm_gallery').scrollIntoView({block: 'start'})")
            pg.wait_for_timeout(500)
            snap(pg, 'P05', lang, 'Photos tab: photos grouped by type, star for the main photo, drag to reorder, '
                 'add photos, specification photos', 'Vehicle > Photos', '.o_i360_vm_gallery')
            pg.click('.o_i360_vm_tile_img')
            settle(pg)
            snap(pg, 'P06', lang, 'Full-screen photo viewer with zoom and previous/next',
                 'Vehicle > Photos > click a photo')
            pg.keyboard.press('Escape')
            settle(pg, 500)

        if want('P07') or want('P08'):
            go(pg, f'/odoo/action-stock.action_picking_tree_all/{RECEIPT}')
            settle(pg)
            snap(pg, 'P07', lang, 'Validated vehicle receipt (Inventory) with the Received with Defects button',
                 'Inventory > Operations > Receipts > a validated vehicle receipt',
                 'button[name="action_i360_vm_report_defect"]')
            pg.click('button[name="action_i360_vm_report_defect"]')
            settle(pg)
            pg.click('.modal-content div[name="lot_id"] input')
            settle(pg, 800)
            pg.click('.o-autocomplete--dropdown-menu li a')
            settle(pg, 800)
            pg.fill('.modal-content div[name="note"] textarea',
                    T('Scratch on the rear door (synthetic)', 'خدش في الباب الخلفي (اصطناعي)'))
            buffer = io.BytesIO()
            Image.new('RGB', (640, 400), (180, 60, 60)).save(buffer, format='JPEG')
            pg.set_input_files('.modal-content div[name="attachment_ids"] input[type="file"]',
                               files=[{'name': 'damage_synthetic.jpg', 'mimeType': 'image/jpeg',
                                       'buffer': buffer.getvalue()}])
            settle(pg, 1500)
            snap(pg, 'P08', lang, 'Received with Defects: VIN, note and damage photo (puts the VIN On Hold, '
                 'manager activity); not confirmed', 'Receipt > Received with Defects', '.modal-content')
            pg.keyboard.press('Escape')
            settle(pg, 500)

        if want('P09'):
            go(pg, f'/odoo/vehicle-management/{LOT_HOLD}')
            settle(pg, 2500)
            snap(pg, 'P09', lang, 'Vehicle On Hold: On Hold step and ribbon, hold type, reason, who and when; '
                 'Release for Vehicle Managers', 'All Vehicles > a vehicle on hold', '.o_form_statusbar')

        if want('P10'):
            go(pg, '/odoo/vehicle-management')
            pg.wait_for_selector('.o_kanban_record', timeout=30000)
            pg.click('[data-menu-xmlid="industry360_vehicle_management.menu_vm_vehicles_root"]')
            settle(pg, 800)
            pg.click('[data-menu-xmlid="industry360_vehicle_management.menu_vm_reservations"]')
            settle(pg, 2000)
            snap(pg, 'P10', lang, 'Reservations list inside the app', 'Vehicle Management > Vehicles > Reservations')

        if want('P11'):
            go(pg, '/odoo/vehicle-management')
            pg.wait_for_selector('.o_kanban_record', timeout=30000)
            pg.click('[data-menu-xmlid="industry360_vehicle_management.menu_vm_sales"]')
            settle(pg, 800)
            pg.click('[data-menu-xmlid="industry360_vehicle_management.menu_vm_deposits"]')
            settle(pg, 2000)
            snap(pg, 'P11', lang, 'Deposits list inside the app (Sales > Deposits)', 'Vehicle Management > Sales > Deposits')
        ctx.close()
    browser.close()

if not ONLY:
    with open(os.path.join(OUT, 'manifest.txt'), 'w', encoding='utf-8') as fh:
        for sid in sorted(manifest):
            fh.write(f'{sid} | {manifest[sid][0]} | {manifest[sid][1]}\n')
print('SHOTS', sorted(manifest))
