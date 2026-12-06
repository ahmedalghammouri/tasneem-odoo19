"""Vehicle Management Phase 3 screens (test drives, leads, overview, ageing), EN and AR, on tasneem_dev.
Synthetic data only; read-only except the overlap attempt, which is refused and leaves nothing behind.

Usage: .local\\venv\\Scripts\\python.exe tools\\screens\\crm_shots.py [en_US,ar_001] [T01 T02 ...]
"""
import os
import sys
import time

from playwright.sync_api import sync_playwright

ROOT = os.path.dirname(os.path.dirname(os.path.dirname(os.path.abspath(__file__))))
PW = open(os.path.join(ROOT, '.local', 'screens_secret.txt')).read().strip()
BASE = 'http://127.0.0.1:8069'
OUT = os.path.join(ROOT, 'docs', 'manual', 'screens_crm')
os.makedirs(OUT, exist_ok=True)
LANGS = sys.argv[1].split(',') if len(sys.argv) > 1 else ['en_US', 'ar_001']
ONLY = set(sys.argv[2:])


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


def snap(pg, sid, lang, sel=None, full=False):
    if sel:
        pg.evaluate("""(s) => { document.querySelectorAll(s).forEach(e => {
            e.style.outline = '3px solid red'; e.style.outlineOffset = '2px'; }); }""", sel)
    pg.wait_for_timeout(300)
    sfx = 'en' if lang == 'en_US' else 'ar'
    pg.screenshot(path=os.path.join(OUT, f'{sid}_{sfx}.png'), timeout=90000, full_page=full)
    pg.screenshot(path=os.path.join(OUT, f'{sid}_{sfx}.jpg'), type='jpeg', quality=80, timeout=90000, full_page=full)
    print('shot', sid, sfx, flush=True)


def go(pg, url, ms=1800):
    pg.goto(BASE + url, timeout=90000)
    settle(pg, ms)


def tall(pg, height):
    pg.set_viewport_size({'width': 1440, 'height': height})
    settle(pg, 600)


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
        for _ in range(2):
            go(pg, '/odoo')
        drives = {d['state']: d['id'] for d in rpc(pg, 'industry360.test.drive', 'search_read', [[]],
                                                   {'fields': ['state'], 'order': 'id desc'})}
        returned = rpc(pg, 'industry360.test.drive', 'search', [[['state', '=', 'returned']]])[0]

        if want('T06'):
            go(pg, '/odoo/vehicle-overview', 2500)
            snap(pg, 'T06', lang, '.o_i360_tile_available, .o_i360_tile_deals')
        if want('T01'):
            go(pg, '/odoo/test-drives', 2500)
            snap(pg, 'T01', lang, '.o_calendar_renderer .fc-event')
        if want('T02'):
            go(pg, f'/odoo/test-drives/{drives["out"]}')
            snap(pg, 'T02', lang, '.o_statusbar_status')
        if want('T03'):
            # A new booking of the same demo car for the same time: the server refuses it on save.
            booked = rpc(pg, 'industry360.test.drive', 'read', [[drives['booked']],
                         ['lot_id', 'date_start', 'date_end', 'company_id', 'licence_number', 'licence_expiry']])[0]
            customer = rpc(pg, 'res.partner', 'search', [[['name', '=', 'Demo Customer 06 (synthetic)']]])[0]
            go(pg, '/odoo/test-drives')
            pg.evaluate('''(b) => odoo.__WOWL_DEBUG__.root.env.services.action.doAction({
                type: 'ir.actions.act_window', res_model: 'industry360.test.drive', views: [[false, 'form']],
                target: 'current', context: {default_lot_id: b.lot_id[0], default_partner_id: b.customer,
                default_company_id: b.company_id[0], default_date_start: b.date_start, default_date_end: b.date_end,
                default_licence_number: b.licence_number, default_licence_expiry: b.licence_expiry}})''',
                        dict(booked, customer=customer))
            settle(pg, 2000)
            pg.click('.o_form_button_save')
            settle(pg, 2000)
            snap(pg, 'T03', lang, '.o_dialog .modal-content')
            pg.keyboard.press('Escape')
            settle(pg, 500)
            try:
                pg.click('.o_form_button_cancel', timeout=3000)
            except Exception:
                pass
        if want('T04'):
            # The printed form follows the customer's language: an Arabic customer for the Arabic shot.
            partner = rpc(pg, 'industry360.test.drive', 'read', [[returned], ['partner_id']])[0]['partner_id'][0]
            old = rpc(pg, 'res.partner', 'read', [[partner], ['lang']])[0]['lang']
            rpc(pg, 'res.partner', 'write', [[partner], {'lang': lang}])
            try:
                go(pg, f'/report/html/industry360_vehicle_crm.report_test_drive/{returned}')
                snap(pg, 'T04', lang, '.i360_placeholder', full=True)
            finally:
                rpc(pg, 'res.partner', 'write', [[partner], {'lang': old}])
        if want('T05'):
            lead = rpc(pg, 'crm.lead', 'search', [[['name', '=', 'Sedan B test drive (synthetic)']]])[0]
            tall(pg, 1150)
            go(pg, f'/odoo/crm/{lead}')
            pg.click('.o_notebook_headers a[name="i360_vehicle_interest"]')
            settle(pg, 800)
            snap(pg, 'T05', lang, '.o_notebook .tab-pane.active, button[name="action_i360_book_test_drive"], '
                                  'button[name="action_i360_new_deal"], button[name="action_i360_tradein_evaluation"]')
            tall(pg, 900)
        if want('T07'):
            go(pg, '/odoo/action-industry360_vehicle_management.action_vm_stock_ageing', 2500)
            snap(pg, 'T07', lang, '.o_pivot table thead')
        ctx.close()
    browser.close()
