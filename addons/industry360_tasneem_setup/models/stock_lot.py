from odoo import _, api, models
from odoo.exceptions import UserError

TRANSIT_XMLID = 'industry360_tasneem_setup.location_inter_branch_transit'


class StockLot(models.Model):
    _inherit = 'stock.lot'

    @api.model_create_multi
    def create(self, vals_list):
        # A vehicle moves between branches (separate companies), and Odoo's company check
        # only accepts a lot of the same company or without company. VINs are unique across
        # all companies anyway, so vehicle lots are created without a company.
        products = self.env['product.product']
        for vals in vals_list:
            product_id = vals.get('product_id', self.env.context.get('default_product_id'))
            if product_id and products.browse(product_id).is_vehicle:
                vals['company_id'] = False
        lots = super().create(vals_list)
        lots.filtered(lambda l: l.is_vehicle and l.company_id).write({'company_id': False})
        return lots

    def action_i360_transfer_to_warehouse(self, dest_warehouse):
        """Send one vehicle to another branch in two steps through the transit location.

        Step 1 (sending branch): stock -> Inter-Branch Transit.
        Step 2 (receiving branch): Inter-Branch Transit -> stock, chained to step 1; the
        vehicle stays in transit until the receiving branch validates it.
        The commercial status is not changed by either step.

        :return: (dispatch picking, receipt picking)
        """
        self.ensure_one()
        lot = self
        if not lot.is_vehicle:
            raise UserError(_('%s is not a vehicle.', lot.display_name))
        quant = lot.quant_ids.filtered(lambda q: q.quantity > 0 and q.location_id.usage == 'internal')[:1]
        if not quant:
            raise UserError(_('Vehicle %s is not in stock.', lot.name))
        source_wh = quant.location_id.warehouse_id
        if not source_wh or source_wh == dest_warehouse:
            raise UserError(_('Choose a different branch warehouse.'))
        transit = self.env.ref(TRANSIT_XMLID)
        product = lot.product_id

        receipt = self.env['stock.picking'].with_company(dest_warehouse.company_id).create({
            'picking_type_id': dest_warehouse.in_type_id.id,
            'location_id': transit.id,
            'location_dest_id': dest_warehouse.lot_stock_id.id,
            'origin': _('Branch transfer %s', lot.name),
            'move_ids': [(0, 0, {
                'product_id': product.id,
                'product_uom_qty': 1,
                'product_uom': product.uom_id.id,
                'location_id': transit.id,
                'location_dest_id': dest_warehouse.lot_stock_id.id,
                'company_id': dest_warehouse.company_id.id,
                'procure_method': 'make_to_order',
            })],
        })
        dispatch = self.env['stock.picking'].with_company(source_wh.company_id).create({
            'picking_type_id': source_wh.int_type_id.id,
            'location_id': quant.location_id.id,
            'location_dest_id': transit.id,
            'origin': _('Branch transfer %s', lot.name),
            'move_ids': [(0, 0, {
                'product_id': product.id,
                'product_uom_qty': 1,
                'product_uom': product.uom_id.id,
                'location_id': quant.location_id.id,
                'location_dest_id': transit.id,
                'company_id': source_wh.company_id.id,
                'move_dest_ids': [(4, receipt.move_ids.id)],
            })],
        })
        dispatch.action_confirm()
        receipt.action_confirm()
        move = dispatch.move_ids
        move.move_line_ids.unlink()
        self.env['stock.move.line'].create({
            'move_id': move.id, 'picking_id': dispatch.id, 'product_id': product.id,
            'product_uom_id': product.uom_id.id, 'location_id': quant.location_id.id,
            'location_dest_id': transit.id, 'lot_id': lot.id, 'quantity': 1,
            'company_id': source_wh.company_id.id,
        })
        return dispatch, receipt
