from odoo import models, fields, api, _
from odoo.exceptions import UserError, ValidationError
import re


class ResPartner(models.Model):
    _inherit = "res.partner"

    normalized_name = fields.Char(
        string="Normalized Name",
        compute="_compute_normalized_name",
        store=True,
        index=True,
    )

    def _compute_display_name(self):
        super()._compute_display_name()
        if self.env.context.get("branch_only_name"):
            for p in self:
                p.display_name = p.name or ""

    def _normalize_partner_name(self, name):
        name = (name or "").strip()
        name = re.sub(r"\s+", " ", name)
        name = name.casefold()

        replacements = {
            "أ": "ا",
            "إ": "ا",
            "آ": "ا",
            "ى": "ي",
        }
        for old, new in replacements.items():
            name = name.replace(old, new)

        return name

    @api.depends('name')
    def _compute_normalized_name(self):
        for rec in self:
            rec.normalized_name = rec._normalize_partner_name(rec.name)

    @api.constrains('normalized_name', 'customer_rank', 'supplier_rank', 'is_company')
    def _check_unique_partner_name(self):
        for rec in self:
            if not rec.normalized_name:
                continue

            if not (rec.customer_rank > 0 or rec.supplier_rank > 0 or rec.is_company):
                continue

            duplicated_partner = self.search([
                ('id', '!=', rec.id),
                ('normalized_name', '=', rec.normalized_name),
                '|', '|',
                ('customer_rank', '>', 0),
                ('supplier_rank', '>', 0),
                ('is_company', '=', True),
            ], limit=1)

            if duplicated_partner:
                raise ValidationError(
                    _("A customer or vendor with the same name already exists.")
                )
                
    def copy(self, default=None):
        for rec in self:
            if rec.customer_rank > 0 or rec.supplier_rank > 0 or rec.is_company:
                raise UserError(_("Duplicating customers or vendors is not allowed."))
        return super().copy(default)