from odoo import models, fields

class ResUsers(models.Model):
    _inherit = "res.users"

    can_edit_contract_after_run = fields.Boolean(string="Can edit contracts after Run")