from datetime import timedelta

from odoo import fields
from odoo.exceptions import UserError
from odoo.tests import tagged

from .common import Industry360VehicleCase, make_vin


@tagged('post_install', '-at_install', 'industry360')
class TestReservation(Industry360VehicleCase):

    def test_tc_res_02_only_available_lots(self):
        """TC-RES-02: reserving an on_hold, reserved or delivered lot is refused."""
        on_hold = self._make_lot(make_vin(2001), state='on_hold')
        delivered = self._make_lot(make_vin(2002), state='delivered')
        incoming = self._make_lot(make_vin(2003), state='incoming')
        reserved = self._make_lot(make_vin(2004))
        self._make_reservation(reserved).action_reserve()
        self.assertEqual(reserved.commercial_state, 'reserved')
        for lot in (on_hold, delivered, incoming, reserved):
            reservation = self._make_reservation(lot, user=self.sales_user)
            with self.subTest(state=lot.commercial_state), self.assertRaises(UserError):
                reservation.action_reserve()
            self.assertEqual(reservation.state, 'draft')
        self.assertEqual(on_hold.commercial_state, 'on_hold')
        self.assertEqual(delivered.commercial_state, 'delivered')
        self.assertEqual(self.env['industry360.vehicle.reservation'].search_count(
            [('lot_id', '=', reserved.id), ('state', '=', 'active')]), 1)

    def test_reserve_as_sales_user(self):
        lot = self._make_lot(make_vin(2101))
        reservation = self._make_reservation(lot, user=self.sales_user)
        reservation.action_reserve()
        self.assertEqual(reservation.state, 'active')
        self.assertEqual(lot.commercial_state, 'reserved')
        self.assertEqual(lot.active_reservation_id, reservation)

    def test_tc_res_03_cron_expires_only_expired(self):
        """TC-RES-03: the cron expires only the expired reservation; extended and delivered are untouched."""
        now = fields.Datetime.now()
        payments_before = self.env['account.payment'].search_count([])
        moves_before = self.env['account.move'].search_count([])

        lot_expired = self._make_lot(make_vin(3001))
        res_expired = self._make_reservation(lot_expired, date_expiry=now + timedelta(hours=1))
        res_expired.action_reserve()
        res_expired.date_expiry = now - timedelta(hours=1)

        lot_extended = self._make_lot(make_vin(3002))
        res_extended = self._make_reservation(lot_extended, date_expiry=now + timedelta(hours=1))
        res_extended.action_reserve()
        res_extended.date_expiry = now + timedelta(days=5)

        # Active and past due, but the vehicle has already been delivered.
        lot_delivered = self._make_lot(make_vin(3003))
        res_delivered = self._make_reservation(lot_delivered, date_expiry=now + timedelta(hours=1))
        res_delivered.action_reserve()
        res_delivered.date_expiry = now - timedelta(hours=1)
        lot_delivered._i360_set_commercial_state('delivered')

        # Converted reservation past its date: not active, so never touched.
        lot_converted = self._make_lot(make_vin(3004))
        res_converted = self._make_reservation(lot_converted, date_expiry=now + timedelta(hours=1))
        res_converted.action_reserve()
        res_converted._i360_set_state('converted')
        res_converted.date_expiry = now - timedelta(hours=1)

        self.env['industry360.vehicle.reservation']._cron_expire_reservations()

        self.assertEqual(res_expired.state, 'expired')
        self.assertEqual(lot_expired.commercial_state, 'available')
        self.assertEqual(res_extended.state, 'active')
        self.assertEqual(lot_extended.commercial_state, 'reserved')
        self.assertEqual(lot_delivered.commercial_state, 'delivered', 'a delivered vehicle is never released')
        self.assertEqual(res_converted.state, 'converted')
        self.assertEqual(lot_converted.commercial_state, 'reserved')
        self.assertEqual(self.env['account.payment'].search_count([]), payments_before)
        self.assertEqual(self.env['account.move'].search_count([]), moves_before)

    def test_tc_res_04_no_direct_active_create(self):
        """TC-RES-04: a sales user cannot create an active reservation directly (create, default, import, write)."""
        lot = self._make_lot(make_vin(4001))
        model = self.env['industry360.vehicle.reservation'].with_user(self.sales_user)
        with self.assertRaises(UserError):
            model.create({'lot_id': lot.id, 'partner_id': self.customer.id, 'state': 'active'})
        with self.assertRaises(UserError):
            model.with_context(default_state='active').create({
                'lot_id': lot.id, 'partner_id': self.customer.id})
        result = model.load(
            ['lot_id/.id', 'partner_id/.id', 'state'],
            [[str(lot.id), str(self.customer.id), 'active']])
        self.assertFalse(result['ids'], 'import of an active reservation is refused')
        self.assertTrue(result['messages'])
        draft = model.create({'lot_id': lot.id, 'partner_id': self.customer.id})
        with self.assertRaises(UserError):
            draft.write({'state': 'active'})
        self.assertEqual(lot.commercial_state, 'available')
        self.assertFalse(self.env['industry360.vehicle.reservation'].search_count(
            [('lot_id', '=', lot.id), ('state', '=', 'active')]))

    def test_tc_res_05_cancel_requires_reason(self):
        """TC-RES-05: cancelling needs a reason and releases the vehicle."""
        lot = self._make_lot(make_vin(5001))
        reservation = self._make_reservation(lot, user=self.sales_user)
        reservation.action_reserve()
        with self.assertRaises(UserError):
            reservation.action_cancel()
        with self.assertRaises(UserError):
            reservation.action_cancel(reason='   ')
        self.assertEqual(reservation.state, 'active')
        self.assertEqual(lot.commercial_state, 'reserved')
        wizard = self.env['industry360.reservation.cancel.wizard'].with_user(self.sales_user).create({
            'reservation_id': reservation.id, 'reason': 'Customer changed their mind'})
        wizard.action_confirm()
        self.assertEqual(reservation.state, 'cancelled')
        self.assertEqual(reservation.cancel_reason, 'Customer changed their mind')
        self.assertEqual(lot.commercial_state, 'available')

    def test_delivery_marks_vehicle_delivered(self):
        lot = self._make_lot(make_vin(6001))
        self.env['stock.quant']._update_available_quantity(self.vehicle, self.stock_location, 1, lot_id=lot)
        reservation = self._make_reservation(lot)
        reservation.action_reserve()
        picking = self.env['stock.picking'].create({
            'picking_type_id': self.warehouse.out_type_id.id,
            'partner_id': self.customer.id,
            'location_id': self.stock_location.id,
            'location_dest_id': self.env.ref('stock.stock_location_customers').id,
            'move_ids': [(0, 0, {
                'product_id': self.vehicle.id,
                'product_uom_qty': 1,
                'location_id': self.stock_location.id,
                'location_dest_id': self.env.ref('stock.stock_location_customers').id,
            })],
        })
        picking.action_confirm()
        picking.action_assign()
        self.assertEqual(picking.move_ids.move_line_ids.lot_id, lot)
        picking.move_ids.picked = True
        picking.button_validate()
        self.assertEqual(picking.state, 'done')
        self.assertEqual(lot.commercial_state, 'delivered')
        self.assertEqual(reservation.state, 'converted')
