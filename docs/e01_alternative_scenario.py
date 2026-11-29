import json
from odoo import Command

company = env.company
company.write({'name': 'E01 Alt Single Company'})
Wh = env['stock.warehouse']
wh_khb = Wh.create({'name': 'Al Khobar', 'code': 'KHB', 'company_id': company.id})
wh_ahs = Wh.create({'name': 'Al Ahsa', 'code': 'AHS', 'company_id': company.id})
plan = env['account.analytic.plan'].create({'name': 'Branch'})
an_khb = env['account.analytic.account'].create({'name': 'Al Khobar', 'plan_id': plan.id})
an_ahs = env['account.analytic.account'].create({'name': 'Al Ahsa', 'plan_id': plan.id})
stock_acc = env['account.account'].search([('account_type', '=', 'asset_current')], limit=1)
categ = env['product.category'].create({
    'name': 'Vehicles', 'property_cost_method': 'average', 'property_valuation': 'real_time',
    'property_stock_valuation_account_id': stock_acc.id})
tmpl = env['product.template'].create({
    'name': 'Sample Sedan B', 'type': 'consu', 'is_storable': True, 'tracking': 'serial',
    'is_vehicle': True, 'lot_valuated': True, 'categ_id': categ.id, 'invoice_policy': 'order'})
variant = tmpl.product_variant_id
supplier = env['res.partner'].create({'name': 'Synthetic Supplier'})
customer = env['res.partner'].create({'name': 'Synthetic Customer'})
freight_acc = env['account.account'].search([('account_type', '=', 'expense')], limit=1)
lc_product = env['product.product'].create({'name': 'Freight', 'type': 'service', 'landed_cost_ok': True})
obs = {'freight_expense_account': freight_acc.display_name}

def lot_cost(lot):
    return {'standard_price': lot.standard_price, 'total_value': lot.total_value, 'qty': lot.product_qty}

# 1. receive at KHB
po = env['purchase.order'].create({'partner_id': supplier.id, 'picking_type_id': wh_khb.in_type_id.id,
    'order_line': [Command.create({'product_id': variant.id, 'product_qty': 1, 'price_unit': 70000.0,
                                   'tax_ids': [Command.clear()],
                                   'analytic_distribution': {str(an_khb.id): 100}})]})
po.button_confirm()
receipt = po.picking_ids
move = receipt.move_ids
move.move_line_ids.unlink()
env['stock.move.line'].create({'move_id': move.id, 'picking_id': receipt.id, 'product_id': variant.id,
    'product_uom_id': move.product_uom.id, 'location_id': move.location_id.id,
    'location_dest_id': move.location_dest_id.id, 'lot_name': 'ALTVH000000000501', 'quantity': 1})
move.picked = True
receipt.button_validate()
lot = env['stock.lot'].search([('name', '=', 'ALTVH000000000501')])
obs['1_after_receipt_khb'] = lot_cost(lot)

# 2. landed cost on that VIN
lc = env['stock.landed.cost'].create({'picking_ids': [Command.set(receipt.ids)],
    'i360_lot_ids': [Command.set(lot.ids)],
    'cost_lines': [Command.create({'product_id': lc_product.id, 'name': 'Freight', 'price_unit': 1500.0,
                                   'split_method': 'equal', 'account_id': freight_acc.id})]})
lc.compute_landed_cost()
lc.button_validate()
obs['2_after_landed_cost'] = lot_cost(lot)
obs['2_landed_cost_entry'] = lc.account_move_id.name

# 3. two-step inter-warehouse transfer through the company's transit location
transit = company.internal_transit_location_id
transfer_in = env['stock.picking'].create({'picking_type_id': wh_ahs.in_type_id.id,
    'location_id': transit.id, 'location_dest_id': wh_ahs.lot_stock_id.id,
    'move_ids': [Command.create({'product_id': variant.id, 'product_uom_qty': 1, 'product_uom': variant.uom_id.id,
                                 'location_id': transit.id, 'location_dest_id': wh_ahs.lot_stock_id.id,
                                 'procure_method': 'make_to_order'})]})
dispatch = env['stock.picking'].create({'picking_type_id': wh_khb.int_type_id.id,
    'location_id': wh_khb.lot_stock_id.id, 'location_dest_id': transit.id,
    'move_ids': [Command.create({'product_id': variant.id, 'product_uom_qty': 1, 'product_uom': variant.uom_id.id,
                                 'location_id': wh_khb.lot_stock_id.id, 'location_dest_id': transit.id,
                                 'move_dest_ids': [Command.link(transfer_in.move_ids.id)]})]})
dispatch.action_confirm()
transfer_in.action_confirm()
dispatch.move_ids.move_line_ids.unlink()
env['stock.move.line'].create({'move_id': dispatch.move_ids.id, 'picking_id': dispatch.id, 'product_id': variant.id,
    'product_uom_id': variant.uom_id.id, 'location_id': wh_khb.lot_stock_id.id, 'location_dest_id': transit.id,
    'lot_id': lot.id, 'quantity': 1})
dispatch.button_validate()
obs['3_dispatch_value'] = dispatch.move_ids.value
obs['3_dispatch_is_out'] = bool(dispatch.move_ids._is_out())
obs['3_after_dispatch'] = lot_cost(lot)
obs['3_lot_location'] = lot.quant_ids.filtered(lambda q: q.quantity > 0).location_id.complete_name
transfer_in.action_assign()
transfer_in.button_validate()
obs['4_branch_receipt_value'] = transfer_in.move_ids.value
obs['4_branch_receipt_is_in'] = bool(transfer_in.move_ids._is_in())
obs['4_after_branch_receipt'] = lot_cost(lot)

# 5. sell at AHS
order = env['sale.order'].create({'partner_id': customer.id, 'warehouse_id': wh_ahs.id,
    'order_line': [Command.create({'product_id': variant.id, 'product_uom_qty': 1, 'price_unit': 95000.0,
                                   'tax_ids': [Command.clear()], 'analytic_distribution': {str(an_ahs.id): 100}})]})
env['industry360.reserve.vin.wizard'].create({'sale_line_id': order.order_line.id, 'lot_id': lot.id}).action_confirm()
order.action_confirm()
invoice = order._create_invoices()
invoice.action_post()
delivery = order.picking_ids
delivery.action_assign()
dm = delivery.move_ids
if dm.move_line_ids:
    dm.move_line_ids[:1].lot_id = lot
dm.picked = True
delivery.with_context(skip_sms=True).button_validate()
obs['5_delivery_value_ahs'] = dm.value
obs['5_after_delivery'] = lot_cost(lot)
report = env['industry360.vin.margin.report'].search([('lot_id', '=', lot.id)])
obs['6_margin_report'] = {'revenue': report.revenue, 'cost': report.cost, 'margin': report.margin,
                          'delivery_value': report.delivery_value}
lines = env['account.move.line'].search([('parent_state', '=', 'posted'), ('product_id', '=', variant.id)])
obs['7_journal_lines'] = [{'move': l.move_id.name, 'type': l.move_id.move_type,
                           'account': f'{l.account_id.code} {l.account_id.name}',
                           'account_type': l.account_id.account_type, 'balance': l.balance,
                           'analytic': l.analytic_distribution} for l in lines]
print('E01-ALT OBSERVATIONS ' + json.dumps(obs, default=str, indent=1))
env.cr.rollback()
