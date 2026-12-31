from odoo import Command, _, api, fields, models
from odoo.exceptions import AccessError, UserError

from odoo.addons.industry360_automotive.models.stock_lot import MANAGER_GROUP

LIFECYCLE_STAGES = [
    ('incoming', 'Incoming'),
    ('available', 'Available'),
    ('on_hold', 'On Hold'),
    ('reserved', 'Reserved'),
    ('ready', 'Ready for Handover'),
    ('delivered', 'Delivered'),
]
HOLD_TYPES = [
    ('manual', 'Manual Hold'),
    ('receipt_inspection', 'Receipt Inspection'),
    ('receipt_defect', 'Received with Defects'),
    ('customer_return', 'Customer Return'),
    ('opening', 'Opening Stock'),
    ('other', 'Other'),
]
HOLD_CTX = 'i360_vm_hold'  # {'type': ..., 'reason': ...} for the next transition to On Hold
NOT_RECORDED = 'Reason not recorded (before v0.5.1)'
COLOUR_ATTRIBUTES = ('colour', 'color', 'exterior colour', 'exterior color')


class VehicleAccessory(models.Model):
    _name = 'industry360.vehicle.accessory'
    _description = 'Fitted Vehicle Accessory'
    _order = 'name'

    name = fields.Char(required=True, translate=True)
    active = fields.Boolean(default=True)


