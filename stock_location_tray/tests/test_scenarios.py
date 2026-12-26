# Copyright 2026 Validatus
# License AGPL-3.0 or later (http://www.gnu.org/licenses/agpl).

from lxml import etree
from psycopg2 import IntegrityError

from odoo.exceptions import AccessError, UserError, ValidationError
from odoo.tests.common import new_test_user
from odoo.tools import mute_logger

from .common import LocationTrayTypeCase


class TestTrayScenarios(LocationTrayTypeCase):
    @classmethod
    def setUpClass(cls):
        super().setUpClass()
        cls.inventory_user = new_test_user(
            cls.env,
            login="tray_operator",
            groups="stock.group_stock_user,stock.group_stock_multi_locations",
            company_id=cls.env.company.id,
            company_ids=[(6, 0, cls.env.company.ids)],
        )
        cls.manager = new_test_user(
            cls.env, login="tray_manager", groups="stock.group_stock_manager"
        )
        cls.unprivileged = new_test_user(cls.env, login="tray_no_inventory")
        cls.other_company = cls.env["res.company"].create(
            {"name": "Other tray company"}
        )
        cls.test_product = cls.env["product.product"].create(
            {"name": "Tray stock product", "is_storable": True}
        )

    def _type(self, rows=2, cols=3):
        return self.env["stock.location.tray.type"].create(
            {"name": "Scenario tray", "code": "SC", "rows": rows, "cols": cols}
        )

    def _tray(self, tray_type=None, **values):
        return self.env["stock.location"].create(
            {
                "name": "Scenario tray",
                "location_id": self.stock_location.id,
                "company_id": self.env.company.id,
                "tray_type_id": (tray_type or self._type()).id,
                **values,
            }
        )

    def _move(self, source, destination, quantity=2, picking_type=None, product=None):
        product = product or self.test_product
        values = {
            "product_id": product.id,
            "product_uom": product.uom_id.id,
            "product_uom_qty": quantity,
            "location_id": source.id,
            "location_dest_id": destination.id,
            "company_id": self.env.company.id,
        }
        if picking_type:
            picking = self.env["stock.picking"].create(
                {
                    "picking_type_id": picking_type.id,
                    "location_id": source.id,
                    "location_dest_id": destination.id,
                }
            )
            values["picking_id"] = picking.id
        move = self.env["stock.move"].create(values)
        move._action_confirm()
        return move

    def test_dimensions_names_coordinates_and_parent(self):
        for rows, cols in [(1, 1), (1, 4), (3, 1), (3, 5)]:
            with self.subTest(rows=rows, cols=cols):
                tray = self._tray(self._type(rows, cols), posz=7)
                cells = tray.child_ids
                self.assertEqual(len(cells), rows * cols)
                self.assertEqual(
                    {(c.posx, c.posy) for c in cells},
                    {(x, y) for x in range(1, cols + 1) for y in range(1, rows + 1)},
                )
                for cell in cells:
                    self.assertEqual(cell.name, f"x{cell.posx:02}y{cell.posy:02}")
                    self.assertEqual(cell.location_id, tray)
                    self.assertEqual(cell.company_id, tray.company_id)
                    self.assertEqual(cell.posz, 7)

    def test_nonpositive_dimensions_rejected(self):
        model = self.env["stock.location.tray.type"]
        before = model.search_count([])
        for rows, cols in [(0, 2), (-1, 2), (2, 0), (2, -1)]:
            with self.subTest(rows=rows, cols=cols):
                with self.assertRaises(ValidationError), self.cr.savepoint():
                    self._type(rows, cols)
                self.assertEqual(model.search_count([]), before)

    def test_missing_dimensions_rejected_without_partial_records(self):
        model = self.env["stock.location.tray.type"]
        before = model.search_count([])
        for missing in ["rows", "cols"]:
            with self.subTest(missing=missing):
                values = {"name": "Incomplete", "code": "INC", "rows": 2, "cols": 2}
                del values[missing]
                with (
                    self.assertRaises(IntegrityError),
                    self.cr.savepoint(),
                    mute_logger("odoo.sql_db"),
                ):
                    model.create(values)
                self.assertEqual(model.search_count([]), before)

    def test_zero_columns_never_divides_by_zero(self):
        try:
            with self.cr.savepoint():
                tray_type = self._type(2, 0)
                tray_type.width = 100
                self.assertEqual(tray_type.width_per_cell, 0)
        except ValidationError as error:
            self.assertTrue(str(error))

    def test_batch_creation_keeps_cells_separate(self):
        types = self._type(1, 2) | self._type(3, 1)
        trays = self.env["stock.location"].create(
            [
                {
                    "name": f"Batch {index}",
                    "location_id": self.stock_location.id,
                    "tray_type_id": tray_type.id,
                }
                for index, tray_type in enumerate(types)
            ]
        )
        self.assertEqual(len(trays[0].child_ids), 2)
        self.assertEqual(len(trays[1].child_ids), 3)
        self.assertFalse(trays[0].child_ids & trays[1].child_ids)

    def test_batch_configuration_generates_cells_only_once(self):
        trays = self._tray() | self._tray()
        original_cells = trays.child_ids
        replacement = self._type(1, 4)
        trays.write({"tray_type_id": replacement.id})
        cells = (
            self.env["stock.location"]
            .with_context(active_test=False)
            .search([("location_id", "in", trays.ids)])
        )
        self.assertEqual(len(cells), len(original_cells) + 8)
        for tray in trays:
            self.assertEqual(len(tray.child_ids), 4)

    def test_repeated_same_configuration_preserves_cells(self):
        tray = self._tray()
        cells = tray.child_ids
        tray.write({"tray_type_id": tray.tray_type_id.id})
        tray.write({"cell_name_format": tray.cell_name_format})
        self.assertEqual(tray.child_ids, cells)

    def test_ordinary_location_preserves_children_and_stock(self):
        parent = self.env["stock.location"].create(
            {"name": "Ordinary", "location_id": self.stock_location.id}
        )
        child = self.env["stock.location"].create(
            {"name": "Ordinary child", "location_id": parent.id}
        )
        self._update_quantity_in_cell(child, self.test_product, 3)
        parent.name = "Ordinary renamed"
        self.assertEqual(parent.tray_matrix, {})
        self.assertEqual(parent.child_ids, child)
        self.assertEqual(sum(child.quant_ids.mapped("quantity")), 3)

    def test_change_and_remove_empty_tray_type(self):
        tray = self._tray()
        original_cells = tray.child_ids
        tray.tray_type_id = self._type(1, 2)
        self.assertFalse(any(original_cells.mapped("active")))
        self.assertEqual(len(tray.child_ids), 2)
        tray.tray_type_id = False
        self.assertFalse(tray.child_ids)
        self.assertEqual(tray.tray_matrix, {})
        self.assertTrue(original_cells.exists())

    def test_pending_destination_is_not_silently_archived(self):
        tray = self._tray()
        destination = tray.child_ids[0]
        move = self._move(self.env.ref("stock.stock_location_suppliers"), destination)
        original_state = move.state
        try:
            with self.cr.savepoint():
                tray.tray_type_id = self._type(1, 1)
        except UserError as error:
            self.assertTrue(str(error))
        self.assertTrue(destination.active, "Pending receipt still targets this cell")
        self.assertEqual(move.location_dest_id, destination)
        self.assertEqual(move.state, original_state)

    def test_conversion_preserves_existing_parent_stock(self):
        location = self.env["stock.location"].create(
            {"name": "Existing stock", "location_id": self.stock_location.id}
        )
        self._update_quantity_in_cell(location, self.test_product, 3)
        location.tray_type_id = self._type(1, 2)
        self.assertEqual(sum(location.quant_ids.mapped("quantity")), 3)
        self.assertFalse(location.child_ids.quant_ids)

    def test_archive_restore_empty_cells(self):
        tray = self._tray()
        cells = tray.child_ids
        tray.active = False
        self.assertFalse(any(cells.mapped("active")))
        tray.active = True
        self.assertTrue(all(cells.mapped("active")))
        self.assertEqual(tray.child_ids, cells)

    def test_negative_stock_prevents_reconfiguration(self):
        tray = self._tray()
        cell = tray.child_ids[0]
        self._update_quantity_in_cell(cell, self.test_product, -2)
        with self.assertRaises(UserError), self.cr.savepoint():
            tray.tray_type_id = self._type(1, 1)
        self.assertTrue(cell.active)
        self.assertEqual(sum(cell.quant_ids.mapped("quantity")), -2)

    def test_delete_unused_tray_type(self):
        tray_type = self._type()
        tray_type.unlink()
        self.assertFalse(tray_type.exists())

    def test_delete_used_tray_type_is_restricted(self):
        tray = self._tray()
        tray_type = tray.tray_type_id
        cells = tray.child_ids
        with (
            self.assertRaises(IntegrityError),
            self.cr.savepoint(),
            mute_logger("odoo.sql_db"),
        ):
            tray_type.unlink()
        self.assertTrue(tray_type.exists())
        self.assertEqual(tray.child_ids, cells)

    def test_receipt_delivery_and_internal_complete_in_selected_cells(self):
        suppliers = self.env.ref("stock.stock_location_suppliers")
        customers = self.env.ref("stock.stock_location_customers")
        for code in ["incoming", "outgoing", "internal"]:
            with self.subTest(operation=code):
                tray = self._tray()
                source, destination = tray.child_ids[:2]
                if code == "incoming":
                    source = suppliers
                    picking_type = self.wh.in_type_id
                elif code == "outgoing":
                    destination = customers
                    picking_type = self.wh.out_type_id
                else:
                    picking_type = self.wh.int_type_id
                if code != "incoming":
                    self._update_quantity_in_cell(source, self.test_product, 4)
                move = self._move(source, destination, picking_type=picking_type)
                move = move.with_user(self.inventory_user)
                move._action_assign()
                move.quantity = 2
                move.picked = True
                line = move.move_line_ids
                self.assertEqual(len(line), 1)
                self.assertEqual(line.show_tray_source_location, code != "incoming")
                self.assertEqual(
                    line.show_tray_destination_location, code != "outgoing"
                )
                move._action_done()
                self.assertEqual(move.state, "done")
                self.assertEqual(line.location_id, source)
                self.assertEqual(line.location_dest_id, destination)
                self.assertEqual(line.quantity, 2)
                self.assertEqual(
                    self.env["stock.quant"]._get_available_quantity(
                        self.test_product, destination
                    ),
                    2,
                )

    def test_detailed_destination_change_preserves_source_reservation(self):
        tray = self._tray()
        source, destination, replacement = tray.child_ids[:3]
        self._update_quantity_in_cell(source, self.test_product, 4)
        move = self._move(source, destination)
        move._action_assign()
        line = move.move_line_ids
        self.assertEqual(len(line), 1)
        line.with_user(self.inventory_user).location_dest_id = replacement
        self.assertEqual(line.location_dest_id, replacement)
        self.assertEqual(sum(source.quant_ids.mapped("reserved_quantity")), 2)
        self.assertEqual(
            line.tray_dest_matrix["selected"], replacement._tray_cell_coords()
        )
        move._do_unreserve()
        self.assertEqual(sum(source.quant_ids.mapped("reserved_quantity")), 0)
        self.assertEqual(sum(source.quant_ids.mapped("quantity")), 4)

    def test_lot_serial_package_and_owner_remain_separate(self):
        tray = self._tray()
        cell = tray.child_ids[0]
        owner = self.env["res.partner"].create({"name": "Tray owner"})
        package = self.env["stock.package"].create({"name": "Tray package"})
        quants = self.env["stock.quant"]
        for tracking, quantity in [("lot", 3), ("serial", 1)]:
            product = self.env["product.product"].create(
                {"name": tracking, "is_storable": True, "tracking": tracking}
            )
            lot = self.env["stock.lot"].create(
                {
                    "name": tracking,
                    "product_id": product.id,
                    "company_id": self.env.company.id,
                }
            )
            self.env["stock.quant"]._update_available_quantity(
                product, cell, quantity, lot_id=lot, package_id=package, owner_id=owner
            )
            quant = cell.quant_ids.filtered_domain([("product_id", "=", product.id)])
            self.assertEqual(len(quant), 1)
            self.assertEqual(quant.lot_id, lot)
            self.assertEqual(quant.package_id, package)
            self.assertEqual(quant.owner_id, owner)
            self.assertEqual(quant.quantity, quantity)
            quants |= quant
        self.assertEqual(len(quants), 2)
        self.assertEqual(tray.tray_matrix["cells"][0][0], 1)

    def test_inventory_user_read_and_configuration_permissions(self):
        tray = self._tray()
        tray_type = tray.tray_type_id
        self.assertEqual(tray_type.with_user(self.inventory_user).rows, 2)
        action = tray.with_user(self.inventory_user).action_tray_matrix_click(0, 0)
        self.assertEqual(action["res_id"], self._cell_for(tray).id)
        for action in [
            lambda: tray_type.with_user(self.inventory_user).write(
                {"name": "Forbidden"}
            ),
            lambda: tray_type.with_user(self.inventory_user).unlink(),
            lambda: self.env["stock.location.tray.type"]
            .with_user(self.inventory_user)
            .create({"name": "Forbidden", "code": "NO", "rows": 1, "cols": 1}),
            lambda: tray_type.with_user(self.unprivileged).read(["name"]),
        ]:
            with self.assertRaises(AccessError), self.cr.savepoint():
                action()
        tray_type.with_user(self.manager).name = "Manager renamed"
        self.assertEqual(tray_type.name, "Manager renamed")

    def test_tracked_transfer_preserves_lot_package_and_owner(self):
        tray = self._tray()
        source, destination = tray.child_ids[:2]
        owner = self.env["res.partner"].create({"name": "Transfer owner"})
        for tracking, quantity in [("lot", 3), ("serial", 1)]:
            with self.subTest(tracking=tracking):
                product = self.env["product.product"].create(
                    {"name": tracking, "is_storable": True, "tracking": tracking}
                )
                lot = self.env["stock.lot"].create(
                    {
                        "name": tracking,
                        "product_id": product.id,
                        "company_id": self.env.company.id,
                    }
                )
                package = self.env["stock.package"].create({"name": tracking})
                quant = self.env["stock.quant"]
                quant._update_available_quantity(
                    product,
                    source,
                    quantity,
                    lot_id=lot,
                    package_id=package,
                    owner_id=owner,
                )
                move = self._move(source, destination, quantity, product=product)
                move = move.with_user(self.inventory_user)
                move._action_assign()
                line = move.move_line_ids
                self.assertEqual(len(line), 1)
                self.assertEqual(line.lot_id, lot)
                self.assertEqual(line.owner_id, owner)
                self.assertEqual(line.package_id, package)
                line.result_package_id = package
                move.picked = True
                move._action_done()
                self.assertEqual(move.state, "done")
                self.assertEqual(
                    quant._get_available_quantity(
                        product,
                        destination,
                        lot_id=lot,
                        package_id=package,
                        owner_id=owner,
                        strict=True,
                    ),
                    quantity,
                )
                self.assertEqual(
                    quant._get_available_quantity(
                        product,
                        source,
                        lot_id=lot,
                        package_id=package,
                        owner_id=owner,
                        strict=True,
                    ),
                    0,
                )

    def test_company_isolation_and_shared_tray_type(self):
        tray_type = self._type()
        company = self.other_company
        other = self.env["stock.location"].create(
            {
                "name": "Restricted tray",
                "company_id": company.id,
                "tray_type_id": tray_type.id,
            }
        )
        own = self._tray(tray_type)
        self.assertTrue(all(c.company_id == company for c in other.child_ids))
        user_model = self.env["stock.location"].with_user(self.inventory_user)
        self.assertFalse(
            user_model.search([("id", "in", (other | other.child_ids).ids)])
        )
        with self.assertRaises(AccessError):
            other.with_user(self.inventory_user).read(["name", "tray_matrix"])
        self.assertEqual(
            own.with_user(self.inventory_user).tray_matrix["cells"], [[0] * 3] * 2
        )
        self.assertEqual(tray_type.with_user(self.inventory_user).code, "SC")

    def test_warehouse_selection_keeps_trays_separate(self):
        warehouse = self.env["stock.warehouse"].create(
            {"name": "Tray warehouse", "code": "TRAY"}
        )
        own = self._tray()
        other = self._tray(location_id=warehouse.lot_stock_id.id)
        action = own.with_user(self.inventory_user).action_tray_matrix_click(0, 0)
        self.assertIn(action["res_id"], own.child_ids.ids)
        self.assertNotIn(action["res_id"], other.child_ids.ids)

    def test_empty_recordsets_and_nontray_move_line(self):
        self.env["stock.location"]._compute_tray_matrix()
        self.env["stock.move.line"]._compute_tray_matrix()
        move = self._move(
            self.stock_location, self.env.ref("stock.stock_location_customers")
        )
        line = self.env["stock.move.line"].create(
            {
                "move_id": move.id,
                "product_id": self.test_product.id,
                "quantity": 0,
                "product_uom_id": self.test_product.uom_id.id,
                "location_id": move.location_id.id,
                "location_dest_id": move.location_dest_id.id,
            }
        )
        self.assertEqual(line.tray_source_matrix, {})
        self.assertEqual(line.tray_dest_matrix, {})

    def test_matrix_selection_switches_between_trays(self):
        tray = self._tray(self._type(1, 2))
        other = self._tray(self._type(3, 1))
        move = self._move(tray.child_ids[0], other.child_ids[-1])
        line = self.env["stock.move.line"].create(
            {
                "move_id": move.id,
                "product_id": self.test_product.id,
                "product_uom_id": self.test_product.uom_id.id,
                "location_id": tray.child_ids[0].id,
                "location_dest_id": other.child_ids[-1].id,
            }
        )
        self.assertEqual(line.tray_source_matrix["cells"], [[0, 0]])
        self.assertEqual(len(line.tray_dest_matrix["cells"]), 3)
        line.location_dest_id = tray.child_ids[-1]
        self.assertEqual(line.tray_dest_matrix["cells"], [[0, 0]])
        self.assertEqual(line.tray_dest_matrix["selected"], [1, 0])

    def test_unsaved_zero_dimensions_do_not_crash(self):
        tray_type = self.env["stock.location.tray.type"].new(
            {"rows": 0, "cols": 0, "width": 100, "depth": 100}
        )
        self.assertEqual(tray_type.width_per_cell, 0)
        self.assertEqual(tray_type.depth_per_cell, 0)

    def test_restoring_reconfigured_tray_keeps_retired_cells_archived(self):
        tray = self._tray()
        retired = tray.child_ids
        tray.tray_type_id = self._type(1, 2)
        current = tray.child_ids
        tray.active = False
        tray.active = True
        self.assertFalse(any(retired.mapped("active")))
        self.assertEqual(tray.child_ids, current)
        self.assertEqual(tray.action_tray_matrix_click(0, 0)["res_id"], current[0].id)

    def test_hidden_company_trays_protect_shared_type(self):
        tray_type = self._type()
        self.env["stock.location"].create(
            {
                "name": "Private company tray",
                "company_id": self.other_company.id,
                "tray_type_id": tray_type.id,
            }
        )
        manager = self.manager.with_context(allowed_company_ids=self.env.company.ids)
        for values in [{"cols": 1}, {"active": False}]:
            with self.subTest(values=values):
                self.env.invalidate_all()
                with self.assertRaises(ValidationError):
                    tray_type.with_user(manager).with_context(
                        allowed_company_ids=self.env.company.ids
                    ).write(values)

    def test_archived_trays_protect_used_type(self):
        tray = self._tray()
        tray_type = tray.tray_type_id
        tray.active = False
        for values in [{"cols": 1}, {"active": False}]:
            with self.subTest(values=values):
                with self.assertRaises(ValidationError):
                    tray_type.write(values)

    def test_all_cell_coordinate_view_fields_are_readonly(self):
        view = self.env["stock.location"].get_view(
            view_id=self.env.ref("stock.view_location_form").id, view_type="form"
        )
        arch = etree.fromstring(view["arch"].encode())
        for name in ["posx", "posy", "posz"]:
            nodes = arch.xpath(f"//field[@name='{name}']")
            self.assertTrue(nodes)
            for node in nodes:
                self.assertEqual(node.get("readonly"), "cell_in_tray_type_id")

    def test_ordinary_create_keeps_inline_children_active(self):
        parent = self.env["stock.location"].create(
            {
                "name": "Ordinary inline",
                "location_id": self.stock_location.id,
                "child_ids": [(0, 0, {"name": "Inline child"})],
            }
        )
        self.assertEqual(len(parent.child_ids), 1)
        self.assertTrue(parent.child_ids.active)

    def test_ordinary_format_change_keeps_children_active(self):
        parent = self.env["stock.location"].create(
            {"name": "Ordinary format", "location_id": self.stock_location.id}
        )
        child = self.env["stock.location"].create(
            {"name": "Child", "location_id": parent.id}
        )
        parent.cell_name_format = "Cell {x}"
        self.assertTrue(child.active)
        self.assertEqual(parent.child_ids, child)

    def test_ordinary_false_tray_type_is_a_noop(self):
        parent = self.env["stock.location"].create(
            {"name": "Ordinary no type", "location_id": self.stock_location.id}
        )
        child = self.env["stock.location"].create(
            {"name": "Child", "location_id": parent.id}
        )
        for value in [False, None]:
            with self.subTest(value=value):
                parent.write({"tray_type_id": value})
                self.assertEqual(parent.child_ids, child)

    def test_archived_cell_click_returns_user_error(self):
        tray = self._tray()
        self._cell_for(tray).active = False
        with self.assertRaises(UserError):
            tray.with_user(self.inventory_user).action_tray_matrix_click(0, 0)

    def test_matrix_click_does_not_match_parent_coordinates(self):
        tray = self._tray(posx=1, posy=1)
        action = tray.with_user(self.inventory_user).action_tray_matrix_click(0, 0)
        self.assertEqual(action["res_id"], self._cell_for(tray).id)

    def test_ancestor_restore_keeps_retired_cells_archived(self):
        shelf = self.env["stock.location"].create(
            {"name": "Shelf", "location_id": self.stock_location.id}
        )
        tray = self._tray(location_id=shelf.id)
        retired = tray.child_ids
        tray.tray_type_id = self._type(1, 2)
        current = tray.child_ids
        shelf.active = False
        shelf.active = True
        self.assertFalse(any(retired.mapped("active")))
        self.assertEqual(tray.child_ids, current)

    def test_pending_detail_destination_prevents_reconfiguration(self):
        tray = self._tray()
        cell = self._cell_for(tray)
        move = self._move(
            self.env.ref("stock.stock_location_suppliers"), self.stock_location
        )
        move._action_assign()
        line = move.move_line_ids
        self.assertEqual(len(line), 1)
        line.with_user(self.inventory_user).location_dest_id = cell
        self.assertEqual(move.location_dest_id, self.stock_location)
        with self.assertRaises(UserError):
            tray.tray_type_id = self._type(1, 1)
        self.assertTrue(cell.active)
        self.assertEqual(line.location_dest_id, cell)

    def test_manually_archived_cell_is_retired_on_reconfiguration(self):
        tray = self._tray()
        old_cell = self._cell_for(tray)
        old_cell.active = False
        tray.tray_type_id = self._type(1, 2)
        current = tray.child_ids
        tray.active = False
        tray.active = True
        self.assertFalse(old_cell.active)
        self.assertEqual(tray.child_ids, current)

    def test_reconfigure_archived_tray_preserves_active_state(self):
        tray = self._tray()
        old_cells = tray.child_ids
        tray.active = False
        tray.tray_type_id = self._type(1, 2)
        self.assertFalse(tray.child_ids)
        all_cells = tray.with_context(active_test=False).child_ids
        current = all_cells - old_cells
        self.assertEqual(len(current), 2)
        self.assertFalse(any(current.mapped("active")))
        tray.active = True
        self.assertFalse(any(old_cells.mapped("active")))
        self.assertEqual(tray.child_ids, current)

    def test_archived_ordinary_children_prevent_conversion(self):
        parent = self.env["stock.location"].create(
            {"name": "Existing archived child", "location_id": self.stock_location.id}
        )
        child = self.env["stock.location"].create(
            {"name": "Original child", "location_id": parent.id, "active": False}
        )
        with self.assertRaises(UserError):
            parent.tray_type_id = self._type()
        self.assertFalse(child.active)
        self.assertEqual(child.location_id, parent)

    def test_tray_creation_does_not_replace_inline_children(self):
        tray_type = self._type()
        with self.assertRaises(UserError):
            self.env["stock.location"].create(
                {
                    "name": "Conflicting inline cells",
                    "location_id": self.stock_location.id,
                    "tray_type_id": tray_type.id,
                    "child_ids": [(0, 0, {"name": "Keep original child"})],
                }
            )

    def test_remove_and_readd_type_preserves_retired_history(self):
        tray = self._tray()
        old_cells = tray.child_ids
        tray.tray_type_id = False
        tray.tray_type_id = self._type(1, 1)
        self.assertEqual(len(tray.child_ids), 1)
        self.assertTrue(old_cells.exists())
        self.assertFalse(any(old_cells.mapped("active")))

    def test_write_conversion_rejects_inline_child_creation(self):
        parent = self.env["stock.location"].create(
            {"name": "Inline conversion", "location_id": self.stock_location.id}
        )
        tray_type = self._type()
        with self.assertRaises(UserError):
            parent.write(
                {
                    "tray_type_id": tray_type.id,
                    "child_ids": [(0, 0, {"name": "Keep ordinary child"})],
                }
            )
        self.assertFalse(parent.tray_type_id)
        self.assertFalse(parent.child_ids)

    def test_write_conversion_rejects_linked_ordinary_child(self):
        parent = self.env["stock.location"].create(
            {"name": "Linked conversion", "location_id": self.stock_location.id}
        )
        child = self.env["stock.location"].create(
            {"name": "Existing child", "location_id": self.stock_location.id}
        )
        tray_type = self._type()
        with self.assertRaises(UserError):
            parent.write({"tray_type_id": tray_type.id, "child_ids": [(4, child.id)]})
        self.assertFalse(parent.tray_type_id)
        self.assertEqual(child.location_id, self.stock_location)

    def test_putaway_rule_does_not_target_a_retired_cell(self):
        tray = self._tray()
        cell = self._cell_for(tray)
        rule = self.env["stock.putaway.rule"].create(
            {
                "product_id": self.test_product.id,
                "location_in_id": self.stock_location.id,
                "location_out_id": cell.id,
            }
        )
        self.assertEqual(
            self.stock_location._get_putaway_strategy(self.test_product, 1), cell
        )
        try:
            with self.cr.savepoint():
                tray.tray_type_id = self._type(1, 1)
        except UserError as error:
            self.assertTrue(str(error))
        target = self.stock_location._get_putaway_strategy(self.test_product, 1)
        self.assertTrue(target.active, "Native putaway still selects a retired cell")
        self.assertTrue(rule.active)

    def test_active_route_does_not_target_a_retired_cell(self):
        tray = self._tray()
        cell = self._cell_for(tray)
        route = self.env["stock.route"].create({"name": "Explicit cell route"})
        rule = self.env["stock.rule"].create(
            {
                "name": "Deliver into cell",
                "route_id": route.id,
                "action": "pull",
                "location_src_id": self.stock_location.id,
                "location_dest_id": cell.id,
                "picking_type_id": self.wh.int_type_id.id,
            }
        )
        try:
            with self.cr.savepoint():
                tray.tray_type_id = self._type(1, 1)
        except UserError as error:
            self.assertTrue(str(error))
        self.assertTrue(rule.active)
        self.assertTrue(rule.location_dest_id.active)

    def test_pending_final_destination_prevents_reconfiguration(self):
        self.wh.reception_steps = "two_steps"
        tray = self._tray()
        cell = self._cell_for(tray)
        intermediate = self.wh.wh_input_stock_loc_id
        move = self._move(
            self.env.ref("stock.stock_location_suppliers"),
            intermediate,
            picking_type=self.wh.in_type_id,
        )
        move.location_final_id = cell
        self.assertEqual(move.location_dest_id, intermediate)
        with self.assertRaises(UserError):
            tray.tray_type_id = self._type(1, 1)
        self.assertTrue(cell.active)
        self.assertEqual(move.location_final_id, cell)

    def test_operation_default_does_not_target_a_retired_cell(self):
        tray = self._tray()
        cell = self._cell_for(tray)
        operation = self.env["stock.picking.type"].create(
            {
                "name": "Cell receipt",
                "code": "incoming",
                "sequence_code": "TCR",
                "default_location_src_id": self.env.ref(
                    "stock.stock_location_suppliers"
                ).id,
                "default_location_dest_id": cell.id,
            }
        )
        try:
            with self.cr.savepoint():
                tray.tray_type_id = self._type(1, 1)
        except UserError as error:
            self.assertTrue(str(error))
        picking = (
            self.env["stock.picking"]
            .with_user(self.inventory_user)
            .create({"picking_type_id": operation.id})
        )
        self.assertTrue(picking.location_dest_id.active)

    def test_orderpoint_does_not_target_a_retired_cell(self):
        tray = self._tray()
        cell = self._cell_for(tray)
        route = self.env["stock.route"].create({"name": "Ancestor replenishment"})
        self.env["stock.rule"].create(
            {
                "name": "Supply stock",
                "route_id": route.id,
                "action": "pull",
                "location_src_id": self.env.ref("stock.stock_location_suppliers").id,
                "location_dest_id": self.stock_location.id,
                "picking_type_id": self.wh.in_type_id.id,
            }
        )
        orderpoint = self.env["stock.warehouse.orderpoint"].create(
            {
                "product_id": self.test_product.id,
                "location_id": cell.id,
                "product_min_qty": 1,
                "product_max_qty": 2,
                "route_id": route.id,
            }
        )
        try:
            with self.cr.savepoint():
                tray.tray_type_id = self._type(1, 1)
        except UserError as error:
            self.assertTrue(str(error))
        self.assertTrue(orderpoint.active)
        self.assertTrue(orderpoint.location_id.active)

    def test_existing_tray_conversion_does_not_retire_new_ordinary_children(self):
        for mode in ["type", "format", "remove"]:
            with self.subTest(mode=mode):
                tray = self._tray()
                child = self.env["stock.location"].create(
                    {
                        "name": "Keep ordinary location",
                        "location_id": self.stock_location.id,
                    }
                )
                field = "cell_name_format" if mode == "format" else "tray_type_id"
                value = self._type(1, 1).id if mode == "type" else False
                if mode == "format":
                    value = "Cell {x}-{y}"
                with self.assertRaises(UserError):
                    tray.write({field: value, "child_ids": [(4, child.id)]})
                self.assertTrue(child.active)
                self.assertEqual(child.location_id, self.stock_location)

    def test_stocked_transit_cell_is_not_retired(self):
        tray = self._tray()
        cell = self._cell_for(tray)
        cell.usage = "transit"
        move = self._move(self.env.ref("stock.stock_location_suppliers"), cell)
        move._action_assign()
        move.quantity = 2
        move.picked = True
        move._action_done()
        try:
            with self.cr.savepoint():
                tray.tray_type_id = self._type(1, 1)
        except UserError as error:
            self.assertTrue(str(error))
        self.assertTrue(cell.active)
        self.assertEqual(
            self.env["stock.quant"]._get_available_quantity(self.test_product, cell), 2
        )

    def test_new_moves_cannot_target_retired_cells_or_descendants(self):
        tray = self._tray()
        old_cell = self._cell_for(tray)
        descendant = self.env["stock.location"].create(
            {"name": "Old subcell", "location_id": old_cell.id}
        )
        tray.tray_type_id = self._type(1, 1)
        for target in old_cell | descendant:
            with self.subTest(target=target.id):
                with self.assertRaises(UserError):
                    self._move(self.env.ref("stock.stock_location_suppliers"), target)

    def test_new_detail_lines_cannot_target_retired_cells(self):
        tray = self._tray()
        old_cell = self._cell_for(tray)
        tray.tray_type_id = self._type(1, 1)
        move = self._move(
            self.env.ref("stock.stock_location_suppliers"), self.stock_location
        )
        with self.assertRaises(UserError):
            self.env["stock.move.line"].with_user(self.inventory_user).create(
                {
                    "move_id": move.id,
                    "product_id": self.test_product.id,
                    "product_uom_id": self.test_product.uom_id.id,
                    "location_id": move.location_id.id,
                    "location_dest_id": old_cell.id,
                    "quantity": 1,
                }
            )

    def test_return_requires_active_destination_and_keeps_history(self):
        tray = self._tray()
        old_cell = self._cell_for(tray)
        self._update_quantity_in_cell(old_cell, self.test_product, 2)
        move = self._move(
            old_cell,
            self.env.ref("stock.stock_location_customers"),
            picking_type=self.wh.out_type_id,
        )
        move._action_assign()
        move.quantity = 2
        move.picked = True
        move._action_done()
        tray.tray_type_id = self._type(1, 1)
        self.wh.out_type_id.return_picking_type_id = False
        model = self.env["stock.return.picking"].with_user(self.inventory_user)
        wizard = model.create({"picking_id": move.picking_id.id})
        wizard.product_return_moves.quantity = 2
        with self.assertRaises(UserError):
            wizard.action_create_returns()
        self.wh.out_type_id.return_picking_type_id = self.wh.in_type_id
        wizard = model.create({"picking_id": move.picking_id.id})
        wizard.product_return_moves.quantity = 2
        result = wizard.action_create_returns()
        returned = self.env["stock.picking"].browse(result["res_id"])
        self.assertEqual(returned.location_dest_id, self.stock_location)
        returned.move_ids.quantity = 2
        returned.move_ids.picked = True
        returned.move_ids.with_user(self.inventory_user)._action_done()
        self.assertEqual(returned.state, "done")
        self.assertEqual(move.location_id, old_cell)

    def test_last_used_putaway_ignores_retired_history(self):
        tray = self._tray()
        old_cell = self._cell_for(tray)
        receipt = self._move(self.env.ref("stock.stock_location_suppliers"), old_cell)
        receipt._action_assign()
        receipt.quantity = 2
        receipt.picked = True
        receipt._action_done()
        delivery = self._move(old_cell, self.env.ref("stock.stock_location_customers"))
        delivery._action_assign()
        delivery.quantity = 2
        delivery.picked = True
        delivery._action_done()
        rule = self.env["stock.putaway.rule"].create(
            {
                "product_id": self.test_product.id,
                "location_in_id": self.stock_location.id,
                "location_out_id": tray.id,
                "sublocation": "last_used",
            }
        )
        self.assertEqual(rule._get_last_used_location(self.test_product), old_cell)
        tray.tray_type_id = self._type(1, 1)
        self.assertFalse(rule._get_last_used_location(self.test_product))
        self.assertEqual(
            self.stock_location._get_putaway_strategy(self.test_product, 1), tray
        )
        self.assertEqual(receipt.move_line_ids.location_dest_id, old_cell)

    def test_unapplied_inventory_count_is_not_retired(self):
        tray = self._tray()
        cell = self._cell_for(tray)
        quant = (
            self.env["stock.quant"]
            .with_context(inventory_mode=True)
            .create(
                {
                    "product_id": self.test_product.id,
                    "location_id": cell.id,
                    "inventory_quantity": 3,
                }
            )
        )
        self.assertEqual(quant.quantity, 0)
        self.assertTrue(quant.inventory_quantity_set)
        try:
            with self.cr.savepoint():
                tray.tray_type_id = self._type(1, 1)
        except UserError as error:
            self.assertTrue(str(error))
        self.assertTrue(cell.active)
        self.assertEqual(quant.inventory_quantity, 3)

    def test_last_used_putaway_ignores_retired_descendants(self):
        tray = self._tray()
        old_cell = self._cell_for(tray)
        child = self.env["stock.location"].create(
            {"name": "Historical subcell", "location_id": old_cell.id}
        )
        for source, destination in [
            (self.env.ref("stock.stock_location_suppliers"), child),
            (child, self.env.ref("stock.stock_location_customers")),
        ]:
            move = self._move(source, destination)
            move._action_assign()
            move.quantity = 2
            move.picked = True
            move._action_done()
        rule = self.env["stock.putaway.rule"].create(
            {
                "product_id": self.test_product.id,
                "location_in_id": self.stock_location.id,
                "location_out_id": tray.id,
                "sublocation": "last_used",
            }
        )
        self.assertEqual(rule._get_last_used_location(self.test_product), child)
        tray.tray_type_id = self._type(1, 1)
        self.assertFalse(rule._get_last_used_location(self.test_product))
        self.assertEqual(
            self.stock_location._get_putaway_strategy(self.test_product, 1), tray
        )

    def test_ordinary_locations_cannot_be_attached_as_extra_cells(self):
        tray = self._tray()
        original_cells = tray.child_ids
        child = self.env["stock.location"].create(
            {"name": "Keep ordinary sibling", "location_id": self.stock_location.id}
        )
        with self.assertRaises(ValidationError):
            child.location_id = tray
        self.assertEqual(child.location_id, self.stock_location)
        self.assertTrue(child.active)
        with self.assertRaises(ValidationError):
            self.env["stock.location"].create(
                {"name": "Extra ordinary cell", "location_id": tray.id}
            )
        self.assertEqual(tray.child_ids, original_cells)

    def test_generated_cells_cannot_be_duplicated(self):
        tray = self._tray()
        cell = self._cell_for(tray)
        with self.assertRaises(ValidationError):
            cell.copy({"name": "Duplicate cell"})
        self.assertEqual(len(tray.child_ids), 6)
        self.assertEqual(tray.action_tray_matrix_click(0, 0)["res_id"], cell.id)

    def test_cell_coordinates_stay_inside_the_grid(self):
        tray = self._tray()
        cell = self._cell_for(tray)
        for x, y in [(0, 1), (4, 1), (1, 3)]:
            with self.subTest(x=x, y=y):
                with self.assertRaises(ValidationError):
                    cell.write({"posx": x, "posy": y})
                self.assertEqual((cell.posx, cell.posy), (1, 1))

    def test_completed_quantity_correction_does_not_restore_retired_stock(self):
        tray = self._tray()
        cell = self._cell_for(tray)
        receipt = self._move(
            self.env.ref("stock.stock_location_suppliers"),
            cell,
            quantity=1,
            picking_type=self.wh.in_type_id,
        )
        receipt._action_assign()
        receipt.quantity = 1
        receipt.picked = True
        receipt._action_done()
        delivery = self._move(
            cell, self.env.ref("stock.stock_location_customers"), quantity=1
        )
        delivery._action_assign()
        delivery.quantity = 1
        delivery.picked = True
        delivery._action_done()
        tray.tray_type_id = self._type(1, 1)
        receipt.picking_id.is_locked = False
        line = receipt.move_line_ids
        try:
            with self.cr.savepoint():
                line.with_user(self.manager).write({"quantity": 2})
                self.assertEqual(
                    self.env["stock.quant"]._get_available_quantity(
                        self.test_product, cell
                    ),
                    0,
                    "Completed correction put stock back into a retired cell",
                )
        except UserError as error:
            self.assertTrue(str(error))
        self.assertEqual(line.quantity, 1)
        self.assertEqual(line.location_dest_id, cell)
        self.assertFalse(cell.active)

    def test_inactive_ordinary_location_cannot_be_attached_to_tray(self):
        tray = self._tray()
        ordinary = self.env["stock.location"].create(
            {
                "name": "Archived ordinary location",
                "location_id": self.stock_location.id,
                "active": False,
            }
        )
        with self.assertRaises(ValidationError):
            ordinary.location_id = tray
        self.assertEqual(ordinary.location_id, self.stock_location)

    def test_ordinary_location_cannot_fill_an_archived_cell_slot(self):
        tray = self._tray()
        self._cell_for(tray).active = False
        ordinary = self.env["stock.location"].create(
            {
                "name": "Ordinary matching coordinates",
                "location_id": self.stock_location.id,
                "posx": 1,
                "posy": 1,
            }
        )
        with self.assertRaises(ValidationError):
            ordinary.location_id = tray
        self.assertEqual(ordinary.location_id, self.stock_location)

    def test_completed_retarget_correction_does_not_reverse_retired_stock(self):
        tray = self._tray()
        old_cell = self._cell_for(tray)
        receipt = self._move(
            self.env.ref("stock.stock_location_suppliers"),
            tray,
            quantity=1,
            picking_type=self.wh.in_type_id,
        )
        receipt._action_assign()
        receipt.move_line_ids.location_dest_id = old_cell
        receipt.quantity = 1
        receipt.picked = True
        receipt._action_done()
        delivery = self._move(
            old_cell, self.env.ref("stock.stock_location_customers"), quantity=1
        )
        delivery._action_assign()
        delivery.quantity = 1
        delivery.picked = True
        delivery._action_done()
        tray.tray_type_id = self._type(1, 1)
        receipt.picking_id.is_locked = False
        line = receipt.move_line_ids
        try:
            with self.cr.savepoint():
                line.with_user(self.manager).location_dest_id = self._cell_for(tray)
                self.assertEqual(
                    sum(old_cell.quant_ids.mapped("quantity")),
                    0,
                    "Retargeting reversed stock at a retired location",
                )
        except UserError as error:
            self.assertTrue(str(error))
        self.assertEqual(line.location_dest_id, old_cell)
        self.assertEqual(sum(old_cell.quant_ids.mapped("quantity")), 0)

    def test_unsaved_smaller_grid_preview_keeps_stock_safe(self):
        tray = self._tray(self._type(2, 3))
        cell = self._cell_for(tray, x=3, y=2)
        self._update_quantity_in_cell(cell, self.test_product, 1)
        smaller = self._type(1, 1)
        preview = self.env["stock.location"].new(
            {"tray_type_id": smaller.id}, origin=tray
        )
        self.assertEqual(preview.tray_matrix, {"selected": [], "cells": [[0]]})
        with self.assertRaises(UserError):
            tray.tray_type_id = smaller
        self.assertEqual(tray.tray_type_id.cols, 3)
        self.assertTrue(cell.active)
        self.assertEqual(sum(cell.quant_ids.mapped("quantity")), 1)

    def test_client_context_cannot_claim_internal_cell_generation(self):
        tray = self._tray()
        self._cell_for(tray).active = False
        model = (
            self.env["stock.location"]
            .with_user(self.manager)
            .with_context(_tray_cell_creation=True)
        )
        with self.assertRaises(ValidationError):
            model.create(
                {
                    "name": "Forged factory call",
                    "location_id": tray.id,
                    "posx": 1,
                    "posy": 1,
                }
            )
