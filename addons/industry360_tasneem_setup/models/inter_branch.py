"""Inter-branch vehicle transfers at cost (decision E-01, option A: branches are child companies).

Odoo Enterprise inter-company rules do the work (sources read in
enterprise/sale_purchase_inter_company_rules, sale_purchase_stock_inter_company_rules and
account_inter_company_rules, 19.0):
- confirming a sale order to the other branch creates that branch's purchase order and receipt;
- validating the delivery copies the VIN to the receipt (lots without company keep the same lot);
- posting the invoice creates the other branch's vendor bill.
Here we only: price the sale at the VIN's current cost, keep it off VAT through the
'Inter-Branch' fiscal position (one taxable person, FR-05), and post it in the inter-branch journals.
"""
from odoo import _, fields, models
from odoo.exceptions import UserError


class AccountJournal(models.Model):
    _inherit = 'account.journal'

    i360_inter_branch = fields.Boolean(
        string='Inter-Branch Journal',
        help='Used only for transfers between branches; never sent to ZATCA.')

    def _i360_ensure_no_einvoicing(self):
        """Inter-branch journals are never sent to ZATCA. account_edi computes e-invoicing formats
        for sales journals (and may add them when l10n_sa_edi is installed after the journal was
        created), so they are removed again before any inter-branch document is posted."""
        journals = self.filtered('i360_inter_branch')
        if 'edi_format_ids' in self._fields:
            journals.filtered('edi_format_ids').sudo().write({'edi_format_ids': [(5, 0, 0)]})


class SaleOrder(models.Model):
    _inherit = 'sale.order'

    def _prepare_invoice(self):
        vals = super()._prepare_invoice()
        if self.i360_internal_transfer:
            journal = self.env['account.journal'].search([
                ('company_id', '=', self.company_id.id), ('type', '=', 'sale'),
                ('i360_inter_branch', '=', True)], limit=1)
            if journal:
                vals['journal_id'] = journal.id
        return vals


class AccountMove(models.Model):
    _inherit = 'account.move'

    def button_draft(self):
        """Odoo makes a new vendor bill in the other branch each time an inter-branch invoice is posted."""
        invoices = self.filtered(lambda m: m.journal_id.i360_inter_branch and m.is_sale_document())
        if invoices and 'auto_invoice_id' in self._fields:
            bill = self.env['account.move'].sudo().search([
                ('auto_invoice_id', 'in', invoices.ids), ('state', '!=', 'cancel')], limit=1)
            if bill:
                raise UserError(_(
                    'Branch %(branch)s already has bill %(bill)s from this invoice. Cancel that bill first, otherwise '
                    'posting again creates a second one.', branch=bill.company_id.name, bill=bill.display_name))
        return super().button_draft()


class StockLot(models.Model):
    _inherit = 'stock.lot'

    def action_i360_transfer_to_branch(self, dest_company):
        """Move this vehicle to another branch company at its current cost.

        Creates and confirms the inter-branch sale order in the sending branch (which creates
        the receiving branch's purchase order and receipt), validates the sending branch's
        delivery and posts its inter-branch invoice (which creates the vendor bill).
        The vehicle is then 'incoming' (in transit) until the receiving branch validates
        its receipt.

        :return: (sale order, delivery picking, receipt picking of the receiving branch)
        """
        self.ensure_one()
        lot = self
        quant = lot.quant_ids.filtered(lambda q: q.quantity > 0 and q.location_id.usage == 'internal')[:1]
        if not quant:
            raise UserError(_('Vehicle %s is not in stock.', lot.name))
        source_company = quant.company_id
        warehouse = quant.location_id.warehouse_id
        if dest_company == source_company:
            raise UserError(_('Choose another branch.'))
        if lot.commercial_state != 'available':
            raise UserError(_('Only an available vehicle can be transferred (status: %s).', lot.commercial_state))
        cost = lot.with_company(source_company).standard_price
        env = self.env(context=dict(self.env.context, allowed_company_ids=(source_company | dest_company
                                                                           | source_company.root_id).ids))
        order = env['sale.order'].with_company(source_company).create({
            'partner_id': dest_company.partner_id.id,
            'company_id': source_company.id,
            'warehouse_id': warehouse.id,
            'i360_internal_transfer': True,
            'client_order_ref': False,
            'order_line': [(0, 0, {
                'product_id': lot.product_id.id, 'product_uom_qty': 1, 'price_unit': cost,
            })],
        })
        order.order_line.price_unit = cost  # keep the cost even if a pricelist recomputed it
        env['industry360.reserve.vin.wizard'].with_company(source_company).create(
            {'sale_line_id': order.order_line.id, 'lot_id': lot.id}).action_confirm()
        order.action_confirm()

        delivery = order.picking_ids
        delivery.action_assign()
        move = delivery.move_ids
        move.move_line_ids.unlink()
        env['stock.move.line'].create({
            'move_id': move.id, 'picking_id': delivery.id, 'product_id': lot.product_id.id,
            'product_uom_id': move.product_uom.id, 'location_id': quant.location_id.id,
            'location_dest_id': move.location_dest_id.id, 'lot_id': lot.id, 'quantity': 1})
        move.picked = True
        delivery.with_context(skip_sms=True).button_validate()

        invoice = order._create_invoices()
        (invoice.journal_id | dest_company.intercompany_purchase_journal_id)._i360_ensure_no_einvoicing()
        invoice.action_post()

        purchase = env['purchase.order'].sudo().search(
            [('auto_sale_order_id', '=', order.id), ('company_id', '=', dest_company.id)], limit=1)
        receipt = purchase.picking_ids.filtered(lambda p: p.state not in ('done', 'cancel'))
        return order, delivery, receipt
