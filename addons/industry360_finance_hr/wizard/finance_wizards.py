from odoo import fields, models


class FinanceReasonWizard(models.TransientModel):
    _name = 'industry360.finance.reason.wizard'
    _description = 'Return a Company-use Vehicle to Stock'

    lot_id = fields.Many2one('stock.lot', required=True, readonly=True)
    reason = fields.Text(string='Reason', required=True)

    def action_confirm(self):
        self.ensure_one()
        self.lot_id.action_i360_return_to_stock(self.reason)
        return {'type': 'ir.actions.act_window_close'}


class MonthReopenWizard(models.TransientModel):
    _name = 'industry360.month.reopen.wizard'
    _description = 'Reopen a Closed Month'

    close_id = fields.Many2one('industry360.month.close', string='Month-end Close', required=True, readonly=True)
    reason = fields.Text(required=True)

    def action_confirm(self):
        self.ensure_one()
        self.close_id.action_reopen_month(self.reason)
        return {'type': 'ir.actions.act_window_close'}
