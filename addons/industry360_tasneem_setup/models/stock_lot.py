from odoo import api, models


class CrmStage(models.Model):
    _inherit = 'crm.stage'

    @api.model
    def _i360_set_arabic_stage_names(self):
        """The dealership pipeline renames CRM's own stages (records of the crm module), so their
        Arabic names come from crm's translation of the old English names. Set the Arabic names
        of the renamed stages explicitly when Arabic is active."""
        if not self.env['res.lang']._lang_get('ar_001'):
            return True
        names = {
            'crm.stage_lead1': 'عميل محتمل',
            'crm.stage_lead2': 'مؤهل',
            'crm.stage_lead3': 'عرض سعر',
            'crm.stage_lead4': 'تم الفوز',
        }
        for xmlid, name in names.items():
            stage = self.env.ref(xmlid, raise_if_not_found=False)
            if stage:
                stage.with_context(lang='ar_001').name = name
        return True


class ProductTemplate(models.Model):
    _inherit = 'product.template'

    @api.model
    def _i360_assign_default_taxes(self):
        """Give vehicle products without taxes the default sales/purchase taxes that the
        chart of accounts set on the company (res.company.account_sale_tax_id /
        account_purchase_tax_id). No rate is invented here; products that already have
        taxes are left alone. Idempotent: safe to run after every chart load or upgrade."""
        company = self.env.ref('base.main_company')
        sale_tax, purchase_tax = company.account_sale_tax_id, company.account_purchase_tax_id
        vehicles = self.sudo().with_context(active_test=False).search([('is_vehicle', '=', True)])
        for template in vehicles.with_company(company):
            vals = {}
            if sale_tax and not template.taxes_id:
                vals['taxes_id'] = [(6, 0, sale_tax.ids)]
            if purchase_tax and not template.supplier_taxes_id:
                vals['supplier_taxes_id'] = [(6, 0, purchase_tax.ids)]
            if vals:
                template.write(vals)
        return True


class StockLot(models.Model):
    _inherit = 'stock.lot'

    @api.model_create_multi
    def create(self, vals_list):
        # A vehicle moves between branches (separate companies), and Odoo's company check
        # only accepts a lot of the same company or without company. VINs are unique across
        # all companies anyway, so vehicle lots are created without a company. This also lets
        # the inter-company receipt keep the same lot (sale_purchase_stock_inter_company_rules).
        products = self.env['product.product']
        for vals in vals_list:
            product_id = vals.get('product_id', self.env.context.get('default_product_id'))
            if product_id and products.browse(product_id).is_vehicle:
                vals['company_id'] = False
        lots = super().create(vals_list)
        lots.filtered(lambda l: l.is_vehicle and l.company_id).write({'company_id': False})
        return lots
