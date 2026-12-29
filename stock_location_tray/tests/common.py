# Copyright 2019 Camptocamp SA
# License AGPL-3.0 or later (http://www.gnu.org/licenses/agpl).

from odoo.tests.common import TransactionCase
from odoo.tools.convert import convert_file


def load_demo_fixture(env, module, filenames, required_xmlids):
    """Load module fixtures in the test transaction if demo is absent."""
    present = []
    for xmlid in required_xmlids:
        record = env.ref(xmlid, raise_if_not_found=False)
        present.append(bool(record and record.exists()))
    if all(present):
        return
    if any(present):
        raise AssertionError(f"Incomplete demo fixture for {module}")
    # Odoo.sh can execute tests before its separate force-demo step.
    # Do not commit or enable global demo loading from a test.
    demo_env = env(su=True, context=dict(env.context, install_demo=True))
    idref = {}
    for filename in filenames:
        convert_file(demo_env, module, filename, idref, mode="init", noupdate=True)
        demo_env.cr.flush()
    for xmlid in required_xmlids:
        assert env.ref(xmlid).exists(), xmlid


def load_tray_demo(env):
    load_demo_fixture(
        env,
        "stock_location_tray",
        ("demo/stock_location_tray_type_demo.xml", "demo/stock_location_demo.xml"),
        (
            "stock_location_tray.stock_location_tray_type_small_8x",
            "stock_location_tray.stock_location_tray_demo",
            "stock_location_tray.stock_location_tray_demo_x3y2",
        ),
    )


class LocationTrayTypeCase(TransactionCase):
    @classmethod
    def setUpClass(cls):
        super().setUpClass()
        load_tray_demo(cls.env)
        cls.wh = cls.env.ref("stock.warehouse0")
        cls.stock_location = cls.env.ref("stock.stock_location_stock")
        cls.product = cls.env["product.product"].create(
            {"name": "Tray test product", "type": "consu", "is_storable": True}
        )
        cls.tray_location = cls.env.ref("stock_location_tray.stock_location_tray_demo")
        cls.tray_type_small_8x = cls.env.ref(
            "stock_location_tray.stock_location_tray_type_small_8x"
        )
        cls.tray_type_small_32x = cls.env.ref(
            "stock_location_tray.stock_location_tray_type_small_32x"
        )

    def _create_tray_z(self, tray_type=None):
        tray_type = tray_type or self.tray_type_small_8x
        tray_z = self.env["stock.location"].create(
            {
                "name": "Tray Z",
                "location_id": self.stock_location.id,
                "usage": "internal",
                "tray_type_id": tray_type.id,
            }
        )
        return tray_z

    def _cell_for(self, tray, x=1, y=1):
        cell = self.env["stock.location"].search(
            [("location_id", "=", tray.id), ("posx", "=", x), ("posy", "=", y)]
        )
        self.assertEqual(len(cell), 1, f"Cell x{x}y{y} not found for {tray.name}")
        return cell

    def _update_quantity_in_cell(self, cell, product, quantity):
        self.env["stock.quant"]._update_available_quantity(product, cell, quantity)
