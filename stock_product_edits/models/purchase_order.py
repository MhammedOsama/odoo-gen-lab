from odoo import models, fields, api, _
from odoo.tools import date_utils
from odoo.exceptions import ValidationError


class PurchaseOrder(models.Model):
    _inherit = "purchase.order"

    def button_confirm(self):
        for order in self:
            for line in order.order_line:
                if line.display_type:
                    continue

                if not line.analytic_distribution:
                    raise ValidationError(
                        _("You must set Analytic Distribution for product %s")
                        % line.product_id.display_name
                    )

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

                lot_names = line.lot_ids.mapped('name')
                if len(lot_names) != len(set(lot_names)):
                    raise ValidationError(
                        _("You have duplicated Serial Numbers for product %s")
                        % line.product_id.display_name
                    )

                for lot in line.lot_ids:
                    existing = self.env['stock.move.line'].search([
                        ('lot_id', '=', lot.id),
                        ('product_id', '=', line.product_id.id),
                        ('state', '!=', 'cancel'),
                    ], limit=1)
                    if existing:
                        raise ValidationError(
                            _("Serial Number %s is already used for product %s.")
                            % (lot.name, line.product_id.display_name)
                        )

        res = super().button_confirm()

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
                    move.move_line_ids.unlink()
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

    analytic_account_id = fields.Many2one(
        'account.analytic.account',
        string='Analytic Account'
    )


    @api.onchange('analytic_account_id')
    def _onchange_analytic_account_id(self):
        for line in self:
            if line.analytic_account_id:
                line.analytic_distribution = {
                    str(line.analytic_account_id.id): 100.0
                }
            else:
                line.analytic_distribution = False

    def write(self, vals):
        res = super().write(vals)

        if 'lot_ids' in vals:
            for line in self:
                order = line.order_id
                if order.state not in ['purchase', 'done']:
                    continue

                for picking in order.picking_ids.filtered(lambda p: p.state != 'cancel'):
                    for move in picking.move_ids.filtered(
                        lambda m: m.product_id == line.product_id
                    ):
                        move.filtered(
                            lambda m: m.product_id == line.product_id
                        ).write({
                            'lot_ids': line.lot_ids.ids
                        })
        return res