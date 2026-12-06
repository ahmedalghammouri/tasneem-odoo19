"""SYNTHETIC demo only (v0.8.1): the chatter of the demo records reads in Arabic for the Arabic demo users.
Messages written by the demo flow (run as the English superuser) are rewritten from their English source
templates into the Arabic translations shipped with the modules. Idempotent: an Arabic body no longer matches."""
import re

from markupsafe import Markup

from odoo import api, models
from odoo.tools.translate import code_translations

MODELS = ['sale.order', 'account.move', 'stock.lot', 'crm.lead', 'industry360.test.drive',
          'industry360.vehicle.tradein', 'industry360.vehicle.handover', 'industry360.vehicle.deposit',
          'stock.picking', 'purchase.order']
MODULES = ['mail', 'sale', 'account', 'crm', 'stock', 'purchase', 'industry360_automotive',
           'industry360_vehicle_management', 'industry360_vehicle_deals', 'industry360_vehicle_crm']
LANG = 'ar_001'
# English templates of v0.7.0/v0.8.0 that changed in v0.8.1 (still found on records written before).
LEGACY = {
    'Follow up test drive %s': 'متابعة تجربة القيادة %s',
    'Call %s about the test drive.': 'اتصل بـ %s بخصوص تجربة القيادة.',
    'Approve trade-in %s': 'اعتماد سيارة الاستبدال %s',
    'Approve discount on %s': 'اعتماد الخصم على %s',
    'Invoice %s paid': 'تم سداد الفاتورة %s',
    'Test drive %(ref)s returned: %(car)s, %(km)s km. %(note)s': 'عادت تجربة القيادة %(ref)s: %(car)s، %(km)s كم. %(note)s',
    'Test drive %(ref)s booked with demo car %(car)s.': 'حُجزت تجربة القيادة %(ref)s بسيارة التجربة %(car)s.',
    'Invoice Created': 'تم إنشاء الفاتورة',
    'Vendor Bill Created': 'تم إنشاء فاتورة المورد',
}
# Phrases inside core message templates (HTML kept as it is).
PHRASES = [
    (r'To-Do\s*done', 'تم إنجاز المهمة'),
    (r'This journal entry has been created from:', 'تم إنشاء هذا القيد المحاسبي من:'),
    (r'^<p>Invoice Created</p>$|^Invoice Created$', 'تم إنشاء الفاتورة'),
    (r'^<p>Vendor Bill Created</p>$|^Vendor Bill Created$', 'تم إنشاء فاتورة المورد'),
    (r'A new lead has been created (?:لـ|for) the team', 'تم إنشاء عميل محتمل جديد لفريق'),
    (r'Automatically generated from (.+?) of company (.+?)\.', r'أُنشئ تلقائيًا من \1 للشركة \2.'),
    (r'\(Customer،', '(العميل،'),
    (r'\(Authorized Agent،', '(وكيل مفوض،'),
    (r'القيد المحاسبي تم إنشائها', 'تم إنشاء القيد المحاسبي'),
]
PARAM = re.compile(r'%\((\w+)\)s|%s')


def _template_regex(source):
    """'Invoice %s paid' -> ^Invoice (?P<p0>.+?) paid$"""
    parts, last, index, seen = [], 0, 0, set()
    for match in PARAM.finditer(source):
        parts.append(re.escape(source[last:match.start()]))
        name = match.group(1) or 'p%d' % index
        parts.append('(?P=%s)' % name if name in seen else '(?P<%s>.+?)' % name)
        seen.add(name)
        index += 1
        last = match.end()
    parts.append(re.escape(source[last:]))
    try:
        return re.compile('^' + ''.join(parts) + '$', re.S)
    except re.error:
        return None


