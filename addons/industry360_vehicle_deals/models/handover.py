from odoo import _, api, fields, models
from odoo.exceptions import UserError

# Checklist item code -> v0.4 check box on the handover (v0.8.1 migration).
DOC_FIELDS = {
    'doc_registration': 'doc_registration',
    'doc_plates': 'doc_plates',
    'doc_warranty_booklet': 'doc_warranty_booklet',
    'doc_owner_manual': 'doc_owner_manual',
    'doc_tax_invoice': 'doc_tax_invoice',
    'doc_finance_documents': 'doc_finance_documents',
}


class VehicleHandover(models.Model):
    _inherit = 'industry360.vehicle.handover'

    i360_plate = fields.Char(string='Plate Number')
    i360_istimara_number = fields.Char(string='Istimara Number')
    i360_istimara_expiry = fields.Date(string='Istimara Expiry')
    i360_insurer_id = fields.Many2one('res.partner', string='Insurer')
    i360_policy_number = fields.Char(string='Insurance Policy Number')
    i360_policy_expiry = fields.Date(string='Policy Expiry')
    i360_warranty_start = fields.Date(string='Warranty Start', related='lot_id.i360_warranty_start')
    i360_checklist_line_ids = fields.One2many(related='sale_order_id.i360_handover_line_ids',
                                              string='Handover Checklist', readonly=False)
    i360_fitted_accessories = fields.Char(string='Fitted Accessories', compute='_compute_i360_fitted_accessories')
    i360_number = fields.Char(string='Handover Number', readonly=True, copy=False, index=True)

    # v0.8.1: a per-branch number (HND/KHB/2026/0001) instead of "Handover <VIN>".
    @api.depends('lot_id.name', 'i360_number')
    def _compute_name(self):
        numbered = self.filtered('i360_number')
        for handover in numbered:
            handover.name = handover.i360_number
        super(VehicleHandover, self - numbered)._compute_name()

    def _i360_assign_number(self):
        Sequence = self.env['ir.sequence'].sudo()
        for handover in self.filtered(lambda h: not h.i360_number):
            warehouse = handover.warehouse_id or handover.sale_order_id.warehouse_id
            company = handover.sale_order_id.company_id or handover.company_id or self.env.company
            code = 'industry360.vehicle.handover.%s' % (warehouse.code or company.id)
            sequence = Sequence.search([('code', '=', code)], limit=1) or Sequence.create({
                'name': 'Vehicle handover %s' % (warehouse.code or company.name), 'code': code,
                'prefix': 'HND/%s/%%(range_year)s/' % (warehouse.code or 'X'), 'padding': 4,
                'use_date_range': True, 'company_id': company.id})
            number = sequence.with_context(ir_sequence_date=handover.handover_datetime or fields.Datetime.now()) \
                .next_by_id()
            handover.with_context(i360_handover_engine=True).sudo().write({'i360_number': number})

    @api.model_create_multi
    def create(self, vals_list):
        handovers = super().create(vals_list)
        handovers._i360_assign_number()
        return handovers

    @api.model
    def _i360_number_existing(self):
        """Upgrade step: number the handovers made before v0.8.1, oldest first. Idempotent."""
        self.sudo().search([('i360_number', '=', False)], order='id')._i360_assign_number()
        return True

    @api.model
    def _i360_migrate_handover_documents(self):
        """Upgrade step (v0.8.1): the v0.4 document check boxes of a handover become done lines of the deal's
        handover checklist (same items, now in the template). The old fields stay in the database. Idempotent."""
        Line = self.env['industry360.deal.checklist.line'].sudo()
        for handover in self.sudo().search([('sale_order_id', '!=', False)]):
            order = handover.sale_order_id
            order._i360_checklist_generate()
            for line in order.i360_handover_line_ids.filtered(lambda l: l.code in DOC_FIELDS and not l.done):
                if handover[DOC_FIELDS[line.code]]:
                    Line.browse(line.id).with_context(i360_checklist_mark=True).write({
                        'done': True, 'done_by_id': handover.user_id.id,
                        'done_on': handover.handover_datetime or handover.create_date})
        return True

    def _compute_i360_fitted_accessories(self):
        for handover in self:
            order = handover.sale_order_id
            lines = order._i360_fitted_accessory_lines() if order else order
            handover.i360_fitted_accessories = ', '.join(lines.mapped('product_id.display_name')) if lines else ''

    def action_validate(self):
        self.ensure_one()
        order = self.sale_order_id
        if order:
            errors = order._i360_handover_gate_errors()
            if errors:
                raise UserError(_(
                    'The vehicle cannot be handed over yet:\n%(errors)s\nA Vehicle Manager can override the '
                    'handover checklist with a reason.', errors='\n'.join('- %s' % e for e in errors)))
        res = super().action_validate()
        self.lot_id.sudo().write({
            'i360_plate': self.i360_plate, 'i360_istimara_number': self.i360_istimara_number,
            'i360_istimara_expiry': self.i360_istimara_expiry, 'i360_insurer_id': self.i360_insurer_id.id,
            'i360_policy_number': self.i360_policy_number, 'i360_policy_expiry': self.i360_policy_expiry,
            'i360_delivery_odometer': self.odometer, 'i360_keys_delivered': self.keys_count,
            'i360_warranty_start': fields.Datetime.context_timestamp(self, self.handover_datetime).date(),
        })
        return res
