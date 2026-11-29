from odoo import _, api, fields, models
from odoo.exceptions import ValidationError


class ResCompany(models.Model):
    _inherit = 'res.company'

    dms_owns_vehicle_sales = fields.Boolean(
        string='Vehicle Sales Owned by DMS', default=False,
        help='When enabled, vehicle sales orders are confirmed in the dealer management system; '
             'Odoo refuses to confirm them unless a Vehicle Manager flags the order as a standalone channel.')
    reservation_days = fields.Integer(
        string='Vehicle Reservation Validity (days)', default=3,
        help='Default number of days a vehicle reservation stays active.')

    @api.constrains('reservation_days')
    def _check_reservation_days(self):
        if any(company.reservation_days < 1 for company in self):
            raise ValidationError(_('The reservation validity must be at least one day.'))


class ResConfigSettings(models.TransientModel):
    _inherit = 'res.config.settings'

    dms_owns_vehicle_sales = fields.Boolean(
        related='company_id.dms_owns_vehicle_sales', readonly=False)
    reservation_days = fields.Integer(
        related='company_id.reservation_days', readonly=False)
