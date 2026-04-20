from odoo import models, fields, api


class SaleOrderElectronicNo(models.Model):
    _inherit = "sale.order"

    electronic_no = fields.Char(string="الرقم الإلكتروني", copy=False)

    def write(self, vals):
        res = super().write(vals)
        if 'electronic_no' in vals:
            for order in self:
                if order.invoice_ids:
                    order.invoice_ids.filtered(
                        lambda m: m.state != 'cancel' and m.electronic_no != order.electronic_no
                    ).write({
                        'electronic_no': order.electronic_no
                    })

                if order.picking_ids:
                    order.picking_ids.filtered(
                        lambda p: p.state != 'cancel' and p.electronic_no != order.electronic_no
                    ).write({
                        'electronic_no': order.electronic_no
                    })
        return res


class PurchaseOrderElectronicNo(models.Model):
    _inherit = "purchase.order"

    electronic_no = fields.Char(string="الرقم الإلكتروني", copy=False)

    def write(self, vals):
        res = super().write(vals)
        if 'electronic_no' in vals:
            for order in self:
                if order.invoice_ids:
                    order.invoice_ids.filtered(
                        lambda m: m.state != 'cancel' and m.electronic_no != order.electronic_no
                    ).write({
                        'electronic_no': order.electronic_no
                    })

                if hasattr(order, 'picking_ids') and order.picking_ids:
                    order.picking_ids.filtered(
                        lambda p: p.state != 'cancel' and p.electronic_no != order.electronic_no
                    ).write({
                        'electronic_no': order.electronic_no
                    })
        return res


class AccountMoveElectronicNo(models.Model):
    _inherit = "account.move"

    electronic_no = fields.Char(string="الرقم الإلكتروني", copy=False)

    @api.model_create_multi
    def create(self, vals_list):
        moves = super().create(vals_list)

        for move in moves:
            if move.electronic_no:
                continue

            if move.move_type in ('out_invoice', 'out_refund'):
                sale_order = self.env['sale.order'].search([
                    ('name', '=', move.invoice_origin)
                ], limit=1)
                if sale_order and sale_order.electronic_no:
                    move.electronic_no = sale_order.electronic_no

            elif move.move_type in ('in_invoice', 'in_refund'):
                purchase_order = self.env['purchase.order'].search([
                    ('name', '=', move.invoice_origin)
                ], limit=1)
                if purchase_order and purchase_order.electronic_no:
                    move.electronic_no = purchase_order.electronic_no

        return moves

    def write(self, vals):
        res = super().write(vals)
        if 'electronic_no' in vals:
            for move in self:
                if move.move_type in ('out_invoice', 'out_refund') and move.invoice_origin:
                    sale_order = self.env['sale.order'].search([
                        ('name', '=', move.invoice_origin)
                    ], limit=1)
                    if sale_order and sale_order.electronic_no != move.electronic_no:
                        sale_order.write({'electronic_no': move.electronic_no})

                elif move.move_type in ('in_invoice', 'in_refund') and move.invoice_origin:
                    purchase_order = self.env['purchase.order'].search([
                        ('name', '=', move.invoice_origin)
                    ], limit=1)
                    if purchase_order and purchase_order.electronic_no != move.electronic_no:
                        purchase_order.write({'electronic_no': move.electronic_no})
        return res


class StockPickingElectronicNo(models.Model):
    _inherit = "stock.picking"

    electronic_no = fields.Char(string="الرقم الإلكتروني", copy=False)

    @api.model_create_multi
    def create(self, vals_list):
        pickings = super().create(vals_list)

        for picking in pickings:
            if picking.electronic_no:
                continue

            if getattr(picking, 'sale_id', False) and picking.sale_id.electronic_no:
                picking.electronic_no = picking.sale_id.electronic_no
                continue

            if picking.origin:
                purchase_order = self.env['purchase.order'].search([
                    ('name', '=', picking.origin)
                ], limit=1)
                if purchase_order and purchase_order.electronic_no:
                    picking.electronic_no = purchase_order.electronic_no

        return pickings

    def write(self, vals):
        res = super().write(vals)
        return res