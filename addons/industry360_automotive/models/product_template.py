from odoo import _, api, fields, models
from odoo.exceptions import ValidationError


class ProductTemplate(models.Model):
    _inherit = 'product.template'

    is_vehicle = fields.Boolean(
        string='Is a Vehicle',
        tracking=True,
        help='Each unit is a physical vehicle tracked by its VIN (serial number).',
    )

    @api.onchange('is_vehicle')
    def _onchange_is_vehicle(self):
        for template in self:
            if template.is_vehicle:
                template.is_storable = True
                template.tracking = 'serial'
                template.lot_valuated = True

    @api.constrains('is_vehicle', 'tracking')
    def _check_vehicle_tracking(self):
        for template in self:
            if template.is_vehicle and template.tracking != 'serial':
                raise ValidationError(_(
                    'Vehicle product "%(product)s" must be tracked by unique serial number (VIN).',
                    product=template.display_name,
                ))

    @api.model_create_multi
    def create(self, vals_list):
        for vals in vals_list:
            # Each vehicle keeps its own cost (valuation by serial number).
            if vals.get('is_vehicle') and vals.get('tracking') == 'serial':
                vals.setdefault('lot_valuated', True)
        return super().create(vals_list)

    def write(self, vals):
        if vals.get('is_vehicle'):
            to_enable = self.filtered(lambda t: not t.is_vehicle)
            if to_enable:
                # Existing lots get a VIN when the product becomes a vehicle:
                # refuse early, with a readable list, instead of failing on the unique index.
                self.env['stock.lot']._i360_raise_if_duplicate_vins(to_enable.ids)
        return super().write(vals)
