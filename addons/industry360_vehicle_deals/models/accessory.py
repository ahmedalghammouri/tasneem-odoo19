from odoo import _, api, fields, models

FITTING = [('fitted', 'Fitted'), ('loose', 'Loose')]
CHARGE = [('paid', 'Paid'), ('complimentary', 'Complimentary')]


class ProductTemplate(models.Model):
    _inherit = 'product.template'

    i360_is_accessory = fields.Boolean(
        string='Vehicle Accessory', compute='_compute_i360_is_accessory', store=True, readonly=False,
        help='Sold on vehicle deals as fitted or loose, paid or complimentary. Set automatically for '
             'products in the Accessories category.')
    i360_accessory_id = fields.Many2one(
        'industry360.vehicle.accessory', string='Accessory (catalogue)',
        help='The entry of the accessories catalogue this product fits on the vehicle.')
    i360_is_used = fields.Boolean(
        string='Used Vehicle', index=True,
        help='A used (trade-in) vehicle. Kept out of the new-vehicle screens.')

    @api.depends('categ_id')
    def _compute_i360_is_accessory(self):
        category = self.env.ref('industry360_vehicle_deals.product_category_accessories', raise_if_not_found=False)
        for template in self:
            if category and template.categ_id:
                template.i360_is_accessory = template.categ_id.parent_path.startswith(category.parent_path)
            else:
                template.i360_is_accessory = template.i360_is_accessory


class ProductCategory(models.Model):
    _inherit = 'product.category'

    @api.model
    def _i360_deals_copy_vehicle_costing(self):
        """Used Vehicles follow the costing of the new-vehicle category already set up (no new
        accounting choice); without one, average cost so a trade-in is valued at its approved value.
        The accounting of trade-ins and used-car VAT is FR-07, pending the accountant."""
        used = self.env.ref('industry360_vehicle_deals.product_category_used_vehicles', raise_if_not_found=False)
        if not used:
            return True
        vehicle = self.env['product.template'].sudo().with_context(active_test=False).search(
            [('is_vehicle', '=', True), ('i360_is_used', '=', False)], limit=1)
        for company in self.env['res.company'].sudo().search([]):
            source = vehicle.categ_id.with_company(company) if vehicle else False
            vals = {'property_cost_method': source.property_cost_method if source else 'average'}
            if source:
                vals['property_valuation'] = source.property_valuation
            used.sudo().with_company(company).write(vals)
        return True


class SaleOrderLine(models.Model):
    _inherit = 'sale.order.line'

    i360_is_accessory = fields.Boolean(related='product_id.product_tmpl_id.i360_is_accessory',
                                       string='Is an Accessory')
    i360_acc_fitting = fields.Selection(FITTING, string='Fitting')
    i360_acc_charge = fields.Selection(CHARGE, string='Charge')
    i360_list_price_unit = fields.Monetary(
        string='List Price', compute='_compute_i360_list_price_unit', store=True, currency_field='currency_id',
        help='Price of the product in the price list of the deal; discounts are measured against it.')

    @api.depends('product_id', 'product_uom_qty', 'order_id.pricelist_id')
    def _compute_i360_list_price_unit(self):
        for line in self:
            if line.order_id.state in ('sale', 'cancel') and line.i360_list_price_unit:
                line.i360_list_price_unit = line.i360_list_price_unit  # the deal keeps the price it was made at
                continue
            if line.is_reward_line:
                line.i360_list_price_unit = 0.0
                continue
            if not line.product_id or line.display_type:
                line.i360_list_price_unit = 0.0
                continue
            if line.order_id.pricelist_id and not line.product_id.product_tmpl_id.i360_is_used:
                # T-204: an approved price list is the price, not a discount.
                line.i360_list_price_unit = line._get_pricelist_price()
                continue
            price = line.product_id.lst_price
            company = line.order_id.company_id or self.env.company
            if line.currency_id and company.currency_id != line.currency_id:
                price = company.currency_id._convert(price, line.currency_id, company, fields.Date.today())
            line.i360_list_price_unit = price

    @api.onchange('product_id')
    def _onchange_i360_accessory_defaults(self):
        if self.product_id.product_tmpl_id.i360_is_accessory:
            self.i360_acc_fitting = self.i360_acc_fitting or 'fitted'
            self.i360_acc_charge = self.i360_acc_charge or 'paid'

    @api.onchange('i360_acc_charge')
    def _onchange_i360_acc_charge(self):
        if self.i360_acc_charge == 'complimentary':
            self.discount = 100.0

    @api.model
    def _i360_accessory_vals(self, vals, product=None):
        product = product or self.env['product.product'].browse(vals.get('product_id'))
        if product.product_tmpl_id.i360_is_accessory:
            vals.setdefault('i360_acc_fitting', 'fitted')
            vals.setdefault('i360_acc_charge', 'paid')
        if vals.get('i360_acc_charge') == 'complimentary':
            # Complimentary: the line keeps its list price and is fully discounted, so the
            # value given away counts toward the deal discount (SAL-01).
            vals['discount'] = 100.0
        return vals

    @api.model_create_multi
    def create(self, vals_list):
        vals_list = [self._i360_accessory_vals(dict(vals)) for vals in vals_list]
        lines = super().create(vals_list)
        lines.order_id._i360_disc_check_reset()
        return lines

    def write(self, vals):
        if vals.get('i360_acc_charge') == 'complimentary':
            vals = dict(vals, discount=100.0)
        res = super().write(vals)
        if {'product_id', 'product_uom_qty', 'price_unit', 'discount', 'i360_acc_charge', 'technical_price_unit'} & set(vals):
            self.order_id._i360_disc_check_reset()
        return res

    def unlink(self):
        orders = self.order_id
        res = super().unlink()
        orders.exists()._i360_disc_check_reset()
        return res

    def _action_launch_stock_rule(self, **kwargs):
        res = super()._action_launch_stock_rule(**kwargs)
        self._i360_accessories_from_location()
        return res

    def _i360_accessories_from_location(self):
        """Accessories are delivered from the branch Accessories location (INV-05)."""
        for line in self.filtered(lambda l: l.i360_is_accessory):
            location = line.order_id.warehouse_id.i360_accessories_location_id
            if not location:
                continue
            moves = line.move_ids.filtered(
                lambda m: m.state not in ('done', 'cancel') and m.location_id == line.order_id.warehouse_id.lot_stock_id
                and location.parent_path.startswith(m.location_id.parent_path))
            if moves:
                moves._do_unreserve()
                moves.write({'location_id': location.id})
                moves._action_assign()


