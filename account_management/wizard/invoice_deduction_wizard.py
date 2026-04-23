from odoo import models, fields, api, _
from odoo.exceptions import UserError, ValidationError

class InvoiceDeductionWizard(models.TransientModel):
    _name = 'invoice.deduction.wizard'

    percentage = fields.Float("Deduction %", required=True)

    def action_apply(self):
        active_ids = self.env.context.get('active_ids')
        invoices = self.env['account.move'].browse(active_ids)

        for inv in invoices:
            total = inv.amount_total
            deduction_amount = total * (self.percentage / 100)

            # إضافة line بالسالب
            self.env['account.move.line'].create({
                'move_id': inv.id,
                'name': 'Deduction',
                'quantity': 1,
                'price_unit': -deduction_amount,
                'account_id': inv.invoice_line_ids[0].account_id.id,
            })