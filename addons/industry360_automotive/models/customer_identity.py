"""T-203: one record per customer. A new contact with a phone, ID, commercial registration or VAT number
that is already registered is refused, and the message opens the existing record."""
import re

from odoo import _, api, fields, models
from odoo.exceptions import AccessError, RedirectWarning

from .stock_lot import MANAGER_GROUP

SKIP_CTX = 'i360_skip_duplicate_check'
DIGITS = str.maketrans('٠١٢٣٤٥٦٧٨٩۰۱۲۳۴۵۶۷۸۹', '01234567890123456789')
KEY_FIELDS = ('i360_phone_key', 'i360_id_key', 'i360_cr_key', 'i360_vat_key')
MIN_LENGTH = 7  # shorter values are placeholders, not identifiers


def phone_key(value):
    """Last nine digits, so 05x, 5x, +966 5x and 00966 5x compare equal."""
    digits = re.sub(r'\D', '', (value or '').translate(DIGITS))
    return digits[-9:] if len(digits) >= 9 else False


def number_key(value):
    text = re.sub(r'[^0-9A-Z]', '', (value or '').translate(DIGITS).upper())
    return text if len(text) >= MIN_LENGTH else False


class ResPartner(models.Model):
    _inherit = 'res.partner'

    i360_national_id = fields.Char(string='National ID / Iqama', tracking=True)
    i360_duplicate_reason = fields.Char(
        string='Reason to Keep a Duplicate', copy=False, tracking=True,
        help='Filled in by a Vehicle Manager to allow a second record with the same phone or number.')
    i360_phone_key = fields.Char(compute='_compute_i360_identity_keys', store=True, index='btree_not_null')
    i360_id_key = fields.Char(compute='_compute_i360_identity_keys', store=True, index='btree_not_null')
    i360_cr_key = fields.Char(compute='_compute_i360_identity_keys', store=True, index='btree_not_null')
    i360_vat_key = fields.Char(compute='_compute_i360_identity_keys', store=True, index='btree_not_null')

    @api.depends('phone', 'i360_national_id', 'company_registry', 'vat')
    def _compute_i360_identity_keys(self):
        for partner in self:
            partner.i360_phone_key = phone_key(partner.phone)
            partner.i360_id_key = number_key(partner.i360_national_id)
            partner.i360_cr_key = number_key(partner.company_registry)
            partner.i360_vat_key = number_key(partner.vat)

    @api.model
    def _i360_find_by_identity(self, exclude=(), **keys):
        """The registered top-level contact with one of these keys: (partner, key name) or (empty, False)."""
        Partner = self.sudo()
        for name in KEY_FIELDS:
            if not keys.get(name):
                continue
            # Branches share the numbers of their company: company records are not customers.
            match = Partner.search([(name, '=', keys[name]), ('parent_id', '=', False), ('id', 'not in', list(exclude)),
                                    ('ref_company_ids', '=', False)], limit=1)
            if match:
                return match.sudo(self.env.su), name
        return self.browse(), False

    @api.model
    def _i360_key_label(self, name):
        return {'i360_phone_key': _('phone number'), 'i360_id_key': _('national ID or Iqama'),
                'i360_cr_key': _('commercial registration'), 'i360_vat_key': _('VAT number')}[name]

    def _i360_check_duplicates(self):
        if self.env.su or self.env.context.get(SKIP_CTX):
            return
        for partner in self:
            if partner.parent_id or partner.i360_duplicate_reason or partner.sudo().ref_company_ids \
                    or partner.sudo().user_ids:
                continue
            match, name = self._i360_find_by_identity(
                exclude=partner.ids, **{key: partner[key] for key in KEY_FIELDS})
            if match:
                raise RedirectWarning(
                    _('This %(key)s is already registered for %(name)s. Use the existing record instead of a new one. '
                      'A Vehicle Manager can keep both by entering a reason.',
                      key=self._i360_key_label(name), name=match.sudo().display_name),
                    {'type': 'ir.actions.act_window', 'res_model': 'res.partner', 'res_id': match.id,
                     'view_mode': 'form', 'views': [(False, 'form')], 'target': 'current',
                     'name': _('Existing Customer')},
                    _('Open the Existing Record'))

    def _i360_check_duplicate_reason(self, vals_list):
        if any(vals.get('i360_duplicate_reason') for vals in vals_list) and not self.env.su \
                and not self.env.user.has_group(MANAGER_GROUP):
            raise AccessError(_('Only a Vehicle Manager can allow a duplicate customer.'))

    @api.model_create_multi
    def create(self, vals_list):
        self._i360_check_duplicate_reason(vals_list)
        partners = super().create(vals_list)
        partners._i360_check_duplicates()
        return partners

    def write(self, vals):
        self._i360_check_duplicate_reason([vals])
        res = super().write(vals)
        if {'phone', 'i360_national_id', 'company_registry', 'vat', 'parent_id', 'i360_duplicate_reason'} & set(vals):
            self._i360_check_duplicates()
        return res
