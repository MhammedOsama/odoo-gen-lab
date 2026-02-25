from odoo import models, fields

class AccountMove(models.Model):
    _inherit = "account.move"

    upload = fields.Boolean()
    upload_date = fields.Date()

    inspection = fields.Boolean()
    inspection_date = fields.Date()

    review = fields.Boolean()
    review_date = fields.Date()

    payment_link = fields.Boolean()
    payment_date = fields.Date()

    cashing = fields.Boolean()
    cashing_date = fields.Date()