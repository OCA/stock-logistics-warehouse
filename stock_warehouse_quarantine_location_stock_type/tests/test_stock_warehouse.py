# Copyright 2026 Camptocamp SA
# @author Simone Orsi <simahawk@gmail.com>
# License LGPL-3.0 or later (https://www.gnu.org/licenses/lgpl).

from odoo.exceptions import UserError
from odoo.tests import tagged
from odoo.tests.common import TransactionCase


# After every module is loaded: creating a warehouse needs the columns other
# installed modules add
@tagged("post_install", "-at_install")
class TestStockWarehouse(TransactionCase):
    """The quarantine stock type is the warehouse quarantine location."""

    @classmethod
    def setUpClass(cls):
        super().setUpClass()
        cls.warehouse = cls.env["stock.warehouse"].create(
            {"name": "Test Quarantine Stock Type Warehouse", "code": "TQSW"}
        )

    def test_quarantine_stock_type(self):
        """The quarantine stock type maps to the quarantine location, both ways."""
        quarantine_location = self.warehouse.wh_quarantine_stock_loc_id
        self.assertTrue(quarantine_location)
        self.assertEqual(
            self.warehouse._get_location_by_stock_type("quarantine"),
            quarantine_location,
        )
        self.assertEqual(
            self.warehouse._get_location_stock_type(quarantine_location), "quarantine"
        )

    def test_quarantine_stock_type_required(self):
        """A required quarantine stock type without location names the field."""
        self.warehouse.wh_quarantine_stock_loc_id = False
        self.assertFalse(self.warehouse._get_location_by_stock_type("quarantine"))
        with self.assertRaisesRegex(
            UserError,
            "^No Quarantine Location is set on warehouse "
            "Test Quarantine Stock Type Warehouse$",
        ):
            self.warehouse._get_location_by_stock_type("quarantine", required=True)
