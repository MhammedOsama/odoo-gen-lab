from odoo import models, fields, api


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


class AccountMoveLine(models.Model):
    _inherit = "account.move.line"

    lot_ids = fields.Many2many(
        'stock.lot',
        compute="_compute_lot_data",
        string="Lots"
    )

    expiration_dates = fields.Char(
        compute="_compute_lot_data",
        string="Expiration Dates"
    )

    @api.depends('sale_line_ids.move_ids.move_line_ids.lot_id')
    def _compute_lot_data(self):
        for line in self:
            lots = self.env['stock.lot']

            if line.sale_line_ids:
                done_moves = line.sale_line_ids.mapped('move_ids').filtered(
                    lambda m: m.state == 'done'
                )
                lots = done_moves.mapped('move_line_ids.lot_id')

            line.lot_ids = lots
            line.expiration_dates = ', '.join(
                [
                    str(lot.expiration_date or lot.use_date or lot.removal_date or '')
                    for lot in lots
                    if (lot.expiration_date or lot.use_date or lot.removal_date)
                ]
            )