from odoo import models, fields
from odoo.exceptions import ValidationError
from odoo import api, _

class AccountJournal(models.Model):
    _inherit = "account.journal"

    book_start_number = fields.Integer(
        string="Start Number"
    )

    book_end_number = fields.Integer(
        string="End Number"
    )
    

    @api.constrains('book_start_number', 'book_end_number')
    def _check_book_numbers(self):
        for rec in self:
            if rec.book_end_number and rec.book_start_number:
                if rec.book_end_number < rec.book_start_number:
                    raise ValidationError(_("End number must be greater than start number"))