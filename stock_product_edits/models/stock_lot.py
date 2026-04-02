from odoo import models, fields, api
from datetime import timedelta
from odoo.tools import date_utils

class StockLot(models.Model):
    _inherit = "stock.lot"

    state = fields.Selection([
        ('valid', 'Valid'),
        ('near_expiry', 'Near Expiry'),
        ('expired', 'Expired'),
    ], compute="_compute_state", store=True)
    need_approval = fields.Boolean(default=True)
    has_approval = fields.Boolean()


    @api.depends('expiration_date')
    def _compute_state(self):
        today = fields.Date.today()
        for rec in self:
            if not rec.expiration_date:
                rec.state = 'valid'
            elif rec.expiration_date.date() < today:
                rec.state = 'expired'
            elif rec.alert_date.date() < today:
                rec.state = 'near_expiry'
            else:
                rec.state = 'valid'

    def cron_check_expiry(self):
        lots = self.search([])
        lots._compute_state()
