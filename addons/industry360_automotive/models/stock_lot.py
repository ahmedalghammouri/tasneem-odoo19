import re

from odoo import _, api, fields, models
from odoo.exceptions import AccessError, UserError, ValidationError
from odoo.tools import SQL

# 17 characters, digits and capital letters except I, O and Q (ISO 3779).
VIN_PATTERN = re.compile(r'^[A-HJ-NPR-Z0-9]{17}$')
VIN_STRIP = re.compile(r'[\s\-]+')

COMMERCIAL_STATES = [
    ('incoming', 'Incoming'),
    ('on_hold', 'On Hold'),
    ('available', 'Available'),
    ('reserved', 'Reserved'),
    ('ready', 'Ready for Handover'),
    ('delivered', 'Delivered'),
]
CLEARANCE_STATES = [
    ('none', 'Not Cleared'),
    ('partial', 'Partially Cleared'),
    ('cleared', 'Cleared'),
    ('exception', 'Exception'),
]

# Context keys only set by this module's server-side methods.
STATE_CHANGE_CTX = 'i360_allow_state_change'
VIN_CORRECTION_CTX = 'i360_vin_correction'

MANAGER_GROUP = 'industry360_automotive.group_vehicle_manager'


def normalize_vin(value):
    """Uppercase and remove spaces and hyphens. Returns falsy values unchanged."""
    if not value or not isinstance(value, str):
        return value
    return VIN_STRIP.sub('', value).upper()


