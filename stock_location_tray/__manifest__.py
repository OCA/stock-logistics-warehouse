# Copyright 2019 Camptocamp SA
# License AGPL-3.0 or later (http://www.gnu.org/licenses/agpl.html).
{
    "name": "Location Trays",
    "summary": "Organize a location as a matrix of cells",
    "version": "20.0.1.0.0",
    "category": "Stock",
    "author": "Camptocamp, Odoo Community Association (OCA)",
    "license": "AGPL-3",
    "depends": ["stock", "stock_location_position"],
    "website": "https://github.com/OCA/stock-logistics-warehouse",
    "demo": ["demo/stock_location_tray_type_demo.xml", "demo/stock_location_demo.xml"],
    "data": [
        "security/ir.access.csv",
        "views/stock_location_views.xml",
        "views/stock_location_tray_type_views.xml",
        "views/stock_move_line_views.xml",
    ],
    "assets": {
        "web.assets_backend": [
            "stock_location_tray/static/src/scss/stock_location_tray.scss",
            "stock_location_tray/static/src/js/backend/stock_location_tray.esm.js",
            "stock_location_tray/static/src/js/backend/stock_location_tray.xml",
        ],
        "web.assets_unit_tests": [
            "stock_location_tray/static/tests/location_tray_matrix.test.js",
        ],
    },
    "installable": True,
}
