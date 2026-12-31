from odoo import _, api, fields, models
from odoo.exceptions import UserError

from .dms_records import is_engine

# Received from the DMS: a change of amounts needs a credit note from the DMS (D-10).
LOCKED_FIELDS = {'i360_dms_invoice_no', 'i360_dms_order_id', 'i360_dms_vehicle_id', 'i360_dms_untaxed', 'i360_dms_total',
                 'invoice_line_ids', 'line_ids', 'currency_id'}


class AccountMove(models.Model):
    _inherit = 'account.move'

    i360_dms_invoice_no = fields.Char(string='DMS Invoice Number', readonly=True, copy=False, index='btree_not_null')
    i360_dms_date = fields.Datetime(string='Issued in DMS', readonly=True, copy=False)
    i360_dms_order_id = fields.Many2one('industry360.dms.order', string='DMS Maintenance Order', readonly=True, copy=False,
                                        index='btree_not_null')
    i360_dms_vehicle_id = fields.Many2one('industry360.dms.vehicle', string='Serviced Vehicle', readonly=True, copy=False,
                                          index='btree_not_null')
    i360_dms_mileage = fields.Integer(string='Mileage (km)', readonly=True, copy=False)
    i360_dms_untaxed = fields.Monetary(string='DMS Total before VAT', readonly=True, copy=False)
    i360_dms_total = fields.Monetary(string='DMS Total', readonly=True, copy=False)
    i360_dms_difference = fields.Monetary(string='Difference from DMS', compute='_compute_i360_dms_difference', store=True)

    _i360_dms_invoice_unique = models.UniqueIndex(
        '(company_id, i360_dms_invoice_no) WHERE i360_dms_invoice_no IS NOT NULL',
        'This DMS invoice was already received.')

    @api.depends('amount_total', 'i360_dms_total', 'i360_dms_invoice_no')
    def _compute_i360_dms_difference(self):
        for move in self:
            move.i360_dms_difference = move.amount_total - move.i360_dms_total if move.i360_dms_invoice_no else 0.0

    def write(self, vals):
        if LOCKED_FIELDS & set(vals) and not is_engine(self.env):
            locked = self.filtered(lambda m: m.i360_dms_invoice_no and m.state == 'draft')
            if locked and not self._i360_dms_only_same(locked, vals):
                raise UserError(_('Invoice %s comes from the DMS. A change of amounts needs a credit note from the DMS.',
                                  locked[:1].i360_dms_invoice_no))
        return super().write(vals)

    def _i360_dms_only_same(self, moves, vals):
        """Odoo's own form sends the lines back untouched (link commands): that is not a change."""
        changed = LOCKED_FIELDS & set(vals)
        return changed <= {'invoice_line_ids', 'line_ids'} and all(
            command[0] == fields.Command.LINK for name in changed for command in (vals[name] or []))

    def _post(self, soft=True):
        for move in self.filtered('i360_dms_invoice_no'):
            if move.currency_id.compare_amounts(abs(move.i360_dms_difference), move.company_id.i360_dms_tolerance) > 0:
                raise UserError(_('Invoice %(number)s differs from the DMS by %(difference)s and cannot be posted.',
                                  number=move.i360_dms_invoice_no, difference=move.i360_dms_difference))
        return super()._post(soft=soft)

    def unlink(self):
        if not is_engine(self.env) and self.filtered('i360_dms_invoice_no'):
            raise UserError(_('An invoice received from the DMS cannot be deleted.'))
        return super().unlink()
