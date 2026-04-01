from odoo import models, fields


class StockMove(models.Model):
    _inherit = "stock.move"

    note = fields.Text(string="Note")
    manual_lot_name = fields.Char(string="Lot")
    manual_expiry_date = fields.Date(string="Expiry Date")
    



class StockMoveLine(models.Model):
    _inherit = "stock.move.line"

    def _action_done(self):
        for line in self:
            if not line.move_id or not line.move_id.manual_lot_name:
                continue

            expected_lot = line.move_id.manual_lot_name.strip()

            lot = self.env['stock.lot'].sudo().search([
                ('name', '=', expected_lot),
                ('product_id', '=', line.product_id.id),
                ('company_id', 'in', [False, line.company_id.id]),
            ], limit=1)

            if lot:
                line.write({
                    'lot_id': lot.id,
                    'lot_name': False,
                })

        return super()._action_done()