class VehicleFittedAccessory(models.Model):
    _name = 'industry360.vehicle.fitted.accessory'
    _description = 'Fitted Accessory'
    _order = 'lot_id, date desc, id'

    lot_id = fields.Many2one('stock.lot', string='Vehicle (VIN)', required=True, index=True, ondelete='cascade')
    product_id = fields.Many2one('product.product', string='Product')
    accessory_id = fields.Many2one('industry360.vehicle.accessory', string='Accessory')
    name = fields.Char(string='Description', required=True)
    sale_line_id = fields.Many2one('sale.order.line', string='Deal Line', index='btree_not_null')
    order_id = fields.Many2one(related='sale_line_id.order_id', string='Deal', store=True)
    charge = fields.Selection(CHARGE, string='Charge')
    date = fields.Date(string='Fitted on', default=fields.Date.context_today)
    source = fields.Selection(
        [('deal', 'Deal delivery'), ('phase1', 'Vehicle record (before deals)'), ('manual', 'Manual')],
        string='Source', default='manual', required=True)

    _deal_line_unique = models.Constraint('UNIQUE(lot_id, sale_line_id)',
                                          'This deal line is already on the vehicle.')

    @api.model
    def _i360_migrate_phase1(self):
        """Phase 1 kept the accessories of a vehicle as tags (i360_vm_accessory_ids). Copy them as
        lines of the fitted-accessories list once; the tags stay as they are. Idempotent."""
        lots = self.env['stock.lot'].sudo().with_context(active_test=False).search(
            [('i360_vm_accessory_ids', '!=', False)])
        existing = {(r.lot_id.id, r.accessory_id.id) for r in self.sudo().search(
            [('lot_id', 'in', lots.ids), ('accessory_id', '!=', False)])}
        vals_list = []
        for lot in lots:
            for accessory in lot.i360_vm_accessory_ids:
                if (lot.id, accessory.id) not in existing:
                    vals_list.append({'lot_id': lot.id, 'accessory_id': accessory.id, 'name': accessory.name,
                                      'source': 'phase1', 'date': False})
        return self.sudo().create(vals_list)


class StockMove(models.Model):
    _inherit = 'stock.move'

    def _action_done(self, cancel_backorder=False):
        moves = super()._action_done(cancel_backorder=cancel_backorder)
        delivered = moves.filtered(
            lambda m: m.state == 'done' and m.location_dest_id.usage == 'customer' and m.sale_line_id
            and m.product_id.is_vehicle)
        for move in delivered:
            for lot in move.move_line_ids.lot_id:
                move.sale_line_id.order_id._i360_fill_fitted_accessories(lot)
        return moves
