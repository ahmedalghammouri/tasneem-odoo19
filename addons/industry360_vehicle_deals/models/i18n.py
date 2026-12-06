"""Texts addressed to one person (activities) are written in that person's language, with amounts formatted
with grouping and the currency in that language (v0.8.1)."""
from odoo.tools.translate import LazyGettext, LazyTranslate

_lt = LazyTranslate('odoo.addons.industry360_vehicle_deals')

T_DISC_SUMMARY = _lt('Approve discount on %(order)s')
T_DISC_NOTE = _lt('Discount %(amount)s (%(pct)s%%) of list price %(list)s; %(level)s approval needed.')
T_TRADEIN_SUMMARY = _lt('Approve trade-in %(name)s')
T_TRADEIN_NOTE = _lt('%(make)s %(model)s, offered %(value)s.')


def tr(term, lang, **params):
    """Translate a lazy term into ``lang``; parameters may be lazy terms or callables taking the language."""
    lang = lang or 'en_US'
    text = term._translate(lang) if isinstance(term, LazyGettext) else term
    values = {}
    for key, value in params.items():
        if isinstance(value, LazyGettext):
            value = value._translate(lang)
        elif callable(value):
            value = value(lang)
        values[key] = value
    return text % values if values else text


def money(currency, amount):
    """Parameter for ``tr``: the amount formatted in the target language."""
    return lambda lang: currency.with_context(lang=lang).format(amount)


def selection_label(record, field, key):
    """Parameter for ``tr``: the label of a selection value in the target language."""
    return lambda lang: dict(record._fields[field]._description_selection(record.with_context(lang=lang).env)).get(key, key)


def activity_for(record, user, summary, note=None, **params):
    """One To-Do for ``user`` in ``user``'s language (not repeated with the same summary)."""
    text = tr(summary, user.lang, **params)
    if record.activity_ids.filtered(lambda a: a.user_id == user and a.summary == text):
        return False
    return record.sudo().activity_schedule('mail.mail_activity_data_todo', user_id=user.id, summary=text,
                                           note=tr(note, user.lang, **params) if note else '')
