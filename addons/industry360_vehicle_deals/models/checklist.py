from odoo import _, api, fields, models
from odoo.exceptions import UserError

CHECKLIST_TYPES = [('documents', 'Documents'), ('handover', 'Handover')]
APPLIES_TO = [('both', 'Cash and Finance'), ('cash', 'Cash'), ('finance', 'Finance')]
ITEM_CODES = [('fitted_accessories', 'Fitted accessories'), ('keys', 'Keys handed over'),
              # v0.8.1: the v0.4 handover check boxes are checklist items now.
              ('doc_registration', 'Registration (Istimara)'), ('doc_plates', 'Plates'),
              ('doc_warranty_booklet', 'Warranty booklet'), ('doc_owner_manual', "Owner's manual"),
              ('doc_tax_invoice', 'Tax invoice'), ('doc_finance_documents', 'Finance documents')]


class DealChecklistTemplate(models.Model):
    _name = 'industry360.deal.checklist.template'
    _description = 'Deal Checklist Template'
    _order = 'checklist_type, sequence, id'

    name = fields.Char(string='Name', required=True, translate=True)
    checklist_type = fields.Selection(CHECKLIST_TYPES, string='Type', required=True, default='documents')
    sequence = fields.Integer(default=10)
    active = fields.Boolean(default=True)
    company_id = fields.Many2one('res.company', string='Branch',
                                 help='Leave empty to use the template in every branch.')
    item_ids = fields.One2many('industry360.deal.checklist.template.item', 'template_id', string='Items')
    note = fields.Char(string='Note', translate=True)


class DealChecklistTemplateItem(models.Model):
    _name = 'industry360.deal.checklist.template.item'
    _description = 'Deal Checklist Item'
    _order = 'sequence, id'

    template_id = fields.Many2one('industry360.deal.checklist.template', required=True, ondelete='cascade',
                                  index=True)
    checklist_type = fields.Selection(related='template_id.checklist_type', store=True)
    sequence = fields.Integer(default=10)
    name = fields.Char(string='Item', required=True, translate=True)
    required = fields.Boolean(string='Required', default=True)
    attachment_required = fields.Boolean(string='Attachment or Photo Required')
    applies_to = fields.Selection(APPLIES_TO, string='Applies to', required=True, default='both')
    code = fields.Selection(ITEM_CODES, string='Special Item',
                            help='Fitted accessories: the line lists the accessories fitted on the deal.')
    active = fields.Boolean(default=True)


class DealChecklistLine(models.Model):
    _name = 'industry360.deal.checklist.line'
    _description = 'Deal Checklist Line'
    _order = 'order_id, checklist_type, sequence, id'

    order_id = fields.Many2one('sale.order', string='Deal', required=True, ondelete='cascade', index=True)
    company_id = fields.Many2one(related='order_id.company_id', store=True, index=True)
    item_id = fields.Many2one('industry360.deal.checklist.template.item', string='Item', required=True,
                              ondelete='restrict')
    name = fields.Char(related='item_id.name', string='Item Name')
    checklist_type = fields.Selection(related='item_id.checklist_type', store=True, string='Type')
    sequence = fields.Integer(related='item_id.sequence', store=True)
    required = fields.Boolean(related='item_id.required')
    attachment_required = fields.Boolean(related='item_id.attachment_required')
    applies_to = fields.Selection(related='item_id.applies_to')
    code = fields.Selection(related='item_id.code')
    # Stored (v0.8.1): the deal shows only the items that apply to its payment type.
    applicable = fields.Boolean(compute='_compute_applicable', string='Applies to this Deal', store=True, index=True)
    attachment_count = fields.Integer(compute='_compute_attachment_count', string='Files')
    done_summary = fields.Char(compute='_compute_done_summary', string='Done by')
    done = fields.Boolean(string='Done', readonly=True, copy=False)
    done_by_id = fields.Many2one('res.users', string='Done by', readonly=True, copy=False)
    done_on = fields.Datetime(string='Done on', readonly=True, copy=False)
    attachment_ids = fields.Many2many('ir.attachment', 'i360_deal_checklist_attachment_rel', 'line_id',
                                      'attachment_id', string='Attachments and Photos')
    note = fields.Char(string='Note')
    info = fields.Char(compute='_compute_info', string='Details')

    _item_unique = models.Constraint('UNIQUE(order_id, item_id)', 'An item appears only once on a deal.')

    @api.depends('item_id.applies_to', 'order_id.i360_payment_type')
    def _compute_applicable(self):
        for line in self:
            line.applicable = line.applies_to in ('both', line.order_id.i360_payment_type)

    @api.depends('attachment_ids')
    def _compute_attachment_count(self):
        for line in self:
            line.attachment_count = len(line.attachment_ids)

    @api.depends('done', 'done_by_id', 'done_on')
    def _compute_done_summary(self):
        for line in self:
            when = fields.Datetime.context_timestamp(line, line.done_on).strftime('%d/%m/%Y %H:%M') if line.done_on else ''
            line.done_summary = ' · '.join(p for p in (line.done_by_id.name, when) if p) if line.done else ''

    @api.depends('code', 'order_id.order_line')
    def _compute_info(self):
        for line in self:
            info = ''
            if line.code == 'fitted_accessories':
                fitted = line.order_id._i360_fitted_accessory_lines()
                info = ', '.join(fitted.mapped('product_id.display_name')) or _('No fitted accessories')
            elif line.code == 'keys':
                handover = line.order_id._i360_deal_handovers()[:1]
                info = _('%s keys', handover.keys_count) if handover else ''
            line.info = info

    def write(self, vals):
        if {'done', 'done_by_id', 'done_on'} & set(vals) and not self.env.context.get('i360_checklist_mark'):
            raise UserError(_('Use the Done button to complete a checklist item.'))
        return super().write(vals)

    def action_open_attachments(self):
        """Attachments and photos of one item, in a small window (keeps the checklist narrow, v0.8.1)."""
        self.ensure_one()
        return {'type': 'ir.actions.act_window', 'name': self.name, 'res_model': self._name, 'res_id': self.id,
                'view_mode': 'form', 'target': 'new',
                'views': [(self.env.ref('industry360_vehicle_deals.view_deal_checklist_line_attachments').id, 'form')]}

    def action_mark_done(self):
        for line in self:
            if line.attachment_required and not line.attachment_ids:
                raise UserError(_('"%s" needs an attachment or a photo before it can be marked done.', line.name))
        self.with_context(i360_checklist_mark=True).write({
            'done': True, 'done_by_id': self.env.user.id, 'done_on': fields.Datetime.now()})
        return True

    def action_mark_undone(self):
        self.with_context(i360_checklist_mark=True).write({'done': False, 'done_by_id': False, 'done_on': False})
        return True
