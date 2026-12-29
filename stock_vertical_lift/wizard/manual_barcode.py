# Copyright 2026 Therp BV (https://therp.nl)
# License AGPL-3.0 or later (https://www.gnu.org/licenses/agpl.html).
from odoo import fields, models
from odoo.exceptions import UserError


class VerticalLiftManualBarcode(models.TransientModel):
    _name = "vertical.lift.manual.barcode"
    _description = "Vertical lift manual barcode input"

    shuttle_id = fields.Many2one("vertical.lift.shuttle", required=True, readonly=True)
    barcode = fields.Char(required=True)

    def action_scan(self):
        self.ensure_one()
        operation = self.shuttle_id._operation_for_mode()
        code = self.barcode.strip()
        if not code:
            raise UserError(self.env._("Enter a barcode."))
        methods = {
            "OBTswitch-pick": "switch_pick",
            "OBTswitch-put": "switch_put",
            "OBTswitch-inventory": "switch_inventory",
            "OBTsave": "button_save",
            "OBTrelease": "button_release",
            "OBTsave-and-release": "button_save_and_release",
            "OBTskip": "button_skip",
        }
        if code in methods and hasattr(operation, methods[code]):
            action = getattr(operation, methods[code])()
            if isinstance(action, dict) and action.get("type"):
                return action
        elif code.startswith(("OBT", "OCD")):
            raise UserError(self.env._("Unsupported barcode command."))
        else:
            operation.action_scan_barcode(code)
        return operation._action_current_screen()
