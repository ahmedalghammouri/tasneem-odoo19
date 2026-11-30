import re

from odoo import models

BODY_DIR = re.compile(r'(<body\b[^>]*\bdir=")(rtl|ltr)(")')
DOC_DIR = re.compile(r'<div\b[^>]*\bclass="[^"]*\bi360_doc\b[^"]*"[^>]*\bdir="(rtl|ltr)"')


class IrActionsReport(models.Model):
    _inherit = 'ir.actions.report'

    def _prepare_html(self, html, report_model=False):
        """PDF only: Odoo renders the page body, header and footer of a PDF in the direction of the
        user's language. For our printouts (pages marked .i360_doc with the document language's
        direction) the PDF pages, header and footer take the direction of each document instead.
        No core template is overridden."""
        bodies, res_ids, header, footer, args = super()._prepare_html(html, report_model=report_model)
        if not (self.report_name or '').startswith('industry360_') or not bodies:
            return bodies, res_ids, header, footer, args

        def set_dir(part, direction):
            return BODY_DIR.sub(lambda m: m.group(1) + direction + m.group(3), str(part), count=1)

        directions = []
        for i, body in enumerate(bodies):
            match = DOC_DIR.search(str(body))
            if match:
                directions.append(match.group(1))
                bodies[i] = set_dir(body, match.group(1))
        if directions and len(set(directions)) == 1:
            # One header/footer document serves every page: only when all documents agree.
            header, footer = set_dir(header, directions[0]), set_dir(footer, directions[0])
        return bodies, res_ids, header, footer, args
