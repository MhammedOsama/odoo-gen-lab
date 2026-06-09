from odoo import models, fields, api


class StockLot(models.Model):
    _inherit = "stock.lot"

    state = fields.Selection([
        ('valid', 'Valid'),
        ('near_expiry', 'Near Expiry'),
        ('expired', 'Expired'),
    ], compute="_compute_state", store=True)

    need_approval = fields.Boolean(default=True)
    has_approval = fields.Boolean()

    @api.depends('expiration_date', 'alert_date')
    def _compute_state(self):
        today = fields.Date.today()

        for rec in self:
            expiration_date = rec.expiration_date.date() if rec.expiration_date else False
            alert_date = rec.alert_date.date() if rec.alert_date else False

            if expiration_date and expiration_date < today:
                rec.state = 'expired'
            elif alert_date and alert_date <= today:
                rec.state = 'near_expiry'
            else:
                rec.state = 'valid'

    def cron_check_expiry(self):
        lots = self.search([])
        lots._compute_state()

    @api.depends('name', 'expiration_date')
    def _compute_display_name(self):
        for rec in self:
            name = rec.name or ''
            if rec.expiration_date:
                name = f"{name} - {rec.expiration_date.strftime('%Y-%m-%d')}"
            rec.display_name = name

    def name_get(self):
        result = []
        for rec in self:
            name = rec.name or ''
            if rec.expiration_date:
                name = f"{name} - {rec.expiration_date.strftime('%Y-%m-%d')}"
            result.append((rec.id, name))
        return result