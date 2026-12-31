from odoo import _, api, fields, models
from odoo.exceptions import ValidationError


class ResCompany(models.Model):
    _inherit = 'res.company'

    dms_owns_vehicle_sales = fields.Boolean(
        string='Vehicle Sales Owned by DMS', default=False,
        help='When enabled, vehicle sales orders are confirmed in the dealer management system; '
             'Odoo refuses to confirm them unless a Vehicle Manager flags the order as a standalone channel.')
    reservation_days = fields.Integer(
        string='Vehicle Reservation Validity (days)', default=2,
        help='Default number of days a vehicle reservation stays active.')

    i360_quote_reserve = fields.Boolean(
        string='Reserve the VIN when a Quotation is Issued', default=True,
        help='Sending a vehicle quotation, or marking it as sent, reserves its VIN for the reservation validity.')
    i360_receipt_inspection = fields.Boolean(
        string='Receipt Inspection before Sale', default=True,
        help='A vehicle received from a supplier stays on hold until its receipt inspection is recorded.')
    i360_bank_po_required = fields.Boolean(
        string='Bank PO Required before Invoicing', default=True,
        help='A financed sale cannot be invoiced before its Bank PO number is entered.')
    i360_bill_variance_check = fields.Boolean(
        string='Approve Vendor Bill Differences', default=True,
        help='A vendor bill whose price or quantity differs from the purchase order is posted only after a '
             'purchase manager approves the differences.')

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
    i360_quote_reserve = fields.Boolean(related='company_id.i360_quote_reserve', readonly=False)
    i360_receipt_inspection = fields.Boolean(related='company_id.i360_receipt_inspection', readonly=False)
    i360_bank_po_required = fields.Boolean(related='company_id.i360_bank_po_required', readonly=False)
    i360_bill_variance_check = fields.Boolean(related='company_id.i360_bill_variance_check', readonly=False)