class ResCompanyChatter(models.Model):
    _inherit = 'res.company'

    @api.model
    def _i360_demo_arabic_chatter(self):
        if not self.env['res.lang']._lang_get(LANG):
            return True
        templates = {}
        for module in MODULES:
            for source, target in code_translations.get_python_translations(module, LANG).items():
                if target and PARAM.search(source) and len(source) > 6:
                    templates[source] = target
        templates.update(LEGACY)
        compiled = [(regex, src, dst) for src, dst in templates.items() if (regex := _template_regex(src))]
        descriptions = {}
        Model = self.env['ir.model'].sudo()
        for model in Model.search([('model', 'in', MODELS + ['sale.order.line'])]):
            descriptions[model.with_context(lang='en_US').name] = model.with_context(lang=LANG).name
        Message = self.env['mail.message'].sudo()
        messages = Message.search([('model', 'in', MODELS), ('message_type', '=', 'notification')])
        for message in messages:
            body = str(message.body or '')
            text = re.sub(r'<[^>]+>', '', body).strip()
            new = self._i360_ar_text(text, compiled, descriptions)
            if new and new != text:
                message.body = Markup('<p>%s</p>') % new
                continue
            fixed = body
            for pattern, arabic in PHRASES:
                fixed = re.sub(pattern, arabic, fixed)
            if fixed != body:
                message.body = Markup(fixed)
        # Approval To-Dos written before v0.8.1 (raw amounts): written again in the approver's language.
        from odoo.addons.industry360_vehicle_deals.models.i18n import (
            T_DISC_NOTE, T_DISC_SUMMARY, activity_for, money, selection_label)
        for tradein in self.env['industry360.vehicle.tradein'].sudo().search([('state', '=', 'evaluated')]):
            if tradein.activity_ids.filtered(lambda a: re.search(r'\d\.\d\b', str(a.note or ''))):
                tradein.activity_ids.unlink()
                tradein._i360_request_approval()
        for order in self.env['sale.order'].sudo().search([('i360_disc_state', '=', 'requested')]):
            olds = order.activity_ids.filtered(lambda a: re.search(r'[A-Za-z]{4}', a.summary or ''))
            if olds:
                user = olds[:1].user_id
                olds.unlink()
                activity_for(order, user, T_DISC_SUMMARY, T_DISC_NOTE, order=order.name,
                             amount=money(order.currency_id, order.i360_disc_amount), pct=order.i360_disc_pct,
                             list=money(order.currency_id, order.i360_list_total),
                             level=selection_label(order, 'i360_disc_level_required', order.i360_disc_level_required))
        # Open To-Dos of Arabic users, written before v0.8.1 in English.
        for activity in self.env['mail.activity'].sudo().search([('res_model', 'in', MODELS)]):
            if (activity.user_id.lang or '') != LANG:
                continue
            vals = {}
            summary = self._i360_ar_text(activity.summary or '', compiled, descriptions)
            if summary:
                vals['summary'] = summary
            note = re.sub(r'<[^>]+>', '', str(activity.note or '')).strip()
            note_ar = self._i360_ar_text(note, compiled, descriptions)
            if note_ar:
                vals['note'] = Markup('<p>%s</p>') % note_ar
            if vals:
                activity.write(vals)
        # Tracked selection values ("Finance", "Cash", ...) in Arabic.
        for value in self.env['mail.tracking.value'].sudo().search([('mail_message_id', 'in', messages.ids),
                                                                     ('field_id.ttype', '=', 'selection')]):
            field = value.field_id
            records = self.env[field.model]
            if field.name not in records._fields:
                continue
            en = dict(records._fields[field.name]._description_selection(records.with_context(lang='en_US').env))
            ar = dict(records._fields[field.name]._description_selection(records.with_context(lang=LANG).env))
            mapping = {en[key]: ar[key] for key in en if key in ar}
            vals = {}
            for col in ('old_value_char', 'new_value_char'):
                if value[col] in mapping and mapping[value[col]] != value[col]:
                    vals[col] = mapping[value[col]]
            if vals:
                value.write(vals)
        return True

    @api.model
    def _i360_ar_text(self, text, compiled, descriptions):
        if not text or re.search('[؀-ۿ]', text) and not text.endswith('تم إنشائها'):
            return False
        if text in LEGACY and not PARAM.search(text):
            return LEGACY[text]
        # "<model> created" (also Odoo's half-translated "<English model> تم إنشائها").
        for suffix in (' created', ' تم إنشائها'):
            if text.endswith(suffix) and text[:-len(suffix)] in descriptions:
                return 'تم إنشاء %s' % descriptions[text[:-len(suffix)]]
        for regex, _source, target in compiled:
            match = regex.match(text)
            if not match:
                continue
            groups = match.groupdict()
            positional = [groups[k] for k in sorted(k for k in groups if re.fullmatch(r'p\d+', k))]
            named = {k: v for k, v in groups.items() if not re.fullmatch(r'p\d+', k)}
            try:
                result = target % tuple(positional) if positional and not named else target % named
            except (TypeError, KeyError, ValueError):
                continue
            # Only a real Arabic text counts (a generic template can match with an untranslated target).
            if result != text and re.search('[؀-ۿ]', target):
                return result
        if text.startswith('A new lead has been created for the team'):
            team = re.search(r'"(.+)"', text)
            return 'تم إنشاء عميل محتمل جديد لفريق «%s».' % (team.group(1) if team else '')
        return False
