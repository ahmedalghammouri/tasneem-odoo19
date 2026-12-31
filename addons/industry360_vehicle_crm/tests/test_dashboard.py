from datetime import timedelta

from freezegun import freeze_time

from odoo import Command, fields
from odoo.exceptions import AccessError, UserError, ValidationError
from odoo.tests import new_test_user, tagged

from .test_crm import CrmCase


@tagged('post_install', '-at_install', 'industry360')
class TestDashboard(CrmCase):
    """T-213 escalation and T-314 dashboards. Synthetic data only."""

    def _lead(self, **vals):
        return self.env['crm.lead'].create(dict({
            'name': 'Synthetic lead', 'partner_id': self.customer.id, 'type': 'opportunity',
            'user_id': self.seller.id, 'i360_branch_id': self.company.id}, **vals))

    def _follow_up(self, record, days):
        return record.activity_schedule('mail.mail_activity_data_todo', user_id=self.seller.id, summary='Call back',
                                        date_deadline=fields.Date.today() + timedelta(days=days))

    def _escalations(self, record):
        return record.activity_ids.filtered('i360_is_escalation')

    def _board(self, section='sales', user=None, **kw):
        kw.setdefault('company_id', self.company.id)
        return self.env['industry360.vehicle.dashboard'].with_user(user or self.manager).with_company(
            self.company).get_dashboard(section, **kw)

    def _tile(self, board, key):
        return next(t for t in board['tiles'] if t['key'] == key)

    def _table(self, board, key):
        return next(t for t in board['tables'] if t['key'] == key)

    # -- T-213 ---------------------------------------------------------------------------------
    def test_escalate_overdue_once(self):
        """An overdue follow-up reaches the branch manager once; the salesperson keeps the original."""
        self.company.i360_escalation_days = 2
        manager = self.env['stock.lot']._i360_branch_manager(self.company)
        late, recent, closed = self._lead(), self._lead(), self._lead()
        original = self._follow_up(late, -2)
        self._follow_up(recent, -1)
        self._follow_up(closed, -5)
        closed.action_set_lost()
        Activity = self.env['mail.activity']
        Activity._cron_i360_escalate_overdue()
        self.assertEqual(self._escalations(late).user_id, manager)
        self.assertIn(self.seller.name, self._escalations(late).note)
        self.assertTrue(original.exists().active and original.i360_escalated_on)
        self.assertFalse(self._escalations(recent), 'not late enough yet')
        self.assertFalse(self._escalations(closed), 'a lost lead is not escalated')
        self._escalations(late).date_deadline = fields.Date.today() - timedelta(days=9)
        Activity._cron_i360_escalate_overdue()
        self.assertEqual(len(self._escalations(late)), 1, 'one escalation, and the escalation is not escalated')

    def test_escalate_off(self):
        self.company.i360_escalation_days = 0
        lead = self._lead()
        self._follow_up(lead, -10)
        self.env['mail.activity']._cron_i360_escalate_overdue()
        self.assertFalse(self._escalations(lead))

    def test_escalate_quotation(self):
        """Vehicle quotations are followed too; a confirmed deal is not."""
        self.company.i360_escalation_days = 1
        order = self.env['sale.order'].create({
            'partner_id': self.customer.id, 'warehouse_id': self.warehouse.id,
            'order_line': [Command.create({'product_id': self.vehicle.id, 'product_uom_qty': 1})]})
        self._follow_up(order, -3)
        self.env['mail.activity']._cron_i360_escalate_overdue()
        self.assertTrue(self._escalations(order))

    # -- response time ------------------------------------------------------------------------------
    def test_first_response(self):
        """A note or a customer message is not a response; a message to the customer or a done follow-up is."""
        lead = self._lead()
        lead.with_user(self.seller).message_post(body='Internal note', subtype_xmlid='mail.mt_note')
        lead.message_post(body='Customer', message_type='comment', subtype_xmlid='mail.mt_comment',
                          author_id=self.customer.id)
        self.assertFalse(lead.i360_first_response)
        lead.with_user(self.seller).message_post(body='Hello', message_type='comment', subtype_xmlid='mail.mt_comment')
        self.assertTrue(lead.i360_first_response)
        first = lead.i360_first_response
        called = self._lead()
        self._follow_up(called, 0).with_user(self.seller).action_feedback('Called')
        self.assertTrue(called.i360_first_response)
        lead._i360_mark_response()
        self.assertEqual(lead.i360_first_response, first)

    # -- T-314 -----------------------------------------------------------------------------------------
    def _sell(self, price=100000.0, user=None, invoice=True, invoice_date=False):
        lot = self._lot()
        order = self.env['sale.order'].create({
            'partner_id': self.customer.id, 'warehouse_id': self.warehouse.id, 'user_id': (user or self.seller).id,
            'order_line': [Command.create({'product_id': self.vehicle.id, 'product_uom_qty': 1, 'price_unit': price,
                                           'tax_ids': [Command.clear()]})]})
        self.env['industry360.reserve.vin.wizard'].create(
            {'sale_line_id': order.order_line.id, 'lot_id': lot.id}).action_confirm()
        order.action_confirm()
        if invoice:
            move = order._create_invoices()
            move.invoice_date = invoice_date or fields.Date.today()
            move.action_post()
        return order, lot

    def test_sales_dashboard(self):
        """Every tile and row counts exactly the records of its own domain; the target is measured."""
        before = int(self._tile(self._board(), 'units')['value'])
        month = fields.Date.today().replace(day=1)
        Target = self.env['industry360.sales.target'].with_user(self.manager)
        Target.create({'company_id': self.company.id, 'month': fields.Date.today(), 'user_id': self.seller.id,
                       'target_units': 4, 'target_amount': 400000.0})
        self._sell()
        self._sell()
        self._sell(invoice=False)
        old, _lot = self._sell(invoice_date=fields.Date.today() - timedelta(days=400))
        returned, _lot = self._sell()
        self.assertTrue(returned.i360_sold_date)
        self.env['account.move.reversal'].with_context(
            active_model='account.move', active_ids=returned.invoice_ids.ids).create({
                'journal_id': returned.invoice_ids.journal_id.id}).refund_moves()
        returned.invoice_ids.filtered(lambda m: m.state == 'draft').action_post()
        self.assertFalse(returned.i360_sold_date, 'a fully credited sale is not a sale')
        self.env.flush_all()
        board = self._board()
        tile = self._tile(board, 'units')
        self.assertEqual(int(tile['value']), before + 2, 'only the sales invoiced in the period count')
        self.assertEqual(self.env['sale.order'].with_user(self.manager).search_count(tile['domain']), before + 2)
        self.assertIn('4', tile['note'])
        row = next(r for r in self._table(board, 'user')['rows'] if r['label'] == self.seller.display_name)
        self.assertEqual(row['values'][:2], ['2', '4'])
        self.assertEqual(self._table(board, 'branch')['rows'][0]['values'][1], '4',
                         'without a branch target: the sum of the salespeople')
        Target.create({'company_id': self.company.id, 'month': month, 'target_units': 10})
        self.assertEqual(self._table(self._board(), 'branch')['rows'][0]['values'][1], '10')
        Target.create({'company_id': self.company.id, 'month': month, 'user_id': self.manager.id, 'target_units': 2})
        idle = next(r for r in self._table(self._board(), 'user')['rows'] if r['label'] == self.manager.display_name)
        self.assertEqual(idle['values'][:2], ['0', '2'], 'a target without a sale is shown')
        self.assertTrue(self._table(board, 'profit') is not None)

    def test_overview_and_payload(self):
        """The Overview comes first; every figure, row and month opens exactly what it counts."""
        self._sell()
        self._sell(price=50000.0, invoice_date=fields.Date.today().replace(day=1) - timedelta(days=1))
        self._lead()
        self.env.flush_all()
        first = self._board(None)
        self.assertEqual(first['section'], 'overview')
        self.assertEqual(first['sections'][0]['key'], 'overview')
        for section in ('overview', 'sales', 'crm', 'stock'):
            board = self._board(section)
            self.assertTrue([t for t in board['tiles'] if t['kind'] == 'kpi'], section)
            for tile in board['tiles']:
                found = self.env[tile['model']].with_user(self.manager).search_count(tile['domain'])
                if str(tile['value']).isdigit() and tile['key'] not in ('units', 'coming'):
                    self.assertEqual(int(tile['value']), found, tile['key'])
            for table in board['tables']:
                self.assertIn(table['view'], ('bars', 'steps', 'funnel', 'share', 'table'))
                for row in table['rows']:
                    self.env[table['model']].with_user(self.manager).search_count(row['domain'])
            for chart in board['charts']:
                self.assertEqual({len(chart['labels']), len(chart['domains'])}, {12})
                for series in chart['series']:
                    self.assertEqual(len(series['values']), 12)
        chart = self._board('sales')['charts'][0]
        for index in (10, 11):
            orders = self.env['sale.order'].with_user(self.manager).search(chart['domains'][index])
            self.assertAlmostEqual(sum(orders.mapped('amount_untaxed')), chart['series'][0]['values'][index], 2)
        self.assertGreaterEqual(chart['series'][0]['values'][10], 50000)
        amount = self._tile(self._board('sales', period='last_month'), 'amount')
        self.assertEqual(amount['number'] + ' ' + amount['unit'], amount['value'])
        self.assertIn('change', amount)

    def test_previous_period(self):
        """A running month is compared with the same days of the month before; a finished one with all of it."""
        Dashboard = self.env['industry360.vehicle.dashboard']
        with freeze_time('2026-03-31 09:00:00'):
            before = Dashboard._i360_before(Dashboard._i360_range({}, *Dashboard._i360_period('month')))
            self.assertEqual((str(before['from']), str(before['to'])), ('2026-02-01', '2026-02-28'))
        with freeze_time('2026-03-10 09:00:00'):
            before = Dashboard._i360_before(Dashboard._i360_range({}, *Dashboard._i360_period('month')))
            self.assertEqual((str(before['from']), str(before['to'])), ('2026-02-01', '2026-02-10'))
            before = Dashboard._i360_before(Dashboard._i360_range({}, *Dashboard._i360_period('last_month')))
            self.assertEqual((str(before['from']), str(before['to'])), ('2026-01-01', '2026-01-31'))
            before = Dashboard._i360_before(Dashboard._i360_range(
                {}, *Dashboard._i360_period('custom', '2026-02-10', '2026-02-19')))
            self.assertEqual((str(before['from']), str(before['to'])), ('2026-01-31', '2026-02-09'))
        good = Dashboard._i360_tile('x', 'x', 5, now=5, before=10, lower_is_better=True)
        self.assertEqual((good['change']['pct'], good['change']['good']), (-50, True))
        self.assertIsNone(Dashboard._i360_tile('x', 'x', 5, now=5, before=0)['change']['pct'])

    def test_dashboard_rights(self):
        """A salesperson sees no profit and no cost, and cannot set targets."""
        for section in ('sales', 'crm', 'stock'):
            board = self._board(section, user=self.seller)
            keys = [t['key'] for t in board['tiles'] + board['tables']]
            self.assertNotIn('profit', keys)
            self.assertFalse(board['is_manager'])
        with self.assertRaises(AccessError):
            self.env['industry360.sales.target'].with_user(self.seller).create({'target_units': 1})
        with self.assertRaises(ValidationError):
            self.env['industry360.sales.target'].create({'target_units': -1, 'month': '2020-01-01'})

    def test_crm_dashboard(self):
        """Funnel, overdue follow-ups, lost reasons and open leads by age."""
        def figures():
            board = self._board('crm')
            return board, {t['key']: t['value'] for t in board['tiles']}, \
                {r['label']: int(r['values'][0]) for r in self._table(board, 'funnel')['rows']}
        _board, tiles0, funnel0 = figures()
        reason = self.env['crm.lost.reason'].create({'name': 'Synthetic price reason'})
        late, lost, buyer = self._lead(), self._lead(), self._lead()
        self._follow_up(late, -3)
        lost.action_set_lost(lost_reason_id=reason.id)
        order, _lot = self._sell()
        order.opportunity_id = buyer
        self.env.flush_all()
        board, tiles, funnel = figures()
        self.assertEqual(tiles['created'], tiles0['created'] + 3, 'lost leads are counted')
        self.assertEqual(tiles['overdue'], tiles0['overdue'] + 1)
        self.assertEqual(funnel['Sale'], funnel0['Sale'] + 1)
        self.assertEqual([r['values'] for r in self._table(board, 'lost')['rows'] if r['label'] == reason.name], [['1']])
        ages = self._table(board, 'ages')['rows']
        self.assertEqual(sum(int(r['values'][0]) for r in ages), tiles['pipeline'], 'every open lead has one age')
        for item in board['tiles']:
            self.env[item['model']].with_user(self.manager).search_count(item['domain'])

    def test_stock_dashboard(self):
        """The branch table adds up to the vehicles in stock."""
        self._lot()
        self.env.flush_all()
        board = self._board('stock')
        total = sum(int(r['values'][-1]) for r in self._table(board, 'branch')['rows'])
        self.assertEqual(total, self._tile(board, 'in_stock')['value'])
        self.assertTrue(total)

    def test_periods(self):
        Dashboard = self.env['industry360.vehicle.dashboard']
        with self.assertRaises(UserError):
            Dashboard.get_dashboard('sales', 'custom', date_from='2026-05-02', date_to='2026-05-01')
        with self.assertRaises(UserError):
            Dashboard.get_dashboard('unknown')
        start, end = Dashboard._i360_period('last_month')
        self.assertEqual((start.day, (end + timedelta(days=1)).day), (1, 1))
        start, end = Dashboard._i360_period('quarter')
        self.assertIn(start.month, (1, 4, 7, 10))
        self.assertTrue(start <= fields.Date.today() <= end)
        other = new_test_user(self.env, login='i360_dash_other', groups='base.group_user')
        with self.assertRaises(AccessError):
            Dashboard.with_user(other).get_dashboard('stock')
