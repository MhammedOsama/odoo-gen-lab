from odoo import models, fields


class AccountPaymentRegister(models.TransientModel):
    _inherit = 'account.payment.register'

    employee_id = fields.Many2one(
        'hr.employee',
        string='Employee',
    )

    def _create_payment_vals_from_wizard(self, batch_result):
        vals = super()._create_payment_vals_from_wizard(batch_result)
        vals['employee_id'] = self.employee_id.id
        return vals


class AccountPayment(models.Model):
    _inherit = 'account.payment'

    employee_id = fields.Many2one(
        'hr.employee',
        string='Employee',
        copy=False,
    )