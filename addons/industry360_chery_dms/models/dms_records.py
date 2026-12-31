"""What Odoo keeps from the Chery DMS: code tables, vehicles, maintenance order references and customer IDs.

Everything here is written by the DMS messages only (dms_handlers.py). Users read it.
"""
from odoo import _, api, fields, models
from odoo.exceptions import AccessError, UserError

ENGINE_CTX = 'i360_dms_engine'
ENGINE_TOKEN = object()  # a context sent by a client can never hold this very object
PAY_TYPES = [('customer', 'Customer'), ('warranty', 'Warranty'), ('internal', 'Internal')]
ORDER_STAGES = [('open', 'Open'), ('progress', 'In Progress'), ('closed', 'Closed'), ('cancelled', 'Cancelled')]


def is_engine(env):
    """True only for the server code that processes a DMS message."""
    return env.su and env.context.get(ENGINE_CTX) is ENGINE_TOKEN


class DmsReadOnly(models.AbstractModel):
    _name = 'industry360.dms.readonly'
    _description = 'Record Owned by the DMS'

    def _i360_check_engine(self):
        if not is_engine(self.env):
            raise AccessError(_('This record belongs to the DMS. It can only be changed in the DMS.'))

    @api.model_create_multi
    def create(self, vals_list):
        self._i360_check_engine()
        return super().create(vals_list)

    def write(self, vals):
        self._i360_check_engine()
        return super().write(vals)

    def unlink(self):
        self._i360_check_engine()
        return super().unlink()


class DmsWarehouse(models.Model):
    _name = 'industry360.dms.warehouse'
    _description = 'DMS Parts Warehouse'
    _order = 'company_id, code'
    _check_company_auto = True

    code = fields.Char(string='DMS Warehouse Code', required=True)
    name = fields.Char(required=True)
    company_id = fields.Many2one('res.company', string='Branch', required=True, default=lambda self: self.env.company)
    location_id = fields.Many2one(
        'stock.location', string='Mirrored Location', readonly=True, copy=False, check_company=True,
        help='Created automatically. Users cannot move or sell stock from it.')
    active = fields.Boolean(default=True)

    _code_unique = models.Constraint('UNIQUE(code)', 'This DMS warehouse code is already used.')

    @api.model_create_multi
    def create(self, vals_list):
        warehouses = super().create(vals_list)
        for warehouse in warehouses:
            parent = self.env.ref('industry360_chery_dms.location_dms_parts')
            warehouse.location_id = self.env['stock.location'].sudo().create({
                'name': '%s (%s)' % (warehouse.name, warehouse.code), 'location_id': parent.id, 'usage': 'internal',
                'company_id': warehouse.company_id.id, 'i360_dms_mirror': True})
        return warehouses

    def write(self, vals):
        if 'company_id' in vals and self.location_id.quant_ids:
            raise UserError(_('A DMS warehouse that already has quantities cannot move to another branch.'))
        res = super().write(vals)
        if 'company_id' in vals:
            for warehouse in self:
                warehouse.location_id.sudo().company_id = warehouse.company_id
        return res


class DmsOrderStatus(models.Model):
    _name = 'industry360.dms.order.status'
    _description = 'DMS Order Status Code'
    _order = 'sequence, id'

    sequence = fields.Integer(default=10)
    code = fields.Char(string='DMS Status Code', required=True)
    name = fields.Char(string='Shown in Odoo', required=True, translate=True)
    stage = fields.Selection(ORDER_STAGES, required=True, default='open')

    _code_unique = models.Constraint('UNIQUE(code)', 'This DMS status code is already mapped.')


