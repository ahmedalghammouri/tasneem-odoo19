from odoo import _, api, fields, models
from odoo.exceptions import UserError

PDI_CTX = 'i360_pdi_engine'


class PdiTemplate(models.Model):
    _name = 'industry360.pdi.template'
    _description = 'PDI Checklist Template'
    _order = 'sequence, id'

    name = fields.Char(string='Name', required=True, translate=True)
    sequence = fields.Integer(default=10)
    active = fields.Boolean(default=True)
    company_id = fields.Many2one('res.company', string='Company')
    item_ids = fields.One2many('industry360.pdi.template.item', 'template_id', string='Checklist Items', copy=True)


class PdiTemplateItem(models.Model):
    _name = 'industry360.pdi.template.item'
    _description = 'PDI Checklist Template Item'
    _order = 'sequence, id'

    template_id = fields.Many2one('industry360.pdi.template', required=True, ondelete='cascade', index=True)
    sequence = fields.Integer(default=10)
    name = fields.Char(string='Check', required=True, translate=True)
    section = fields.Char(string='Section', translate=True)


class VehiclePdi(models.Model):
    _name = 'industry360.vehicle.pdi'
    _description = 'Vehicle Pre-Delivery Inspection'
    _inherit = ['mail.thread', 'mail.activity.mixin']
    _order = 'id desc'

    name = fields.Char(string='Reference', compute='_compute_name', store=True)
    lot_id = fields.Many2one(
        'stock.lot', string='Vehicle (VIN)', required=True, index=True, tracking=True,
        domain="[('is_vehicle', '=', True)]", ondelete='restrict')
    company_id = fields.Many2one(
        'res.company', string='Company', compute='_compute_company_id', store=True, readonly=False,
        help='Company (branch) where the vehicle is when it is inspected.')
    template_id = fields.Many2one(
        'industry360.pdi.template', string='Checklist', tracking=True,
        default=lambda self: self.env['industry360.pdi.template'].search([], limit=1))
    inspector_id = fields.Many2one(
        'res.users', string='Inspector', default=lambda self: self.env.user, tracking=True)
    date = fields.Datetime(string='Inspection Date', readonly=True, copy=False)
    line_ids = fields.One2many('industry360.vehicle.pdi.line', 'pdi_id', string='Checks', copy=True)
    state = fields.Selection(
        [('draft', 'Draft'), ('in_progress', 'In Progress'), ('passed', 'Passed'), ('failed', 'Failed')],
        string='Status', default='draft', required=True, readonly=True, copy=False, index=True, tracking=True)
    open_issue_count = fields.Integer(string='Open Issues', compute='_compute_open_issue_count')
    note = fields.Text(string='Notes')

    @api.depends('lot_id')
    def _compute_company_id(self):
        for pdi in self:
            quant = pdi.lot_id.sudo().quant_ids.filtered(lambda q: q.quantity > 0 and q.location_id.usage == 'internal')[:1]
            pdi.company_id = pdi.lot_id.company_id or quant.company_id or self.env.company

    @api.depends('lot_id.name')
    def _compute_name(self):
        for pdi in self:
            pdi.name = _('PDI %s', pdi.lot_id.name or '')

    @api.depends('line_ids.result', 'line_ids.resolved')
    def _compute_open_issue_count(self):
        for pdi in self:
            pdi.open_issue_count = len(pdi.line_ids.filtered(lambda l: l.result == 'issue' and not l.resolved))

    @api.model_create_multi
    def create(self, vals_list):
        if not self.env.context.get(PDI_CTX) and any(v.get('state', 'draft') != 'draft' for v in vals_list):
            raise UserError(_('Inspections are created as drafts.'))
        return super().create(vals_list)

    def write(self, vals):
        if 'state' in vals and not self.env.context.get(PDI_CTX):
            raise UserError(_('The inspection status changes through its buttons only.'))
        if self.filtered(lambda p: p.state in ('passed', 'failed')) and set(vals) - {'note', 'message_main_attachment_id'} \
                and not self.env.context.get(PDI_CTX):
            raise UserError(_('A finished inspection cannot be changed. Start a new inspection instead.'))
        return super().write(vals)

    def _i360_set_state(self, state, **extra):
        self.with_context(**{PDI_CTX: True}).write(dict(extra, state=state))

    def action_start(self):
        for pdi in self:
            if pdi.state != 'draft':
                raise UserError(_('Only draft inspections can be started.'))
            if not pdi.line_ids and pdi.template_id:
                pdi.line_ids = [
                    fields.Command.create({'sequence': item.sequence, 'name': item.name, 'section': item.section})
                    for item in pdi.template_id.item_ids
                ]
            if not pdi.line_ids:
                raise UserError(_('Choose a checklist with at least one check.'))
        self._i360_set_state('in_progress')
        return True

    def action_pass(self):
        for pdi in self:
            if pdi.state != 'in_progress':
                raise UserError(_('Only inspections in progress can pass.'))
            pending = pdi.line_ids.filtered(lambda l: l.result == 'pending')
            if pending:
                raise UserError(_('%s checks have no result yet.', len(pending)))
            if pdi.open_issue_count:
                raise UserError(_(
                    'The inspection has %s open issue(s). Resolve them or fail the inspection.',
                    pdi.open_issue_count))
        self._i360_set_state('passed', date=fields.Datetime.now())
        self.lot_id._i360_on_pdi_passed()
        return True

    def action_fail(self):
        for pdi in self:
            if pdi.state != 'in_progress':
                raise UserError(_('Only inspections in progress can fail.'))
        self._i360_set_state('failed', date=fields.Datetime.now())
        return True


class VehiclePdiLine(models.Model):
    _name = 'industry360.vehicle.pdi.line'
    _description = 'Vehicle PDI Check'
    _order = 'sequence, id'

    pdi_id = fields.Many2one('industry360.vehicle.pdi', required=True, ondelete='cascade', index=True)
    sequence = fields.Integer(default=10)
    section = fields.Char(string='Section')
    name = fields.Char(string='Check', required=True)
    result = fields.Selection(
        [('pending', 'Pending'), ('ok', 'OK'), ('issue', 'Issue')], string='Result',
        default='pending', required=True)
    note = fields.Char(string='Note')
    resolved = fields.Boolean(string='Resolved')

    def write(self, vals):
        if any(line.pdi_id.state in ('passed', 'failed') for line in self) \
                and not self.env.context.get(PDI_CTX):
            raise UserError(_('A finished inspection cannot be changed. Start a new inspection instead.'))
        return super().write(vals)
