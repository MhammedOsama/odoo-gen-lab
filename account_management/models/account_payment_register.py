from odoo import models, fields, api


class AccountPaymentRegister(models.TransientModel):
    _inherit = 'account.payment.register'

    employee_id = fields.Many2one(
        'hr.employee',
        string='Employee',
    )
    analytic_account_id = fields.Many2one(
        'account.analytic.account',
        string='Analytic Account',
    )
    analytic_distribution = fields.Json(
        string='Analytic Distribution',
    )
    analytic_precision = fields.Integer(
        string='Analytic Precision',
        default=2,
    )

    @api.onchange('analytic_account_id')
    def _onchange_analytic_account_id(self):
        for rec in self:
            if rec.analytic_account_id:
                rec.analytic_distribution = {
                    str(rec.analytic_account_id.id): 100.0
                }
            else:
                rec.analytic_distribution = False

    @api.onchange('analytic_distribution')
    def _onchange_analytic_distribution(self):
        for rec in self:
            distribution = rec.analytic_distribution or {}
            if distribution and len(distribution) == 1:
                rec.analytic_account_id = int(list(distribution.keys())[0])
            else:
                rec.analytic_account_id = False

    def _create_payment_vals_from_wizard(self, batch_result):
        vals = super()._create_payment_vals_from_wizard(batch_result)
        vals.update({
            'employee_id': self.employee_id.id,
            'analytic_account_id': self.analytic_account_id.id,
            'analytic_distribution': self.analytic_distribution or False,
        })
        return vals


class AccountPayment(models.Model):
    _inherit = 'account.payment'

    employee_id = fields.Many2one(
        'hr.employee',
        string='Employee',
        copy=False,
    )
    analytic_account_id = fields.Many2one(
        'account.analytic.account',
        string='Analytic Account',
        copy=False,
    )
    analytic_distribution = fields.Json(
        string='Analytic Distribution',
        copy=False,
    )
    analytic_precision = fields.Integer(
        string='Analytic Precision',
        default=2,
    )

    @api.onchange('analytic_account_id')
    def _onchange_analytic_account_id(self):
        for rec in self:
            if rec.analytic_account_id:
                rec.analytic_distribution = {
                    str(rec.analytic_account_id.id): 100.0
                }
            else:
                rec.analytic_distribution = False

    @api.onchange('analytic_distribution')
    def _onchange_analytic_distribution(self):
        for rec in self:
            distribution = rec.analytic_distribution or {}
            if distribution and len(distribution) == 1:
                rec.analytic_account_id = int(list(distribution.keys())[0])
            else:
                rec.analytic_account_id = False

    @api.model_create_multi
    def create(self, vals_list):
        for vals in vals_list:
            if vals.get('analytic_account_id') and not vals.get('analytic_distribution'):
                vals['analytic_distribution'] = {
                    str(vals['analytic_account_id']): 100.0
                }
            elif vals.get('analytic_distribution') and not vals.get('analytic_account_id'):
                distribution = vals.get('analytic_distribution') or {}
                if distribution and len(distribution) == 1:
                    vals['analytic_account_id'] = int(list(distribution.keys())[0])
        return super().create(vals_list)

    def write(self, vals):
        res = super().write(vals)

        for rec in self:
            if 'analytic_account_id' in vals:
                distribution = False
                if rec.analytic_account_id:
                    distribution = {
                        str(rec.analytic_account_id.id): 100.0
                    }

                if rec.analytic_distribution != distribution:
                    super(AccountPayment, rec).write({
                        'analytic_distribution': distribution
                    })

            elif 'analytic_distribution' in vals:
                distribution = rec.analytic_distribution or {}
                analytic_id = False
                if distribution and len(distribution) == 1:
                    analytic_id = int(list(distribution.keys())[0])

                if rec.analytic_account_id.id != analytic_id:
                    super(AccountPayment, rec).write({
                        'analytic_account_id': analytic_id
                    })

        return res