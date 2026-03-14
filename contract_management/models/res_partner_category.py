from odoo import models, fields, api, _
from odoo.exceptions import UserError, ValidationError
import re


class ResPartnerCategory(models.Model):
    _inherit = "res.partner.category"

    category_type = fields.Selection([('internal_vendor', 'مورد محلي'), ('external_vendor', 'مورد خارجي'), ('other', 'أخرى')], default='other', required=1)