"""T-302: a stand-in for the Chery DMS. It hands made-up messages to the same entry point as a real connector and
makes no network call. It works only where the simulator is switched on, and never where ZATCA production is active."""
import random
import uuid

from odoo import _, fields, models
from odoo.exceptions import AccessError, UserError

SCENARIOS = [
    ('visit', 'Maintenance visit: customer, vehicle, order, parts issued, invoice'),
    ('parts_sale', 'Parts sale at the counter'),
    ('credit', 'Credit note for the last DMS invoice'),
    ('balance', 'Daily parts balance'),
    ('repeat', 'The last invoice sent again under a new message'),
    ('wrong_total', 'Invoice whose total differs'),
    ('unknown_customer', 'Invoice of a customer not received yet'),
    ('warranty', 'Closed warranty order'),
]
PARTS = [('SIM-OIL-5W30', 'Engine oil 5W-30, 1 L (simulated)', 45.0), ('SIM-FLT-OIL', 'Oil filter (simulated)', 60.0),
         ('SIM-FLT-AIR', 'Air filter (simulated)', 85.0), ('SIM-PAD-FR', 'Front brake pads (simulated)', 320.0)]


class DmsSimulator(models.TransientModel):
    _name = 'industry360.dms.simulator'
    _description = 'DMS Simulator'

    company_id = fields.Many2one('res.company', string='Branch', required=True, default=lambda self: self.env.company)
    scenario = fields.Selection(SCENARIOS, required=True, default='visit')

    def _check_allowed(self):
        if not self.env.su and not self.env.user.has_group('base.group_system'):
            raise AccessError(_('Only an administrator can use the DMS simulator.'))
        if self.env.ref('industry360_chery_dms.group_dms_simulator') not in self.env.ref('base.group_system').sudo().all_implied_ids:
            raise UserError(_('The DMS simulator is switched off. It is for test databases only.'))
        journals = self.env['account.journal'].sudo().search([])
        if 'l10n_sa_production_csid_json' in journals._fields and journals.filtered('l10n_sa_production_csid_json'):
            raise UserError(_('This database sends invoices to ZATCA. The DMS simulator cannot be used here.'))

    def _prepare_branch(self):
        """Codes a real DMS would bring. Accounts are finance settings: the branch's default income account is used
        in a simulation only."""
        company = self.company_id.sudo()
        code = 'SIM-B%s' % company.id
        vals = {'i360_dms_integration_enabled': True}
        if not company.i360_dms_branch_code:
            vals['i360_dms_branch_code'] = code
        income = self.env['account.journal'].sudo().search(
            [('company_id', 'parent_of', company.id), ('type', '=', 'sale'), ('default_account_id', '!=', False)],
            order='sequence, id', limit=1).default_account_id
        for name in ('i360_dms_parts_account_id', 'i360_dms_labour_account_id'):
            if not company[name]:
                vals[name] = income.id
        company.write(vals)
        Warehouse = self.env['industry360.dms.warehouse'].sudo()
        warehouse = Warehouse.search([('company_id', '=', company.id)], limit=1) \
            or Warehouse.create({'code': 'SIM-W%s' % company.id, 'name': company.name, 'company_id': company.id})
        Status = self.env['industry360.dms.order.status'].sudo()
        for sequence, (status, name, stage) in enumerate([
                ('SIM-10', 'Received', 'open'), ('SIM-20', 'In Workshop', 'progress'), ('SIM-90', 'Closed', 'closed'),
                ('SIM-99', 'Cancelled', 'cancelled')]):
            if not Status.search_count([('code', '=', status)]):
                Status.create({'code': status, 'name': name, 'stage': stage, 'sequence': sequence})
        return company, warehouse

    def _send(self, message_type, payload):
        return self.env['industry360.dms.message']._i360_receive(
            message_type, payload, 'SIM-%s' % uuid.uuid4().hex[:12].upper(), simulated=True)

    def _now(self):
        return fields.Datetime.now().isoformat()

    def _customer(self):
        number = random.randint(10000, 99999)
        return {'dms_customer_id': 'SIM-C%s' % number, 'name': 'Simulated Customer %s' % number,
                'mobile': '+966 50 00%s' % number, 'city': 'Al Khobar'}

    def _invoice(self, company, customer, lines, **extra):
        rows, untaxed, vat = [], 0.0, 0.0
        rate = company.sudo().account_sale_tax_id.amount
        for kind, part, description, quantity, price in lines:
            amount = round(quantity * price, 2)
            tax = round(amount * rate / 100, 2)
            rows.append({'type': kind, 'part_no': part, 'description': description, 'quantity': quantity,
                         'unit_price': price, 'discount_percent': 0, 'vat_rate': rate, 'vat_amount': tax})
            untaxed, vat = untaxed + amount, vat + tax
        return dict({
            'invoice_no': 'SIM-INV-%s' % uuid.uuid4().hex[:8].upper(), 'invoice_date': self._now(),
            'document_type': 'invoice', 'pay_type': 'customer', 'branch': company.sudo().i360_dms_branch_code,
            'customer': customer, 'lines': rows, 'amount_untaxed': round(untaxed, 2),
            'amount_total': round(untaxed + vat, 2)}, **extra)

    def _stock(self, warehouse, part, quantity):
        number, description, price = part
        return {'part_no': number, 'description': description, 'uom': 'Units', 'warehouse': warehouse.code,
                'quantity': quantity, 'retail_price': price, 'timestamp': self._now()}

    def _last_invoice(self, company):
        message = self.env['industry360.dms.message'].sudo().search([
            ('message_type', '=', 'invoice'), ('company_id', '=', company.id), ('state', '=', 'done'), ('simulated', '=', True),
            ('payload', 'like', '"document_type": "invoice"')], limit=1)
        if not message:
            raise UserError(_('Run the maintenance visit or the parts sale first.'))
        return message

    def _run(self):
        self.ensure_one()
        self._check_allowed()
        company, warehouse = self._prepare_branch()
        branch, customer = company.i360_dms_branch_code, self._customer()
        oil, oil_filter = PARTS[0], PARTS[1]
        messages = self.env['industry360.dms.message']
        if self.scenario in ('visit', 'warranty'):
            vin = 'SMVDM%012d' % random.randint(1, 999999999999)
            order = {'order_no': 'SIM-RO-%s' % random.randint(100000, 999999), 'branch': branch, 'vin': vin,
                     'customer': customer, 'order_type': 'Periodic service', 'mileage': 10250, 'date_open': self._now(),
                     'pay_type': 'customer' if self.scenario == 'visit' else 'warranty'}
            messages |= self._send('customer', customer)
            messages |= self._send('vehicle', {
                'vin': vin, 'dms_vehicle_id': 'SIM-V%s' % vin[-6:], 'brand': 'Chery', 'model': 'Simulated Model',
                'plate': 'SIM 1234', 'owner': customer, 'timestamp': self._now()})
            messages |= self._send('order', dict(order, status='SIM-10', timestamp=self._now()))
            messages |= self._send('stock', self._stock(warehouse, oil, 96))
            messages |= self._send('stock', self._stock(warehouse, oil_filter, 23))
            messages |= self._send('order', dict(order, status='SIM-90', date_close=self._now(), timestamp=self._now()))
            if self.scenario == 'visit':
                messages |= self._send('invoice', self._invoice(company, customer, [
                    ('part', oil[0], oil[1], 4, oil[2]), ('part', oil_filter[0], oil_filter[1], 1, oil_filter[2]),
                    ('labour', '', 'Periodic service labour (simulated)', 1, 150.0)],
                    vin=vin, order_no=order['order_no'], mileage=10250))
        elif self.scenario == 'parts_sale':
            messages |= self._send('customer', customer)
            messages |= self._send('stock', self._stock(warehouse, PARTS[3], 11))
            messages |= self._send('invoice', self._invoice(
                company, customer, [('part', PARTS[3][0], PARTS[3][1], 1, PARTS[3][2])]))
        elif self.scenario == 'balance':
            messages |= self._send('stock_balance', {
                'warehouse': warehouse.code, 'timestamp': self._now(),
                'lines': [dict(self._stock(warehouse, part, random.randint(5, 120))) for part in PARTS]})
        elif self.scenario == 'unknown_customer':
            messages |= self._send('invoice', self._invoice(
                company, customer, [('part', oil[0], oil[1], 2, oil[2])]))
        elif self.scenario == 'wrong_total':
            messages |= self._send('customer', customer)
            invoice = self._invoice(company, customer, [('part', oil[0], oil[1], 2, oil[2])])
            messages |= self._send('invoice', dict(invoice, amount_total=invoice['amount_total'] + 5))
        else:
            payload = self._last_invoice(company)._i360_payload()
            if self.scenario == 'credit':
                payload.update(document_type='credit_note', original_invoice_no=payload['invoice_no'],
                               invoice_no='SIM-CN-%s' % uuid.uuid4().hex[:8].upper(), invoice_date=self._now(),
                               reason='Simulated return')
            messages |= self._send('invoice', payload)
        messages._i360_process()
        return messages

    def action_run(self):
        messages = self._run()
        action = self.env['ir.actions.act_window']._for_xml_id('industry360_chery_dms.action_dms_message')
        return dict(action, domain=[('id', 'in', messages.ids)], context={})
