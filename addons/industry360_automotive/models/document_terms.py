from odoo import api, fields, models


class DocumentTerms(models.Model):
    """T-206: the commercial and legal text of the printed forms, edited by the company, not in the code."""
    _name = 'industry360.document.terms'
    _description = 'Terms of the Printed Forms'
    _order = 'code, company_id'

    code = fields.Selection([
        ('quotation', 'Vehicle Quotation'), ('agreement', 'Sales Agreement'), ('deposit', 'Deposit Receipt'),
        ('test_drive', 'Test Drive Form'), ('handover', 'Handover Record')], string='Printed Form', required=True)
    company_id = fields.Many2one('res.company', string='Branch', help='Empty: used by every branch without its own text.')
    body_ar = fields.Html(string='Arabic Text', required=True)
    body_en = fields.Html(string='English Text', required=True)
    active = fields.Boolean(default=True)

    _code_company_unique = models.UniqueIndex(
        '(code, COALESCE(company_id, 0)) WHERE active', 'This form already has its text for this branch.')

    @api.depends('code', 'company_id')
    def _compute_display_name(self):
        labels = dict(self._fields['code']._description_selection(self.env))
        for terms in self:
            terms.display_name = ' - '.join(p for p in (labels.get(terms.code), terms.company_id.name) if p)

    @api.model
    def _i360_text(self, code, company, lang=None):
        """The text of one form for a branch, its company or everyone, in the language of the document."""
        terms = self.sudo().search([('code', '=', code), ('company_id', 'in', [False] + company.parent_ids.ids)])
        terms = terms.sorted(lambda t: len(t.company_id.parent_ids), reverse=True)[:1]
        if not terms:
            return False
        return terms.body_ar if (lang or self.env.lang or '').startswith('ar') else terms.body_en
