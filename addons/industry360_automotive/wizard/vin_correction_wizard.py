from odoo import _, api, fields, models
from odoo.exceptions import AccessError, UserError, ValidationError

from ..models.stock_lot import VIN_CORRECTION_CTX, VIN_PATTERN, normalize_vin
from ..models.vin_correction_log import LOG_CTX

CORRECTOR_GROUP = 'industry360_automotive.group_vin_corrector'


class VinCorrectionWizard(models.TransientModel):
    _name = 'industry360.vin.correction.wizard'
    _description = 'Correct a Vehicle VIN'

    lot_id = fields.Many2one(
        'stock.lot', string='Vehicle', required=True, domain="[('is_vehicle', '=', True)]")
    current_vin = fields.Char(related='lot_id.name', string='Current VIN')
    new_vin = fields.Char(string='Correct VIN', required=True)
    reason = fields.Text(string='Reason', required=True)

    @api.model
    def _i360_check_corrector(self):
        if not self.env.user.has_group(CORRECTOR_GROUP):
            raise AccessError(_('Only VIN Correctors can correct a VIN.'))

    @api.model_create_multi
    def create(self, vals_list):
        self._i360_check_corrector()
        return super().create(vals_list)

    def action_confirm(self):
        self.ensure_one()
        self._i360_check_corrector()
        reason = (self.reason or '').strip()
        if not reason:
            raise UserError(_('A reason is required to correct a VIN.'))
        lot = self.lot_id
        if not lot.is_vehicle:
            raise UserError(_('%s is not a vehicle.', lot.display_name))
        new_vin = normalize_vin(self.new_vin)
        if not VIN_PATTERN.match(new_vin or ''):
            raise ValidationError(_(
                'Invalid VIN "%(vin)s": a VIN has exactly 17 characters, using digits and '
                'capital letters except I, O and Q.', vin=self.new_vin))
        old_vin = lot.name
        if new_vin == old_vin:
            raise UserError(_('The new VIN is the same as the current one.'))
        lot.sudo().with_context(**{VIN_CORRECTION_CTX: True}).write({'name': new_vin})
        self.env['industry360.vin.correction.log'].sudo().with_context(**{LOG_CTX: True}).create({
            'lot_id': lot.id,
            'old_vin': old_vin,
            'new_vin': new_vin,
            'reason': reason,
            'user_id': self.env.user.id,
            'date': fields.Datetime.now(),
        })
        lot.sudo().message_post(body=_(
            'VIN corrected from %(old)s to %(new)s. Reason: %(reason)s',
            old=old_vin, new=new_vin, reason=reason))
        return {'type': 'ir.actions.act_window_close'}
