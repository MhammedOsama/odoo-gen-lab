from odoo import models, api

class ResPartner(models.Model):
    _inherit = "res.partner"

    def _compute_display_name(self):
        super()._compute_display_name()
        if self.env.context.get("branch_only_name"):
            for p in self:
                p.display_name = p.name or ""