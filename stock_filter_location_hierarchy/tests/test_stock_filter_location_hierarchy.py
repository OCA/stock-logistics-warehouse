from odoo.addons.base.tests.common import BaseCommon


class StockFilterLocationHierarchy(BaseCommon):
    @classmethod
    def setUpClass(cls):
        super().setUpClass()
        cls.warehouse = cls.env.ref("stock.warehouse0")
        cls.stock_location = cls.env["stock.location"].create(
            {
                "name": "stock_location",
                "usage": "internal",
                "location_id": cls.warehouse.lot_stock_id,
            }
        )

        cls.stock_child1 = cls.env["stock.location"].create(
            {
                "name": "stockChild1",
                "usage": "internal",
                "location_id": cls.stock_location,
            }
        )
        cls.stock_child2 = cls.env["stock.location"].create(
            {
                "name": "stockChild2",
                "usage": "internal",
                "location_id": cls.stock_location,
            }
        )
        cls.stock_subchild1 = cls.env["stock.location"].create(
            {
                "name": "stockSubchild1",
                "usage": "internal",
                "location_id": cls.stock_child2,
            }
        )

    def test_compute_first_level_location(self):
        self.assertEqual(self.stock_location.warehouse_id, self.warehouse)
        self.assertEqual(
            self.stock_location.first_level_location_id, self.stock_location
        )
        self.assertEqual(self.stock_child1.first_level_location_id, self.stock_location)
        self.assertEqual(self.stock_child2.first_level_location_id, self.stock_location)
        self.assertEqual(
            self.stock_subchild1.first_level_location_id, self.stock_location
        )
        # Update warehouse 'lot_stock_id'
        self.warehouse.lot_stock_id = self.stock_location
        self.assertFalse(self.stock_location.first_level_location_id)
        self.assertEqual(self.stock_child1.first_level_location_id, self.stock_child1)
        self.assertEqual(self.stock_child2.first_level_location_id, self.stock_child2)
        self.assertEqual(
            self.stock_subchild1.first_level_location_id, self.stock_child2
        )
        # Update first_level_location_id
        self.stock_child2.first_level_location_id = self.stock_child1
        self.assertEqual(
            self.stock_subchild1.first_level_location_id, self.stock_child1
        )
