"""Vehicle Management Phase 2 (deals) screens, EN and AR, on tasneem_dev. Synthetic data only; read-only.

Usage: .local\\venv\\Scripts\\python.exe tools\\screens\\deal_shots.py [en_US,ar_001] [G01 G02 ...]
"""
import os
import sys
import time

from playwright.sync_api import sync_playwright

ROOT = os.path.dirname(os.path.dirname(os.path.dirname(os.path.abspath(__file__))))
PW = open(os.path.join(ROOT, '.local', 'screens_secret.txt')).read().strip()
BASE = 'http://127.0.0.1:8069'
OUT = os.path.join(ROOT, 'docs', 'manual', 'screens_deals')
os.makedirs(OUT, exist_ok=True)
LANGS = sys.argv[1].split(',') if len(sys.argv) > 1 else ['en_US', 'ar_001']
ONLY = set(sys.argv[2:])
REFS = {'A': 'DEMO-DEAL-A', 'B': 'DEMO-DEAL-B', 'C': 'DEMO-DEAL-C', 'D': 'DEMO-DEAL-D'}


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


def outline(pg, sel):
    pg.evaluate("""(s) => { document.querySelectorAll(s).forEach(e => {
        e.style.outline = '3px solid red'; e.style.outlineOffset = '2px'; }); }""", sel)


def snap(pg, sid, lang, sel=None, full=False):
    if sel:
        outline(pg, sel)
    pg.wait_for_timeout(300)
    sfx = 'en' if lang == 'en_US' else 'ar'
    pg.screenshot(path=os.path.join(OUT, f'{sid}_{sfx}.png'), timeout=90000, full_page=full)
    pg.screenshot(path=os.path.join(OUT, f'{sid}_{sfx}.jpg'), type='jpeg', quality=80, timeout=90000, full_page=full)
    print('shot', sid, sfx)


def go(pg, url, ms=1800):
    pg.goto(BASE + url, timeout=90000)
    settle(pg, ms)


def tab(pg, name):
    pg.click(f'.o_notebook_headers a[name="{name}"]')
    settle(pg, 800)


def tall(pg, height):
    pg.set_viewport_size({'width': 1440, 'height': height})
    settle(pg, 800)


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
        deal = {k: rpc(pg, 'sale.order', 'search', [[['client_order_ref', '=', v]]])[0] for k, v in REFS.items()}
        tradeins = rpc(pg, 'industry360.vehicle.tradein', 'search_read', [[]], {'fields': ['state'], 'order': 'id'})
        ti = {t['state']: t['id'] for t in tradeins}

        if want('G01'):
            go(pg, '/odoo/vehicle-deals', 2500)
            snap(pg, 'G01', lang, '.o_kanban_record:has(.text-danger)')
        if want('G02') or want('G04'):
            go(pg, f'/odoo/vehicle-deals/{deal["A"]}')
            if want('G04'):
                snap(pg, 'G04', lang, '.o_field_widget[name="order_line"]')
            if want('G02'):
                tall(pg, 1250)
                tab(pg, 'breakdown')
                snap(pg, 'G02', lang, '.o_notebook .tab-pane.active .o_group:first-child')
                tall(pg, 900)
        if want('G03'):
            go(pg, f'/odoo/vehicle-deals/{deal["A"]}')
            tab(pg, 'breakdown')
            outline(pg, 'button[name="action_i360_open_reason_wizard"]')
            snap(pg, 'G03', lang, '.o_group[name="discount_approval"], div[name="discount_approval"]')
        if want('G03b'):
            go(pg, f'/odoo/vehicle-deals/{deal["B"]}')
            tab(pg, 'breakdown')
            snap(pg, 'G03b', lang, '.o_group[name="discount_approval"], div[name="discount_approval"]')
        if want('G05'):
            go(pg, f'/odoo/vehicle-deals/{deal["C"]}')
            tall(pg, 1200)
            tab(pg, 'documents')
            snap(pg, 'G05', lang, '.alert-danger')
            tall(pg, 900)
        if want('G06'):
            handover = rpc(pg, 'industry360.vehicle.handover', 'search',
                           [[['sale_order_id.i360_payment_type', '=', 'finance'], ['state', '=', 'done']]])[0]
            go(pg, f'/odoo/industry360.vehicle.handover/{handover}')
            tall(pg, 2000)
            snap(pg, 'G06', lang, '[name="i360_dealer_fields"], .o_field_widget[name="i360_checklist_line_ids"]')
            tall(pg, 900)
        if want('G07'):
            tall(pg, 1300)
            go(pg, f'/odoo/trade-ins/{ti["evaluated"]}')
            snap(pg, 'G07', lang, '.o_field_widget[name="condition_line_ids"]')
            tall(pg, 900)
        if want('G08'):
            go(pg, f'/odoo/trade-ins/{ti["received"]}')
            tab(pg, 'intake')
            snap(pg, 'G08', lang, '.alert-warning, .oe_button_box')
        if want('G08b'):
            go(pg, '/odoo/used-cars', 2500)
            snap(pg, 'G08b', lang)
        if want('G09'):
            go(pg, f'/odoo/vehicle-deals/{deal["D"]}')
            tab(pg, 'fnc03')
            snap(pg, 'G09', lang, '.o_field_widget[name="i360_fnc_difference"], .alert-danger')
        if want('G10'):
            partner = rpc(pg, 'sale.order', 'read', [[deal['D']], ['partner_id']])[0]['partner_id'][0]
            old = rpc(pg, 'res.partner', 'read', [[partner], ['lang']])[0]['lang']
            rpc(pg, 'res.partner', 'write', [[partner], {'lang': lang}])
            try:
                go(pg, f'/report/html/industry360_automotive_reports.report_vehicle_proforma/{deal["D"]}')
                snap(pg, 'G10', lang, '.i360_proforma_financing', full=True)
            finally:
                rpc(pg, 'res.partner', 'write', [[partner], {'lang': old}])
        ctx.close()
    browser.close()
