"""Deposit (v0.6.0) screens, EN and AR, on tasneem_dev. Synthetic data only; nothing is confirmed.

Usage: .local\\venv\\Scripts\\python.exe tools\\screens\\dep_shots.py [en_US,ar_001] [D01 D02 ...]
For the printed documents the synthetic customers' language is switched for the shot and restored.
"""
import os
import sys
import time

from playwright.sync_api import sync_playwright

ROOT = os.path.dirname(os.path.dirname(os.path.dirname(os.path.abspath(__file__))))
PW = open(os.path.join(ROOT, '.local', 'screens_secret.txt')).read().strip()
BASE = 'http://127.0.0.1:8069'
OUT = os.path.join(ROOT, 'docs', 'manual', 'screens_dep')
os.makedirs(OUT, exist_ok=True)
DEP_APPLIED, DEP_DECISION, ORDER_PROFORMA = 4, 2, 10  # S00010: taxed quotation with a received deposit (v0.6.2)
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


def snap(pg, sid, lang, what, path, sel=None, full=False):
    if not want(sid):
        return
    if sel:
        pg.evaluate("""(s) => { const e = document.querySelector(s); if (e) {
            e.style.outline = '3px solid red'; e.style.outlineOffset = '2px'; } }""", sel)
    pg.wait_for_timeout(300)
    sfx = 'en' if lang == 'en_US' else 'ar'
    pg.screenshot(path=os.path.join(OUT, f'{sid}_{sfx}.png'), timeout=90000, full_page=full)
    pg.screenshot(path=os.path.join(OUT, f'{sid}_{sfx}.jpg'), type='jpeg', quality=80, timeout=90000, full_page=full)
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
        for _ in range(2):
            go(pg, '/odoo')

        if want('D01'):
            go(pg, '/odoo/vehicle-management')
            pg.wait_for_selector('.o_kanban_record', timeout=30000)
            pg.click('[data-menu-xmlid="industry360_vehicle_management.menu_vm_sales"]')
            settle(pg, 800)
            pg.click('[data-menu-xmlid="industry360_vehicle_management.menu_vm_deposits"]')
            settle(pg, 2000)
            snap(pg, 'D01', lang, 'Deposits list: number per branch, customer, order, VIN, journal, amount, applied, '
                 'open and status, with totals', 'Vehicle Management > Sales > Deposits')
        if want('D02'):
            go(pg, f'/odoo/action-industry360_vehicle_management.action_vm_deposits/{DEP_APPLIED}')
            settle(pg, 2000)
            pg.evaluate("""() => { const seps = [...document.querySelectorAll('.o_horizontal_separator')];
                const sep = seps.find(s => ['Application', 'التطبيق'].includes(s.innerText.trim()));
                const box = sep && (sep.closest('.o_group') || sep.parentElement);
                if (box) { box.style.outline = '3px solid red'; box.style.outlineOffset = '2px'; } }""")
            snap(pg, 'D02', lang, 'Deposit form: applied to the invoice, payment, receipt button',
                 'Sales > Deposits > a deposit')
        if want('D05'):
            go(pg, f'/odoo/action-industry360_vehicle_management.action_vm_deposits/{DEP_DECISION}')
            settle(pg, 2000)
            snap(pg, 'D05', lang, 'Deposit that needs a decision (order cancelled): Refund or Retain, Transfer, Keep '
                 'for the Order, and the activity for the branch manager', 'Sales > Deposits > Needs Decision',
                 '.alert-warning')
        if want('D06'):
            go(pg, '/odoo/action-industry360_vehicle_management.action_vm_settings')
            settle(pg, 1500)
            pg.evaluate("""() => { const s = document.querySelector('#i360_dep_mode'); if (!s) { return; }
                s.scrollIntoView({block: 'start'}); window.scrollBy(0, -80);
                [s, document.querySelector('#i360_dep_required'), document.querySelector('#i360_dep_retained_account')]
                    .forEach(e => { if (e) { e.style.outline = '3px solid red'; e.style.outlineOffset = '2px'; } }); }""")
            settle(pg, 500)
            snap(pg, 'D06', lang, 'Settings: deposit accounting (pending the accountant, FR-06), deposit required to '
                 'reserve and minimum, retained deposits account', 'Vehicle Management > Configuration > Settings')
        for sid, model, rec_id in (('D03', 'industry360.vehicle.deposit', DEP_APPLIED),
                                   ('D04', 'sale.order', ORDER_PROFORMA)):
            if not want(sid):
                continue
            partner_ids = rpc(pg, model, 'read', [[rec_id], ['partner_id']])[0]['partner_id'][:1]
            old = rpc(pg, 'res.partner', 'read', [partner_ids, ['lang']])[0]['lang']
            rpc(pg, 'res.partner', 'write', [partner_ids, {'lang': lang}])
            try:
                if sid == 'D03':
                    go(pg, f'/report/html/industry360_vehicle_management.report_vehicle_deposit/{rec_id}')
                    snap(pg, 'D03', lang, 'Deposit receipt (customer language): amount in figures and words, VIN, '
                         'payment method, received by, terms placeholder', 'Deposit > Print Receipt', full=True)
                else:
                    go(pg, f'/report/html/industry360_automotive_reports.report_vehicle_proforma/{rec_id}')
                    snap(pg, 'D04', lang, 'Pro forma with the deposits received and the balance due',
                         'Sales order > Print > Pro Forma', '.i360_proforma_deposits', full=True)
            finally:
                rpc(pg, 'res.partner', 'write', [partner_ids, {'lang': old}])
        ctx.close()
    browser.close()
print('SHOTS', sorted(manifest))
