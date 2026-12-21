# Copyright 2019 Camptocamp SA
# License AGPL-3.0 or later (http://www.gnu.org/licenses/agpl).

from odoo import api, fields, models

from odoo.addons.base_sparse_field.models.fields import Serialized

_STOCK_FIELDS = (
    "location_id",
    "location_dest_id",
    "quantity",
    "product_uom_id",
    "lot_id",
    "package_id",
    "result_package_id",
    "owner_id",
    "product_id",
)


class StockMoveLine(models.Model):
    _inherit = "stock.move.line"

    tray_source_matrix = Serialized(
        string="Source Cell", compute="_compute_tray_matrix"
    )
    tray_dest_matrix = Serialized(
        string="Destination Cell", compute="_compute_tray_matrix"
    )
    show_tray_source_location = fields.Boolean(compute="_compute_show_tray_location")
    show_tray_destination_location = fields.Boolean(
        compute="_compute_show_tray_location"
    )

    @api.constrains(*_STOCK_FIELDS)
    def _check_retired_tray_locations(self):
        (self.location_id | self.location_dest_id)._check_not_retired_tray_cell()

    def write(self, vals):
        # Native corrections reverse old quants before updating the endpoints.
        if "quant_id" in vals or any(name in vals for name in _STOCK_FIELDS):
            (self.location_id | self.location_dest_id)._check_not_retired_tray_cell()
        return super().write(vals)

    @api.depends("location_id", "location_dest_id")
    def _compute_tray_matrix(self):
        for record in self:
            record.tray_source_matrix = record.location_id.tray_matrix
            record.tray_dest_matrix = record.location_dest_id.tray_matrix

    @api.depends("move_id.picking_type_id.code")
    def _compute_show_tray_location(self):
        for line in self:
            picking_type_code = line.move_id.picking_type_id.code
            line.show_tray_source_location = picking_type_code != "incoming"
            line.show_tray_destination_location = picking_type_code != "outgoing"

    def _action_show_tray(self, location_from):
        assert location_from in ("source", "dest")
        self.ensure_one()
        view = self.env.ref("stock_location_tray.view_stock_move_line_tray")
        context = self.env.context.copy()
        if location_from == "source":
            name = self.env._("Source Tray")
            context["show_source_tray"] = True
        else:
            name = self.env._("Destination Tray")
            context["show_dest_tray"] = True
        return {
            "name": name,
            "type": "ir.actions.act_window",
            "view_type": "form",
            "view_mode": "form",
            "res_model": "stock.move.line",
            "views": [(view.id, "form")],
            "view_id": view.id,
            "target": "new",
            "res_id": self.id,
            "context": context,
        }

    def action_show_source_tray(self):
        return self._action_show_tray("source")

    def action_show_dest_tray(self):
        return self._action_show_tray("dest")
