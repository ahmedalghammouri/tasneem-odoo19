from odoo import _, api, fields, models
from odoo.exceptions import ValidationError


class SalesTarget(models.Model):
    """T-314: monthly target of a branch or of one salesperson, entered by the Vehicle Manager."""
    _name = 'industry360.sales.target'
    _description = 'Monthly Sales Target'
    _order = 'month desc, company_id, user_id'

    company_id = fields.Many2one('res.company', string='Branch', required=True, index=True,
                                 default=lambda self: self.env.company)
    user_id = fields.Many2one('res.users', string='Salesperson', index=True, domain="[('share', '=', False)]",
                              help='Empty: the target of the whole branch.')
    month = fields.Date(string='Month', required=True, index=True,
                        default=lambda self: fields.Date.context_today(self).replace(day=1))
    target_units = fields.Integer(string='Target Vehicles')
    target_amount = fields.Monetary(string='Target Sales (before VAT)', currency_field='currency_id')
    currency_id = fields.Many2one(related='company_id.currency_id')

    _branch_unique = models.UniqueIndex('(company_id, month) WHERE user_id IS NULL',
                                        'This branch already has a target for this month.')
    _user_unique = models.UniqueIndex('(company_id, month, user_id) WHERE user_id IS NOT NULL',
                                      'This salesperson already has a target for this month in this branch.')

    @api.depends('company_id', 'user_id', 'month')
    def _compute_display_name(self):
        for target in self:
            who = target.user_id.name or target.company_id.name or ''
            target.display_name = '%s %s' % (who, target.month.strftime('%Y-%m') if target.month else '')

    @api.constrains('target_units', 'target_amount')
    def _check_i360_targets(self):
        if self.filtered(lambda t: t.target_units < 0 or t.target_amount < 0):
            raise ValidationError(_('A target cannot be negative.'))

    @api.model_create_multi
    def create(self, vals_list):
        return super().create([self._i360_first_day(vals) for vals in vals_list])

    def write(self, vals):
        return super().write(self._i360_first_day(vals))

    @api.model
    def _i360_first_day(self, vals):
        if vals.get('month'):
            vals = dict(vals, month=fields.Date.to_date(vals['month']).replace(day=1))
        return vals

    @api.model
    def _i360_totals(self, companies, date_from, date_to):
        """Targets of the whole months touched by the period: ({company: (units, amount)}, {user: (units, amount)}).
        A branch without its own target has the sum of its salespeople's targets."""
        targets = self.search([('company_id', 'in', companies.ids), ('month', '>=', date_from.replace(day=1)),
                               ('month', '<=', date_to)])
        branches, people = {}, {}
        for target in targets.filtered('user_id'):
            units, amount = people.get(target.user_id, (0, 0.0))
            people[target.user_id] = (units + target.target_units, amount + target.target_amount)
        for company in companies:
            units, amount = 0, 0.0
            own = targets.filtered(lambda t: t.company_id == company)
            for month in set(own.mapped('month')):
                rows = own.filtered(lambda t: t.month == month)
                rows = rows.filtered(lambda t: not t.user_id) or rows
                units += sum(rows.mapped('target_units'))
                amount += sum(rows.mapped('target_amount'))
            branches[company] = (units, amount)
        return branches, people


class SaleOrder(models.Model):
    _inherit = 'sale.order'

    i360_sold_date = fields.Date(
        string='Sold on', compute='_compute_i360_sold_date', store=True, index=True,
        help='Date of the first posted invoice of the vehicle. Empty again when credit notes cancel it completely.')

    @api.depends('i360_internal_transfer', 'order_line.product_id', 'order_line.invoice_lines.quantity',
                 'order_line.invoice_lines.move_id.state', 'order_line.invoice_lines.move_id.invoice_date',
                 'order_line.invoice_lines.move_id.move_type')
    def _compute_i360_sold_date(self):
        """Sales are reported at the posted invoice (proposal of decision D-13); a deposit invoice is not a sale."""
        for order in self:
            lines = order.order_line.filtered(lambda l: l.product_id.is_vehicle and not l.is_downpayment)
            posted = lines.sudo().invoice_lines.filtered(lambda l: l.move_id.state == 'posted')
            invoices = posted.filtered(lambda l: l.move_id.move_type == 'out_invoice')
            net = sum(invoices.mapped('quantity')) - sum((posted - invoices).mapped('quantity'))
            dates = [d for d in invoices.move_id.mapped('invoice_date') if d]
            order.i360_sold_date = min(dates) if dates and net > 0 and not order.i360_internal_transfer else False