class StockLot(models.Model):
    _inherit = 'stock.lot'

    is_vehicle = fields.Boolean(
        related='product_id.is_vehicle', store=True, index=True, string='Is a Vehicle')
    vin = fields.Char(
        string='VIN', compute='_compute_vin', store=True, precompute=True,
        readonly=True, copy=False, index=True,
        help='Normalized vehicle identification number. Unique across all companies.')
    model_year = fields.Integer(string='Model Year')
    condition = fields.Selection(
        [('new', 'New'), ('demo', 'Demo'), ('used', 'Used'), ('damaged', 'Damaged')],
        string='Condition', default='new', tracking=True)
    odometer = fields.Integer(string='Odometer (km)')
    receipt_date = fields.Datetime(string='Receipt Date', compute='_compute_receipt_info')
    supplier_id = fields.Many2one('res.partner', string='Supplier', compute='_compute_receipt_info')
    commercial_state = fields.Selection(
        COMMERCIAL_STATES, string='Commercial Status', default='incoming',
        readonly=True, copy=False, index=True, tracking=True)
    clearance_state = fields.Selection(
        CLEARANCE_STATES, string='Clearance Status', default='none',
        readonly=True, copy=False, tracking=True)
    reservation_ids = fields.One2many(
        'industry360.vehicle.reservation', 'lot_id', string='Reservations')
    active_reservation_id = fields.Many2one(
        'industry360.vehicle.reservation', string='Active Reservation',
        compute='_compute_active_reservation_id')
    vin_correction_log_ids = fields.One2many(
        'industry360.vin.correction.log', 'lot_id', string='VIN Corrections')

    _vin_unique = models.UniqueIndex(
        '(vin) WHERE vin IS NOT NULL',
        'This VIN is already registered on another vehicle (VINs are unique across all companies).',
    )

    # ------------------------------------------------------------------
    # Computes
    # ------------------------------------------------------------------
    @api.depends('name', 'product_id.is_vehicle')
    def _compute_vin(self):
        for lot in self:
            lot.vin = normalize_vin(lot.name) if lot.product_id.is_vehicle else False

    def _compute_receipt_info(self):
        move_line_model = self.env['stock.move.line'].sudo()
        for lot in self:
            line = move_line_model
            if lot._origin.id:
                line = move_line_model.search([
                    ('lot_id', '=', lot._origin.id),
                    ('state', '=', 'done'),
                    ('location_id.usage', '=', 'supplier'),
                ], order='date asc, id asc', limit=1)
            lot.receipt_date = line.date if line else False
            lot.supplier_id = (line.picking_id.partner_id or line.move_id.partner_id) if line else False

    @api.depends('reservation_ids.state')
    def _compute_active_reservation_id(self):
        for lot in self:
            lot.active_reservation_id = lot.reservation_ids.filtered(lambda r: r.state == 'active')[:1]

    # ------------------------------------------------------------------
    # VIN validation
    # ------------------------------------------------------------------
    @api.model
    def _i360_product_is_vehicle(self, product_id):
        if not product_id:
            return False
        return bool(self.env['product.product'].sudo().browse(product_id).is_vehicle)

    @api.model
    def _i360_check_vins_free(self, vins, exclude_ids=()):
        """Refuse VINs used more than once in ``vins`` or already used by another vehicle lot."""
        vins = [v for v in vins if v]
        seen, dupes = set(), set()
        for vin in vins:
            (dupes if vin in seen else seen).add(vin)
        existing = self.sudo().with_context(active_test=False).search_fetch(
            [('vin', 'in', list(seen)), ('id', 'not in', list(exclude_ids))], ['vin', 'company_id'])
        if dupes or existing:
            lines = [_(' - %(vin)s (repeated in this operation)', vin=vin) for vin in sorted(dupes)]
            lines += [
                _(' - %(vin)s (already used in company %(company)s)',
                  vin=lot.vin, company=lot.company_id.name or _('(no company)'))
                for lot in existing
            ]
            raise ValidationError(_(
                'A VIN can only be registered once across all companies.\n%(lines)s',
                lines='\n'.join(lines),
            ))

    @api.constrains('name', 'product_id')
    def _check_vehicle_vin(self):
        for lot in self.filtered('is_vehicle'):
            if not VIN_PATTERN.match(lot.vin or ''):
                raise ValidationError(_(
                    'Invalid VIN "%(vin)s": a VIN has exactly 17 characters, using digits and '
                    'capital letters except I, O and Q.', vin=lot.name))
        vehicle_lots = self.filtered('is_vehicle')
        if vehicle_lots:
            others = self.sudo().search_count([
                ('vin', 'in', vehicle_lots.mapped('vin')), ('id', 'not in', vehicle_lots.ids)])
            if others:
                raise ValidationError(_(
                    'A VIN can only be registered once across all companies.'))

    # ------------------------------------------------------------------
    # CRUD guards
    # ------------------------------------------------------------------
    @api.model_create_multi
    def create(self, vals_list):
        default_product_id = self.env.context.get('default_product_id')
        new_vins = []
        for vals in vals_list:
            if self._i360_product_is_vehicle(vals.get('product_id', default_product_id)) and vals.get('name'):
                vals['name'] = normalize_vin(vals['name'])
                new_vins.append(vals['name'])
        if new_vins:
            self._i360_check_vins_free(new_vins)
        lots = super().create(vals_list)
        if not self.env.context.get(STATE_CHANGE_CTX):
            if any(lot.commercial_state != 'incoming' or lot.clearance_state != 'none' for lot in lots):
                raise UserError(_(
                    'The commercial and clearance status of a vehicle cannot be set directly; '
                    'they follow receipts, reservations and deliveries.'))
        # Names generated by a sequence (no name in vals) still need normalizing.
        to_fix = lots.filtered(lambda l: l.is_vehicle and l.name != normalize_vin(l.name))
        for lot in to_fix:
            lot.with_context(**{VIN_CORRECTION_CTX: True}).write({'name': normalize_vin(lot.name)})
        return lots

    def write(self, vals):
        ctx = self.env.context
        if not ctx.get(STATE_CHANGE_CTX) and {'commercial_state', 'clearance_state'} & set(vals):
            raise UserError(_(
                'The commercial and clearance status of a vehicle can only be changed '
                'through its workflow buttons.'))
        if 'product_id' in vals and not ctx.get(VIN_CORRECTION_CTX):
            new_is_vehicle = self._i360_product_is_vehicle(vals['product_id'])
            if any(lot.product_id.id != vals['product_id'] and (lot.is_vehicle or new_is_vehicle)
                   for lot in self):
                raise UserError(_('The product of a vehicle serial number cannot be changed.'))
        if 'name' in vals:
            vehicle_lots = self.filtered('is_vehicle')
            if vehicle_lots:
                new_vin = normalize_vin(vals['name'])
                if not ctx.get(VIN_CORRECTION_CTX) and any(lot.vin != new_vin for lot in vehicle_lots):
                    raise UserError(_(
                        'The VIN of a vehicle cannot be edited directly. '
                        'Use the "Correct VIN" action, which requires a reason and is logged.'))
                if len(vehicle_lots) > 1:
                    raise UserError(_('Several vehicles cannot share the same VIN.'))
                vals = dict(vals, name=new_vin)
                self._i360_check_vins_free([new_vin], exclude_ids=vehicle_lots.ids)
        return super().write(vals)

    # ------------------------------------------------------------------
    # Server-side state changes
    # ------------------------------------------------------------------
    def _i360_set_commercial_state(self, state):
        if state not in dict(COMMERCIAL_STATES):
            raise UserError(_('Unknown commercial status: %s', state))
        lots = self.filtered(lambda l: l.commercial_state != state)
        if lots:
            lots.sudo().with_context(**{STATE_CHANGE_CTX: True}).write({'commercial_state': state})

    def _i360_set_clearance_state(self, state):
        if state not in dict(CLEARANCE_STATES):
            raise UserError(_('Unknown clearance status: %s', state))
        lots = self.filtered(lambda l: l.clearance_state != state)
        if lots:
            lots.sudo().with_context(**{STATE_CHANGE_CTX: True}).write({'clearance_state': state})

    def _i360_check_manager(self):
        if not self.env.user.has_group(MANAGER_GROUP):
            raise AccessError(_('Only Vehicle Managers can change this status.'))

    def _i360_transition(self, allowed_from, target):
        self._i360_check_manager()
        for lot in self:
            if not lot.is_vehicle:
                raise UserError(_('%s is not a vehicle.', lot.display_name))
            if lot.commercial_state not in allowed_from:
                raise UserError(_(
                    'Vehicle %(vin)s is %(state)s; this action is not possible.',
                    vin=lot.name,
                    state=dict(self._fields['commercial_state']._description_selection(self.env))[lot.commercial_state],
                ))
        self._i360_set_commercial_state(target)
        return True

    def action_i360_put_on_hold(self):
        return self._i360_transition(('incoming', 'available'), 'on_hold')

    def action_i360_release_hold(self):
        return self._i360_transition(('on_hold',), 'available')

    def action_i360_mark_ready(self):
        return self._i360_transition(('reserved',), 'ready')

    def _i360_clearance(self, state):
        self._i360_check_manager()
        self._i360_set_clearance_state(state)
        return True

    def action_i360_clearance_partial(self):
        return self._i360_clearance('partial')

    def action_i360_clearance_cleared(self):
        return self._i360_clearance('cleared')

    def action_i360_clearance_exception(self):
        return self._i360_clearance('exception')

    def action_i360_open_vin_correction(self):
        self.ensure_one()
        return {
            'type': 'ir.actions.act_window',
            'name': _('Correct VIN'),
            'res_model': 'industry360.vin.correction.wizard',
            'view_mode': 'form',
            'target': 'new',
            'context': {'default_lot_id': self.id},
        }

    # ------------------------------------------------------------------
    # Preflight for the cross-company unique VIN index
    # ------------------------------------------------------------------
    @api.model
    def i360_preflight_duplicate_vins(self, product_tmpl_ids=None):
        """List normalized VINs used by more than one lot of a vehicle product.

        :param product_tmpl_ids: also treat these templates as vehicles (used before
            turning existing products into vehicles).
        :return: list of dicts ``{'vin', 'lot_ids', 'company_ids'}``
        """
        self.env['stock.lot'].flush_model(['name', 'product_id', 'company_id'])
        self.env['product.template'].flush_model(['is_vehicle'])
        condition = SQL("pt.is_vehicle IS TRUE")
        if product_tmpl_ids:
            condition = SQL("(pt.is_vehicle IS TRUE OR pt.id IN %s)", tuple(product_tmpl_ids))
        self.env.cr.execute(SQL("""
            SELECT upper(regexp_replace(l.name, '[[:space:]-]', '', 'g')) AS vin,
                   array_agg(l.id ORDER BY l.id),
                   array_agg(DISTINCT l.company_id)
              FROM stock_lot l
              JOIN product_product pp ON pp.id = l.product_id
              JOIN product_template pt ON pt.id = pp.product_tmpl_id
             WHERE %s
          GROUP BY 1
            HAVING count(*) > 1
          ORDER BY 1
        """, condition))
        return [
            {'vin': vin, 'lot_ids': lot_ids, 'company_ids': [c for c in company_ids if c]}
            for vin, lot_ids, company_ids in self.env.cr.fetchall()
        ]

    @api.model
    def _i360_raise_if_duplicate_vins(self, product_tmpl_ids):
        duplicates = self.i360_preflight_duplicate_vins(product_tmpl_ids)
        if duplicates:
            raise ValidationError(_(
                'These products cannot become vehicles because some serial numbers would '
                'give the same VIN:\n%(lines)s',
                lines='\n'.join(' - %s (%d lots)' % (d['vin'], len(d['lot_ids'])) for d in duplicates),
            ))
