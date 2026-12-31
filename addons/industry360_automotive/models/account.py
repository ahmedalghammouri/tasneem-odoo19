from odoo import fields, models


class AccountPayment(models.Model):
    _inherit = 'account.payment'

    i360_sale_order_id = fields.Many2one(
        'sale.order', string='Deposit for Order', index='btree_not_null', copy=False)
    i360_reservation_id = fields.Many2one(
        'industry360.vehicle.reservation', string='Deposit for Reservation',
        index='btree_not_null', copy=False)

    def action_i360_print_deposit_receipt(self):
        # Standard payment receipt for now; a dedicated deposit layout comes later.
        return self.env.ref('account.action_report_payment_receipt').report_action(self)


class AccountMove(models.Model):
    _inherit = 'account.move'

    bank_po_number = fields.Char(string='Bank PO Number', index=True, copy=False, tracking=True)

    def _post(self, soft=True):
        posted = super()._post(soft=soft)
        posted._i360_apply_deposits()
        return posted

    def _i360_apply_deposits(self):
        """Apply posted deposits of the related sales orders to their customer invoices.

        Uses the standard outstanding-credit reconciliation, the same as the
        "Add" button on an invoice; deposits are never turned into revenue.
        """
        for move in self.filtered(lambda m: m.move_type == 'out_invoice' and m.state == 'posted'):
            orders = move.line_ids.sale_line_ids.order_id
            deposits = orders.i360_deposit_ids.filtered(lambda p: p.state in ('in_process', 'paid') and p.move_id)
            for deposit in deposits:
                if move.payment_state in ('paid', 'in_payment', 'reversed'):
                    break
                lines = deposit.move_id.line_ids.filtered(
                    lambda l: l.account_id == deposit.destination_account_id
                    and l.account_id in move.line_ids.account_id
                    and not l.reconciled and l.balance < 0)
                for line in lines:
                    move.js_assign_outstanding_line(line.id)


class AccountMoveLine(models.Model):
    _inherit = 'account.move.line'

    def _get_cogs_value(self):
        """Cost of sales of a vehicle: the cost of its own VIN.

        Odoo books the average cost of the variant, also when every serial number is valued on its own; two cars
        of one variant bought at different prices would share one cost of sales.
        """
        self.ensure_one()
        if self.product_id.is_vehicle and self.product_id.lot_valuated:
            cost = self.sudo()._i360_vin_cost()
            if cost:
                return cost
        return super()._get_cogs_value()

    def _i360_vin_cost(self):
        sale_lines = self.sale_line_ids
        if self.move_id.move_type == 'out_refund':
            # A credit note takes back what the invoice of the same vehicle booked.
            invoices = self.move_id.reversed_entry_id or sale_lines.invoice_lines.move_id.filtered(
                lambda m: m.move_type == 'out_invoice' and m.state == 'posted')
            booked = invoices.line_ids.filtered(
                lambda l: l.display_type == 'cogs' and l.price_unit > 0 and l.cogs_origin_id.sale_line_ids & sale_lines)
            return booked[-1:].price_unit and booked[-1:].price_unit + self._i360_late_vin_cost(booked[-1:].move_id)
        lots = sale_lines.i360_reservation_ids.filtered(lambda r: r.state in ('active', 'converted')).lot_id
        if not lots or len(lots) != sum(sale_lines.mapped('product_uom_qty')):
            return 0.0
        total = 0.0
        for lot in lots:
            # A delivered vehicle left the stock at the value of its delivery; a later cost has its own entry.
            delivery = sale_lines.move_ids.move_line_ids.filtered(
                lambda ml: ml.lot_id == lot and ml.state == 'done' and ml.location_dest_id.usage == 'customer'
            ).move_id.sorted('id')[-1:]
            if delivery and lot.commercial_state == 'delivered':
                total += delivery.value / (delivery.quantity or 1.0)
            else:
                total += lot.with_company(self.company_id).standard_price
        return total / len(lots)

    def _i360_late_vin_cost(self, invoice):
        """Cost added to the cost of sales out of the stock account after this invoice, for each vehicle."""
        return 0.0


class PurchaseOrder(models.Model):
    _inherit = 'purchase.order'

    bank_po_number = fields.Char(string='Bank PO Number', index=True, copy=False, tracking=True)

    def _prepare_invoice(self):
        vals = super()._prepare_invoice()
        if self.bank_po_number:
            vals['bank_po_number'] = self.bank_po_number
        return vals
