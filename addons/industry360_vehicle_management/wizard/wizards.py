from odoo import _, api, fields, models
from odoo.exceptions import UserError

from odoo.addons.industry360_automotive.models.stock_lot import MANAGER_GROUP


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
                lambda l: l.is_vehicle and l.commercial_state in ('incoming', 'available'))

    def action_confirm(self):
        self.ensure_one()
        if self.picking_id.picking_type_code != 'incoming' or self.picking_id.state != 'done':
            raise UserError(_('Defects are reported on a validated vehicle receipt.'))
        if self.lot_id not in self.picking_id.move_line_ids.lot_id:
            raise UserError(_('Vehicle %s is not on this receipt.', self.lot_id.name))
        images = self.attachment_ids.sudo().filtered(lambda a: (a.mimetype or '').startswith('image/'))
        if not images:
            raise UserError(_('Add at least one photo of the damage.'))
        photo_type = self.env.ref('industry360_vehicle_management.photo_type_damage_receipt')
        self.env['industry360.vehicle.photo'].create([{
            'lot_id': self.lot_id.id, 'photo_type_id': photo_type.id, 'name': attachment.name,
            'image_1920': attachment.datas, 'note': self.note,
        } for attachment in images])
        lot = self.lot_id
        lot._i360_vm_put_on_hold(self.note, hold_type='receipt_defect', move_to_hold_location=True)
        manager = self._i360_branch_manager(lot.i360_vm_company_id or self.picking_id.company_id)
        if manager:
            lot.sudo().activity_schedule(
                'mail.mail_activity_data_todo', user_id=manager.id,
                summary=_('Vehicle received with defects: %s', lot.name),
                note=_('Receipt %(receipt)s. Defects: %(note)s', receipt=self.picking_id.name, note=self.note))
        self.attachment_ids.sudo().unlink()
        return {'type': 'ir.actions.act_window_close'}

    @api.model
    def _i360_branch_manager(self, company):
        """The branch's Vehicle Manager: a manager whose main company is the branch, else any
        manager allowed in the branch (internal users only, not the system bot)."""
        group = self.env.ref(MANAGER_GROUP)
        managers = group.sudo().all_user_ids.filtered(
            lambda u: not u.share and u.active and u != self.env.ref('base.user_root') and company in u.company_ids)
        return managers.filtered(lambda u: u.company_id == company)[:1] or managers.sorted('id')[:1]
