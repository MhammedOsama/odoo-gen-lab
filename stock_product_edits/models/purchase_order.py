from odoo import models, fields, api, _
from odoo.tools import date_utils
from odoo.exceptions import ValidationError

class PurchaseOrder(models.Model):
    _inherit = "purchase.order"

    def button_confirm(self):
        for order in self:
            for line in order.order_line:
                # نهتم بس بالمنتجات اللي بتتتبع بسيريال
                if line.product_id.tracking != 'serial':
                    continue
                if not line.serial_number:
                    raise ValidationError(
                        _("You must enter Serial Number for product %s") % line.product_id.display_name
                    )
                if not line.product_create_date:
                    raise ValidationError(
                        _("You must enter Creation Date for product %s") % line.product_id.display_name
                    )
                if not line.product_expiry_date:
                    raise ValidationError(
                        _("You must enter Expiry Date for product %s") % line.product_id.display_name
                    )
                # تحقق إن مفيش serial مكرر
                existing_lot = self.env['stock.lot'].search([
                    ('name', '=', line.serial_number),
                    ('product_id', '=', line.product_id.id),
                    ('company_id', '=', order.company_id.id),
                ], limit=1)
                if existing_lot:
                    raise ValidationError(
                        _("Serial Number %s already exists for product %s")
                        % (line.serial_number, line.product_id.display_name)
                    )
                # تأكد إن الكمية = 1 في حالة serial علشان ميحصلش تكرار
                if line.product_qty != 1:
                    raise ValidationError(
                        _("Product %s tracked by Serial must have quantity = 1")
                        % line.product_id.display_name
                    )
                # إنشاء الـ Lot
                self.env['stock.lot'].create({
                    'name': line.serial_number,
                    'product_id': line.product_id.id,
                    'company_id': order.company_id.id,
                    'creation_date': line.product_create_date,
                    'expiry_date': line.product_expiry_date,
                })

        return super().button_confirm()


class PurchaseOrderLine(models.Model):
    _inherit = "purchase.order.line"

    serial_number = fields.Char(string='Serial Number')
    product_create_date = fields.Date(string='Product Create Date')
    product_expiry_date = fields.Date(string='Product Expiry Date')



