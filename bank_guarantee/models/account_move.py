from odoo import models, fields, api, _
from odoo.exceptions import UserError, ValidationError


class AccountMove(models.Model):
    _inherit = 'account.move'

    bank_guarantee_id = fields.Many2one('bank.guarantee', string="خطاب الضمان")