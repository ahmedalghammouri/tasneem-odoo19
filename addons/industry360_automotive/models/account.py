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


class PurchaseOrder(models.Model):
    _inherit = 'purchase.order'

    bank_po_number = fields.Char(string='Bank PO Number', index=True, copy=False, tracking=True)

    def _prepare_invoice(self):
        vals = super()._prepare_invoice()
        if self.bank_po_number:
            vals['bank_po_number'] = self.bank_po_number
        return vals
