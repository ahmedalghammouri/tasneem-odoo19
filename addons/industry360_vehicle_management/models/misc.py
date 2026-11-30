from odoo import _, api, fields, models
from odoo.exceptions import AccessError

from odoo.addons.industry360_automotive.models.stock_lot import MANAGER_GROUP
from odoo.addons.industry360_automotive.models.vehicle_reservation import RESERVATION_ENGINE_CTX


class VehicleReservation(models.Model):
    _inherit = 'industry360.vehicle.reservation'

    def write(self, vals):
        # RES-02: once a reservation is active, only a Vehicle Manager can change its expiry.
        if ('date_expiry' in vals and not self.env.context.get(RESERVATION_ENGINE_CTX)
                and not self.env.su and not self.env.user.has_group(MANAGER_GROUP)
                and any(reservation.state != 'draft' for reservation in self)):
            raise AccessError(_('Only a Vehicle Manager can extend or shorten an active reservation.'))
        return super().write(vals)


class StockPicking(models.Model):
    _inherit = 'stock.picking'

    i360_vm_has_vehicles = fields.Boolean(compute='_compute_i360_vm_has_vehicles')

    @api.depends('move_line_ids.lot_id')
    def _compute_i360_vm_has_vehicles(self):
        for picking in self:
            picking.i360_vm_has_vehicles = any(picking.move_line_ids.lot_id.mapped('is_vehicle'))

    def action_i360_vm_report_defect(self):
        self.ensure_one()
        lots = self.move_line_ids.lot_id.filtered('is_vehicle')
        return {
            'type': 'ir.actions.act_window', 'name': _('Received with Defects'),
            'res_model': 'industry360.receipt.defect.wizard', 'view_mode': 'form', 'target': 'new',
            'context': {'default_picking_id': self.id,
                        'default_lot_id': lots[:1].id if len(lots) == 1 else False},
        }


class ResCompany(models.Model):
    _inherit = 'res.company'

    i360_vm_quote_photo = fields.Boolean(
        string='Vehicle Photo on Quotations', default=False,
        help='Print the main photo of each vehicle on the printed vehicle quotation.')


class ResConfigSettings(models.TransientModel):
    _inherit = 'res.config.settings'

    i360_vm_quote_photo = fields.Boolean(related='company_id.i360_vm_quote_photo', readonly=False)


class SaleOrder(models.Model):
    _inherit = 'sale.order'

    def _i360_vm_quote_photos(self):
        """(label, image) pairs for the printed quotation, when the company setting is on."""
        self.ensure_one()
        if not self.company_id.i360_vm_quote_photo:
            return []
        photos = []
        Photo = self.env['industry360.vehicle.photo'].sudo()
        for line in self.order_line.filtered(lambda l: l.product_id.is_vehicle):
            reservation = self.env['industry360.vehicle.reservation'].sudo().search(
                [('sale_line_id', '=', line.id), ('state', 'in', ('active', 'converted'))], limit=1)
            image = False
            if reservation:
                image = reservation.lot_id._i360_vm_main_photo().image_1024
            if not image:
                image = Photo.search([('product_id', '=', line.product_id.id), ('is_main', '=', True)],
                                     limit=1).image_1024 or line.product_id.image_1024
            if image:
                photos.append((line.product_id.display_name, image))
        return photos


class AccountPayment(models.Model):
    _inherit = 'account.payment'

    # Display only (Deposits list of the app); the deposit logic stays in industry360_automotive.
    i360_vm_lot_id = fields.Many2one(related='i360_reservation_id.lot_id', string='VIN')
    i360_vm_deposit_decision = fields.Selection(related='i360_sale_order_id.deposit_decision',
                                                string='Deposit Decision')
