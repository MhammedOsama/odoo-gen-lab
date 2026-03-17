from odoo import models, _
from odoo.exceptions import ValidationError


class StockPicking(models.Model):
    _inherit = "stock.picking"

    def _get_or_create_manual_lot(self, move):
        self.ensure_one()
        StockLot = self.env['stock.lot']

        lot_name = (move.manual_lot_name or '').strip()
        if not lot_name:
            return False

        lot = StockLot.search([
            ('name', '=', lot_name),
            ('product_id', '=', move.product_id.id),
            ('company_id', '=', self.company_id.id),
        ], limit=1)

        if not lot:
            lot = StockLot.create({
                'name': lot_name,
                'product_id': move.product_id.id,
                'company_id': self.company_id.id,
            })

        if move.manual_expiry_date:
            lot.expiration_date = move.manual_expiry_date

        return lot

    def _apply_manual_lot_on_move_lines(self):
        for picking in self:
            for move in picking.move_ids:
                if not move.product_id or not move.manual_lot_name:
                    continue

                # اشتغل فقط على المنتجات اللي عليها تتبع باللوت
                if move.product_id.tracking not in ('lot', 'serial'):
                    continue

                lot = picking._get_or_create_manual_lot(move)
                if not lot:
                    continue

                # في السيناريو بتاعك: كل line = lot واحد
                # هنحاول نستخدم move line موجود، ولو مش موجود نعمل واحد
                target_mls = move.move_line_ids.filtered(
                    lambda ml: not ml.lot_id and not ml.lot_name
                )

                qty_to_set = move.product_uom_qty or 0.0

                if target_mls:
                    ml = target_mls[0]
                    ml.lot_id = lot.id
                    ml.qty_done = qty_to_set
                else:
                    self.env['stock.move.line'].create({
                        'picking_id': picking.id,
                        'move_id': move.id,
                        'company_id': picking.company_id.id,
                        'product_id': move.product_id.id,
                        'product_uom_id': move.product_uom.id,
                        'location_id': move.location_id.id,
                        'location_dest_id': move.location_dest_id.id,
                        'lot_id': lot.id,
                        'qty_done': qty_to_set,
                    })

    def button_validate(self):
        for picking in self:
            for move in picking.move_ids:
                if move.product_id and move.product_id.tracking in ('lot', 'serial'):
                    if not move.manual_lot_name:
                        raise ValidationError(_(
                            "Please set Lot for product: %s"
                        ) % move.product_id.display_name)

            picking._apply_manual_lot_on_move_lines()

        return super().button_validate()