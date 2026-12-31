"""D-19: how offers combine. T-206: the quotation the customer signs online becomes the signed sales agreement."""
import base64

from odoo import _, api, fields, models
from odoo.exceptions import UserError

from .sale_order import LEVEL_RANK


class SaleOrder(models.Model):
    _inherit = 'sale.order'

    i360_offer_count = fields.Integer(string='Offers Used', compute='_compute_i360_offer_count')

    @api.depends('order_line.reward_id')
    def _compute_i360_offer_count(self):
        for order in self:
            order.i360_offer_count = len(order.order_line.reward_id.program_id)

    def _i360_disc_required_level(self):
        level = super()._i360_disc_required_level()
        if self.i360_has_vehicle and self.company_id.i360_single_offer and self.i360_offer_count > 1:
            return 'gm'
        return level

    def _i360_disc_current_key(self):
        key = super()._i360_disc_current_key()
        programs = self.order_line.reward_id.program_id
        return key + '#offers:%s' % ','.join(map(str, sorted(programs.ids))) if len(programs) > 1 else key

    def action_quotation_send(self):
        """The discount is settled before the customer sees it (SAL-01). Whoever may approve it approves by sending."""
        for order in self.filtered(lambda o: o.state in ('draft', 'sent') and o.i360_has_vehicle):
            required = order._i360_disc_required_level()
            if required == 'none' or order.i360_disc_ok:
                continue
            level = order._i360_user_disc_level()
            if LEVEL_RANK[level] < LEVEL_RANK[required]:
                raise UserError(order._i360_disc_confirm_error())
            order._i360_disc_set({
                'i360_disc_state': 'approved', 'i360_disc_approver_id': self.env.user.id,
                'i360_disc_decided_on': fields.Datetime.now(), 'i360_disc_approved_amount': order.i360_disc_amount,
                'i360_disc_approved_pct': order.i360_disc_pct, 'i360_disc_approval_level': level,
                'i360_disc_key': order._i360_disc_current_key(),
                'i360_disc_reason': _('Within the limit of the person who sent the quotation')})
        return super().action_quotation_send()

    def action_confirm(self):
        res = super().action_confirm()
        self._i360_file_signed_agreement()
        return res

    def _i360_file_signed_agreement(self):
        """Signed online: the agreement with the customer's signature is filed on the deal and its checklist item
        is done. A paper agreement is still scanned and attached by hand."""
        item = self.env.ref('industry360_vehicle_deals.checklist_doc_agreement', raise_if_not_found=False)
        for order in self.sudo().filtered(lambda o: o.signature and o.i360_has_vehicle and o.state == 'sale'):
            line = order.i360_checklist_line_ids.filtered(lambda l: l.item_id == item and not l.done)
            if not line:
                continue
            content, _kind = self.env['ir.actions.report'].sudo()._render_qweb_pdf(
                'industry360_automotive_reports.report_sales_agreement', order.ids)
            attachment = self.env['ir.attachment'].sudo().create({
                'name': _('Sales Agreement %s.pdf', order.name), 'datas': base64.b64encode(content),
                'res_model': order._name, 'res_id': order.id, 'mimetype': 'application/pdf'})
            line.attachment_ids = [(4, attachment.id)]
            line.note = _('Signed online by %s', order.signed_by)
            line.action_mark_done()
