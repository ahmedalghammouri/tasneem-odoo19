"""T-201: issuing a vehicle quotation reserves its VIN automatically (2 days by default)."""
from odoo import _, api, fields, models
from odoo.exceptions import UserError

LINE_SYNC_CTX = 'i360_vin_sync'


class SaleOrder(models.Model):
    _inherit = 'sale.order'

    def _i360_needs_controls(self):
        """Vehicle deals with a customer (not the at-cost sales that move a vehicle between branches)."""
        return self.filtered(lambda o: o.i360_has_vehicle and not o.i360_internal_transfer)

    def _i360_reserve_line_vins(self, required=True):
        """Reserve the VIN chosen on each vehicle line that has no active reservation yet."""
        for line in self._i360_needs_controls()._i360_vehicle_lines():
            missing = int(line.product_uom_qty) - len(
                line.i360_reservation_ids.filtered(lambda r: r.state == 'active'))
            if missing <= 0:
                continue
            if line.i360_vin_id and missing == 1:
                line._i360_reserve(line.i360_vin_id)
            elif required:
                raise UserError(_(
                    'Choose the VIN on line "%(product)s" before issuing quotation %(order)s: issuing it reserves '
                    'the vehicle for the customer. For more than one vehicle on a line, use "Reserve VIN" for each.',
                    product=line.product_id.display_name, order=line.order_id.name))

    def _i360_on_quotation_issued(self):
        """Hook: the quotation was just given to the customer (status Quotation Sent)."""
        self.filtered('company_id.i360_quote_reserve')._i360_reserve_line_vins()

    def action_quotation_send(self):
        # Say what is missing before the email is written, not after.
        for order in self.filtered(lambda o: o.state == 'draft' and o.company_id.i360_quote_reserve):
            for line in order._i360_needs_controls()._i360_vehicle_lines():
                if not line.i360_vin_id and not line.i360_reservation_ids.filtered(lambda r: r.state == 'active'):
                    raise UserError(_('Choose the VIN on line "%s" before sending the quotation.',
                                      line.product_id.display_name))
        return super().action_quotation_send()

    @api.model_create_multi
    def create(self, vals_list):
        orders = super().create(vals_list)
        orders.filtered(lambda o: o.state == 'sent')._i360_needs_controls()._i360_on_quotation_issued()
        return orders

    def write(self, vals):
        issued = self.filtered(lambda o: o.state != 'sent') if vals.get('state') == 'sent' else self.browse()
        res = super().write(vals)
        if issued:
            issued._i360_needs_controls()._i360_on_quotation_issued()
        return res

    def action_confirm(self):
        # A VIN chosen on a quotation confirmed at once is reserved here; the confirmation check follows.
        self.filtered(lambda o: o.state in ('draft', 'sent'))._i360_reserve_line_vins(required=False)
        return super().action_confirm()


class SaleOrderLine(models.Model):
    _inherit = 'sale.order.line'

    i360_vin_id = fields.Many2one(
        'stock.lot', string='VIN', copy=False, index='btree_not_null', ondelete='restrict',
        help='The vehicle offered. Issuing the quotation reserves it for the validity set in the settings.')

    @api.onchange('product_id')
    def _onchange_i360_vin_product(self):
        if self.i360_vin_id and self.i360_vin_id.product_id != self.product_id:
            self.i360_vin_id = False

    @api.constrains('i360_vin_id', 'product_id')
    def _check_i360_vin_product(self):
        for line in self.filtered('i360_vin_id'):
            if line.i360_vin_id.product_id != line.product_id:
                raise UserError(_('Vehicle %(vin)s is not a %(product)s.', vin=line.i360_vin_id.name,
                                  product=line.product_id.display_name))

    def _i360_reserve(self, lot):
        self.ensure_one()
        order = self.order_id
        reservation = self.env['industry360.vehicle.reservation'].with_company(order.company_id).create({
            'lot_id': lot.id, 'partner_id': order.partner_id.id, 'sale_order_id': order.id,
            'sale_line_id': self.id, 'user_id': order.user_id.id or self.env.user.id})
        reservation.action_reserve()
        return reservation

    def write(self, vals):
        changed = self.browse()
        if 'i360_vin_id' in vals and not self.env.context.get(LINE_SYNC_CTX):
            changed = self.filtered(lambda l: l.i360_vin_id.id != vals['i360_vin_id'])
            if changed.filtered(lambda l: l.order_id.state == 'sale'):
                raise UserError(_('The VIN of a confirmed order cannot be changed.'))
        res = super().write(vals)
        for line in changed.filtered(lambda l: l.product_uom_qty == 1):
            stale = line.i360_reservation_ids.filtered(
                lambda r: r.state == 'active' and r.lot_id != line.i360_vin_id)
            stale.action_cancel(reason=_('Another VIN was chosen on the quotation.'))
            if (line.i360_vin_id and line.order_id.state == 'sent' and line.company_id.i360_quote_reserve
                    and not line.i360_reservation_ids.filtered(lambda r: r.state == 'active')):
                line._i360_reserve(line.i360_vin_id)
        return res


class VehicleReservation(models.Model):
    _inherit = 'industry360.vehicle.reservation'

    def action_reserve(self):
        res = super().action_reserve()
        # The VIN shown on a one-vehicle line is always the one reserved for it.
        for reservation in self.filtered(lambda r: r.sale_line_id.product_uom_qty == 1):
            line = reservation.sale_line_id
            if line.i360_vin_id != reservation.lot_id and line.order_id.state in ('draft', 'sent'):
                line.with_context(**{LINE_SYNC_CTX: True}).i360_vin_id = reservation.lot_id
        return res
