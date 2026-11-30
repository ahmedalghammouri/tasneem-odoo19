from odoo import fields, models


class DepositDecisionWizard(models.TransientModel):
    _name = 'industry360.deposit.decision.wizard'
    _description = 'Deposit Decision (Refund or Retain)'

    deposit_id = fields.Many2one('industry360.vehicle.deposit', required=True, readonly=True)
    currency_id = fields.Many2one(related='deposit_id.currency_id')
    amount_open = fields.Monetary(related='deposit_id.amount_open')
    decision = fields.Selection([('refund', 'Refund'), ('retain', 'Retain')], required=True, default='refund')
    amount = fields.Monetary(string='Amount', required=True)
    reason = fields.Text(string='Reason', required=True)
    retained_account_id = fields.Many2one(related='deposit_id.company_id.i360_dep_retained_account_id',
                                          string='Retained Deposits Account')

    def action_confirm(self):
        self.ensure_one()
        self.deposit_id._i360_approve(self.decision, self.amount, self.reason)
        return {'type': 'ir.actions.act_window_close'}


class DepositTransferWizard(models.TransientModel):
    _name = 'industry360.deposit.transfer.wizard'
    _description = 'Transfer a Deposit to Another Order'

    deposit_id = fields.Many2one('industry360.vehicle.deposit', required=True, readonly=True)
    partner_id = fields.Many2one(related='deposit_id.partner_id')
    company_id = fields.Many2one(related='deposit_id.company_id')
    target_order_id = fields.Many2one(
        'sale.order', string='New Order', required=True,
        domain="[('company_id', '=', company_id), ('partner_id.commercial_partner_id', '=', partner_id), "
               "('state', '!=', 'cancel'), ('id', '!=', source_order_id)]")
    source_order_id = fields.Many2one(related='deposit_id.sale_order_id')
    reason = fields.Text(string='Reason', required=True)

    def action_confirm(self):
        self.ensure_one()
        new = self.deposit_id._i360_transfer(self.target_order_id, self.reason)
        return {
            'type': 'ir.actions.act_window', 'res_model': 'industry360.vehicle.deposit',
            'res_id': new.id, 'view_mode': 'form',
        }
