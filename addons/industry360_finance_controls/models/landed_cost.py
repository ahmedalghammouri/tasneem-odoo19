"""T-224 / D-11: a cost that arrives after the vehicle was sold goes to the cost of sales of the same VIN.

Odoo adds a landed cost to the stock account only for quantity still in stock. For a VIN that was delivered the
cost stays on the account of the cost line, and for a VIN invoiced but not yet delivered it would stay in stock
after the cost of sales was booked. Both are moved to the cost of sales account of the vehicle.
"""
from odoo import Command, _, api, fields, models


class StockLandedCost(models.Model):
    _inherit = 'stock.landed.cost'

    i360_late_move_id = fields.Many2one('account.move', string='Cost of Sales Entry', readonly=True, copy=False,
                                        help='Cost that arrived after these vehicles were sold.')
    i360_late_vins = fields.Char(string='Sold before this Cost', readonly=True, copy=False)
    i360_bill_amount = fields.Monetary(string='Billed', compute='_compute_i360_bill', currency_field='currency_id')
    i360_bill_difference = fields.Monetary(string='Difference from the Bill', compute='_compute_i360_bill',
                                           currency_field='currency_id')
    i360_shipment = fields.Char(string='Shipment', compute='_compute_i360_shipment')

    @api.depends('vendor_bill_id.state', 'vendor_bill_id.line_ids.balance', 'amount_total', 'cost_lines.price_unit')
    def _compute_i360_bill(self):
        for cost in self:
            bill = cost.vendor_bill_id
            cost.i360_bill_amount = sum(bill.line_ids.filtered('is_landed_costs_line').mapped('balance')) if bill else 0.0
            cost.i360_bill_difference = cost.amount_total - cost.i360_bill_amount

    def _compute_i360_shipment(self):
        for cost in self:
            orders = cost.sudo().picking_ids.move_ids.purchase_line_id.order_id
            names = [o.i360_bill_of_lading or o.i360_vessel or o.name for o in orders]
            cost.i360_shipment = ', '.join(dict.fromkeys(names)) or False

    def _i360_late_lines(self):
        """[(adjustment line, lot, amount, credit account)] for the VINs of this cost that were already sold."""
        self.ensure_one()
        late = []
        for line in self.valuation_adjustment_lines.filtered(lambda l: l.move_id and l.product_id.is_vehicle):
            lots = line.move_id.move_line_ids.lot_id
            accounts = line.product_id.product_tmpl_id.with_company(self.company_id).get_product_accounts()
            if not lots or line.product_id.with_company(self.company_id).valuation != 'real_time':
                continue
            share = line.additional_landed_cost / (line.quantity or 1.0)
            for lot in lots:
                left = self.env['stock.move.line'].sudo().search_count([
                    ('lot_id', '=', lot.id), ('state', '=', 'done'), ('company_id', '=', self.company_id.id),
                    ('location_dest_id.usage', '=', 'customer'), ('date', '>=', line.move_id.date)])
                back = self.env['stock.move.line'].sudo().search_count([
                    ('lot_id', '=', lot.id), ('state', '=', 'done'), ('company_id', '=', self.company_id.id),
                    ('location_id.usage', '=', 'customer'), ('date', '>=', line.move_id.date)])
                if left > back:
                    cost_product = line.cost_line_id.product_id.with_company(self.company_id)
                    source = line.cost_line_id.account_id or cost_product._get_product_accounts()['expense']
                elif self._i360_invoiced(lot):
                    source = accounts.get('stock_valuation')
                else:
                    continue
                late.append((line, lot, share, source, accounts.get('expense')))
        return late

    def _i360_invoiced(self, lot):
        sale_lines = lot.sudo().reservation_ids.filtered(
            lambda r: r.state in ('active', 'converted') and r.sale_order_id.company_id == self.company_id).sale_line_id
        invoices = sale_lines.invoice_lines.move_id.filtered(lambda m: m.state == 'posted')
        return len(invoices.filtered(lambda m: m.move_type == 'out_invoice')) > len(
            invoices.filtered(lambda m: m.move_type == 'out_refund'))

    def compute_landed_cost(self):
        if self._i360_finance_only():
            self.check_access('write')
            return self.sudo().compute_landed_cost()
        return super().compute_landed_cost()

    def _i360_finance_only(self):
        return not self.env.su and self.env.user.has_group('industry360_finance_controls.group_vehicle_finance')

    def button_validate(self):
        if self._i360_finance_only():
            # Finance may share a cost over vehicles without any right on stock itself.
            self.check_access('write')
            return self.sudo().button_validate()
        for cost in self:
            # The entry belongs to the branch of the cost, also when its journal is the parent company's.
            super(StockLandedCost, cost.with_context(default_company_id=cost.company_id.id)).button_validate()
        res = True
        for cost in self.filtered(lambda c: c.state == 'done' and not c.i360_late_move_id):
            cost._i360_post_late_cost()
        return res

    def _i360_post_late_cost(self):
        self.ensure_one()
        late = self._i360_late_lines()
        if not late:
            return False
        currency, commands = self.company_id.currency_id, []
        for line, lot, amount, source, target in late:
            amount = currency.round(amount)
            # Already on the cost of sales account: nothing to move, the VIN stays listed on the landed cost.
            if not source or not target or source == target or currency.is_zero(amount):
                continue
            label = _('Late cost %(cost)s, VIN %(vin)s', cost=self.name, vin=lot.name)
            for account, balance in ((target, amount), (source, -amount)):
                commands.append(Command.create({
                    'name': label, 'account_id': account.id, 'product_id': line.product_id.id, 'quantity': 0,
                    'debit': max(balance, 0.0), 'credit': max(-balance, 0.0)}))
        vals = {'i360_late_vins': ', '.join(dict.fromkeys(lot.name for _l, lot, *_rest in late))}
        if commands:
            move = self.env['account.move'].sudo().with_company(self.company_id).create({
                'move_type': 'entry', 'company_id': self.company_id.id, 'journal_id': self.account_journal_id.id, 'date': self.date,
                'ref': _('Late cost %s to cost of sales', self.name), 'line_ids': commands})
            move._post()
            vals['i360_late_move_id'] = move.id
        self.sudo().write(vals)
        self.sudo().message_post(body=_('Cost of vehicles already sold moved to cost of sales: %s',
                                        vals['i360_late_vins']))
        return True
