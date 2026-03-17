from odoo import models, fields, api, _
from odoo.exceptions import ValidationError

class StockPicking(models.Model):
    _inherit = "stock.picking"

    def button_validate(self):
        for picking in self:

            # تحقق من الكميات لو delivery
            if picking.picking_type_code != 'outgoing':
                continue

            sale_order = picking.sale_id
            if not sale_order:
                continue

            for move in picking.move_ids:
                sale_line = move.sale_line_id
                if not sale_line:
                    continue

                previous_received = sum(
                    m.quantity
                    for m in sale_line.move_ids
                    if m.state == 'done' and m.id != move.id
                )

                current_qty = move.quantity
                total = previous_received + current_qty

                if total > sale_line.product_uom_qty:
                    raise ValidationError(
                        _("المنتج '%s' سيتجاوز الكمية المطلوبة!\n"
                          "الكمية المطلوبة: %s\n"
                          "إجمالي الكمية المستلمة سيكون: %s")
                        % (
                            sale_line.product_id.name,
                            sale_line.product_uom_qty,
                            total,
                        )
                    )

            # إشعار لليوزر بتاع المبيعات
            sale_user = sale_order.user_id
            if sale_user:
                activity_type = self.env.ref('mail.mail_activity_data_todo')
                sale_order.activity_schedule(
                    activity_type_id=activity_type.id,
                    summary=_("تم تأكيد شحنة"),
                    note=_("تم تأكيد الشحنة <b>%s</b> المرتبطة بأمر البيع <b>%s</b>.") % (
                        picking.name,
                        sale_order.name,
                    ),
                    user_id=sale_user.id,
                )

        return super().button_validate()