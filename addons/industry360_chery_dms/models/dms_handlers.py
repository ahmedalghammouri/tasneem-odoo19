"""What each DMS message does in Odoo (IF-01 to IF-05). The payload keys are in docs/DMS_MESSAGES.md.

Chery's own field names are not known yet: the future connector translates them to these keys, and nothing here changes.
"""
from datetime import datetime

from odoo import _, fields, models

from odoo.addons.industry360_automotive.models.customer_identity import number_key, phone_key

from .dms_message import DmsHold, DmsIgnore, DmsReject
from .dms_records import PAY_TYPES

DOC_TYPES = ('invoice', 'credit_note', 'debit_note')


class DmsMessage(models.Model):
    _inherit = 'industry360.dms.message'

    # -- reading the payload -------------------------------------------------------------------
    def _i360_need(self, payload, *names):
        missing = [name for name in names if payload.get(name) in (None, '', [])]
        if missing:
            raise DmsHold('data', _('Missing in the message: %s', ', '.join(missing)))

    def _i360_number(self, payload, name, default=0.0):
        value = payload.get(name)
        if value in (None, ''):
            return default
        if isinstance(value, bool):
            raise DmsHold('data', _('%(field)s is not a number: %(value)s', field=name, value=value))
        try:
            number = float(value)
        except (TypeError, ValueError):
            number = float('nan')
        if number != number or number in (float('inf'), float('-inf')):
            raise DmsHold('data', _('%(field)s is not a number: %(value)s', field=name, value=value))
        return number

    def _i360_moment(self, payload, name):
        """A DMS date and time as UTC. With an offset it is converted; without one it is taken as UTC."""
        value = payload.get(name)
        if not value:
            return False
        try:
            moment = datetime.fromisoformat(str(value).replace('Z', '+00:00'))
        except ValueError:
            raise DmsHold('data', _('%(field)s is not a date: %(value)s', field=name, value=value))
        if moment.tzinfo:
            moment = (moment - moment.utcoffset()).replace(tzinfo=None)
        return moment.replace(microsecond=0)

    def _i360_day(self, payload, name):
        """The calendar day as written in the DMS (a legal date is not shifted to UTC)."""
        value = str(payload.get(name) or '')[:10]
        if not value:
            return False
        try:
            return fields.Date.to_date(value)
        except ValueError:
            raise DmsHold('data', _('%(field)s is not a date: %(value)s', field=name, value=value))

    def _i360_need_branch(self, payload):
        company = self._i360_branch(payload)
        if not company:
            raise DmsHold('warehouse', _('Branch code "%s" is not set on any branch.', payload.get('branch') or ''))
        if self.company_id != company:
            self.company_id = company
        return company

    # -- IF-01 customers -----------------------------------------------------------------------
    def _i360_match_customer(self, data):
        """The Odoo customer of a DMS customer block, or an empty record. Several matches wait for a person."""
        Partner = self.env['res.partner'].sudo().with_context(active_test=False)
        dms_id = str(data.get('dms_customer_id') or '').strip()
        if dms_id:
            partner = Partner.search([('i360_dms_customer_id', '=', dms_id)], limit=1)
            if partner:
                return partner
        odoo_id = str(data.get('odoo_customer_id') or '').strip()
        if odoo_id.isdigit():
            partner = Partner.browse(int(odoo_id)).exists()
            if partner and not partner.ref_company_ids:
                self._i360_check_other_dms_id(partner, dms_id)
                return partner
        keys = {'i360_id_key': number_key(str(data.get('national_id') or '')),
                'i360_cr_key': number_key(str(data.get('cr_number') or '')),
                'i360_vat_key': number_key(str(data.get('vat_number') or '')),
                'i360_phone_key': phone_key(str(data.get('mobile') or ''))}
        found = Partner.browse()
        for name, value in keys.items():
            if value:
                found |= Partner.search([(name, '=', value), ('parent_id', '=', False), ('ref_company_ids', '=', False)])
        if len(found) > 1:
            raise DmsHold('customer_many', _(
                'DMS customer %(ref)s matches several customers: %(names)s. Merge them, or enter the DMS customer ID on the right one.',
                ref=dms_id or data.get('name') or '', names=', '.join(found.mapped('display_name'))))
        if found:
            self._i360_check_other_dms_id(found, dms_id)
        return found

    def _i360_check_other_dms_id(self, partner, dms_id):
        if dms_id and partner.i360_dms_customer_id and partner.i360_dms_customer_id != dms_id:
            raise DmsHold('customer_many', _(
                '%(name)s is already linked to DMS customer %(old)s; the message says %(new)s.',
                name=partner.display_name, old=partner.i360_dms_customer_id, new=dms_id))

    def _i360_customer_vals(self, data):
        saudi = self.env.ref('base.sa')
        vals = {
            'name': data.get('name') or data.get('name_ar'), 'phone': data.get('mobile'), 'email': data.get('email'),
            'i360_national_id': data.get('national_id'), 'company_registry': data.get('cr_number'),
            'vat': data.get('vat_number'), 'street': data.get('street'), 'street2': data.get('district'),
            'city': data.get('city'), 'zip': data.get('postal_code'),
            'l10n_sa_edi_building_number': data.get('building_no'), 'l10n_sa_edi_plot_identification': data.get('additional_no')}
        vals = {name: str(value) for name, value in vals.items()
                if value not in (None, '') and name in self.env['res.partner']._fields}
        if data.get('street') or data.get('city') or data.get('vat_number'):
            country = data.get('country')
            vals['country_id'] = (self.env['res.country'].search([('code', '=', country)], limit=1) if country else saudi).id
        return vals

    def _i360_create_customer(self, data):
        self._i360_need(data, 'name')
        if not any(data.get(key) for key in ('mobile', 'national_id', 'cr_number', 'vat_number')):
            raise DmsHold('data', _('Customer %s has no mobile, ID, commercial registration or VAT number.', data['name']))
        return self.env['res.partner'].sudo().create(dict(
            self._i360_customer_vals(data), is_company=bool(data.get('is_company')),
            i360_dms_customer_id=str(data.get('dms_customer_id') or '') or False))

    def _i360_handle_customer(self, data):
        self._i360_need(data, 'dms_customer_id')
        status = data.get('status') or 'active'
        partner = self._i360_match_customer(data)
        if status == 'merged':
            raise DmsHold('customer_many', _(
                'DMS merged customer %(ref)s into %(target)s. Merge the two customers in Odoo, then set this message aside.',
                ref=data['dms_customer_id'], target=data.get('merged_into') or ''))
        if not partner:
            if status == 'inactive':
                raise DmsIgnore(_('Inactive in the DMS and not registered in Odoo.'))
            return self._i360_create_customer(data)
        # Matched: link both IDs and fill what is empty. A value already in Odoo is never overwritten.
        vals = {name: value for name, value in self._i360_customer_vals(data).items() if not partner[name]}
        vals['i360_dms_customer_id'] = str(data['dms_customer_id'])
        partner.write(vals)
        if status == 'inactive' and partner.active and not partner.user_ids:
            partner.active = False
        elif status == 'active' and not partner.active:
            partner.active = True
        return partner

    # -- IF-02 parts ---------------------------------------------------------------------------
    def _i360_part(self, data):
        """The product of a part number; an unknown part is created and flagged for review."""
        self._i360_need(data, 'part_no')
        number = str(data['part_no']).strip()
        Product = self.env['product.product'].sudo().with_context(active_test=False, lang='en_US')
        product = Product.search([('i360_dms_part', '=', True), ('default_code', '=', number)], limit=1)
        price = self._i360_number(data, 'retail_price', None)
        if not product:
            unit = str(data.get('uom') or '').strip()
            uom = self.env['uom.uom'].sudo().with_context(lang='en_US').search([('name', '=ilike', unit)], limit=1) if unit else self.env['uom.uom']
            product = Product.create({
                'name': data.get('description') or number, 'default_code': number, 'type': 'consu', 'is_storable': True,
                'sale_ok': False, 'purchase_ok': False, 'standard_price': 0.0, 'list_price': price or 0.0,
                'categ_id': self.env.ref('industry360_chery_dms.product_category_dms_parts').id,
                'uom_id': (uom or self.env.ref('uom.product_uom_unit')).id, 'company_id': False,
                'i360_dms_part': True, 'i360_dms_review': True, 'taxes_id': False, 'supplier_taxes_id': False})
        else:
            vals = {}
            if price is not None and product.list_price != price:
                vals['list_price'] = price
            if data.get('description') and product.name != data['description']:
                vals['name'] = data['description']
            if vals:
                product.write(vals)
        if data.get('replaced_by'):
            newer = self._i360_part({'part_no': data['replaced_by']})
            if newer != product:
                product.product_tmpl_id.i360_dms_replaced_by_id = newer.product_tmpl_id
        return product

    def _i360_warehouse(self, data):
        self._i360_need(data, 'warehouse')
        warehouse = self.env['industry360.dms.warehouse'].sudo().search([('code', '=', str(data['warehouse']).strip())], limit=1)
        if not warehouse:
            raise DmsHold('warehouse', _('DMS warehouse "%s" is not registered in Odoo.', data['warehouse']))
        if self.company_id != warehouse.company_id:
            self.company_id = warehouse.company_id
        return warehouse

    def _i360_part_stock(self, product, warehouse):
        Stock = self.env['industry360.dms.part.stock'].sudo()
        return Stock.search([('product_id', '=', product.id), ('warehouse_id', '=', warehouse.id)], limit=1) \
            or Stock.create({'product_id': product.id, 'warehouse_id': warehouse.id})

    def _i360_quantity(self, data):
        self._i360_need(data, 'quantity')
        quantity = self._i360_number(data, 'quantity')
        if quantity < 0:
            raise DmsHold('data', _('Part %(part)s has a negative quantity in the DMS: %(qty)s.', part=data.get('part_no'), qty=quantity))
        return quantity

    def _i360_handle_stock(self, data):
        self._i360_need(data, 'timestamp')
        warehouse, moment = self._i360_warehouse(data), self._i360_moment(data, 'timestamp')
        quantity = self._i360_quantity(data)
        stock = self._i360_part_stock(self._i360_part(data), warehouse)
        if stock.dms_updated_at and stock.dms_updated_at > moment:
            raise DmsIgnore(_('A newer quantity of this part was already received.'))
        stock._i360_set_quantity(quantity, moment)
        return stock

    def _i360_handle_stock_balance(self, data):
        self._i360_need(data, 'timestamp')
        warehouse, moment = self._i360_warehouse(data), self._i360_moment(data, 'timestamp')
        if not data.get('lines'):
            # An empty balance would set every part to zero: never without a person looking at it.
            raise DmsHold('data', _('The daily balance of %s is empty.', warehouse.name))
        differences, seen = [], self.env['industry360.dms.part.stock'].sudo()
        for line in data['lines']:
            quantity = self._i360_quantity(line)
            stock = self._i360_part_stock(self._i360_part(line), warehouse)
            if stock in seen:
                raise DmsHold('data', _('Part %s is twice in the daily balance.', line['part_no']))
            seen |= stock
            if stock.dms_updated_at and stock.dms_updated_at > moment:
                continue  # moved in the DMS after this balance was taken
            before = stock._i360_odoo_quantity()
            if stock._i360_set_quantity(quantity, moment):
                differences.append((stock.product_id, before, quantity, 'changed'))
        for stock in seen.search([('warehouse_id', '=', warehouse.id), ('id', 'not in', seen.ids)]):
            if stock.dms_updated_at and stock.dms_updated_at > moment:
                continue
            before = stock._i360_odoo_quantity()
            if stock._i360_set_quantity(0.0, moment):
                differences.append((stock.product_id, before, 0.0, 'missing'))
        return self.env['industry360.dms.stock.check'].sudo().create({
            'date': moment, 'warehouse_id': warehouse.id, 'part_count': len(seen),
            'line_ids': [fields.Command.create({
                'product_id': product.id, 'odoo_quantity': before, 'dms_quantity': after, 'difference': before - after,
                'note': note}) for product, before, after, note in differences]})

    # -- IF-05 vehicles ------------------------------------------------------------------------
    def _i360_vin(self, data):
        return str(data.get('vin') or '').strip().upper()

    def _i360_find_vehicle(self, vin):
        """The DMS vehicle of this VIN; a VIN that Odoo already knows is linked on the way."""
        Vehicle = self.env['industry360.dms.vehicle'].sudo()
        vehicle = Vehicle.search([('vin', '=', vin)], limit=1)
        lot = self.env['stock.lot'].sudo().search([('is_vehicle', '=', True), ('name', '=ilike', vin)], limit=1)
        if not vehicle and lot:
            vehicle = Vehicle.create({'vin': vin, 'lot_id': lot.id})
        elif vehicle and lot and vehicle.lot_id != lot:
            vehicle.lot_id = lot
        return vehicle

    def _i360_handle_vehicle(self, data):
        self._i360_need(data, 'vin')
        vin, moment = self._i360_vin(data), self._i360_moment(data, 'timestamp')
        vehicle = self._i360_find_vehicle(vin)
        if vehicle and moment and vehicle.dms_updated_at and vehicle.dms_updated_at > moment:
            raise DmsIgnore(_('Newer data of this vehicle was already received.'))
        vals = {'dms_updated_at': moment or fields.Datetime.now()}
        for name, key in (('dms_vehicle_id', 'dms_vehicle_id'), ('brand', 'brand'), ('model', 'model'),
                          ('model_year', 'model_year'), ('plate', 'plate'), ('color', 'color')):
            if data.get(key):
                vals[name] = str(data[key])
        for key in ('warranty_start', 'warranty_end'):
            if data.get(key):
                vals[key] = self._i360_day(data, key)
        if data.get('warranty_km'):
            vals['warranty_km'] = int(self._i360_number(data, 'warranty_km'))
        if data.get('owner'):
            owner = self._i360_match_customer(data['owner'])
            if not owner:
                raise DmsHold('customer', _('The owner of %s is not registered in Odoo yet.', vin))
            vals['partner_id'] = owner.id
        if vehicle:
            vehicle.write(vals)
        else:
            vehicle = self.env['industry360.dms.vehicle'].sudo().create(dict(vals, vin=vin))
        if vehicle.lot_id and vals.get('dms_vehicle_id') and vehicle.lot_id.i360_dms_vehicle_id != vals['dms_vehicle_id']:
            vehicle.lot_id.sudo().write({'i360_dms_vehicle_id': vals['dms_vehicle_id']})
        return vehicle

    # -- IF-03 maintenance orders --------------------------------------------------------------
    def _i360_pay_type(self, data):
        if data.get('pay_type') not in dict(PAY_TYPES):
            raise DmsHold('data', _('Unknown pay type: %s', data.get('pay_type') or '-'))
        return data['pay_type']

    def _i360_need_customer(self, data):
        block = data.get('customer') or {}
        partner = self._i360_match_customer(block)
        if not partner:
            raise DmsHold('customer', _('Customer %s is not registered in Odoo yet.',
                                        block.get('dms_customer_id') or block.get('name') or '-'))
        dms_id = str(block.get('dms_customer_id') or '')
        if dms_id and not partner.i360_dms_customer_id:
            partner.i360_dms_customer_id = dms_id
        return partner

    def _i360_need_vehicle(self, data):
        vehicle = self._i360_find_vehicle(self._i360_vin(data))
        if not vehicle:
            raise DmsHold('vehicle', _('Vehicle %s is not registered in Odoo yet.', data.get('vin')))
        return vehicle

    def _i360_handle_order(self, data):
        self._i360_need(data, 'order_no', 'vin', 'customer', 'status', 'timestamp')
        company, moment = self._i360_need_branch(data), self._i360_moment(data, 'timestamp')
        status = self.env['industry360.dms.order.status'].sudo().search([('code', '=', str(data['status']))], limit=1)
        if not status:
            raise DmsHold('status', _('DMS status code "%s" is not mapped.', data['status']))
        Order = self.env['industry360.dms.order'].sudo()
        order = Order.search([('company_id', '=', company.id), ('name', '=', str(data['order_no']))], limit=1)
        if order and order.dms_updated_at and order.dms_updated_at > moment:
            raise DmsIgnore(_('A newer status of this order was already received.'))
        vals = {'partner_id': self._i360_need_customer(data).id, 'vehicle_id': self._i360_need_vehicle(data).id,
                'pay_type': self._i360_pay_type(data), 'status_id': status.id, 'dms_updated_at': moment}
        if data.get('order_type'):
            vals['order_type'] = str(data['order_type'])
        if data.get('mileage'):
            vals['mileage'] = int(self._i360_number(data, 'mileage'))
        for name in ('date_open', 'date_close'):
            if data.get(name):
                vals[name] = self._i360_moment(data, name)
        if order:
            order.write(vals)
            return order
        return Order.create(dict(vals, name=str(data['order_no']), company_id=company.id))

    # -- IF-04 invoices ------------------------------------------------------------------------
    def _i360_invoice_customer(self, data, company):
        partner = self._i360_match_customer(data['customer'])
        if not partner and company.i360_dms_create_customer:
            return self._i360_create_customer(data['customer'])
        return self._i360_need_customer(data)

    def _i360_line_account(self, company, kind):
        field = {'part': 'i360_dms_parts_account_id', 'labour': 'i360_dms_labour_account_id'}.get(kind)
        if not field:
            raise DmsHold('data', _('Unknown line type "%s": it must be part or labour.', kind or '-'))
        account = company[field]
        if not account:
            raise DmsHold('setup', _('Set the revenue account of DMS parts and labour for %s in the Vehicle Management settings.', company.name))
        return account

    def _i360_line_tax(self, company, rate):
        tax = company.account_sale_tax_id
        if tax and tax.amount_type == 'percent' and tax.amount == rate:
            return tax
        taxes = self.env['account.tax'].sudo().search([
            ('company_id', 'parent_of', company.id), ('type_tax_use', '=', 'sale'), ('amount_type', '=', 'percent'),
            ('amount', '=', rate)])
        if len(taxes) != 1:
            # Zero-rated and exempt sales have different legal reasons: finance decides, Odoo does not guess.
            raise DmsHold('setup', _('No single sales tax of %(rate)s%% is set up for %(company)s.', rate=rate, company=company.name))
        return taxes

    def _i360_original(self, data, company, doc_type):
        self._i360_need(data, 'original_invoice_no', 'reason')
        original = self.env['account.move'].sudo().search([
            ('company_id', '=', company.id), ('i360_dms_invoice_no', '=', str(data['original_invoice_no'])),
            ('move_type', '=', 'out_invoice'), ('state', '=', 'posted')], limit=1)
        if not original:
            raise DmsHold('original', _('The original invoice %s is not posted in Odoo.', data['original_invoice_no']))
        return original

    def _i360_handle_invoice(self, data):
        self._i360_need(data, 'invoice_no', 'invoice_date', 'document_type', 'pay_type', 'branch')
        if self._i360_pay_type(data) != 'customer':
            raise DmsIgnore(_('Warranty and internal invoices stay in the DMS.'))
        self._i360_need(data, 'customer', 'lines', 'amount_untaxed', 'amount_total')
        company, number = self._i360_need_branch(data), str(data['invoice_no'])
        doc_type = data['document_type']
        if doc_type not in DOC_TYPES:
            raise DmsHold('data', _('Unknown document type: %s', doc_type))
        Move = self.env['account.move'].sudo().with_company(company)
        known = Move.search([('company_id', '=', company.id), ('i360_dms_invoice_no', '=', number)], limit=1)
        if known:
            raise DmsReject(_('DMS invoice %(number)s is already in Odoo as %(move)s.', number=number, move=known.name))
        original = self._i360_original(data, company, doc_type) if doc_type != 'invoice' else Move
        order = self.env['industry360.dms.order'].sudo()
        if data.get('order_no'):
            order = order.search([('company_id', '=', company.id), ('name', '=', str(data['order_no']))], limit=1)
            if not order:
                raise DmsHold('order', _('Maintenance order %s is not registered in Odoo yet.', data['order_no']))
            if order.pay_type != 'customer':
                raise DmsHold('data', _('Order %(order)s is not paid by the customer in Odoo.', order=order.name))
        partner = self._i360_invoice_customer(data, company)
        if order.partner_id and order.partner_id.commercial_partner_id != partner.commercial_partner_id:
            raise DmsHold('data', _('The invoice is for %(invoice)s, but order %(order)s is for %(customer)s.',
                                    invoice=partner.display_name, order=order.name, customer=order.partner_id.display_name))
        if original and original.commercial_partner_id != partner.commercial_partner_id:
            raise DmsHold('data', _('The original invoice %s belongs to another customer.', original.name))
        vehicle = self._i360_need_vehicle(data) if data.get('vin') else order.vehicle_id

        vals = {
            'move_type': 'out_refund' if doc_type == 'credit_note' else 'out_invoice', 'company_id': company.id,
            'partner_id': partner.id, 'invoice_date': self._i360_day(data, 'invoice_date'), 'ref': data.get('reason') or False,
            'i360_dms_invoice_no': number, 'i360_dms_date': self._i360_moment(data, 'invoice_date'),
            'i360_dms_order_id': order.id, 'i360_dms_vehicle_id': vehicle.id,
            'i360_dms_mileage': int(self._i360_number(data, 'mileage')),
            'i360_dms_untaxed': self._i360_number(data, 'amount_untaxed'), 'i360_dms_total': self._i360_number(data, 'amount_total'),
            'invoice_line_ids': []}
        if company.i360_dms_journal_id:
            vals['journal_id'] = company.i360_dms_journal_id.id
        if doc_type == 'credit_note':
            vals['reversed_entry_id'] = original.id
        elif doc_type == 'debit_note' and 'debit_origin_id' in Move._fields:
            vals['debit_origin_id'] = original.id
        reasons = Move._fields.get('l10n_sa_reason')
        if original and reasons and data.get('zatca_reason') in dict(reasons._description_selection(self.env)):
            vals['l10n_sa_reason'] = data['zatca_reason']
        vat = []
        for line in data['lines']:
            self._i360_need(line, 'type', 'description', 'quantity', 'unit_price')
            if line.get('vat_rate') is None or line.get('vat_amount') is None:
                raise DmsHold('data', _('Line "%s" has no VAT rate or VAT amount.', line['description']))
            quantity, price = self._i360_number(line, 'quantity'), self._i360_number(line, 'unit_price')
            if quantity <= 0 or price < 0:
                raise DmsHold('data', _('Line "%s" has a negative or zero quantity, or a negative price.', line['description']))
            label = str(line['description'])
            if line.get('part_no'):
                label = '[%s] %s' % (line['part_no'], label)
            # No product on purpose: a product could create a stock move or a cost entry.
            vals['invoice_line_ids'].append(fields.Command.create({
                'name': label, 'quantity': quantity, 'price_unit': price, 'discount': self._i360_number(line, 'discount_percent'),
                'account_id': self._i360_line_account(company, line['type']).id,
                'tax_ids': [fields.Command.set(self._i360_line_tax(company, self._i360_number(line, 'vat_rate')).ids)]}))
            vat.append(self._i360_number(line, 'vat_amount'))
        move = Move.create(vals)
        self._i360_check_totals(move, data, vat, company)
        if original and doc_type == 'credit_note':
            credited = sum(original.reversal_move_ids.filtered(lambda m: m.state != 'cancel').mapped('amount_total'))
            if move.currency_id.compare_amounts(credited, original.amount_total) > 0:
                raise DmsHold('totals', _('The credit notes of %(move)s would be %(credit)s, more than its total %(total)s.',
                                          move=original.name, credit=credited, total=original.amount_total))
        if company.i360_dms_auto_post:
            move.action_post()
        return move

    def _i360_check_totals(self, move, data, vat, company):
        """Odoo's own calculation must equal the DMS, within the tolerance agreed with finance."""
        tolerance, currency = company.i360_dms_tolerance, move.currency_id
        checks = [(_('VAT of "%s"', line.name), line.price_total - line.price_subtotal, dms)
                  for line, dms in zip(move.invoice_line_ids.sorted('id'), vat)]
        checks += [(_('Total before VAT'), move.amount_untaxed, move.i360_dms_untaxed),
                   (_('Total'), move.amount_total, move.i360_dms_total)]
        wrong = [_('%(what)s: Odoo %(odoo)s, DMS %(dms)s', what=what, odoo=currency.round(odoo), dms=dms)
                 for what, odoo, dms in checks if currency.compare_amounts(abs(odoo - dms), tolerance) > 0]
        if wrong:
            raise DmsHold('totals', _('Not posted, the amounts differ:\n%s', '\n'.join(wrong)))
