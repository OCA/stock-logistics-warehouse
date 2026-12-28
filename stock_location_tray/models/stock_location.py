# Copyright 2019 Camptocamp SA
# License AGPL-3.0 or later (http://www.gnu.org/licenses/agpl).

from collections import defaultdict

from odoo import api, exceptions, fields, models

from odoo.addons.base_sparse_field.models.fields import Serialized

_TRAY_CELL_CREATION = object()


class StockLocation(models.Model):
    _inherit = "stock.location"

    tray_type_id = fields.Many2one(
        comodel_name="stock.location.tray.type", ondelete="restrict"
    )
    tray_cell_retired = fields.Boolean(default=False, copy=False, readonly=True)
    cell_in_tray_type_id = fields.Many2one(
        string="Cell Tray Type", related="location_id.tray_type_id"
    )
    tray_cell_contains_stock = fields.Boolean(
        compute="_compute_tray_cell_contains_stock",
        help="Used to know if a cell of a Tray location is empty.",
    )
    tray_matrix = Serialized(string="Cells", compute="_compute_tray_matrix")
    cell_name_format = fields.Char(
        string="Name Format for Cells",
        default=lambda self: self._default_cell_name_format(),
        help="Cells sub-locations generated in a tray will be named"
        " after this format. Replacement fields between curly braces are used"
        " to inject positions. {x}, {y}, and {z} will be replaced by their"
        " corresponding position. Complex formatting (such as padding, ...)"
        " can be done using the format specification at "
        " https://docs.python.org/3/library/string.html#formatstrings",
    )

    def _default_cell_name_format(self):
        return "x{x:0>2}y{y:0>2}"

    @api.depends("quant_ids.quantity")
    def _compute_tray_cell_contains_stock(self):
        for location in self:
            if not location.cell_in_tray_type_id:
                # Not a tray cell so the value is irrelevant,
                # best to skip them for performance.
                location.tray_cell_contains_stock = False
                continue
            quants = location.quant_ids.filtered(lambda r: r.quantity > 0)
            location.tray_cell_contains_stock = bool(quants)

    @api.depends("quant_ids.quantity", "tray_type_id", "location_id.tray_type_id")
    def _compute_tray_matrix(self):
        for location in self:
            if not (location.tray_type_id or location.cell_in_tray_type_id):
                location.tray_matrix = {}
                continue
            location.tray_matrix = location._tray_matrix_for_widget()

    def _tray_matrix_for_widget(self):
        selected = self._tray_cell_coords()
        cells = self._tray_cell_matrix()
        return {
            # x, y: position of the selected cell
            "selected": selected,
            # 0 is empty, 1 is not
            "cells": cells,
        }

    def action_tray_matrix_click(self, coordX, coordY):
        self.ensure_one()
        if self.cell_in_tray_type_id:
            tray = self.location_id
        else:
            tray = self
        location = self.search(
            [
                ("location_id", "=", tray.id),
                # we receive positions counting from 0 but they are stored
                # in the "human" format starting from 1
                ("posx", "=", coordX + 1),
                ("posy", "=", coordY + 1),
            ]
        )
        if len(location) != 1:
            raise exceptions.UserError(
                self.env._(
                    "This tray cell is unavailable. "
                    "Reopen the tray and select an active cell."
                )
            )
        view = self.env.ref("stock.view_location_form")
        action = self.env["ir.actions.act_window"]._for_xml_id(
            "stock.action_location_form"
        )
        action.update(
            {
                "res_id": location.id,
                "view_mode": "form",
                "view_type": "form",
                "view_id": view.id,
                "views": [(view.id, "form")],
                "target": "new",
            }
        )
        return action

    @api.model_create_multi
    def create(self, vals_list):
        records = super().create(vals_list)
        if self.env.context.get("_tray_cell_creation") is not _TRAY_CELL_CREATION:
            if records.filtered(lambda record: record.location_id.tray_type_id):
                raise exceptions.ValidationError(
                    self.env._(
                        "Tray cells are generated automatically; "
                        "do not add ordinary child locations."
                    )
                )
        trays = records.filtered("tray_type_id")
        for tray in trays:
            tray._check_before_add_tray_type()
        trays._update_tray_sublocations()
        return records

    def _check_before_add_tray_type(self):
        children = self.with_context(active_test=False).child_ids
        if children.filtered(lambda child: not child.tray_cell_retired):
            raise exceptions.UserError(
                self.env._(
                    "Location %(display_name)s has sub-locations, "
                    "it cannot be converted to a tray.",
                    display_name=self.display_name,
                )
            )

    @api.constrains("location_id", "posx", "posy", "active", "tray_cell_retired")
    def _check_cell_coordinates(self):
        for cell in self:
            tray_type = cell.location_id.tray_type_id
            if not tray_type or not cell.active or cell.tray_cell_retired:
                continue
            if not (
                1 <= cell.posx <= tray_type.cols and 1 <= cell.posy <= tray_type.rows
            ):
                raise exceptions.ValidationError(
                    self.env._(
                        "Tray cell coordinates must lie inside the configured grid."
                    )
                )
            if self.sudo().search_count(
                [
                    ("location_id", "=", cell.location_id.id),
                    ("active", "=", True),
                    ("tray_cell_retired", "=", False),
                    ("posx", "=", cell.posx),
                    ("posy", "=", cell.posy),
                    ("id", "!=", cell.id),
                ],
                limit=1,
            ):
                raise exceptions.ValidationError(
                    self.env._(
                        "An active tray cell already occupies these coordinates."
                    )
                )

    def write(self, vals):
        for location in self:
            trays_to_update = False
            adding_tray_type = False
            if "tray_type_id" in vals:
                new_tray_type_id = vals.get("tray_type_id") or False
                adding_tray_type = bool(new_tray_type_id and not location.tray_type_id)
                trays_to_update = location.tray_type_id.id != new_tray_type_id
            # short-circuit this check if we already know that we have to
            # update trays
            if (
                not trays_to_update
                and location.tray_type_id
                and "cell_name_format" in vals
            ):
                new_format = vals.get("cell_name_format")
                trays_to_update = location.cell_name_format != new_format
            previous_children = (
                location.with_context(active_test=False).child_ids
                if trays_to_update
                else self.browse()
            )
            previous_parent = (
                location.location_id if "location_id" in vals else self.browse()
            )
            super(StockLocation, location).write(vals)
            if (
                "location_id" in vals
                and location.location_id != previous_parent
                and location.location_id.tray_type_id
            ):
                raise exceptions.ValidationError(
                    self.env._("Ordinary locations cannot be attached as tray cells.")
                )
            if adding_tray_type:
                location._check_before_add_tray_type()
            elif trays_to_update:
                added_children = (
                    location.with_context(active_test=False).child_ids
                    - previous_children
                )
                if added_children:
                    raise exceptions.UserError(
                        self.env._(
                            "Do not add ordinary child locations "
                            "while replacing tray cells."
                        )
                    )
            if vals.get("active"):
                # Native restore also activates descendants from retired generations.
                self.search(
                    [("id", "child_of", location.id), ("tray_cell_retired", "=", True)]
                ).write({"active": False})
            if trays_to_update:
                location._update_tray_sublocations()
            elif "posz" in vals and location.tray_type_id:
                # On initial generation (when tray_to_update is true),
                # the sublocations are already generated with the pos z.
                location.child_ids.write({"posz": vals["posz"]})
        return True

    def _check_not_retired_tray_cell(self):
        if self and self.sudo().with_context(active_test=False).search_count(
            [("id", "parent_of", self.ids), ("tray_cell_retired", "=", True)],
            limit=1,
        ):
            raise exceptions.UserError(
                self.env._("Select an active location instead of a retired tray cell.")
            )

    def tray_cell_center_position(self):
        """Return the center position in mm of a cell

        The returned position is a tuple with the number of millimeters
        from the bottom-left corner. Tuple: (left, bottom)
        """
        if not self.cell_in_tray_type_id:
            return 0, 0
        posx = self.posx
        posy = self.posy
        cell_width = self.cell_in_tray_type_id.width_per_cell
        cell_depth = self.cell_in_tray_type_id.depth_per_cell
        # posx and posy start at one, we want to count from 0
        from_left = (posx - 1) * cell_width + (cell_width / 2)
        from_bottom = (posy - 1) * cell_depth + (cell_depth / 2)
        return from_left, from_bottom

    def _tray_cell_coords(self):
        if not self.cell_in_tray_type_id:
            return []
        return [self.posx - 1, self.posy - 1]

    def _tray_cell_matrix(self):
        assert self.tray_type_id or self.cell_in_tray_type_id
        if self.tray_type_id:
            location = self
        else:  # cell
            location = self.location_id
        cells = location.tray_type_id._generate_cells_matrix()
        for cell in location.child_ids:
            if (
                cell.tray_cell_contains_stock
                and 1 <= cell.posy <= len(cells)
                and 1 <= cell.posx <= len(cells[cell.posy - 1])
            ):
                # 1 mean used
                cells[cell.posy - 1][cell.posx - 1] = 1
        return cells

    def _format_tray_sublocation_name(self, x, y, z):
        template = self.cell_name_format or self._default_cell_name_format()
        # using format_map allows to have missing replacement strings
        return template.format_map(defaultdict(str, x=x, y=y, z=z))

    def _update_tray_sublocations(self):
        values = []
        for location in self:
            tray_type = location.tray_type_id
            cells = location.with_context(active_test=False).child_ids
            stock_domain = [
                ("location_id", "child_of", cells.ids),
                "|",
                ("quantity", "!=", 0),
                ("reserved_quantity", "!=", 0),
            ]
            if cells and self.env["stock.quant"].sudo().search_count(
                stock_domain, limit=1
            ):
                names = (
                    self.env["stock.quant"]
                    .search(stock_domain)
                    .mapped("location_id.display_name")
                )
                if names:
                    raise exceptions.UserError(
                        self.env._(
                            "You can't disable locations %s "
                            "because they still contain products.",
                            ", ".join(names),
                        )
                    )
                raise exceptions.UserError(
                    self.env._("Tray cells still contain stock or reservations.")
                )
            if cells and self.env["stock.quant"].sudo().search_count(
                [
                    ("location_id", "child_of", cells.ids),
                    ("inventory_quantity_set", "=", True),
                ],
                limit=1,
            ):
                raise exceptions.UserError(
                    self.env._(
                        "Finish or reset inventory counts before replacing tray cells."
                    )
                )
            pending_domain = [
                ("state", "not in", ("done", "cancel")),
                "|",
                ("location_id", "child_of", cells.ids),
                ("location_dest_id", "child_of", cells.ids),
            ]
            if cells and (
                any(
                    self.env[model].sudo().search_count(pending_domain, limit=1)
                    for model in ("stock.move", "stock.move.line")
                )
                or self.env["stock.move"]
                .sudo()
                .search_count(
                    [
                        ("state", "not in", ("done", "cancel")),
                        ("location_final_id", "child_of", cells.ids),
                    ],
                    limit=1,
                )
            ):
                raise exceptions.UserError(
                    self.env._(
                        "Tray cells cannot be replaced "
                        "while stock movements are pending."
                    )
                )
            if cells and (
                self.env["stock.rule"]
                .sudo()
                .search_count(
                    [
                        ("active", "=", True),
                        "|",
                        ("location_src_id", "child_of", cells.ids),
                        ("location_dest_id", "child_of", cells.ids),
                    ],
                    limit=1,
                )
                or self.env["stock.putaway.rule"]
                .sudo()
                .search_count(
                    [
                        ("active", "=", True),
                        "|",
                        ("location_in_id", "child_of", cells.ids),
                        ("location_out_id", "child_of", cells.ids),
                    ],
                    limit=1,
                )
                or self.env["stock.picking.type"]
                .sudo()
                .search_count(
                    [
                        ("active", "=", True),
                        "|",
                        ("default_location_src_id", "child_of", cells.ids),
                        ("default_location_dest_id", "child_of", cells.ids),
                    ],
                    limit=1,
                )
                or self.env["stock.warehouse.orderpoint"]
                .sudo()
                .search_count(
                    [("active", "=", True), ("location_id", "child_of", cells.ids)],
                    limit=1,
                )
            ):
                raise exceptions.UserError(
                    self.env._(
                        "Update stock configuration before replacing its tray cells."
                    )
                )
            cells.write({"active": False, "tray_cell_retired": True})
            if not tray_type:
                continue

            # create accepts several records now
            posz = location.posz or 0
            for row in range(1, tray_type.rows + 1):
                for col in range(1, tray_type.cols + 1):
                    cell_name = location._format_tray_sublocation_name(col, row, posz)
                    subloc_values = {
                        "name": cell_name,
                        "posx": col,
                        "posy": row,
                        "posz": posz,
                        "location_id": location.id,
                        "company_id": location.company_id.id,
                        "tray_type_id": False,
                        "active": location.active,
                    }
                    values.append(subloc_values)
        if values:
            self.with_context(_tray_cell_creation=_TRAY_CELL_CREATION).create(values)

    def _create_tray_xmlids(self, module):
        """Create external IDs for generated cells

        If the tray location has one. Used for the demo/test data. It will not
        handle properly changing the tray format as the former cells will keep
        the original xmlid built on x and y, the new ones will not be able to
        use them. As these xmlids are meant for the demo data and the tests,
        it is not a problem and should not be used for other purposes.

        Called from stock_location_tray/demo/stock_location_demo.xml.
        """
        xmlids_to_create = []
        ModelData = self.env["ir.model.data"]

        def has_ref(xmlid):
            __, res_id = ModelData._xmlid_to_res_model_res_id(xmlid)
            return bool(res_id)

        for location in self:
            if not location.cell_in_tray_type_id:
                continue
            tray = location.location_id
            tray_external_id = tray.get_external_id().get(tray.id)
            if not tray_external_id:
                continue
            # This will never happen as both name and module are required
            # in ir.model.data
            # if "." not in tray_external_id:
            #     continue
            namespace, tray_name = tray_external_id.split(".")
            if module != namespace:
                continue
            tray_external = self.env["ir.model.data"].search(
                [("module", "=", module), ("name", "=", tray_name)], limit=1
            )
            cell_external_id = f"{tray_name}_x{location.posx}y{location.posy}"
            cell_xmlid = f"{module}.{cell_external_id}"
            if not has_ref(cell_xmlid):
                xmlids_to_create.append(
                    {
                        "name": cell_external_id,
                        "module": module,
                        "model": self._name,
                        "res_id": location.id,
                        "noupdate": tray_external.noupdate,
                    }
                )

        ModelData.create(xmlids_to_create)
