from odoo import models, fields

class ResConfigSettings(models.TransientModel):
    _inherit = 'res.config.settings'

    army_payable_account_id = fields.Many2one(
        'account.account',
        string="حساب الدائن",
        config_parameter='stock_product_edits.army_payable_account_id'
    )

    army_receivable_account_id = fields.Many2one(
        'account.account',
        string="حساب المدين",
        config_parameter='stock_product_edits.army_receivable_account_id'
    )