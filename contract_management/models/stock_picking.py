from odoo import models, fields, api, _
from odoo.exceptions import ValidationError

class StockPicking(models.Model):
    _inherit = "stock.picking"

    approval_number = fields.Char(string="Approval Number")
    is_approved = fields.Boolean(string="Approved", default=True)

    def _is_import(self):
        """الشحنة استيرادية لو المصدر خارجي"""
        # return self.location_id.usage == 'supplier'
        return self.picking_type_code == 'incoming'

    def action_approve(self):
        self.is_approved = True

    def button_validate(self):
        for picking in self:
            # لو استيرادية، رقم الموافقة اجباري
            if picking._is_import() and not picking.approval_number:
                raise ValidationError(
                    _("Approval Number is required for import shipments.")
                )

            # تحقق من الموافقة على التعديلات
            # الموافقة بتتعطي عن طريق اليوزر اللي معاه حروب مدير المشتريات لكن لو عايزها بجروب مختلف تتعمل عادي مش مشكلة
            if not picking.is_approved:
                raise ValidationError(
                    _("This shipment requires approval before confirmation. Please contact the authorized person.")
                )

        return super().button_validate()

    def write(self, vals):
        # لو حد عدّل المصدر أو الكميات، ارجع is_approved لـ False
        tracked_fields = {'origin', 'move_ids', 'move_line_ids'}
        if any(f in vals for f in tracked_fields):
            vals['is_approved'] = False
        return super().write(vals)