class StockLot(models.Model):
    _inherit = 'stock.lot'

    # -- where the vehicle is (vehicle lots have no company: they move between branches)
    i360_vm_company_id = fields.Many2one(
        'res.company', string='Branch', compute='_compute_i360_vm_position', store=True, index=True)
    i360_vm_warehouse_id = fields.Many2one(
        'stock.warehouse', string='Warehouse', compute='_compute_i360_vm_position', store=True)
    i360_vm_location_id = fields.Many2one(
        'stock.location', string='Current Location', compute='_compute_i360_vm_position', store=True)
    i360_vm_in_stock_since = fields.Date(
        string='In Stock Since', compute='_compute_i360_vm_position', store=True)
    i360_vm_days_in_stock = fields.Integer(string='Days in Stock', compute='_compute_i360_vm_days_in_stock')

    # -- lifecycle stage computed from the three independent states (VIN-05 unchanged)
    i360_vm_stage = fields.Selection(
        LIFECYCLE_STAGES, string='Stage', compute='_compute_i360_vm_stage', store=True, index=True)
    i360_vm_on_hold = fields.Boolean(string='On Hold', compute='_compute_i360_vm_stage', store=True)
    i360_vm_hold_type = fields.Selection(HOLD_TYPES, string='Hold Type', readonly=True, copy=False)
    i360_vm_hold_reason = fields.Text(string='Hold Reason', readonly=True, copy=False)
    i360_vm_hold_user_id = fields.Many2one('res.users', string='Put on Hold by', readonly=True, copy=False)
    i360_vm_hold_date = fields.Datetime(string='On Hold Since', readonly=True, copy=False)
    i360_vm_hold_from_location_id = fields.Many2one('stock.location', readonly=True, copy=False)

    # -- specification and dealer extras
    i360_vm_colour_id = fields.Many2one(
        'product.attribute.value', string='Colour', compute='_compute_i360_vm_colour', store=True)
    i360_vm_currency_id = fields.Many2one('res.currency', compute='_compute_i360_vm_currency_id')
    i360_vm_list_price = fields.Monetary(string='List Price', compute='_compute_i360_vm_list_price',
                                         currency_field='i360_vm_currency_id')
    i360_vm_keys_count = fields.Integer(string='Keys', tracking=True)
    i360_vm_accessory_ids = fields.Many2many(
        'industry360.vehicle.accessory', 'i360_vm_lot_accessory_rel', 'lot_id', 'accessory_id',
        string='Fitted Accessories')
    i360_vm_document_ids = fields.Many2many(
        'ir.attachment', 'i360_vm_lot_document_rel', 'lot_id', 'attachment_id', string='Documents')

    # -- photos
    i360_vm_photo_ids = fields.One2many('industry360.vehicle.photo', 'lot_id', string='Photos')
    i360_vm_photo_count = fields.Integer(string='Photo Count', compute='_compute_i360_vm_photo_count')
    i360_vm_image_1024 = fields.Image(string='Main Photo', compute='_compute_i360_vm_images')
    i360_vm_image_512 = fields.Image(string='Main Photo (512)', compute='_compute_i360_vm_images')

    # -- links
    i360_vm_sale_order_count = fields.Integer(compute='_compute_i360_vm_counts')
    i360_vm_move_line_count = fields.Integer(compute='_compute_i360_vm_counts')

    # -- cost and margin: Vehicle Managers only (field-level groups)
    i360_vm_cost = fields.Monetary(string='Vehicle Cost', compute='_compute_i360_vm_margin',
                                   currency_field='i360_vm_currency_id', groups=MANAGER_GROUP)
    i360_vm_revenue = fields.Monetary(string='Revenue', compute='_compute_i360_vm_margin',
                                      currency_field='i360_vm_currency_id', groups=MANAGER_GROUP)
    i360_vm_margin = fields.Monetary(string='Margin', compute='_compute_i360_vm_margin',
                                     currency_field='i360_vm_currency_id', groups=MANAGER_GROUP)
    i360_vm_margin_percent = fields.Float(string='Margin %', compute='_compute_i360_vm_margin',
                                          digits=(16, 2), groups=MANAGER_GROUP)

    # ------------------------------------------------------------------
    # Computes
    # ------------------------------------------------------------------
    @api.depends('quant_ids.quantity', 'quant_ids.location_id')
    def _compute_i360_vm_position(self):
        MoveLine = self.env['stock.move.line'].sudo()
        for lot in self:
            company = warehouse = location = since = False
            if lot.is_vehicle and lot._origin.id:
                quant = lot.sudo().quant_ids.filtered(
                    lambda q: q.quantity > 0 and q.location_id.usage in ('internal', 'transit'))[:1]
                last = MoveLine.search([('lot_id', '=', lot._origin.id), ('state', '=', 'done')],
                                       order='date desc, id desc', limit=1)
                if quant:
                    location = quant.location_id
                    company = location.company_id or quant.company_id
                    warehouse = location.warehouse_id
                elif last:
                    location = last.location_dest_id
                    company = last.move_id.company_id or last.company_id
                    warehouse = last.picking_type_id.warehouse_id or last.location_id.warehouse_id
                if quant:
                    first_in = MoveLine.search([
                        ('lot_id', '=', lot._origin.id), ('state', '=', 'done'),
                        ('location_dest_id.usage', '=', 'internal'),
                        ('location_id.usage', 'in', ('supplier', 'inventory', 'customer', 'transit')),
                    ], order='date desc, id desc', limit=1)
                    since = fields.Date.to_date((first_in or last).date) if (first_in or last) else False
            lot.i360_vm_company_id = company
            lot.i360_vm_warehouse_id = warehouse
            lot.i360_vm_location_id = location
            lot.i360_vm_in_stock_since = since

    @api.depends('i360_vm_in_stock_since', 'i360_vm_stage')
    def _compute_i360_vm_days_in_stock(self):
        today = fields.Date.context_today(self)
        for lot in self:
            since = lot.i360_vm_in_stock_since
            lot.i360_vm_days_in_stock = (today - since).days if since and lot.i360_vm_stage != 'delivered' else 0

    @api.depends('is_vehicle', 'commercial_state', 'i360_vm_location_id.usage')
    def _compute_i360_vm_stage(self):
        for lot in self:
            state = lot.commercial_state
            if not lot.is_vehicle:
                stage = False
            elif state in ('delivered', 'ready', 'reserved', 'on_hold'):
                stage = state
            elif state == 'incoming' or lot.i360_vm_location_id.usage == 'transit':
                stage = 'incoming'
            else:
                stage = 'available'
            lot.i360_vm_stage = stage
            lot.i360_vm_on_hold = state == 'on_hold'

    @api.depends('product_id.product_template_attribute_value_ids')
    def _compute_i360_vm_colour(self):
        for lot in self:
            colour = self.env['product.attribute.value']
            for ptav in lot.product_id.with_context(lang='en_US').product_template_attribute_value_ids:
                if (ptav.attribute_id.name or '').strip().lower() in COLOUR_ATTRIBUTES:
                    colour = ptav.product_attribute_value_id
                    break
            lot.i360_vm_colour_id = colour

    @api.depends('i360_vm_company_id')
    def _compute_i360_vm_currency_id(self):
        for lot in self:
            lot.i360_vm_currency_id = (lot.i360_vm_company_id or self.env.company).currency_id

    @api.depends('product_id.lst_price')
    def _compute_i360_vm_list_price(self):
        for lot in self:
            lot.i360_vm_list_price = lot.product_id.lst_price

    def _compute_i360_vm_photo_count(self):
        """Every photo the gallery shows: the vehicle's own and its specification's."""
        Photo = self.env['industry360.vehicle.photo']
        own = dict(Photo._read_group([('lot_id', 'in', self.ids)], ['lot_id'], ['__count']))
        spec = dict(Photo._read_group([('product_id', 'in', self.product_id.ids)], ['product_id'], ['__count']))
        for lot in self:
            lot.i360_vm_photo_count = own.get(lot._origin, 0) + spec.get(lot.product_id, 0)

    @api.depends('i360_vm_photo_ids.is_main', 'i360_vm_photo_ids.image_1024', 'product_id')
    def _compute_i360_vm_images(self):
        for lot in self:
            photo = lot._i360_vm_main_photo()
            lot.i360_vm_image_1024 = photo.image_1024 if photo else lot.product_id.image_1024
            lot.i360_vm_image_512 = photo.image_512 if photo else lot.product_id.image_512

    def _i360_vm_main_photo(self):
        """The vehicle's own main photo, else the main photo of its specification."""
        self.ensure_one()
        Photo = self.env['industry360.vehicle.photo'].sudo()
        own = Photo.search([('lot_id', '=', self._origin.id), ('is_main', '=', True)], limit=1) \
            if self._origin.id else Photo
        if own:
            return own
        return Photo.search([('product_id', '=', self.product_id.id), ('is_main', '=', True)], limit=1) \
            if self.product_id else Photo

    def _i360_vm_sale_orders(self):
        self.ensure_one()
        return self.sudo().reservation_ids.sale_order_id

    def _compute_i360_vm_counts(self):
        MoveLine = self.env['stock.move.line'].sudo()
        for lot in self:
            lot.i360_vm_sale_order_count = len(lot._i360_vm_sale_orders()) if lot._origin.id else 0
            lot.i360_vm_move_line_count = MoveLine.search_count(
                [('lot_id', '=', lot._origin.id)]) if lot._origin.id else 0

    def _compute_i360_vm_margin(self):
        Report = self.env['industry360.vin.margin.report'].sudo()
        for lot in self:
            row = Report.search([('lot_id', '=', lot._origin.id)], limit=1) if lot._origin.id else Report
            company = lot.i360_vm_company_id or self.env.company
            lot.i360_vm_cost = row.cost if row else lot.sudo().with_company(company).standard_price
            lot.i360_vm_revenue = row.revenue
            lot.i360_vm_margin = row.margin
            lot.i360_vm_margin_percent = row.margin_percent

    # ------------------------------------------------------------------
    # Hold and release (reason required; release by Vehicle Managers)
    # ------------------------------------------------------------------
    def _i360_vm_put_on_hold(self, reason, hold_type='manual', move_to_hold_location=False):
        reason = (reason or '').strip()
        if not reason:
            raise UserError(_('Give the reason for putting the vehicle on hold.'))
        for lot in self:
            if not lot.is_vehicle:
                raise UserError(_('%s is not a vehicle.', lot.display_name))
            if lot.commercial_state not in ('incoming', 'available') and not lot.i360_inspection_pending:
                raise UserError(_(
                    'Vehicle %(vin)s cannot be put on hold in status %(state)s.',
                    vin=lot.name, state=lot._i360_vm_state_label()))
            from_location = False
            if move_to_hold_location:
                from_location = lot._i360_vm_move_to_hold_location()
            lot.sudo().write({
                'i360_vm_hold_type': hold_type,
                'i360_vm_hold_reason': reason,
                'i360_vm_hold_user_id': self.env.user.id,
                'i360_vm_hold_date': fields.Datetime.now(),
                'i360_vm_hold_from_location_id': from_location.id if from_location else False,
            })
            lot._i360_set_commercial_state('on_hold')
            lot.sudo().message_post(body=_(
                'Put on hold (%(type)s) by %(user)s: %(reason)s',
                type=dict(HOLD_TYPES)[hold_type], user=self.env.user.name, reason=reason))
        return True

    def _i360_vm_release(self, note):
        note = (note or '').strip()
        if not self.env.user.has_group(MANAGER_GROUP):
            raise AccessError(_('Only a Vehicle Manager can release a vehicle from hold.'))
        if not note:
            raise UserError(_('Give a release note.'))
        back_to = {lot.id: lot.i360_vm_hold_from_location_id for lot in self}
        self.action_i360_release_hold()  # clears the hold details (see _i360_set_commercial_state)
        for lot in self:
            location = back_to[lot.id]
            if location and lot.i360_vm_location_id and lot.i360_vm_location_id != location:
                lot._i360_vm_internal_move(location, _('Release from hold: %s', lot.name))
            lot.sudo().message_post(body=_('Released from hold by %(user)s: %(note)s',
                                           user=self.env.user.name, note=note))
        return True

    # ------------------------------------------------------------------
    # Every path to On Hold records type, reason, user and date
    # ------------------------------------------------------------------
    def _i360_set_commercial_state(self, state):
        entering = self.filtered(lambda l: l.commercial_state != 'on_hold') if state == 'on_hold' else self.browse()
        previous = {lot.id: lot.commercial_state for lot in entering}
        leaving = self.filtered(lambda l: l.commercial_state == 'on_hold') if state != 'on_hold' else self.browse()
        res = super()._i360_set_commercial_state(state)
        info = self.env.context.get(HOLD_CTX) or {}
        for lot in entering.filtered(lambda l: not l.i360_vm_hold_type):
            if info.get('type'):
                hold_type, reason = info['type'], info.get('reason')
            elif previous[lot.id] == 'delivered':
                hold_type = 'customer_return'
                reason = _('Returned by the customer: a new inspection must pass before resale.')
            else:
                hold_type, reason = 'other', None
            lot.sudo().write({
                'i360_vm_hold_type': hold_type,
                'i360_vm_hold_reason': reason or _('Put on hold without a stated reason.'),
                'i360_vm_hold_user_id': self.env.uid,
                'i360_vm_hold_date': fields.Datetime.now(),
            })
        if leaving:
            leaving.sudo().write({
                'i360_vm_hold_type': False, 'i360_vm_hold_reason': False, 'i360_vm_hold_user_id': False,
                'i360_vm_hold_date': False, 'i360_vm_hold_from_location_id': False,
            })
        return res

    def _i360_require_receipt_inspection(self):
        return super(StockLot, self.with_context(**{HOLD_CTX: {
            'type': 'receipt_inspection',
            'reason': _('Received from the supplier: waiting for the receipt inspection.')}}))._i360_require_receipt_inspection()

    def _i360_report_receipt_defect(self, note, attachments, picking=None):
        """INV-02: damage photos, On Hold in the hold location, and a To-Do for the branch's Vehicle Manager."""
        self.ensure_one()
        images = attachments.sudo().filtered(lambda a: (a.mimetype or '').startswith('image/'))
        if not images:
            raise UserError(_('Add at least one photo of the damage.'))
        photo_type = self.env.ref('industry360_vehicle_management.photo_type_damage_receipt')
        self.env['industry360.vehicle.photo'].create([{
            'lot_id': self.id, 'photo_type_id': photo_type.id, 'name': attachment.name,
            'image_1920': attachment.datas, 'note': note,
        } for attachment in images])
        self._i360_vm_put_on_hold(note, hold_type='receipt_defect', move_to_hold_location=True)
        if self.i360_inspection_pending:
            self._i360_record_receipt_inspection('failed', note)
        picking = picking or self.env['stock.move.line'].sudo().search([
            ('lot_id', '=', self.id), ('state', '=', 'done'), ('location_id.usage', '=', 'supplier')],
            order='date desc, id desc', limit=1).picking_id
        manager = self._i360_branch_manager(self.i360_vm_company_id or picking.company_id or self.env.company)
        if manager:
            self.sudo().activity_schedule(
                'mail.mail_activity_data_todo', user_id=manager.id,
                summary=_('Vehicle received with defects: %s', self.name),
                note=_('Receipt %(receipt)s. Defects: %(note)s', receipt=picking.name or '', note=note))
        attachments.sudo().unlink()
        return True

    @api.model
    def _i360_branch_manager(self, company):
        """The branch's Vehicle Manager: a manager whose main company is the branch, else any
        manager allowed in the branch (internal users only, not the system bot)."""
        group = self.env.ref(MANAGER_GROUP)
        managers = group.sudo().all_user_ids.filtered(
            lambda u: not u.share and u.active and u != self.env.ref('base.user_root') and company in u.company_ids)
        return managers.filtered(lambda u: u.company_id == company)[:1] or managers.sorted('id')[:1]

    def action_i360_vm_inspect(self):
        return {
            'type': 'ir.actions.act_window', 'name': _('Receipt Inspection'),
            'res_model': 'industry360.receipt.inspection.wizard', 'view_mode': 'form', 'target': 'new',
            'context': {'default_lot_ids': self.filtered('i360_inspection_pending').ids},
        }

    def action_i360_put_on_hold(self):
        # The Inventory lot form's button (Vehicle Managers) asks for no reason.
        return super(StockLot, self.with_context(**{HOLD_CTX: {
            'type': 'manual', 'reason': _('Put on hold from the Inventory vehicle form.')}})).action_i360_put_on_hold()

    @api.model
    def _i360_vm_backfill_hold_details(self):
        """Upgrade step: vehicles already on hold before v0.5.1 get a hold type and reason."""
        lots = self.sudo().search([('is_vehicle', '=', True), ('commercial_state', '=', 'on_hold'),
                                   ('i360_vm_hold_type', '=', False)])
        for lot in lots:
            lot.write({
                'i360_vm_hold_type': 'customer_return' if lot.i360_needs_pdi else 'other',
                'i360_vm_hold_reason': NOT_RECORDED,
                'i360_vm_hold_date': lot.write_date,
            })
        # Vehicles on hold before v0.5.1 had the stage 'available' (On Hold was not a stage yet).
        stale = self.sudo().search([('is_vehicle', '=', True), ('commercial_state', '=', 'on_hold'),
                                    ('i360_vm_stage', '!=', 'on_hold')])
        if stale:
            self.env.add_to_compute(self._fields['i360_vm_stage'], stale)
            self.env.add_to_compute(self._fields['i360_vm_on_hold'], stale)
            stale.flush_recordset()
        return True

    def _i360_vm_state_label(self):
        self.ensure_one()
        return dict(self._fields['commercial_state']._description_selection(self.env)).get(
            self.commercial_state, self.commercial_state)

    def _i360_vm_move_to_hold_location(self):
        """Move the vehicle to its warehouse's On Hold location, if one is configured.
        Returns the location it came from (or False when nothing was moved)."""
        self.ensure_one()
        quant = self.sudo().quant_ids.filtered(lambda q: q.quantity > 0 and q.location_id.usage == 'internal')[:1]
        hold = quant.location_id.warehouse_id.i360_vm_hold_location_id if quant else False
        if not quant or not hold or quant.location_id == hold:
            return False
        source = quant.location_id
        self._i360_vm_internal_move(hold, _('Hold: %s', self.name))
        return source

    def _i360_vm_internal_move(self, destination, origin):
        """Standard internal transfer of this one vehicle (keeps cost and commercial status)."""
        self.ensure_one()
        quant = self.sudo().quant_ids.filtered(lambda q: q.quantity > 0 and q.location_id.usage == 'internal')[:1]
        if not quant:
            return False
        source = quant.location_id
        warehouse = source.warehouse_id
        company = quant.company_id
        picking_type = warehouse.int_type_id.sudo()
        if not picking_type.active:
            picking_type.active = True
        Picking = self.env['stock.picking'].sudo().with_company(company)
        picking = Picking.create({
            'picking_type_id': picking_type.id, 'location_id': source.id, 'location_dest_id': destination.id,
            'origin': origin,
            'move_ids': [Command.create({
                'product_id': self.product_id.id, 'product_uom_qty': 1,
                'location_id': source.id, 'location_dest_id': destination.id})],
        })
        picking.action_confirm()
        picking.action_assign()
        move = picking.move_ids
        if move.move_line_ids:
            move.move_line_ids.write({'lot_id': self.id, 'quantity': 1})
        else:
            self.env['stock.move.line'].sudo().with_company(company).create({
                'move_id': move.id, 'picking_id': picking.id, 'product_id': self.product_id.id,
                'product_uom_id': move.product_uom.id, 'location_id': source.id,
                'location_dest_id': destination.id, 'lot_id': self.id, 'quantity': 1})
        move.picked = True
        picking.button_validate()
        return picking

    # ------------------------------------------------------------------
    # Header buttons of the app's vehicle form
    # ------------------------------------------------------------------
    def action_i360_vm_reserve(self):
        self.ensure_one()
        return {
            'type': 'ir.actions.act_window', 'name': _('Reserve %s', self.name),
            'res_model': 'industry360.vehicle.reservation', 'view_mode': 'form', 'target': 'new',
            'context': {'default_lot_id': self.id},
        }

    def action_i360_vm_transfer(self):
        self.ensure_one()
        if not hasattr(self, 'action_i360_open_branch_transfer'):
            raise UserError(_('Inter-branch transfers are not set up in this database.'))
        return self.action_i360_open_branch_transfer()

    def action_i360_vm_hold(self):
        return self._i360_vm_hold_wizard('hold')

    def action_i360_vm_release(self):
        return self._i360_vm_hold_wizard('release')

    def _i360_vm_hold_wizard(self, mode):
        self.ensure_one()
        return {
            'type': 'ir.actions.act_window',
            'name': _('Put on Hold') if mode == 'hold' else _('Release from Hold'),
            'res_model': 'industry360.vehicle.hold.wizard', 'view_mode': 'form', 'target': 'new',
            'context': {'default_lot_id': self.id, 'default_mode': mode},
        }

    def action_i360_vm_new_quotation(self):
        """Opens a new quotation for this vehicle's specification in its branch and warehouse.
        Issuing the quotation reserves this VIN."""
        self.ensure_one()
        context = {
            'default_order_line': [Command.create({
                'product_id': self.product_id.id, 'product_uom_qty': 1, 'i360_vin_id': self.id})],
            'i360_vm_lot_id': self.id,
        }
        if self.i360_vm_warehouse_id:
            context['default_warehouse_id'] = self.i360_vm_warehouse_id.id
        if self.i360_vm_company_id:
            context['default_company_id'] = self.i360_vm_company_id.id
        return {
            'type': 'ir.actions.act_window', 'name': _('New Quotation'),
            'res_model': 'sale.order', 'view_mode': 'form', 'views': [(False, 'form')],
            'context': context,
        }

    def action_i360_vm_photos(self):
        self.ensure_one()
        return {
            'type': 'ir.actions.act_window', 'name': _('Photos of %s', self.name),
            'res_model': 'industry360.vehicle.photo', 'view_mode': 'kanban,list,form',
            'domain': ['|', ('lot_id', '=', self.id), ('product_id', '=', self.product_id.id)],
            'context': {'default_lot_id': self.id},
        }

    def action_i360_vm_sale_orders(self):
        self.ensure_one()
        orders = self._i360_vm_sale_orders()
        return {
            'type': 'ir.actions.act_window', 'name': _('Sales Orders'),
            'res_model': 'sale.order', 'view_mode': 'list,form', 'domain': [('id', 'in', orders.ids)],
        }

    def action_i360_vm_move_lines(self):
        self.ensure_one()
        return {
            'type': 'ir.actions.act_window', 'name': _('Stock Moves'),
            'res_model': 'stock.move.line', 'view_mode': 'list,form',
            'domain': [('lot_id', '=', self.id)], 'context': {'create': False},
        }


