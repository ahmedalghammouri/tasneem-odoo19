"""Write addons/<module>/i18n/ar.po from the module's .pot.

Translations come from the ar.po files already in the repository, then tools/i18n/ar_terms.py
(AR for new terms, OVERRIDES per module). Run inside the Odoo container:
    docker compose run --rm -T --entrypoint python3 odoo /mnt/extra-addons/../tools/i18n/make_ar_po.py
or from the host with any Python 3: python tools/i18n/make_ar_po.py
Untranslated msgids are listed in .local/ar_missing_<module>.txt.
"""
import os
import re
import sys

HERE = os.path.dirname(os.path.abspath(__file__))
ROOT = os.path.dirname(os.path.dirname(HERE))
ADDONS = os.path.join(ROOT, 'addons')
MODULES = ['industry360_automotive', 'industry360_tasneem_setup', 'industry360_chery_dms',
           'industry360_tasneem_migration', 'industry360_vehicle_management',
           'industry360_automotive_reports', 'industry360_automotive_service', 'industry360_vehicle_deals', 'industry360_vehicle_crm', 'industry360_finance_hr',
           'industry360_finance_controls', 'industry360_hr_controls', 'industry360_tasneem_standards']
sys.path.insert(0, HERE)
from ar_terms import AR, OVERRIDES, REPLACE  # noqa: E402


def unquote(s):
    return s.replace('\\"', '"').replace('\\n', '\n').replace('\\\\', '\\')


def quote(s):
    return s.replace('\\', '\\\\').replace('"', '\\"').replace('\n', '\\n')


def entries(path):
    """Yield (block_lines, msgid, msgstr_index) for each entry of a .po/.pot file."""
    text = open(path, encoding='utf-8').read().replace('\r\n', '\n')
    for block in text.split('\n\n'):
        lines = block.split('\n')
        starts = [k for k, line in enumerate(lines) if line.startswith('msgid ')]
        if not starts:
            yield lines, None, None
            continue
        i = starts[0]
        j = next(k for k, line in enumerate(lines) if line.startswith('msgstr '))
        msgid = ''.join(unquote(re.match(r'^(?:msgid )?"(.*)"$', line).group(1)) for line in lines[i:j])
        yield lines, msgid, j


def msgstr_of(lines, j):
    return ''.join(unquote(re.match(r'^(?:msgstr )?"(.*)"$', line).group(1)) for line in lines[j:]
                   if line.startswith('"') or line.startswith('msgstr '))


known = {}
for module in MODULES:
    po = os.path.join(ADDONS, module, 'i18n', 'ar.po')
    if os.path.exists(po):
        for lines, msgid, j in entries(po):
            if msgid:
                value = msgstr_of(lines, j)
                if value and msgid not in OVERRIDES.get(module, {}):
                    known.setdefault(msgid, value)
known.update(AR)

os.makedirs(os.path.join(ROOT, '.local'), exist_ok=True)
total = 0
for module in MODULES:
    pot = os.path.join(ADDONS, module, 'i18n', f'{module}.pot')
    if not os.path.exists(pot):
        continue
    out, missing = [], []
    own = {}
    own_po = os.path.join(ADDONS, module, 'i18n', 'ar.po')
    if os.path.exists(own_po):
        for lines, msgid, j in entries(own_po):
            if msgid and msgstr_of(lines, j):
                own[msgid] = msgstr_of(lines, j)
    for lines, msgid, j in entries(pot):
        if msgid is None:
            out.append('\n'.join(lines))
            continue
        if msgid == '':
            header = '\n'.join(lines)
            if 'Language: ar' not in header:
                header = header.replace('"Language: \\n"', '"Language: ar\\n"')
                if 'Language: ar' not in header:
                    header = header.replace('"Content-Type:', '"Language: ar\\n"\n"Content-Type:')
            out.append(header)
            continue
        value = OVERRIDES.get(module, {}).get(msgid) or own.get(msgid) or AR.get(msgid) or known.get(msgid)
        for old, new in REPLACE:
            value = value.replace(old, new) if value else value
        if not value:
            missing.append(msgid)
            value = ''
        out.append('\n'.join(lines[:j] + ['msgstr "%s"' % quote(value)]))
    with open(os.path.join(ADDONS, module, 'i18n', 'ar.po'), 'w', encoding='utf-8', newline='\n') as fh:
        fh.write('\n\n'.join(out))
    with open(os.path.join(ROOT, '.local', f'ar_missing_{module}.txt'), 'w', encoding='utf-8') as fh:
        fh.write('\n=====\n'.join(missing))
    total += len(missing)
    print(module, 'missing', len(missing))
print('TOTAL MISSING', total)
