from odoo import models, fields

class StockMove(models.Model):
    _inherit = "stock.move"

    note = fields.Text(string="Note")
