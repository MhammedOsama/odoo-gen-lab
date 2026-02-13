from odoo import models, fields, api, _
from odoo.tools import date_utils
from odoo.exceptions import ValidationError


class PurchaseOrder(models.Model):
    _inherit = "purchase.order"

    def button_confirm(self):
        for order in self:
            for line in order.order_line:
                if line.product_id.tracking != 'serial':
                    continue
                if not line.lot_ids:
                    raise ValidationError(
                        _("You must add at least one Serial Number for product %s")
                        % line.product_id.display_name
                    )
                if len(line.lot_ids) != int(line.product_qty):
                    raise ValidationError(
                        _("Serial count must match ordered quantity for %s")
                        % line.product_id.display_name
                    )
                # منع التكرار داخل نفس السطر
                lot_ids = line.lot_ids.ids
                if len(lot_ids) != len(set(lot_ids)):
                    raise ValidationError(
                        _("You have duplicated Serial Numbers for product %s")
                        % line.product_id.display_name
                    )
                # منع استخدام Serial مستخدم قبل كده
                for lot in line.lot_ids:
                    existing = self.env['stock.move.line'].search([
                        ('lot_id', '=', lot.id),
                        ('state', '!=', 'cancel'),
                    ], limit=1)
                    if existing:
                        raise ValidationError(
                            _("Serial Number %s is already used.")
                            % lot.name
                        )
        # نعمل confirm الأول عشان الـ picking يتولد
        res = super().button_confirm()
        # بعد ما الـ picking اتولد
        for order in self:
            for picking in order.picking_ids:
                for move in picking.move_ids:
                    move.update({
                        'note': move.product_id.display_name,
                    })
                    po_line = order.order_line.filtered(
                        lambda l: l.product_id == move.product_id
                    )
                    if not po_line or not po_line.lot_ids:
                        continue
                    # امسح أي move lines اتعملت تلقائي
                    move.move_line_ids.unlink()
                    # اعمل move line لكل lot
                    for lot in po_line.lot_ids:
                        self.env['stock.move.line'].create({
                            'move_id': move.id,
                            'picking_id': picking.id,
                            'product_id': move.product_id.id,
                            'product_uom_id': move.product_uom.id,
                            'qty_done': 1,
                            'location_id': move.location_id.id,
                            'location_dest_id': move.location_dest_id.id,
                            'lot_id': lot.id,
                        })
        return res


class PurchaseOrderLine(models.Model):
    _inherit = "purchase.order.line"

    lot_ids = fields.Many2many('stock.lot')
