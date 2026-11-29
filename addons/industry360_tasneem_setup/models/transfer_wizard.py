from odoo import _, api, fields, models
from odoo.exceptions import UserError


class BranchTransferWizard(models.TransientModel):
    _name = 'industry360.branch.transfer.wizard'
    _description = 'Transfer a Vehicle to Another Branch'

    lot_id = fields.Many2one('stock.lot', required=True, readonly=True)
    source_company_id = fields.Many2one('res.company', compute='_compute_source_company_id')
    dest_company_id = fields.Many2one(
        'res.company', string='To Branch', required=True,
        domain="[('id', '!=', source_company_id), ('parent_id', '!=', False)]")

    @api.depends('lot_id')
    def _compute_source_company_id(self):
        for wizard in self:
            quant = wizard.lot_id.sudo().quant_ids.filtered(
                lambda q: q.quantity > 0 and q.location_id.usage == 'internal')[:1]
            wizard.source_company_id = quant.company_id

    def action_confirm(self):
        self.ensure_one()
        if not self.source_company_id:
            raise UserError(_('Vehicle %s is not in stock.', self.lot_id.name))
        _order, _delivery, receipt = self.lot_id.action_i360_transfer_to_branch(self.dest_company_id)
        return {
            'type': 'ir.actions.act_window', 'res_model': 'stock.picking', 'res_id': receipt.id,
            'view_mode': 'form', 'target': 'current',
        }


class StockLot(models.Model):
    _inherit = 'stock.lot'

    def action_i360_open_branch_transfer(self):
        self.ensure_one()
        return {
            'type': 'ir.actions.act_window', 'name': _('Transfer to Branch'),
            'res_model': 'industry360.branch.transfer.wizard', 'view_mode': 'form', 'target': 'new',
            'context': {'default_lot_id': self.id},
        }
