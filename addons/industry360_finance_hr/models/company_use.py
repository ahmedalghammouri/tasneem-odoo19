from odoo import _, api, fields, models
from odoo.exceptions import AccessError, UserError

from odoo.tools.translate import LazyTranslate

from odoo.addons.industry360_vehicle_deals.models.i18n import activity_for
from odoo.addons.industry360_vehicle_deals.models.res_company import MANAGER_GROUP

from .res_company import ACCOUNTANT_GROUP, FINANCE_MANAGER_GROUP

USE_CTX = 'i360_company_use_engine'
_lt = LazyTranslate('odoo.addons.industry360_finance_hr')
T_BACK_SUMMARY = _lt('Company-use vehicle %(vin)s back in stock')
T_BACK_NOTE = _lt('Handle the asset (sale or disposal) in standard Odoo. Reason: %(reason)s')


class StockLot(models.Model):
    _inherit = 'stock.lot'

    i360_company_use = fields.Boolean(string='In Company Use', readonly=True, copy=False, tracking=True, index=True)
    i360_asset_id = fields.Many2one('account.asset', string='Company-use Asset', readonly=True, copy=False)

    def write(self, vals):
        if {'i360_company_use', 'i360_asset_id'} & set(vals) and not self.env.context.get(USE_CTX):
            raise UserError(_('Use "Move to Company Use" or "Return to Stock for Sale".'))
        return super().write(vals)

    def _i360_fin_move(self, destination, origin):
        """Validated internal transfer of the vehicle (same branch)."""
        self.ensure_one()
        quant = self.sudo().quant_ids.filtered(lambda q: q.quantity > 0 and q.location_id.usage == 'internal')[:1]
        if not quant:
            raise UserError(_('Vehicle %s is not in stock.', self.name))
        warehouse = quant.location_id.warehouse_id
        company = quant.company_id or warehouse.company_id
        picking = self.env['stock.picking'].sudo().with_company(company).create({
            'picking_type_id': warehouse.int_type_id.id, 'location_id': quant.location_id.id,
            'location_dest_id': destination.id, 'origin': origin,
            'move_ids': [(0, 0, {'product_id': self.product_id.id, 'product_uom_qty': 1,
                                 'product_uom': self.product_id.uom_id.id, 'location_id': quant.location_id.id,
                                 'location_dest_id': destination.id, 'company_id': company.id})]})
        picking.action_confirm()
        move = picking.move_ids
        move.move_line_ids.unlink()
        self.env['stock.move.line'].sudo().create({
            'move_id': move.id, 'picking_id': picking.id, 'product_id': self.product_id.id,
            'product_uom_id': move.product_uom.id, 'location_id': quant.location_id.id,
            'location_dest_id': destination.id, 'lot_id': self.id, 'quantity': 1})
        move.picked = True
        picking.with_context(skip_backorder=True, skip_sms=True).button_validate()
        return picking, warehouse, company

    def action_i360_move_to_company_use(self):
        """FIN-08: the vehicle leaves the saleable stock for the branch Company Use location and a draft asset
        is prepared at its cost with the asset model of the settings (refused while none is set)."""
        user = self.env.user
        if not (user.has_group(MANAGER_GROUP) or user.has_group(ACCOUNTANT_GROUP)):
            raise AccessError(_('Only a Vehicle Manager or an accountant can move a vehicle to company use.'))
        for lot in self:
            if lot.i360_company_use or lot.commercial_state != 'available':
                raise UserError(_('Only an available vehicle can move to company use (%s).', lot.name))
            company = lot.i360_vm_company_id
            model = company.sudo().i360_company_use_asset_model_id
            if not model:
                raise UserError(_('The asset model for company-use vehicles is not set for %s (pending the '
                                  'accountant, FIN-08). Ask the accountant to set it in Settings.', company.name))
            cost = lot.with_company(company).sudo().total_value
            picking, warehouse, company = lot._i360_fin_move(
                lot.i360_vm_warehouse_id.i360_company_use_location_id, _('Company use %s', lot.name))
            Asset = self.env['account.asset'].sudo().with_company(company)
            asset = Asset.new({'name': _('Company-use vehicle %(vin)s (%(model)s)', vin=lot.name,
                                         model=lot.product_id.display_name),
                               'company_id': company.id, 'model_id': model.id, 'original_value': cost,
                               'acquisition_date': fields.Date.context_today(self), 'state': 'draft'})
            asset._onchange_model_id()
            asset = Asset.create(asset._convert_to_write(asset._cache))
            lot.sudo().with_context(**{USE_CTX: True}).write({'i360_company_use': True, 'i360_asset_id': asset.id})
            lot.sudo().message_post(body=_('Moved to company use by %(user)s (%(picking)s); draft asset %(asset)s at '
                                           '%(cost)s. Nothing posted.', user=user.name, picking=picking.name,
                                           asset=asset.display_name, cost=company.currency_id.format(cost)))
        return True

    def action_i360_return_to_stock(self, reason=None):
        reason = (reason or self.env.context.get('i360_reason') or '').strip()
        if not self.env.user.has_group(MANAGER_GROUP):
            raise AccessError(_('Only a Vehicle Manager can return a company-use vehicle to stock for sale.'))
        if not reason:
            raise UserError(_('Please give a reason.'))
        for lot in self.filtered('i360_company_use'):
            picking, warehouse, company = lot._i360_fin_move(lot.i360_vm_warehouse_id.lot_stock_id,
                                                             _('Return to stock %s', lot.name))
            asset = lot.i360_asset_id
            accountant = self.env.ref(FINANCE_MANAGER_GROUP).sudo().all_user_ids.filtered(
                lambda u: company in u.company_ids and u.active and not u.share and u.id != 1)[:1] or self.env.user
            target = asset.sudo() if asset else lot.sudo()
            # In the accountant's language (as all activities since v0.8.1).
            activity_for(target, accountant, T_BACK_SUMMARY, T_BACK_NOTE, vin=lot.name, reason=reason)
            lot.sudo().with_context(**{USE_CTX: True}).write({'i360_company_use': False})
            lot.sudo().message_post(body=_('Returned to stock for sale by %(user)s (%(picking)s). Reason: %(reason)s',
                                           user=self.env.user.name, picking=picking.name, reason=reason))
        return True

    def action_i360_open_return_wizard(self):
        self.ensure_one()
        return {'type': 'ir.actions.act_window', 'name': _('Return to Stock for Sale'),
                'res_model': 'industry360.finance.reason.wizard', 'view_mode': 'form', 'target': 'new',
                'context': {'default_lot_id': self.id}}


class VehicleReservation(models.Model):
    _inherit = 'industry360.vehicle.reservation'

    def _i360_check_not_company_use(self, lots):
        for lot in lots.filtered('i360_company_use'):
            raise UserError(_('Vehicle %s is in company use: it cannot be reserved or sold.', lot.name))

    @api.model_create_multi
    def create(self, vals_list):
        self._i360_check_not_company_use(
            self.env['stock.lot'].browse([v.get('lot_id') for v in vals_list if v.get('lot_id')]))
        return super().create(vals_list)

    def action_reserve(self):
        self._i360_check_not_company_use(self.lot_id)
        return super().action_reserve()
