from odoo import _, api, fields, models


class VehicleDashboard(models.AbstractModel):
    """T-316: maintenance orders, their invoices and the mirrored parts, all as received from the DMS."""
    _inherit = 'industry360.vehicle.dashboard'

    @api.model
    def _i360_sections(self):
        return super()._i360_sections() + [('dms', _('Maintenance and Parts'))]

    @api.model
    def _i360_section_dms(self, ctx):
        Order, Part = self.env['industry360.dms.order'], self.env['industry360.dms.part.stock']
        ids = ctx['companies'].ids
        base = [('company_id', 'in', ids)]
        opened = base + [('date_open', '>=', ctx['utc_from']), ('date_open', '<', ctx['utc_to'])]
        running = base + [('stage', 'in', ('open', 'progress'))]
        closed = base + [('stage', '=', 'closed'), ('date_close', '>=', ctx['utc_from']), ('date_close', '<', ctx['utc_to'])]
        missing = base + [('invoice_missing', '=', True)]
        missing_count = Order.search_count(missing)
        tiles = [
            self._i360_tile('running', _('Orders in the workshop'), Order.search_count(running), Order._name, running,
                            icon='fa-wrench'),
            self._i360_tile('opened', _('Opened in the period'), Order.search_count(opened), Order._name, opened,
                            icon='fa-sign-in'),
            self._i360_tile('closed', _('Closed in the period'), Order.search_count(closed), Order._name, closed,
                            icon='fa-check'),
            self._i360_tile('missing', _('Closed orders without an invoice'), missing_count, Order._name, missing,
                            icon='fa-exclamation-triangle', alert=missing_count)]
        tables = []

        stages = dict(Order._fields['stage']._description_selection(self.env))
        pay_types = dict(Order._fields['pay_type']._description_selection(self.env))
        counts = {(stage, pay): count for stage, pay, count in Order._read_group(opened, ['stage', 'pay_type'], ['__count'])}
        rows = []
        for stage, label in stages.items():
            values = [counts.get((stage, pay), 0) for pay in pay_types]
            if sum(values):
                rows.append((label, values + [sum(values)], sum(values), opened + [('stage', '=', stage)]))
        tables.append(self._i360_table('orders', _('Orders of the period by status and payer'),
                                       list(pay_types.values()) + [_('Total')], rows, Order._name))

        Move = self.env['account.move']
        if Move.has_access('read'):
            invoices = [('i360_dms_invoice_no', '!=', False), ('state', '=', 'posted'), ('company_id', 'in', ids)]
            period = invoices + [('invoice_date', '>=', fields.Date.to_string(ctx['from'])),
                                 ('invoice_date', '<=', fields.Date.to_string(ctx['to']))]
            measures = ['amount_untaxed_signed:sum', 'amount_total_signed:sum', 'amount_residual_signed:sum', '__count']
            untaxed, total, residual, count = Move._read_group(period, [], measures)[0]
            tiles.append(self._i360_tile('invoiced', _('Maintenance and parts sales before VAT'),
                                         self._i360_money(untaxed), Move._name, period,
                                         _('%s documents, credit notes deducted', count), 'fa-money'))
            tiles.append(self._i360_tile('collected', _('Collected from them'),
                                         self._i360_money((total or 0) - (residual or 0)), Move._name, period,
                                         self._i360_pct((total or 0) - (residual or 0), total), 'fa-check-circle'))
            open_domain = invoices + [('payment_state', 'in', ('not_paid', 'partial'))]
            tiles.append(self._i360_tile('open', _('Still to collect'), self._i360_money(
                Move._read_group(open_domain, [], ['amount_residual_signed:sum'])[0][0]), Move._name, open_domain,
                _('All periods'), 'fa-hourglass-half'))
            tables.append(self._i360_table(
                'branch', _('Invoices by branch'), [_('Documents'), _('Before VAT'), _('Still to collect')],
                [(company.display_name, [number, self._i360_money(value), self._i360_money(left)], value,
                  period + [('company_id', '=', company.id)])
                 for company, value, _total, left, number in Move._read_group(period, ['company_id'], measures)],
                Move._name))

        tables.append(self._i360_table('parts', _('Parts balance from the DMS'), [_('Parts'), _('Out of stock')], [
            (warehouse.display_name, [
                count, Part.search_count(base + [('warehouse_id', '=', warehouse.id), ('dms_quantity', '<=', 0)])],
             count, base + [('warehouse_id', '=', warehouse.id)])
            for warehouse, count in Part._read_group(base, ['warehouse_id'], ['__count'])], Part._name))
        Message = self.env['industry360.dms.message']
        if Message.has_access('read'):
            # A message with an unknown branch has none: it must not disappear from the monitor.
            open_messages = [('company_id', 'in', ids + ([False] if ctx['all'] else [])),
                             ('state', 'in', ('retry', 'held', 'failed'))]
            number = Message.search_count(open_messages)
            tiles.append(self._i360_tile('messages', _('Messages that need attention'), number, Message._name,
                                         open_messages, icon='fa-plug', alert=number))
            received = [open_messages[0], ('create_date', '>=', ctx['utc_from']), ('create_date', '<', ctx['utc_to'])]
            types = dict(Message._fields['message_type']._description_selection(self.env))
            done = dict(Message._read_group(received + [('state', 'in', ('done', 'superseded', 'ignored'))],
                                            ['message_type'], ['__count']))
            late = dict(Message._read_group(received + [('state', 'in', ('retry', 'held', 'failed'))],
                                            ['message_type'], ['__count']))
            tables.append(self._i360_table(
                'messages', _('Messages of the period'), [_('Received'), _('Processed'), _('Need attention')],
                [(types[kind], [count, done.get(kind, 0), late.get(kind, 0)], count,
                  received + [('message_type', '=', kind)])
                 for kind, count in Message._read_group(received, ['message_type'], ['__count'])], Message._name))
        return {'tiles': tiles, 'tables': tables}
