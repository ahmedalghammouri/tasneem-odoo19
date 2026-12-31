from odoo import _, api, fields, models
from odoo.exceptions import AccessError, UserError


class VehicleHoldWizard(models.TransientModel):
    _name = 'industry360.vehicle.hold.wizard'
    _description = 'Put a Vehicle on Hold or Release it'

    lot_id = fields.Many2one('stock.lot', string='Vehicle (VIN)', required=True, readonly=True)
    mode = fields.Selection([('hold', 'Put on Hold'), ('release', 'Release')], required=True, default='hold')
    reason = fields.Text(string='Reason', required=True)

    def action_confirm(self):
        self.ensure_one()
        if self.mode == 'hold':
            self.lot_id._i360_vm_put_on_hold(self.reason)
        else:
            self.lot_id._i360_vm_release(self.reason)
        return {'type': 'ir.actions.act_window_close'}


class ReceiptInspectionWizard(models.TransientModel):
    """T-220: the result of the receipt inspection; the vehicle is only available after it passes."""
    _name = 'industry360.receipt.inspection.wizard'
    _description = 'Record a Receipt Inspection'

    lot_ids = fields.Many2many('stock.lot', 'i360_vm_inspection_wizard_lot_rel', 'wizard_id', 'lot_id',
                               string='Vehicles', domain="[('i360_inspection_pending', '=', True)]")
    result = fields.Selection([('passed', 'Passed: no defects'), ('failed', 'Defects found')], string='Result',
                              required=True)
    note = fields.Text(string='Note')
    attachment_ids = fields.Many2many(
        'ir.attachment', 'i360_vm_inspection_wizard_attachment_rel', 'wizard_id', 'attachment_id', string='Photos')

    def action_confirm(self):
        self.ensure_one()
        if not self.lot_ids:
            raise UserError(_('Choose at least one vehicle waiting for its receipt inspection.'))
        user = self.env.user
        if not self.env.su and not (user.has_group('stock.group_stock_user')
                                    or user.has_group('industry360_automotive.group_vehicle_user')):
            raise AccessError(_('Only warehouse and vehicle staff can record a receipt inspection.'))
        if self.result == 'passed':
            self.lot_ids._i360_record_receipt_inspection('passed', self.note)
            return {'type': 'ir.actions.act_window_close'}
        if len(self.lot_ids) > 1:
            raise UserError(_('Record vehicles with defects one by one, each with its own note and photos.'))
        if not (self.note or '').strip():
            raise UserError(_('Describe the defects found.'))
        self.lot_ids._i360_report_receipt_defect(self.note, self.attachment_ids)
        return {'type': 'ir.actions.act_window_close'}


class ReceiptDefectWizard(models.TransientModel):
    """INV-02: a vehicle received with defects goes On Hold with a note and damage photos."""
    _name = 'industry360.receipt.defect.wizard'
    _description = 'Vehicle Received with Defects'

    picking_id = fields.Many2one('stock.picking', string='Receipt', required=True, readonly=True)
    available_lot_ids = fields.Many2many('stock.lot', compute='_compute_available_lot_ids')
    lot_id = fields.Many2one('stock.lot', string='Vehicle (VIN)', required=True,
                             domain="[('id', 'in', available_lot_ids)]")
    note = fields.Text(string='Defects Found', required=True)
    attachment_ids = fields.Many2many(
        'ir.attachment', 'i360_vm_defect_wizard_attachment_rel', 'wizard_id', 'attachment_id',
        string='Damage Photos')

    @api.depends('picking_id')
    def _compute_available_lot_ids(self):
        for wizard in self:
            wizard.available_lot_ids = wizard.picking_id.move_line_ids.lot_id.filtered(
                lambda l: l.is_vehicle and (l.commercial_state in ('incoming', 'available') or l.i360_inspection_pending))

    def action_confirm(self):
        self.ensure_one()
        if self.picking_id.picking_type_code != 'incoming' or self.picking_id.state != 'done':
            raise UserError(_('Defects are reported on a validated vehicle receipt.'))
        if self.lot_id not in self.picking_id.move_line_ids.lot_id:
            raise UserError(_('Vehicle %s is not on this receipt.', self.lot_id.name))
        self.lot_id._i360_report_receipt_defect(self.note, self.attachment_ids, self.picking_id)
        return {'type': 'ir.actions.act_window_close'}
