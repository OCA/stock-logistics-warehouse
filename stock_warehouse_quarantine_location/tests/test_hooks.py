# Copyright 2026 Camptocamp SA
# @author Hadrien Huvelle <hadrien.huvelle@camptocamp.com>
# @author Simone Orsi <simahawk@gmail.com>
# License LGPL-3.0 or later (https://www.gnu.org/licenses/lgpl)

from odoo.tests.common import TransactionCase

from .. import post_init_hook


class TestWarehouseLocationsHook(TransactionCase):
    """Warehouses get their quarantine location, on creation or on install."""

    def test_create_missing_locations_creates_quarantine_location(self):
        """A warehouse without a quarantine location gets one.

        Expected: an internal "Quarantine" location under the warehouse view
        location.
        """
        warehouse = self.env.ref("stock.warehouse0")
        warehouse.wh_quarantine_stock_loc_id = False

        warehouse._create_missing_locations({})
        warehouse = self.env["stock.warehouse"].browse(warehouse.id)

        location = warehouse.wh_quarantine_stock_loc_id
        self.assertTrue(location)
        self.assertEqual(location.name, "Quarantine")
        self.assertEqual(location.usage, "internal")
        self.assertEqual(location.location_id, warehouse.view_location_id)

    def test_post_init_hook_backfills_missing_quarantine_locations(self):
        """Installing the module gives existing warehouses a quarantine location."""
        warehouse = self.env.ref("stock.warehouse0")
        warehouse.wh_quarantine_stock_loc_id = False

        post_init_hook(self.env)
        warehouse = self.env["stock.warehouse"].browse(warehouse.id)

        self.assertTrue(warehouse.wh_quarantine_stock_loc_id)
