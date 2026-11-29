from contextlib import closing
from datetime import timedelta

import psycopg2.errors

from odoo import SUPERUSER_ID, api, fields
from odoo.exceptions import UserError
from odoo.sql_db import db_connect
from odoo.tests import BaseCase, tagged
from odoo.tools import mute_logger

from ..models.vehicle_reservation import RESERVATION_ENGINE_CTX

CONCURRENCY_VIN = 'CNCRVH00000000001'


@tagged('post_install', '-at_install', 'industry360')
class TestReservationConcurrency(BaseCase):
    """TC-RES-01 uses independent database connections, so its data must be committed.

    Everything created here is removed again in ``_cleanup``.
    """

    def setUp(self):
        super().setUp()
        from odoo.tests.common import get_db_name
        self.dbname = get_db_name()
        self.connection = db_connect(self.dbname)
        self.ids = {}
        with closing(self.connection.cursor()) as cr:
            env = api.Environment(cr, SUPERUSER_ID, {})
            tmpl = env['product.template'].create({
                'name': 'Synthetic Concurrency Sedan', 'type': 'consu', 'is_storable': True,
                'tracking': 'serial', 'is_vehicle': True, 'company_id': False})
            partner_a = env['res.partner'].create({'name': 'Synthetic Customer A'})
            partner_b = env['res.partner'].create({'name': 'Synthetic Customer B'})
            lot = env['stock.lot'].create({
                'name': CONCURRENCY_VIN, 'product_id': tmpl.product_variant_id.id,
                'company_id': env.company.id})
            lot._i360_set_commercial_state('available')
            reservation_model = env['industry360.vehicle.reservation']
            expiry = fields.Datetime.now() + timedelta(days=1)
            res_a = reservation_model.create({'lot_id': lot.id, 'partner_id': partner_a.id, 'date_expiry': expiry})
            res_b = reservation_model.create({'lot_id': lot.id, 'partner_id': partner_b.id, 'date_expiry': expiry})
            cr.commit()
            self.ids = {
                'tmpl': tmpl.id, 'partners': (partner_a | partner_b).ids,
                'lot': lot.id, 'res_a': res_a.id, 'res_b': res_b.id,
            }
        self.addCleanup(self._cleanup)

    def _cleanup(self):
        with closing(self.connection.cursor()) as cr:
            env = api.Environment(cr, SUPERUSER_ID, {})
            reservations = env['industry360.vehicle.reservation'].browse(
                [self.ids['res_a'], self.ids['res_b']]).exists()
            reservations.with_context(**{RESERVATION_ENGINE_CTX: True}).write(
                {'state': 'cancelled', 'cancel_reason': 'test cleanup'})
            reservations.unlink()
            env['stock.lot'].browse(self.ids['lot']).exists().unlink()
            env['product.template'].browse(self.ids['tmpl']).exists().unlink()
            env['res.partner'].browse(self.ids['partners']).exists().unlink()
            cr.commit()

    @mute_logger('odoo.sql_db')  # the refused lock and the refused duplicate row are expected
    def test_tc_res_01_two_cursors_same_lot(self):
        """TC-RES-01: two cursors reserve the same lot at the same time; exactly one succeeds."""
        cr_a = self.connection.cursor()
        cr_b = self.connection.cursor()
        try:
            env_a = api.Environment(cr_a, SUPERUSER_ID, {})
            env_b = api.Environment(cr_b, SUPERUSER_ID, {})
            # A reserves and keeps its transaction open (row lock held, nothing committed).
            env_a['industry360.vehicle.reservation'].browse(self.ids['res_a']).action_reserve()
            env_a.flush_all()
            # B tries at the same moment: it must fail fast instead of waiting or double-booking.
            with self.assertRaises(UserError):
                env_b['industry360.vehicle.reservation'].browse(self.ids['res_b']).action_reserve()
            cr_b.rollback()
            cr_a.commit()

            # Once A has committed, B sees the vehicle as reserved and is refused again.
            env_b.invalidate_all()
            with self.assertRaises(UserError):
                env_b['industry360.vehicle.reservation'].browse(self.ids['res_b']).action_reserve()
            cr_b.rollback()

            # Even code that skips the workflow cannot create a second active row.
            env_b.invalidate_all()
            res_b = env_b['industry360.vehicle.reservation'].browse(self.ids['res_b'])
            with self.assertRaises(psycopg2.errors.UniqueViolation):
                res_b.with_context(**{RESERVATION_ENGINE_CTX: True}).write({'state': 'active'})
                env_b.flush_all()
            cr_b.rollback()
        finally:
            cr_a.close()
            cr_b.close()

        with closing(self.connection.cursor()) as cr:
            env = api.Environment(cr, SUPERUSER_ID, {})
            reservations = env['industry360.vehicle.reservation'].search([('lot_id', '=', self.ids['lot'])])
            self.assertEqual(len(reservations.filtered(lambda r: r.state == 'active')), 1)
            self.assertEqual(env['industry360.vehicle.reservation'].browse(self.ids['res_a']).state, 'active')
            self.assertEqual(env['industry360.vehicle.reservation'].browse(self.ids['res_b']).state, 'draft')
            self.assertEqual(env['stock.lot'].browse(self.ids['lot']).commercial_state, 'reserved')
