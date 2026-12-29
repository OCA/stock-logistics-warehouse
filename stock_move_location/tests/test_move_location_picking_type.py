# Copyright 2026 ForgeFlow S.L. (https://www.forgeflow.com)
# License AGPL-3.0 or later (http://www.gnu.org/licenses/agpl)

from odoo.tests import Form

from .test_common import TestsCommon


class TestMoveLocationPickingType(TestsCommon):
    @classmethod
    def setUpClass(cls):
        super().setUpClass()
        cls.picking_obj = cls.env["stock.picking"]
        cls.warehouse = cls.env.ref("stock.warehouse0")
        cls.area = cls._create_location("Area")
        cls.zone_a = cls._create_location("Zone A", cls.area)
        cls.bin_a = cls._create_location("Bin A1", cls.zone_a)
        cls.zone_b = cls._create_location("Zone B", cls.area)
        cls.bin_b = cls._create_location("Bin B1", cls.zone_b)
        cls.zone_c = cls._create_location("Zone C", cls.area)
        cls.zone_d = cls._create_location("Zone D", cls.area)
        cls.type_a_b = cls._create_picking_type("A2B", cls.zone_a, cls.zone_b, 1)
        cls.type_a_c = cls._create_picking_type("A2C", cls.zone_a, cls.zone_c, 2)
        cls.type_area = cls._create_picking_type("AREA", cls.area, cls.area, 0)

    @classmethod
    def _create_location(cls, name, parent=None):
        return cls.location_obj.create(
            {
                "name": name,
                "usage": "internal",
                "company_id": cls.company.id,
                "location_id": parent.id if parent else False,
            }
        )

    @classmethod
    def _create_picking_type(cls, code, source, destination, sequence):
        return cls.env["stock.picking.type"].create(
            {
                "name": code,
                "code": "internal",
                "sequence_code": code,
                "sequence": sequence,
                "warehouse_id": cls.warehouse.id,
                "default_location_src_id": source.id,
                "default_location_dest_id": destination.id,
            }
        )

    def _move(self, wizard_form):
        action = wizard_form.save().action_move_location()
        return self.picking_obj.browse(action["res_id"])

    def test_picking_type_follows_destination(self):
        self.set_product_amount(self.product_no_lots, self.zone_a, 10)
        wizard_form = Form(self.wizard_obj)
        wizard_form.origin_location_id = self.zone_a
        self.assertEqual(wizard_form.picking_type_id, self.type_a_b)
        wizard_form.destination_location_id = self.zone_c
        self.assertEqual(wizard_form.picking_type_id, self.type_a_c)
        wizard_form.destination_location_id = self.bin_b
        self.assertEqual(wizard_form.picking_type_id, self.type_a_b)
        wizard_form.destination_location_id = self.zone_d
        self.assertEqual(wizard_form.picking_type_id, self.type_area)
        picking = self._move(wizard_form)
        self.assertEqual(picking.picking_type_id, self.type_area)
        self.assertEqual(picking.state, "done")
        self.check_product_amount(self.product_no_lots, self.zone_d, 10)

    def test_picking_type_without_match(self):
        self.set_product_amount(self.product_no_lots, self.bin_a, 10)
        wizard_form = Form(self.wizard_obj)
        wizard_form.origin_location_id = self.bin_a
        wizard_form.destination_location_id = self.zone_c
        self.assertEqual(wizard_form.picking_type_id, self.type_a_c)
        wizard_form.destination_location_id = self.internal_loc_2
        self.assertEqual(wizard_form.picking_type_id, self.type_a_b)
        wizard_form.picking_type_id = self.type_a_c
        picking = self._move(wizard_form)
        self.assertEqual(picking.picking_type_id, self.type_a_c)
        self.assertEqual(picking.state, "done")
        self.check_product_amount(self.product_no_lots, self.internal_loc_2, 10)