class ProductProduct(models.Model):
    _inherit = 'product.product'

    i360_vm_photo_ids = fields.One2many('industry360.vehicle.photo', 'product_id', string='Specification Photos')
    i360_vm_photo_count = fields.Integer(compute='_compute_i360_vm_photo_count')

    def _compute_i360_vm_photo_count(self):
        data = self.env['industry360.vehicle.photo']._read_group(
            [('product_id', 'in', self.ids)], ['product_id'], ['__count'])
        counts = {product.id: count for product, count in data}
        for product in self:
            product.i360_vm_photo_count = counts.get(product.id, 0)


class StockWarehouse(models.Model):
    _inherit = 'stock.warehouse'

    i360_vm_hold_location_id = fields.Many2one(
        'stock.location', string='Vehicles On Hold Location',
        domain="[('usage', '=', 'internal'), ('warehouse_id', '=', id)]",
        help='Vehicles received with defects are moved here while they are on hold.')

    @api.model
    def _i360_vm_fill_hold_locations(self):
        """Upgrade step: use an internal location named 'On Hold' of each warehouse."""
        for warehouse in self.sudo().search([('i360_vm_hold_location_id', '=', False)]):
            location = self.env['stock.location'].sudo().with_context(lang='en_US').search([
                ('usage', '=', 'internal'), ('location_id', 'child_of', warehouse.view_location_id.id),
                ('name', '=ilike', 'On Hold')], limit=1)
            if location:
                warehouse.i360_vm_hold_location_id = location
        return True
