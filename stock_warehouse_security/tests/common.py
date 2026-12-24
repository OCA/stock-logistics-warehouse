from odoo.fields import Command
from odoo.tests import new_test_user

from odoo.addons.base.tests.common import BaseCommon


class TestStockCommon(BaseCommon):
    @classmethod
    def setUpClass(cls):
        super().setUpClass()

        cls.company_1 = cls.env.company
        cls.company_2 = cls.env["res.company"].create({"name": "company 2"})
        cls.warehouse_0 = cls.env["stock.warehouse"].search(
            [("company_id", "=", cls.company_1.id)], limit=1
        )
        cls.warehouse_1 = cls.env["stock.warehouse"].create(
            {
                "name": "Warehouse 1",
                "company_id": cls.company_1.id,
                "reception_steps": "one_step",
                "delivery_steps": "pick_ship",
                "code": "WH1",
            }
        )
        cls.warehouse_2 = cls.env["stock.warehouse"].create(
            {
                "name": "Warehouse 2",
                "company_id": cls.company_1.id,
                "reception_steps": "one_step",
                "delivery_steps": "pick_ship",
                "code": "WH2",
            }
        )
        cls.warehouse_3 = cls.env["stock.warehouse"].create(
            {
                "name": "Warehouse 3 - company 2",
                "company_id": cls.company_2.id,
                "reception_steps": "one_step",
                "delivery_steps": "pick_ship",
                "code": "WH3",
            }
        )
        cls.warehouses = cls.warehouse_1 | cls.warehouse_2 | cls.warehouse_3
        cls.suppliers_location = cls.env.ref("stock.stock_location_suppliers")
        cls.customers_location = cls.env.ref("stock.stock_location_customers")

        cls.stock_user_c1_wh12 = new_test_user(
            cls.env,
            login="stock_user_c1_wh12",
            groups="stock.group_stock_user",
            warehouse_ids=[],
            company_ids=[Command.set(cls.company_1.ids)],
        )
        cls.stock_user_c12_wh2 = new_test_user(
            cls.env,
            login="stock_user_c12_wh2",
            groups="stock.group_stock_user",
            warehouse_ids=[Command.set(cls.warehouse_2.ids)],
            company_ids=[Command.set((cls.company_1 | cls.company_2).ids)],
        )
        cls.stock_user_c12_wh23 = new_test_user(
            cls.env,
            login="stock_user_c12_wh23",
            groups="stock.group_stock_user",
            warehouse_ids=[Command.set((cls.warehouse_2 | cls.warehouse_3).ids)],
            company_ids=[Command.set((cls.company_1 | cls.company_2).ids)],
        )
        cls.product = cls.env["product.product"].create(
            {
                "name": "Product for test",
                "type": "consu",
                "is_storable": True,
            }
        )
        cls.stock_picking_wh_1 = cls._create_picking(
            cls.warehouse_1, location_src=cls.suppliers_location
        )
        cls.stock_picking_wh_2 = cls._create_picking(
            cls.warehouse_2, location_src=cls.suppliers_location
        )
        cls.stock_picking_wh_3 = cls._create_picking(
            cls.warehouse_3, location_src=cls.suppliers_location
        )
        for wh in cls.warehouses:
            cls.env["stock.warehouse.orderpoint"].with_company(wh.company_id).create(
                {
                    "name": f"RR for {wh.name}",
                    "warehouse_id": wh.id,
                    "location_id": wh.lot_stock_id.id,
                    "product_id": cls.product.id,
                    "product_min_qty": 1,
                    "product_max_qty": 5,
                }
            )

    @classmethod
    def _create_picking(
        cls,
        warehouse,
        picking_type=None,
        location_src=None,
        location_dest=None,
        env=None,
    ):
        picking_type = picking_type or warehouse.in_type_id
        location_src = location_src or picking_type.default_location_src_id
        location_dest = location_dest or picking_type.default_location_dest_id
        location_src.ensure_one()
        location_dest.ensure_one()
        env = env or cls.env
        return (
            env["stock.picking"]
            .with_company(warehouse.company_id)
            .create(
                {
                    "picking_type_id": picking_type.id,
                    "location_id": location_src.id,
                    "location_dest_id": location_dest.id,
                    "move_ids": [
                        Command.create(
                            {
                                "product_id": cls.product.id,
                                "product_uom_qty": 5.0,
                                "uom_id": cls.product.uom_id.id,
                            }
                        ),
                    ],
                }
            )
        )
