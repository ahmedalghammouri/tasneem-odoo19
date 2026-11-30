from odoo import _, fields, models

AGING_BUCKETS = [(30, '0-30'), (60, '31-60'), (90, '61-90'), (180, '91-180'), (None, '180+')]


class SaleOrder(models.Model):
    _inherit = 'sale.order'

    def _i360_reservation_expiry(self):
        self.ensure_one()
        active = self.i360_reservation_ids.filtered(lambda r: r.state == 'active')
        return min(active.mapped('date_expiry')) if active else False

    def _i360_financing(self):
        self.ensure_one()
        return self.i360_financing_ids.filtered(lambda f: f.state != 'rejected')[:1]


class SaleOrderLine(models.Model):
    _inherit = 'sale.order.line'

    def _i360_spec(self, lang=None):
        """Variant attributes (model year, trim, colour) as 'Attribute: value' pairs, in `lang`."""
        self.ensure_one()
        product = self.product_id.with_context(lang=lang) if lang else self.product_id
        return [(ptav.attribute_id.name, ptav.name)
                for ptav in product.product_template_attribute_value_ids]

    def _prepare_invoice_line(self, **optional_values):
        # The VIN goes into the invoice line description; the Saudi invoice layout is untouched.
        vals = super()._prepare_invoice_line(**optional_values)
        vins = self.i360_reservation_ids.filtered(lambda r: r.state in ('active', 'converted')).lot_id
        if self.product_id.is_vehicle and vins:
            vals['name'] = '%s\n%s' % (vals.get('name') or self.name, _('VIN: %s', ', '.join(vins.mapped('name'))))
        return vals


class StockLot(models.Model):
    _inherit = 'stock.lot'

    def _i360_stock_quant(self):
        self.ensure_one()
        return self.sudo().quant_ids.filtered(
            lambda q: q.quantity > 0 and q.location_id.usage in ('internal', 'transit'))[:1]

    def _i360_age_days(self, today=None):
        self.ensure_one()
        if not self.receipt_date:
            return 0
        today = today or fields.Date.context_today(self)
        return (today - fields.Date.to_date(self.receipt_date)).days

    def _i360_age_bucket(self, today=None):
        days = self._i360_age_days(today)
        for limit, label in AGING_BUCKETS:
            if limit is None or days <= limit:
                return label

    def _i360_cost(self):
        self.ensure_one()
        company = self._i360_stock_quant().company_id or self.env.company
        return self.with_company(company).standard_price
