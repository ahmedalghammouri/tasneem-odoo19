from odoo import _, api, fields, models
from odoo.exceptions import UserError


class NewDealWizard(models.TransientModel):
    _name = 'industry360.new.deal.wizard'
    _description = 'New Deal from a Lead'

    lead_id = fields.Many2one('crm.lead', required=True, readonly=True)
    company_id = fields.Many2one('res.company', string='Branch', required=True)
    product_id = fields.Many2one('product.product', string='Spec', required=True,
                                 domain="[('is_vehicle', '=', True)]")
    suggested_lot_ids = fields.Many2many('stock.lot', string='Available VINs', compute='_compute_suggested_lot_ids')
    lot_id = fields.Many2one('stock.lot', string='VIN to Reserve', domain="[('id', 'in', suggested_lot_ids)]",
                             help='Optional: the VIN is reserved on the new quotation.')

    @api.model
    def default_get(self, fields_list):
        res = super().default_get(fields_list)
        lead = self.env['crm.lead'].browse(res.get('lead_id') or self.env.context.get('default_lead_id'))
        if lead:
            res.setdefault('company_id', lead._i360_branch().id)
            product = lead.i360_interest_product_id or lead.i360_interest_tmpl_id.product_variant_ids[:1]
            res.setdefault('product_id', product.id)
        return res

    @api.depends('product_id', 'company_id')
    def _compute_suggested_lot_ids(self):
        for wizard in self:
            lots = self.env['sale.order']._i360_suggest_lots(wizard.product_id, wizard.company_id) \
                if wizard.product_id and wizard.company_id else self.env['stock.lot']
            wizard.suggested_lot_ids = lots

    def action_create(self):
        self.ensure_one()
        lead = self.lead_id
        partner = lead._i360_customer()
        warehouse = self.env['stock.warehouse'].search([('company_id', '=', self.company_id.id)], limit=1)
        order = self.env['sale.order'].with_company(self.company_id).create({
            'partner_id': partner.id, 'company_id': self.company_id.id, 'warehouse_id': warehouse.id,
            'opportunity_id': lead.id, 'user_id': (lead.user_id or self.env.user).id,
            'team_id': lead.team_id.id,
            'order_line': [(0, 0, {'product_id': self.product_id.id, 'product_uom_qty': 1})],
        })
        if self.lot_id:
            if self.lot_id not in self.suggested_lot_ids:
                raise UserError(_('VIN %s is not available for this spec in this branch.', self.lot_id.name))
            self.env['industry360.reserve.vin.wizard'].with_company(self.company_id).create(
                {'sale_line_id': order.order_line.id, 'lot_id': self.lot_id.id}).action_confirm()
        lead.message_post(body=_('Deal %s created.', order.name))
        return {'type': 'ir.actions.act_window', 'res_model': 'sale.order', 'res_id': order.id, 'view_mode': 'form',
                'views': [(self.env.ref('industry360_vehicle_deals.view_vm_deal_form').id, 'form')]}
