from odoo import models, fields, api, _
from odoo.exceptions import UserError, ValidationError
import re


class ResPartner(models.Model):
    _inherit = "res.partner"

    def _compute_display_name(self):
        super()._compute_display_name()
        if self.env.context.get("branch_only_name"):
            for p in self:
                p.display_name = p.name or ""

    @api.constrains('name')
    def _check_partner_name(self):
        for rec in self:
            if rec.name:
                duplications = self.search([
                    ('name', '=', rec.name),
                    ('id', '!=', rec.id)
                ])
                if duplications:
                    raise ValidationError(
                        _("A partner with the same name already exists. Please use a different name."))

    def copy(self, default=None):
        for rec in self:
            raise UserError(_("Duplicating customers or vendors is not allowed."))
        return super().copy(default)