from odoo import _, api, fields, models
from odoo.exceptions import AccessError, UserError

from odoo.addons.industry360_vehicle_deals.models.res_company import MANAGER_GROUP

from .res_company import DEFAULT_BUCKETS, bucket_for, bucket_keys, bucket_label, parse_buckets

DEMO_CTX = 'i360_demo_car_engine'


class StockLot(models.Model):
    _inherit = 'stock.lot'

    i360_is_demo_car = fields.Boolean(string='Demo Car', readonly=True, copy=False, tracking=True, index=True,
                                      help='Used for test drives: cannot be reserved or sold while flagged.')
    i360_test_drive_ids = fields.One2many('industry360.test.drive', 'lot_id', string='Test Drives')
    i360_test_drive_count = fields.Integer(compute='_compute_i360_test_drive_count')
    # Stock ageing (counted from the first receipt into the company; refreshed daily).
    i360_age_since = fields.Date(string='In the Company Since', readonly=True, copy=False)
    i360_age_days = fields.Integer(string='Age (days)', readonly=True, copy=False, aggregator='avg')
    i360_age_bucket = fields.Selection('_i360_age_bucket_selection', string='Age Bucket', readonly=True, copy=False,
                                       index=True)
    # Float (not Monetary): the pivot needs a stored currency to sum a Monetary; amounts are in SAR.
    i360_age_cost = fields.Float(string='Cost Tied Up', readonly=True, copy=False, aggregator='sum', digits=(16, 2),
                                 groups=MANAGER_GROUP)
    i360_spec_tmpl_id = fields.Many2one(related='product_id.product_tmpl_id', string='Model', store=True)

    @api.model
    def _i360_age_bucket_selection(self):
        """Buckets of every company (they are a per-company setting), labels in the user's language."""
        keys = set()
        for text in set(self.env['res.company'].sudo().search([]).mapped('i360_age_buckets')) | {DEFAULT_BUCKETS}:
            try:
                keys.update(bucket_keys(parse_buckets(text)))
            except ValueError:
                continue
        lang = self.env.lang or 'en_US'
        return [(key, bucket_label(key, lang)) for key in sorted(keys, key=lambda k: (k.startswith('over'), k))]

    def _compute_i360_test_drive_count(self):
        for lot in self:
            lot.i360_test_drive_count = len(lot.i360_test_drive_ids)

    def write(self, vals):
        if 'i360_is_demo_car' in vals and not self.env.context.get(DEMO_CTX):
            raise UserError(_('Use "Make Demo Car" or "End Demo Use" to change the demo car flag.'))
        return super().write(vals)

    # ------------------------------------------------------------------
    # Demo cars
    # ------------------------------------------------------------------
    def _i360_move_internal(self, destination, origin):
        """Move the vehicle within its branch with a validated internal transfer."""
        self.ensure_one()
        quant = self.sudo().quant_ids.filtered(lambda q: q.quantity > 0 and q.location_id.usage == 'internal')[:1]
        if not quant:
            raise UserError(_('Vehicle %s is not in stock.', self.name))
        if quant.location_id == destination:
            return False
        warehouse = quant.location_id.warehouse_id
        company = quant.company_id or warehouse.company_id
        picking = self.env['stock.picking'].sudo().with_company(company).create({
            'picking_type_id': warehouse.int_type_id.id, 'location_id': quant.location_id.id,
            'location_dest_id': destination.id, 'origin': origin,
            'move_ids': [(0, 0, {'product_id': self.product_id.id, 'product_uom_qty': 1,
                                 'product_uom': self.product_id.uom_id.id, 'location_id': quant.location_id.id,
                                 'location_dest_id': destination.id, 'company_id': company.id,
                                 'description_picking': origin})],
        })
        picking.action_confirm()
        move = picking.move_ids
        move.move_line_ids.unlink()
        self.env['stock.move.line'].sudo().create({
            'move_id': move.id, 'picking_id': picking.id, 'product_id': self.product_id.id,
            'product_uom_id': move.product_uom.id, 'location_id': quant.location_id.id,
            'location_dest_id': destination.id, 'lot_id': self.id, 'quantity': 1})
        move.picked = True
        picking.with_context(skip_backorder=True, skip_sms=True).button_validate()
        return picking

    def action_i360_make_demo_car(self):
        if not self.env.user.has_group(MANAGER_GROUP):
            raise AccessError(_('Only a Vehicle Manager can make a vehicle a demo car.'))
        for lot in self:
            if lot.commercial_state != 'available' or lot.i360_is_demo_car or lot.i360_is_used:
                raise UserError(_('Only an available new vehicle can become a demo car (%s).', lot.name))
            warehouse = lot.i360_vm_warehouse_id
            if not warehouse.i360_demo_location_id:
                raise UserError(_('Warehouse %s has no Demo Cars location.', warehouse.name or '-'))
            lot._i360_move_internal(warehouse.i360_demo_location_id, _('Demo car %s', lot.name))
            lot.with_context(**{DEMO_CTX: True}).sudo().write({'i360_is_demo_car': True})
            lot.sudo().message_post(body=_('Made a demo car by %s.', self.env.user.name))
        return True

    def action_i360_end_demo_car(self):
        if not self.env.user.has_group(MANAGER_GROUP):
            raise AccessError(_('Only a Vehicle Manager can end the demo use of a vehicle.'))
        for lot in self.filtered('i360_is_demo_car'):
            if lot.i360_test_drive_ids.filtered(lambda d: d.state in ('booked', 'out')):
                raise UserError(_('Vehicle %s has open test drives; cancel or finish them first.', lot.name))
            warehouse = lot.i360_vm_warehouse_id
            lot._i360_move_internal(warehouse.lot_stock_id, _('End of demo use %s', lot.name))
            lot.with_context(**{DEMO_CTX: True}).sudo().write({'i360_is_demo_car': False})
            lot.sudo().message_post(body=_('Demo use ended by %s; the vehicle is back in stock for sale.',
                                           self.env.user.name))
        return True

    def action_i360_view_test_drives(self):
        self.ensure_one()
        return {'type': 'ir.actions.act_window', 'name': _('Test Drives'), 'res_model': 'industry360.test.drive',
                'view_mode': 'list,calendar,form', 'domain': [('lot_id', '=', self.id)],
                'context': {'default_lot_id': self.id}}

    # ------------------------------------------------------------------
    # Ageing
    # ------------------------------------------------------------------
    def _i360_first_receipt_date(self, company):
        """Date of the first receipt of the vehicle into the company (from outside the company)."""
        self.ensure_one()
        lines = self.env['stock.move.line'].sudo().search([
            ('lot_id', '=', self.id), ('state', '=', 'done'), ('location_dest_id.usage', '=', 'internal'),
            ('location_dest_id.company_id', '=', company.id)], order='date asc, id asc')
        for line in lines:
            source = line.location_id
            if source.usage != 'internal' or source.company_id != company:
                return fields.Date.to_date(line.date)
        return False

    @api.model
    def _cron_i360_ageing(self):
        return self.sudo().search([('is_vehicle', '=', True)])._i360_refresh_ageing(with_cost=True)

    def _i360_live_cost(self):
        """Cost of these vehicles now, each in the company that owns it."""
        total = 0.0
        for company, lots in self.sudo().grouped('i360_vm_company_id').items():
            for lot in lots.with_company(company or self.env.company):
                total += lot.total_value if lot.product_id.lot_valuated else lot.product_id.standard_price
        return total

    def _i360_refresh_ageing(self, with_cost=False):
        """Store age and bucket of these vehicles, and their cost: every night, and at once when a vehicle moves."""
        today = fields.Date.context_today(self)
        lots = self.sudo()
        in_stock = lots.filtered(lambda l: l.i360_vm_stage not in ('delivered', False) and l.i360_vm_company_id
                                 and l.quant_ids.filtered(lambda q: q.quantity > 0
                                                          and q.location_id.usage == 'internal'))
        (lots - in_stock).filtered('i360_age_bucket').write(
            {'i360_age_since': False, 'i360_age_days': 0, 'i360_age_bucket': False, 'i360_age_cost': 0.0})
        for lot in in_stock:
            company = lot.i360_vm_company_id
            limits = parse_buckets(company.i360_age_buckets)
            since = lot._i360_first_receipt_date(company) or lot.i360_vm_in_stock_since or today
            days = max((today - since).days, 0)
            vals = {'i360_age_since': since, 'i360_age_days': days, 'i360_age_bucket': bucket_for(days, limits)}
            if with_cost:
                vals['i360_age_cost'] = lot._i360_live_cost()
            lot.write(vals)
        return True


