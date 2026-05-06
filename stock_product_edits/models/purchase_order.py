from odoo import models, fields, api, _
from odoo.exceptions import ValidationError


class PurchaseOrder(models.Model):
    _inherit = "purchase.order"

    analytic_account_id = fields.Many2one(
        'account.analytic.account',
        string='Analytic Account'
    )



    @api.depends('analytic_account_id')
    def _compute_analytic_distribution(self):
        for order in self:
            if order.analytic_account_id:
                order.analytic_distribution = {
                    str(order.analytic_account_id.id): 100.0
                }
            else:
                order.analytic_distribution = False

    def _inverse_analytic_distribution(self):
        for order in self:
            distribution = order.analytic_distribution or {}
            if distribution and len(distribution) == 1:
                analytic_id = list(distribution.keys())[0]
                order.analytic_account_id = int(analytic_id)
            else:
                order.analytic_account_id = False
                
    def write(self, vals):

        res = super().write(vals)
        for order in self:
            if 'analytic_account_id' in vals:
                distribution = {
                    str(order.analytic_account_id.id): 100.0
                }
                for line in order.order_line.filtered(lambda l: not l.display_type):
                    line.analytic_distribution = distribution
        return res

    @api.onchange('analytic_account_id')
    def _onchange_analytic_account_id(self):
        for order in self:
            distribution = False
            if order.analytic_account_id:
                distribution = {
                    str(order.analytic_account_id.id): 100.0
                }

            for line in order.order_line.filtered(lambda l: not l.display_type):
                line.analytic_account_id = order.analytic_account_id
                line.analytic_distribution = distribution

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

                if line.product_id.tracking != 'lot':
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
                    )[:1]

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

    @api.model_create_multi
    def create(self, vals_list):
        lines = super().create(vals_list)

        for line in lines:
            if (
                line.order_id.analytic_account_id
                and not line.display_type
                and not line.analytic_distribution
            ):
                line.analytic_account_id = line.order_id.analytic_account_id
                line.analytic_distribution = {
                    str(line.order_id.analytic_account_id.id): 100.0
                }

        return lines

    def write(self, vals):
        res = super().write(vals)

        if 'lot_ids' in vals:
            for line in self:
                order = line.order_id
                if order.state not in ['purchase', 'done']:
                    continue

                for picking in order.picking_ids.filtered(lambda p: p.state != 'cancel'):
                    for move in picking.move_ids.filtered(lambda m: m.product_id == line.product_id):
                        move.write({
                            'lot_ids': [(6, 0, line.lot_ids.ids)]
                        })
        return res