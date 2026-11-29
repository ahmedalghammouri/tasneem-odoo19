from odoo import _, api, fields, models
from odoo.exceptions import AccessError, UserError

REFERENCE_FIELDS = {'i360_dms_vehicle_id', 'i360_dms_order_ref'}


def _check_reference_write(model, vals):
    """DMS reference fields are filled by the (future) integration or an administrator only."""
    if REFERENCE_FIELDS & set(vals) and not (model.env.su or model.env.user.has_group('base.group_system')):
        raise AccessError(model.env._('DMS reference fields can only be changed by an administrator or the DMS integration.'))


class ResCompany(models.Model):
    _inherit = 'res.company'

    i360_dms_integration_enabled = fields.Boolean(
        string='Chery DMS Integration', default=False,
        help='Off until the Chery DMS specification is received and the connector is built. '
             'Turning it on does not start any synchronisation: no connector exists yet.')


class ResConfigSettings(models.TransientModel):
    _inherit = 'res.config.settings'

    i360_dms_integration_enabled = fields.Boolean(
        related='company_id.i360_dms_integration_enabled', readonly=False)


class VehicleBrand(models.Model):
    _name = 'industry360.vehicle.brand'
    _description = 'Vehicle Brand'
    _order = 'name'

    name = fields.Char(required=True)
    active = fields.Boolean(default=True)
    dms_owns_sales = fields.Boolean(
        string='Sales Owned by DMS',
        help='Decision S-01: customer sales of this brand are made in the DMS. Odoo refuses to '
             'confirm customer sales orders for its vehicles; purchases, stock, inter-branch '
             'transfers and service are not affected.')

    _name_unique = models.Constraint('UNIQUE(name)', 'This brand already exists.')


class ProductTemplate(models.Model):
    _inherit = 'product.template'

    i360_brand_id = fields.Many2one('industry360.vehicle.brand', string='Vehicle Brand', index='btree_not_null')


class StockLot(models.Model):
    _inherit = 'stock.lot'

    i360_dms_vehicle_id = fields.Char(
        string='DMS Vehicle ID', copy=False, readonly=True, index='btree_not_null',
        help='Reference of this vehicle in the Chery DMS, for later matching. Empty until the integration exists.')

    def write(self, vals):
        _check_reference_write(self, vals)
        return super().write(vals)


class SaleOrder(models.Model):
    _inherit = 'sale.order'

    i360_dms_order_ref = fields.Char(
        string='DMS Order Reference', copy=False, readonly=True, index='btree_not_null',
        help='Reference of this sale in the Chery DMS, for later matching. Empty until the integration exists.')

    def write(self, vals):
        _check_reference_write(self, vals)
        return super().write(vals)

    def _i360_dms_owned_lines(self):
        self.ensure_one()
        if self.i360_internal_transfer:
            return self.env['sale.order.line']
        return self.order_line.filtered(
            lambda l: not l.display_type and l.product_id.is_vehicle
            and l.product_id.product_tmpl_id.i360_brand_id.dms_owns_sales)

    def action_confirm(self):
        for order in self:
            lines = order._i360_dms_owned_lines()
            if lines:
                brands = lines.product_id.product_tmpl_id.i360_brand_id
                raise UserError(_(
                    'Customer sales of %(brands)s vehicles are owned by the Chery DMS (decision S-01). '
                    'Confirm this sale in the DMS; order %(order)s cannot be confirmed in Odoo.',
                    brands=', '.join(brands.mapped('name')), order=order.name))
        return super().action_confirm()


class DmsFieldMapping(models.Model):
    _name = 'industry360.dms.field.mapping'
    _description = 'Chery DMS Field Mapping'
    _order = 'sequence, id'

    sequence = fields.Integer(default=10)
    dms_field_name = fields.Char(string='DMS Field Name', required=True,
                                 help='As named in the Chery DMS specification (not available yet).')
    odoo_model_id = fields.Many2one('ir.model', string='Odoo Model', ondelete='cascade')
    odoo_field_id = fields.Many2one('ir.model.fields', string='Odoo Field', ondelete='cascade',
                                    domain="[('model_id', '=', odoo_model_id)]")
    direction = fields.Selection(
        [('dms_to_odoo', 'DMS to Odoo'), ('odoo_to_dms', 'Odoo to DMS'), ('both', 'Both ways')],
        string='Direction', required=True, default='dms_to_odoo')
    transform_note = fields.Text(string='Transformation Note')
    status = fields.Selection(
        [('pending', 'Pending'), ('confirmed', 'Confirmed')], string='Status', default='pending', required=True)


class DmsSyncLog(models.Model):
    _name = 'industry360.dms.sync.log'
    _description = 'Chery DMS Sync Log'
    _order = 'timestamp desc, id desc'

    timestamp = fields.Datetime(string='Timestamp', default=fields.Datetime.now, required=True, readonly=True)
    direction = fields.Selection(
        [('dms_to_odoo', 'DMS to Odoo'), ('odoo_to_dms', 'Odoo to DMS')], string='Direction',
        required=True, readonly=True)
    res_model = fields.Char(string='Model', readonly=True)
    res_id = fields.Integer(string='Record ID', readonly=True)
    record_name = fields.Char(string='Record', readonly=True)
    status = fields.Selection(
        [('pending', 'Pending'), ('success', 'Success'), ('error', 'Error')], string='Status',
        required=True, default='pending', readonly=True)
    message = fields.Text(string='Message', readonly=True)

    @api.model
    def _i360_log(self, direction, record=None, status='pending', message=''):
        """For the future connector. Nothing writes here yet."""
        return self.sudo().create({
            'direction': direction,
            'res_model': record._name if record else False,
            'res_id': record.id if record else 0,
            'record_name': record.display_name if record else False,
            'status': status,
            'message': message,
        })
