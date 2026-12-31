"""IF-02: parts quantities. Odoo mirrors the DMS; nobody moves, buys or sells these parts in Odoo."""
from odoo import _, api, fields, models
from odoo.exceptions import UserError

from .dms_records import is_engine


class ProductTemplate(models.Model):
    _inherit = 'product.template'

    i360_dms_part = fields.Boolean(string='DMS Spare Part', readonly=True, copy=False, index=True)
    i360_dms_review = fields.Boolean(
        string='To Review', copy=False, help='Created from a DMS stock message; check its name and unit.')
    i360_dms_replaced_by_id = fields.Many2one('product.template', string='Replaced by Part', readonly=True, copy=False)

    def action_i360_dms_reviewed(self):
        self.write({'i360_dms_review': False})


class StockLocation(models.Model):
    _inherit = 'stock.location'

    i360_dms_mirror = fields.Boolean(string='Mirrored from the DMS', readonly=True, copy=False)


def check_not_mirrored(records, products, locations):
    """Refuse any parts transaction that does not come from a DMS stock message."""
    if is_engine(records.env):
        return
    parts = products.sudo().filtered('i360_dms_part')
    if parts:
        raise UserError(records.env._(
            'Part %s is managed in the DMS. Buy, sell, move or count it there; Odoo only shows its quantity.',
            parts[:1].display_name))
    if locations.sudo().filtered('i360_dms_mirror'):
        raise UserError(records.env._('Location %s mirrors a DMS warehouse. Stock cannot be moved in it from Odoo.',
                          locations.sudo().filtered('i360_dms_mirror')[:1].display_name))


class StockMove(models.Model):
    _inherit = 'stock.move'

    @api.constrains('product_id', 'location_id', 'location_dest_id')
    def _check_i360_dms_mirror(self):
        check_not_mirrored(self, self.product_id, self.location_id | self.location_dest_id)


class StockMoveLine(models.Model):
    _inherit = 'stock.move.line'

    @api.constrains('product_id', 'location_id', 'location_dest_id')
    def _check_i360_dms_mirror(self):
        check_not_mirrored(self, self.product_id, self.location_id | self.location_dest_id)


class StockQuant(models.Model):
    _inherit = 'stock.quant'

    @api.constrains('product_id', 'location_id', 'inventory_quantity')
    def _check_i360_dms_mirror(self):
        check_not_mirrored(self, self.product_id, self.location_id.filtered('i360_dms_mirror'))


class SaleOrderLine(models.Model):
    _inherit = 'sale.order.line'

    @api.constrains('product_id')
    def _check_i360_dms_part(self):
        check_not_mirrored(self, self.product_id, self.env['stock.location'])


class PurchaseOrderLine(models.Model):
    _inherit = 'purchase.order.line'

    @api.constrains('product_id')
    def _check_i360_dms_part(self):
        check_not_mirrored(self, self.product_id, self.env['stock.location'])


class DmsPartStock(models.Model):
    _name = 'industry360.dms.part.stock'
    _inherit = ['industry360.dms.readonly']
    _description = 'DMS Part Quantity'
    _order = 'warehouse_id, product_id'

    product_id = fields.Many2one('product.product', string='Part', required=True, readonly=True, index=True, ondelete='cascade')
    warehouse_id = fields.Many2one('industry360.dms.warehouse', required=True, readonly=True, index=True, ondelete='cascade')
    company_id = fields.Many2one(related='warehouse_id.company_id', store=True)
    dms_quantity = fields.Float(string='DMS Quantity', digits='Product Unit', readonly=True)
    dms_updated_at = fields.Datetime(string='Updated in DMS', readonly=True)
    odoo_quantity = fields.Float(string='Odoo Quantity', digits='Product Unit', compute='_compute_odoo_quantity')
    difference = fields.Float(digits='Product Unit', compute='_compute_odoo_quantity')
    uom_id = fields.Many2one(related='product_id.uom_id')
    retail_price = fields.Float(related='product_id.list_price', string='Retail Price')

    _part_unique = models.Constraint('UNIQUE(product_id, warehouse_id)', 'One quantity per part and warehouse.')

    @api.depends('product_id', 'warehouse_id', 'dms_quantity')
    def _compute_odoo_quantity(self):
        for stock in self:
            stock.odoo_quantity = stock._i360_odoo_quantity()
            stock.difference = stock.odoo_quantity - stock.dms_quantity

    def _i360_odoo_quantity(self):
        self.ensure_one()
        return sum(self.env['stock.quant'].sudo().search([
            ('product_id', '=', self.product_id.id), ('location_id', '=', self.warehouse_id.location_id.id)]).mapped('quantity'))

    def _i360_set_quantity(self, quantity, updated_at):
        """Odoo's quantity becomes the DMS quantity, by an inventory adjustment only."""
        self.ensure_one()
        self.write({'dms_quantity': quantity, 'dms_updated_at': updated_at})
        if self.product_id.uom_id.compare(self._i360_odoo_quantity(), quantity) == 0:
            return False
        Quant = self.env['stock.quant'].with_company(self.company_id).with_context(
            inventory_mode=True, inventory_name=_('DMS quantity (%s)', self.warehouse_id.code))
        location = self.warehouse_id.location_id
        quant = Quant.search([('product_id', '=', self.product_id.id), ('location_id', '=', location.id)], limit=1)
        if quant:
            quant.inventory_quantity = quantity
        else:
            quant = Quant.create({'product_id': self.product_id.id, 'location_id': location.id,
                                  'inventory_quantity': quantity})
        quant._apply_inventory()
        return True


class DmsStockCheck(models.Model):
    _name = 'industry360.dms.stock.check'
    _inherit = ['industry360.dms.readonly']
    _description = 'Daily Parts Reconciliation'
    _order = 'date desc, id desc'

    name = fields.Char(compute='_compute_name')
    date = fields.Datetime(string='Balance Date', required=True, readonly=True)
    warehouse_id = fields.Many2one('industry360.dms.warehouse', required=True, readonly=True)
    company_id = fields.Many2one(related='warehouse_id.company_id', store=True)
    part_count = fields.Integer(string='Parts Compared', readonly=True)
    line_ids = fields.One2many('industry360.dms.stock.check.line', 'check_id', string='Differences Corrected', readonly=True)
    difference_count = fields.Integer(compute='_compute_difference_count', store=True)

    @api.depends('warehouse_id', 'date')
    def _compute_name(self):
        for check in self:
            check.name = '%s %s' % (check.warehouse_id.name or '', fields.Date.to_string(check.date) or '')

    @api.depends('line_ids')
    def _compute_difference_count(self):
        for check in self:
            check.difference_count = len(check.line_ids)


class DmsStockCheckLine(models.Model):
    _name = 'industry360.dms.stock.check.line'
    _inherit = ['industry360.dms.readonly']
    _description = 'Daily Parts Reconciliation Difference'

    check_id = fields.Many2one('industry360.dms.stock.check', required=True, readonly=True, index=True, ondelete='cascade')
    company_id = fields.Many2one(related='check_id.company_id', store=True)
    product_id = fields.Many2one('product.product', string='Part', required=True, readonly=True)
    odoo_quantity = fields.Float(string='Odoo Quantity Before', digits='Product Unit', readonly=True)
    dms_quantity = fields.Float(string='DMS Quantity', digits='Product Unit', readonly=True)
    difference = fields.Float(digits='Product Unit', readonly=True)
    note = fields.Selection([('missing', 'Not in the DMS balance'), ('changed', 'Quantity differs')], readonly=True)