class StockMove(models.Model):
    _inherit = 'stock.move'

    def _action_done(self, cancel_backorder=False):
        moves = super()._action_done(cancel_backorder=cancel_backorder)
        lots = moves.move_line_ids.lot_id.filtered('is_vehicle')
        lots._i360_refresh_ageing(with_cost=True)
        lots.invalidate_recordset(['total_value'])
        return moves

    def _set_value(self, correction_quantity=None):
        # A vendor bill or a landed cost changes the cost of a vehicle that is already in stock.
        res = super()._set_value(correction_quantity=correction_quantity)
        lots = self.sudo().move_line_ids.lot_id.filtered(lambda lot: lot.is_vehicle and lot.i360_age_bucket)
        lots.invalidate_recordset(['total_value'])
        for lot in lots:
            lot.i360_age_cost = lot._i360_live_cost()
        # total_value only: avg_cost is stored and may still wait to be saved.
        # Not kept in cache: Odoo does not refresh this value when the stock changes later in the transaction.
        lots.invalidate_recordset(['total_value'])
        return res


class VehicleReservation(models.Model):
    _inherit = 'industry360.vehicle.reservation'

    def _i360_check_not_demo(self, lots):
        for lot in lots.filtered('i360_is_demo_car'):
            raise UserError(_('Vehicle %s is a demo car: it cannot be reserved or sold. A Vehicle Manager must end '
                              'its demo use first.', lot.name))

    @api.model_create_multi
    def create(self, vals_list):
        self._i360_check_not_demo(self.env['stock.lot'].browse([v.get('lot_id') for v in vals_list if v.get('lot_id')]))
        return super().create(vals_list)

    def action_reserve(self):
        self._i360_check_not_demo(self.lot_id)
        return super().action_reserve()


class SaleOrder(models.Model):
    _inherit = 'sale.order'

    def _i360_confirmation_errors(self):
        error = super()._i360_confirmation_errors()
        if error:
            return error
        demo = self.i360_reservation_ids.filtered(lambda r: r.state == 'active').lot_id.filtered('i360_is_demo_car')
        if demo:
            return _('Vehicle %s is a demo car: it cannot be sold.', demo[:1].name)
        return False
