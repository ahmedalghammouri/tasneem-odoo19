from odoo import _, api, fields, models
from odoo.exceptions import UserError

LOG_CTX = 'i360_vin_log_write'


class VinCorrectionLog(models.Model):
    _name = 'industry360.vin.correction.log'
    _description = 'VIN Correction Log'
    _order = 'date desc, id desc'
    _rec_name = 'new_vin'

    lot_id = fields.Many2one('stock.lot', string='Vehicle', required=True, readonly=True,
                             index=True, ondelete='restrict')
    company_id = fields.Many2one(related='lot_id.company_id', store=True, string='Company')
    old_vin = fields.Char(string='Old VIN', required=True, readonly=True)
    new_vin = fields.Char(string='New VIN', required=True, readonly=True)
    reason = fields.Text(string='Reason', required=True, readonly=True)
    user_id = fields.Many2one('res.users', string='Corrected By', required=True, readonly=True)
    date = fields.Datetime(string='Date', required=True, readonly=True)

    @api.model_create_multi
    def create(self, vals_list):
        if not self.env.context.get(LOG_CTX):
            raise UserError(_('VIN correction log entries are created by the VIN correction wizard only.'))
        return super().create(vals_list)

    def write(self, vals):
        raise UserError(_('VIN correction log entries cannot be modified.'))

    def unlink(self):
        raise UserError(_('VIN correction log entries cannot be deleted.'))