class DmsVehicle(models.Model):
    """A vehicle known to the DMS. It never creates stock: a VIN that Odoo sold or stocks is only linked."""
    _name = 'industry360.dms.vehicle'
    _inherit = ['industry360.dms.readonly']
    _description = 'DMS Vehicle'
    _rec_name = 'vin'
    _order = 'vin'

    vin = fields.Char(string='VIN', required=True, readonly=True)
    dms_vehicle_id = fields.Char(string='DMS Vehicle ID', readonly=True, index=True)
    lot_id = fields.Many2one('stock.lot', string='Vehicle in Odoo', readonly=True, index='btree_not_null')
    brand = fields.Char(readonly=True)
    model = fields.Char(string='Vehicle Model', readonly=True)
    model_year = fields.Char(readonly=True)
    plate = fields.Char(string='Plate Number', readonly=True)
    color = fields.Char(string='Colour', readonly=True)
    partner_id = fields.Many2one('res.partner', string='Current Owner', readonly=True, index='btree_not_null')
    warranty_start = fields.Date(readonly=True)
    warranty_end = fields.Date(readonly=True)
    warranty_km = fields.Integer(string='Warranty Kilometre Limit', readonly=True)
    order_ids = fields.One2many('industry360.dms.order', 'vehicle_id', string='Maintenance Orders')
    dms_updated_at = fields.Datetime(string='Updated in DMS', readonly=True)

    _vin_unique = models.Constraint('UNIQUE(vin)', 'This VIN is already registered.')


class DmsOrder(models.Model):
    _name = 'industry360.dms.order'
    _inherit = ['industry360.dms.readonly']
    _description = 'DMS Maintenance Order'
    _order = 'date_open desc, id desc'

    name = fields.Char(string='DMS Order Number', required=True, readonly=True)
    company_id = fields.Many2one('res.company', string='Branch', required=True, readonly=True, index=True)
    partner_id = fields.Many2one('res.partner', string='Customer', readonly=True, index=True)
    vehicle_id = fields.Many2one('industry360.dms.vehicle', string='VIN', readonly=True, index=True)
    lot_id = fields.Many2one(related='vehicle_id.lot_id', store=True, index='btree_not_null')
    order_type = fields.Char(readonly=True)
    pay_type = fields.Selection(PAY_TYPES, required=True, readonly=True)
    status_id = fields.Many2one('industry360.dms.order.status', string='Status', required=True, readonly=True)
    stage = fields.Selection(related='status_id.stage', store=True, index=True)
    mileage = fields.Integer(string='Mileage (km)', readonly=True)
    date_open = fields.Datetime(string='Opened', readonly=True)
    date_close = fields.Datetime(string='Closed on', readonly=True)
    dms_updated_at = fields.Datetime(string='Updated in DMS', readonly=True)
    invoice_ids = fields.One2many('account.move', 'i360_dms_order_id', string='Invoices', readonly=True)
    invoice_count = fields.Integer(compute='_compute_invoice', store=True)
    invoice_missing = fields.Boolean(
        string='Invoice Missing', compute='_compute_invoice', store=True, index=True,
        help='Closed and paid by the customer, but no invoice was received from the DMS.')

    _name_unique = models.Constraint('UNIQUE(company_id, name)', 'This DMS order is already registered.')

    @api.depends('stage', 'pay_type', 'invoice_ids.state', 'invoice_ids.move_type')
    def _compute_invoice(self):
        for order in self:
            invoices = order.sudo().invoice_ids.filtered(lambda m: m.move_type == 'out_invoice' and m.state != 'cancel')
            order.invoice_count = len(invoices)
            order.invoice_missing = order.stage == 'closed' and order.pay_type == 'customer' and not invoices


class ResPartner(models.Model):
    _inherit = 'res.partner'

    i360_dms_customer_id = fields.Char(
        string='DMS Customer ID', copy=False, readonly=True, index='btree_not_null', tracking=True,
        help='Number of this customer in the Chery DMS, received with the customer record.')

    _i360_dms_customer_unique = models.UniqueIndex(
        '(i360_dms_customer_id) WHERE i360_dms_customer_id IS NOT NULL', 'This DMS customer ID is already linked.')


class StockLot(models.Model):
    _inherit = 'stock.lot'

    i360_dms_order_ids = fields.One2many('industry360.dms.order', 'lot_id', string='DMS Maintenance Orders')
    i360_dms_order_count = fields.Integer(compute='_compute_i360_dms_order_count')

    def _compute_i360_dms_order_count(self):
        counts = dict(self.env['industry360.dms.order']._read_group([('lot_id', 'in', self.ids)], ['lot_id'], ['__count']))
        for lot in self:
            lot.i360_dms_order_count = counts.get(lot, 0)

    def action_i360_dms_orders(self):
        self.ensure_one()
        action = self.env['ir.actions.act_window']._for_xml_id('industry360_chery_dms.action_dms_order')
        return dict(action, domain=[('lot_id', '=', self.id)], context={})
