from odoo import models, fields, api
from datetime import timedelta
from odoo.tools import date_utils

class StockLot(models.Model):
    _inherit = "stock.lot"

    creation_date = fields.Date(
        string="Creation Date",
        default=fields.Date.today,
    )

    expiry_date = fields.Date(
        string="Expiry Date"
    )

    state = fields.Selection([
        ('valid', 'Valid'),
        ('near_expiry', 'Near Expiry'),
        ('expired', 'Expired'),
    ], compute="_compute_state", store=True)


    @api.depends('expiry_date')
    def _compute_state(self):
        today = fields.Date.today()
        for rec in self:
            if not rec.expiry_date:
                rec.state = 'valid'
            elif rec.expiry_date < today:
                rec.state = 'expired'
            elif rec.expiry_date <= today + timedelta(days=7): #we can make days changeable if we put it on configuration
                rec.state = 'near_expiry'
            else:
                rec.state = 'valid'

    def cron_check_expiry(self):
        lots = self.search([])
        lots._compute_state()
