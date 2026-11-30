from contextlib import closing
from datetime import timedelta

from odoo import SUPERUSER_ID, api, fields
from odoo.exceptions import UserError
from odoo.sql_db import db_connect
from odoo.tests import BaseCase, tagged
from odoo.tools import mute_logger

from ..models.stock_lot import DEMO_CTX

CONCURRENCY_VIN = 'CNCRTD00000000001'


@tagged('post_install', '-at_install', 'industry360')
class TestTestDriveConcurrency(BaseCase):
    """CRM-02b uses independent connections, so its data is committed and removed again in _cleanup."""

    def setUp(self):
        super().setUp()
        from odoo.tests.common import get_db_name
        self.connection = db_connect(get_db_name())
        with closing(self.connection.cursor()) as cr:
            env = api.Environment(cr, SUPERUSER_ID, {})
            tmpl = env['product.template'].create({
                'name': 'Synthetic Demo Car', 'type': 'consu', 'is_storable': True, 'tracking': 'serial',
                'is_vehicle': True, 'company_id': False})
            partner = env['res.partner'].create({'name': 'Synthetic Driver'})
            lot = env['stock.lot'].create({'name': CONCURRENCY_VIN, 'product_id': tmpl.product_variant_id.id,
                                           'company_id': env.company.id})
            lot.with_context(**{DEMO_CTX: True}).write({'i360_is_demo_car': True})
            cr.commit()
            self.ids = {'tmpl': tmpl.id, 'partner': partner.id, 'lot': lot.id, 'company': env.company.id}
        self.addCleanup(self._cleanup)

    def _cleanup(self):
        with closing(self.connection.cursor()) as cr:
            env = api.Environment(cr, SUPERUSER_ID, {})
            env['industry360.test.drive'].search([('lot_id', '=', self.ids['lot'])]).unlink()
            env['stock.lot'].browse(self.ids['lot']).exists().unlink()
            env['product.template'].browse(self.ids['tmpl']).exists().unlink()
            env['res.partner'].browse(self.ids['partner']).exists().unlink()
            cr.commit()

    def _vals(self, start):
        # A fixed name: no sequence row is created inside the open transactions.
        return {'name': 'TD-CONCURRENCY', 'lot_id': self.ids['lot'], 'partner_id': self.ids['partner'], 'company_id': self.ids['company'],
                'date_start': start, 'date_end': start + timedelta(hours=1)}

    @mute_logger('odoo.sql_db')
    def test_crm_02b_two_cursors_same_slot(self):
        """CRM-02b: two users book the same demo car for the same time at the same moment; one succeeds."""
        start = fields.Datetime.now().replace(microsecond=0) + timedelta(days=1)
        cr_a, cr_b = self.connection.cursor(), self.connection.cursor()
        try:
            env_a = api.Environment(cr_a, SUPERUSER_ID, {})
            env_b = api.Environment(cr_b, SUPERUSER_ID, {})
            env_a['industry360.test.drive'].create(self._vals(start))
            env_a.flush_all()
            with self.assertRaises(UserError):
                env_b['industry360.test.drive'].create(self._vals(start))
            cr_b.rollback()
            cr_a.commit()
            with self.assertRaises(UserError):
                env_b['industry360.test.drive'].create(self._vals(start))
            cr_b.rollback()
        finally:
            cr_a.close()
            cr_b.close()
