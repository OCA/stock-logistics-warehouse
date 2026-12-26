# Copyright 2022 ACSONE SA/NV
# License AGPL-3.0 or later (https://www.gnu.org/licenses/agpl).

from lxml import etree

from odoo.tests.common import new_test_user

from odoo.addons.base.tests.common import BaseCommon


class TestStockLocationZone(BaseCommon):
    @classmethod
    def setUpClass(cls):
        super().setUpClass()
        cls.location_obj = cls.env["stock.location"]
        # Create the following structure:
        # # [Zone Location]
        # # # [Area Location]
        # # # # [Bin Location]
        cls.location_zone = cls.location_obj.create(
            {
                "name": "Zone Location",
                "is_zone": True,
            }
        )
        cls.location_area = cls.location_obj.create(
            {"name": "Area Location", "location_id": cls.location_zone.id}
        )
        cls.location_bin = cls.location_obj.create(
            {"name": "Bin Location", "location_id": cls.location_area.id}
        )
        cls.scrap_location = cls.location_obj.create(
            {
                "name": "Scrap Location",
                "usage": "inventory",
            }
        )
        cls.stock_location = cls.env.ref("stock.warehouse0").lot_stock_id

    def test_location_kind(self):
        self.assertEqual("zone", self.location_zone.location_kind)
        self.assertEqual("area", self.location_area.location_kind)
        self.assertEqual("bin", self.location_bin.location_kind)
        self.assertEqual("stock", self.stock_location.location_kind)
        self.assertEqual("other", self.scrap_location.location_kind)

    def test_location_zone(self):
        # Check that Zone Location has:
        # # The zone location as self
        # # No area location
        self.assertEqual(
            self.location_zone.zone_location_id,
            self.location_zone,
        )
        self.assertFalse(self.location_zone.area_location_id)
        # Check that Area Location has:
        # # The zone location is Zone Location
        # # The area location is self
        self.assertEqual(self.location_zone, self.location_area.zone_location_id)
        self.assertEqual(self.location_area, self.location_area.area_location_id)
        # Check the Bin Location
        # # The zone location is Zone Location
        # # The area location is Area Location
        self.assertEqual(self.location_zone, self.location_bin.zone_location_id)
        self.assertEqual(self.location_area, self.location_bin.area_location_id)

    def test_zone_flag_recomputes_descendants(self):
        locations = self.location_zone | self.location_area | self.location_bin
        self.location_zone.is_zone = False
        self.assertFalse(locations.mapped("zone_location_id"))
        self.assertFalse(locations.mapped("area_location_id"))
        self.assertEqual(set(locations.mapped("location_kind")), {"other"})

        self.location_zone.is_zone = True
        self.assertEqual(self.location_bin.zone_location_id, self.location_zone)
        self.assertEqual(self.location_bin.area_location_id, self.location_area)
        self.assertEqual(self.location_zone.location_kind, "zone")
        self.assertEqual(self.location_area.location_kind, "area")
        self.assertEqual(self.location_bin.location_kind, "bin")

    def test_reparenting_area_updates_descendants(self):
        second_zone = self.location_obj.create({"name": "Second Zone", "is_zone": True})
        self.location_area.location_id = second_zone

        # Check stored results after flushing and clearing the ORM cache.
        self.env.flush_all()
        self.env.invalidate_all()

        self.assertEqual(self.location_area.zone_location_id, second_zone)
        self.assertEqual(self.location_bin.zone_location_id, second_zone)
        self.assertEqual(self.location_area.area_location_id, self.location_area)
        self.assertEqual(self.location_bin.area_location_id, self.location_area)
        self.assertEqual(self.location_area.location_kind, "area")
        self.assertEqual(self.location_bin.location_kind, "bin")

    def test_moving_outside_zone_clears_relations(self):
        outside = self.location_obj.create({"name": "Outside Zone"})
        self.location_area.location_id = outside

        descendants = self.location_area | self.location_bin
        self.assertFalse(descendants.mapped("zone_location_id"))
        self.assertFalse(descendants.mapped("area_location_id"))
        self.assertEqual(set(descendants.mapped("location_kind")), {"other"})

    def test_nested_zone_uses_nearest_zone(self):
        self.location_area.is_zone = True

        self.assertEqual(self.location_area.zone_location_id, self.location_area)
        self.assertFalse(self.location_area.area_location_id)
        self.assertEqual(self.location_area.location_kind, "zone")
        self.assertEqual(self.location_bin.zone_location_id, self.location_area)
        self.assertEqual(self.location_bin.area_location_id, self.location_bin)
        self.assertEqual(self.location_bin.location_kind, "bin")

        self.location_area.is_zone = False
        self.assertEqual(self.location_bin.zone_location_id, self.location_zone)
        self.assertEqual(self.location_bin.area_location_id, self.location_area)

    def test_child_creation_and_removal_reclassifies_bin(self):
        child = self.location_obj.create(
            {
                "name": "Child of Bin",
                "location_id": self.location_bin.id,
            }
        )
        self.assertEqual(self.location_bin.location_kind, "area")
        self.assertEqual(child.location_kind, "bin")
        self.assertEqual(child.zone_location_id, self.location_zone)
        self.assertEqual(child.area_location_id, self.location_area)

        child.unlink()
        self.assertEqual(self.location_bin.location_kind, "bin")

    def test_archiving_child_reclassifies_parent(self):
        self.env.flush_all()
        self.env.invalidate_all()
        self.assertEqual(self.location_area.location_kind, "area")
        self.assertEqual(self.location_area.child_ids, self.location_bin)

        for active, expected in ((False, "bin"), (True, "area")):
            with self.subTest(active=active):
                self.location_bin.active = active
                self.env.flush_all()
                self.env.invalidate_all()
                self.assertEqual(bool(self.location_area.child_ids), active)
                self.assertEqual(
                    self.location_area.location_kind,
                    expected,
                    "The saved location kind must follow child archive/restore.",
                )

    def test_inventory_user_can_read_zone_fields_and_views(self):
        user = new_test_user(
            self.env,
            login="stock_zone_inventory_user",
            groups=("stock.group_stock_user,stock.group_stock_multi_locations"),
            context={"no_reset_password": True},
        )
        self.assertFalse(user.has_group("stock.group_stock_manager"))
        self.assertFalse(user.has_group("base.group_system"))

        locations = (
            self.location_zone | self.location_area | self.location_bin
        ).with_user(user)
        self.assertFalse(locations.env.su)
        locations.check_access("read")

        names = [
            "is_zone",
            "zone_location_id",
            "area_location_id",
            "location_kind",
        ]
        self.assertTrue(set(names) <= set(locations.fields_get(names)))
        values = locations.read(names)
        kinds = {value["id"]: value["location_kind"] for value in values}
        self.assertEqual(
            kinds,
            {
                self.location_zone.id: "zone",
                self.location_area.id: "area",
                self.location_bin.id: "bin",
            },
        )

        for view_type, reference in (
            ("form", "stock.view_location_form"),
            ("search", "stock.view_location_search"),
        ):
            with self.subTest(view_type=view_type):
                result = locations.get_view(
                    view_id=self.env.ref(reference).id,
                    view_type=view_type,
                )
                architecture = etree.fromstring(result["arch"])
                for name in names:
                    self.assertTrue(
                        architecture.xpath(".//field[@name=$name]", name=name),
                        f"{name} missing from {view_type} view",
                    )
