from odoo import models, fields

class ResConfigSettings(models.TransientModel):
    _inherit = 'res.config.settings'

    guarantee_account_id = fields.Many2one(
        'account.account',
        string="حساب خطاب الضمان",
        config_parameter='bank_guarantee.guarantee_account_id'
    )

    guarantee_coverage_account_id = fields.Many2one(
        'account.account',
        string="حساب تغطية خطابات الضمان",
        config_parameter='bank_guarantee.guarantee_coverage_account_id'
    )