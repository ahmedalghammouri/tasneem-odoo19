from odoo.tests import TransactionCase, new_test_user


def make_vin(number, prefix='TSTVH'):
    """Synthetic, valid 17-character VIN: 5-letter prefix + 12 digits."""
    return f'{prefix}{number:012d}'


class Industry360VehicleCase(TransactionCase):

    @classmethod
    def setUpClass(cls):
        super().setUpClass()
        cls.company = cls.env.company
        # The Final Blueprint controls have their own tests; the older ones start without them.
        cls.company.write({'i360_quote_reserve': False, 'i360_receipt_inspection': False,
                           'i360_bank_po_required': False, 'i360_bill_variance_check': False})
        # The same for the approvals of the adopted standard (industry360_tasneem_standards).
        cls.company.write({name: False for name in (
            'i360_payment_approval', 'i360_credit_note_approval', 'i360_entry_approval') if name in cls.company._fields})
        cls.warehouse = cls.env['stock.warehouse'].search([('company_id', '=', cls.company.id)], limit=1)
        cls.stock_location = cls.warehouse.lot_stock_id
        cls.supplier = cls.env['res.partner'].create({'name': 'Synthetic Motors Supplier'})
        cls.customer = cls.env['res.partner'].create({'name': 'Synthetic Customer'})
        cls.vehicle_tmpl = cls.env['product.template'].create({
            'name': 'Synthetic Sedan',
            'type': 'consu',
            'is_storable': True,
            'tracking': 'serial',
            'is_vehicle': True,
            'company_id': False,
        })
        cls.vehicle = cls.vehicle_tmpl.product_variant_id
        cls.vehicle_user = new_test_user(
            cls.env, login='i360_vehicle_user',
            groups='base.group_user,industry360_automotive.group_vehicle_user')
        cls.sales_user = new_test_user(
            cls.env, login='i360_sales_user',
            groups='sales_team.group_sale_salesman,industry360_automotive.group_vehicle_user')
        cls.corrector = new_test_user(
            cls.env, login='i360_vin_corrector',
            groups='base.group_user,industry360_automotive.group_vin_corrector')
        cls.vehicle_manager = new_test_user(
            cls.env, login='i360_vehicle_manager',
            groups='stock.group_stock_user,industry360_automotive.group_vehicle_manager')

    @classmethod
    def _make_lot(cls, vin, state='available', company=None, product=None):
        lot = cls.env['stock.lot'].create({
            'name': vin,
            'product_id': (product or cls.vehicle).id,
            'company_id': (company or cls.company).id,
        })
        if state != 'incoming':
            lot._i360_set_commercial_state(state)
        return lot

    @classmethod
    def _make_reservation(cls, lot, user=None, **vals):
        model = cls.env['industry360.vehicle.reservation']
        if user:
            model = model.with_user(user)
        return model.create(dict({'lot_id': lot.id, 'partner_id': cls.customer.id}, **vals))
