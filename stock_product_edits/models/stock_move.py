from odoo import models, fields


class StockMove(models.Model):
    _inherit = "stock.move"

    note = fields.Text(string="Note")
    manual_lot_name = fields.Char(string="Lot")
    manual_expiry_date = fields.Date(string="Expiry Date")