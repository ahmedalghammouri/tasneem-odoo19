from odoo import _, api, fields, models
from odoo.exceptions import ValidationError
from odoo.tools.translate import LazyTranslate

DEFAULT_BUCKETS = '30,60,90,180'


def parse_buckets(text):
    """'30,60,90,180' -> [30, 60, 90, 180] (strictly increasing positive day limits)."""
    limits = [int(part) for part in (text or DEFAULT_BUCKETS).replace(' ', '').split(',') if part]
    if not limits or any(b <= a for a, b in zip(limits, limits[1:])) or limits[0] < 1:
        raise ValueError(text)
    return limits


_lt = LazyTranslate('odoo.addons.industry360_vehicle_crm')
T_OVER = _lt('Over %s')


def bucket_keys(limits):
    """Bucket keys in order: '000-030', '031-060', ..., 'over-180' (zero-padded so they sort)."""
    keys, low = [], 0
    for limit in limits:
        keys.append('%03d-%03d' % (low, limit))
        low = limit + 1
    keys.append('over-%03d' % limits[-1])
    return keys


def bucket_label(key, lang):
    """'000-030' -> '0-30'; 'over-180' -> 'Over 180' / «أكثر من 180» (v0.8.1: no '>' that flips in RTL)."""
    if key.startswith('over-'):
        return T_OVER._translate(lang or 'en_US') % int(key[5:])
    low, high = key.split('-')
    return '%s-%s' % (int(low), int(high))


def bucket_for(days, limits):
    keys = bucket_keys(limits)
    for limit, key in zip(limits, keys):
        if days <= limit:
            return key
    return keys[-1]


class ResCompany(models.Model):
    _inherit = 'res.company'

    i360_age_buckets = fields.Char(
        string='Stock Ageing Buckets (days)', default=DEFAULT_BUCKETS,
        help='Upper limits of the age buckets in days, separated by commas. Default 30,60,90,180 gives '
             '0-30, 31-60, 61-90, 91-180 and >180.')

    @api.constrains('i360_age_buckets')
    def _check_i360_age_buckets(self):
        for company in self:
            try:
                parse_buckets(company.i360_age_buckets)
            except ValueError:
                raise ValidationError(_('Age buckets must be increasing whole numbers of days, for example '
                                        '30,60,90,180.')) from None

    def write(self, vals):
        res = super().write(vals)
        if 'i360_age_buckets' in vals:
            self.env['stock.lot']._cron_i360_ageing()
        return res


class ResConfigSettings(models.TransientModel):
    _inherit = 'res.config.settings'

    i360_age_buckets = fields.Char(related='company_id.i360_age_buckets', readonly=False)


class StockWarehouse(models.Model):
    _inherit = 'stock.warehouse'

    i360_demo_location_id = fields.Many2one(
        'stock.location', string='Demo Cars Location', check_company=True,
        domain="[('usage', '=', 'internal'), ('company_id', '=', company_id)]",
        help='Demo cars of the branch are kept in this location.')

    @api.model
    def _i360_crm_fill_demo_locations(self):
        Location = self.env['stock.location'].sudo()
        for warehouse in self.sudo().search([('i360_demo_location_id', '=', False)]):
            demo = Location.search([('location_id', '=', warehouse.lot_stock_id.id), ('name', '=', 'Demo Cars')],
                                   limit=1) or Location.create({
                'name': 'Demo Cars', 'location_id': warehouse.lot_stock_id.id, 'usage': 'internal',
                'company_id': warehouse.company_id.id})
            warehouse.i360_demo_location_id = demo
        return True

    @api.model_create_multi
    def create(self, vals_list):
        warehouses = super().create(vals_list)
        self._i360_crm_fill_demo_locations()
        return warehouses
