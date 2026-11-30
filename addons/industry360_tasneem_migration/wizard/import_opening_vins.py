import base64
import csv
import io

from odoo import _, api, fields, models
from odoo.exceptions import AccessError, UserError

from odoo.addons.industry360_automotive.models.stock_lot import (
    COMMERCIAL_STATES, MANAGER_GROUP, VIN_PATTERN, normalize_vin)

COLUMNS = ['vin', 'model', 'model_year', 'trim', 'colour', 'branch', 'location',
           'unit_cost', 'landed_cost', 'commercial_state', 'received_date']
REQUIRED = ['vin', 'model', 'branch', 'unit_cost']
OPENING_STATES = {'available', 'on_hold'}
VARIANT_ATTRIBUTES = [('model_year', 'Model Year'), ('trim', 'Trim'), ('colour', 'Colour')]


class ImportOpeningVins(models.TransientModel):
    _name = 'industry360.import.opening.vins'
    _description = 'Import Opening VINs'

    file = fields.Binary(string='CSV File', required=True)
    filename = fields.Char(string='File Name')
    state = fields.Selection([('draft', 'Draft'), ('checked', 'Checked'), ('done', 'Imported')],
                             default='draft', readonly=True)
    line_ids = fields.One2many('industry360.import.opening.vins.line', 'wizard_id', string='Rows', readonly=True)
    error_count = fields.Integer(compute='_compute_counts')
    valid_count = fields.Integer(compute='_compute_counts')
    result_message = fields.Text(readonly=True)

    @api.depends('line_ids.error')
    def _compute_counts(self):
        for wizard in self:
            wizard.error_count = len(wizard.line_ids.filtered('error'))
            wizard.valid_count = len(wizard.line_ids) - wizard.error_count

    def _i360_check_manager(self):
        if not self.env.user.has_group(MANAGER_GROUP):
            raise AccessError(_('Only Vehicle Managers can import opening vehicles.'))

    # ------------------------------------------------------------------
    # Parsing and validation (dry run)
    # ------------------------------------------------------------------
    def _i360_rows(self):
        try:
            text = base64.b64decode(self.file).decode('utf-8-sig')
        except (ValueError, UnicodeDecodeError):
            raise UserError(_('The file must be a UTF-8 CSV file.'))
        reader = csv.DictReader(io.StringIO(text))
        headers = [(h or '').strip().lower() for h in (reader.fieldnames or [])]
        missing = [c for c in REQUIRED if c not in headers]
        if missing:
            raise UserError(_('Missing columns: %s', ', '.join(missing)))
        for number, raw in enumerate(reader, start=2):
            yield number, {(k or '').strip().lower(): (v or '').strip() for k, v in raw.items()}

    @api.model
    def _i360_find_warehouse(self, branch):
        Warehouse = self.env['stock.warehouse'].sudo()
        return (Warehouse.search([('code', '=ilike', branch)], limit=1)
                or Warehouse.search([('name', '=ilike', branch)], limit=1)
                or Warehouse.search([('company_id.name', '=ilike', branch)], limit=1))

    @api.model
    def _i360_find_location(self, warehouse, name):
        if not name:
            return warehouse.lot_stock_id
        Location = self.env['stock.location'].sudo()
        return (Location.search([('complete_name', '=ilike', name), ('usage', '=', 'internal')], limit=1)
                or Location.search([('name', '=ilike', name), ('usage', '=', 'internal'),
                                    ('location_id', 'child_of', warehouse.view_location_id.id)], limit=1))

    @api.model
    def _i360_find_variant(self, row):
        # The CSV uses the English model and attribute names, whatever the user's language.
        self = self.with_context(lang='en_US')
        templates = self.env['product.template'].sudo().search(
            [('name', '=ilike', row.get('model')), ('is_vehicle', '=', True)])
        wanted = {label.lower(): (row.get(key) or '').lower()
                  for key, label in VARIANT_ATTRIBUTES if row.get(key)}
        for variant in templates.product_variant_ids:
            values = {ptav.attribute_id.name.lower(): ptav.name.lower()
                      for ptav in variant.product_template_attribute_value_ids}
            if values == wanted:  # every attribute of the variant given and matching
                return variant
        return self.env['product.product']

    def _i360_validate(self):
        self.ensure_one()
        self.line_ids.unlink()
        seen = {}
        lines = []
        for number, row in self._i360_rows():
            errors = []
            vin = normalize_vin(row.get('vin', ''))
            if not VIN_PATTERN.match(vin or ''):
                errors.append(_('invalid VIN format'))
            elif vin in seen:
                errors.append(_('duplicate VIN in the file (row %s)', seen[vin]))
            elif self.env['stock.lot'].sudo().search_count([('vin', '=', vin)]):
                errors.append(_('VIN already exists in Odoo'))
            seen.setdefault(vin, number)
            variant = self._i360_find_variant(row)
            if not variant:
                errors.append(_('unknown variant'))
            warehouse = self._i360_find_warehouse(row.get('branch', '')) if row.get('branch') else False
            location = self.env['stock.location']
            if not warehouse:
                errors.append(_('unknown branch'))
            else:
                location = self._i360_find_location(warehouse, row.get('location'))
                if not location:
                    errors.append(_('unknown location'))
            costs = {}
            for key in ('unit_cost', 'landed_cost'):
                value = row.get(key) or '0'
                try:
                    costs[key] = float(value.replace(',', ''))
                except ValueError:
                    errors.append(_('bad %(column)s "%(value)s"', column=key, value=value))
                    continue
                if costs[key] < 0 or (key == 'unit_cost' and costs[key] == 0):
                    errors.append(_('bad %(column)s "%(value)s"', column=key, value=value))
            state = (row.get('commercial_state') or 'available').lower()
            if state not in OPENING_STATES:
                errors.append(_('commercial state must be available or on_hold'))
            received = False
            if row.get('received_date'):
                try:
                    received = fields.Datetime.to_datetime(fields.Date.to_date(row['received_date']))
                except ValueError:
                    errors.append(_('bad received date (use YYYY-MM-DD)'))
            lines.append({
                'wizard_id': self.id, 'row_number': number, 'vin': vin or row.get('vin'),
                'product_id': variant.id, 'location_id': location.id,
                'cost': sum(costs.values()) if len(costs) == 2 else 0.0,
                'commercial_state': state if state in OPENING_STATES else False,
                'received_date': received, 'error': '; '.join(str(e) for e in errors),
            })
        self.env['industry360.import.opening.vins.line'].create(lines)
        return not self.line_ids.filtered('error')

    def action_check(self):
        self._i360_check_manager()
        valid = self._i360_validate()
        self.state = 'checked'
        self.result_message = _('Dry run: %(ok)s valid row(s), %(bad)s row(s) with errors. Nothing has been imported.',
                                ok=self.valid_count, bad=self.error_count)
        return self._i360_reopen()

    # ------------------------------------------------------------------
    # Import through the standard inventory adjustment
    # ------------------------------------------------------------------
    def action_import(self):
        self._i360_check_manager()
        if not self._i360_validate():
            self.state = 'checked'
            raise UserError(_('The file still has errors. Run the check and fix the rows first.'))
        Lot = self.env['stock.lot']
        Quant = self.env['stock.quant']
        for line in self.line_ids:
            company = line.location_id.company_id
            lot = Lot.with_company(company).create({
                'name': line.vin, 'product_id': line.product_id.id, 'company_id': company.id,
                'i360_opening_receipt_date': line.received_date,
            })
            quant = Quant.with_company(company).with_context(inventory_mode=True).create({
                'product_id': line.product_id.id, 'location_id': line.location_id.id,
                'lot_id': lot.id, 'inventory_quantity': 1,
            })
            quant.with_company(company).action_apply_inventory()
            # Opening cost of this VIN (unit cost + landed cost) on the adjustment move, through
            # Odoo 19's standard manual move value (stock.move.value_manual -> product.value).
            move = self.env['stock.move'].search([
                ('move_line_ids.lot_id', '=', lot.id), ('is_inventory', '=', True), ('state', '=', 'done')],
                order='id desc', limit=1)
            move.with_company(company).value_manual = line.cost
            if line.commercial_state and line.commercial_state != lot.commercial_state:
                lot.with_context(i360_vm_hold={
                    'type': 'opening',
                    'reason': _('Imported On Hold with the opening stock (file %s).', self.filename or '-'),
                })._i360_set_commercial_state(line.commercial_state)
            line.lot_id = lot
        self.state = 'done'
        self.result_message = _('%s vehicle(s) imported.', len(self.line_ids))
        return self._i360_reopen()

    def _i360_reopen(self):
        return {'type': 'ir.actions.act_window', 'res_model': self._name, 'res_id': self.id,
                'view_mode': 'form', 'target': 'new'}


class ImportOpeningVinsLine(models.TransientModel):
    _name = 'industry360.import.opening.vins.line'
    _description = 'Import Opening VINs Row'
    _order = 'row_number'

    wizard_id = fields.Many2one('industry360.import.opening.vins', required=True, ondelete='cascade')
    row_number = fields.Integer(string='Row')
    vin = fields.Char(string='VIN')
    product_id = fields.Many2one('product.product', string='Variant')
    location_id = fields.Many2one('stock.location', string='Location')
    cost = fields.Float(string='Opening Cost')
    commercial_state = fields.Selection(
        [(key, label) for key, label in COMMERCIAL_STATES if key in OPENING_STATES], string='Commercial Status')
    received_date = fields.Datetime(string='Received')
    error = fields.Char(string='Error')
    lot_id = fields.Many2one('stock.lot', string='Created VIN')
