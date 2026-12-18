# Copyright 2019 Tecnativa - Ernesto Tejeda
# Copyright 2019 Tecnativa - Pedro M. Baeza
# License AGPL-3.0 or later (https://www.gnu.org/licenses/agpl).

from lxml import html

from odoo import Command
from odoo.exceptions import AccessError
from odoo.tests.common import TransactionCase, new_test_user, tagged
from odoo.tools import format_amount


@tagged("post_install", "-at_install")
class TestStockQuantCostInfo(TransactionCase):
    def setUp(self):
        super().setUp()
        product_obj = self.env["product.product"]
        self.product_1 = product_obj.create(
            {
                "name": "product test 1",
                "type": "consu",
                "standard_price": 1000,
                "is_storable": True,
            }
        )
        self.product_2 = product_obj.create(
            {
                "name": "product test 2",
                "type": "consu",
                "standard_price": 2000,
                "is_storable": True,
            }
        )

    def test_compute_adjustment_cost(self):
        """Tests if the adjustment_cost is correctly computed."""
        quant_prod_1 = self.env["stock.quant"].create(
            {
                "product_id": self.product_1.id,
                "location_id": self.env.ref("stock.stock_location_stock").id,
                "inventory_quantity": 10.0,
            }
        )
        self.assertEqual(quant_prod_1.adjustment_cost, 10000)
        quant_prod_2 = self.env["stock.quant"].create(
            {
                "product_id": self.product_2.id,
                "location_id": self.env.ref("stock.stock_location_stock").id,
                "inventory_quantity": 20.0,
            }
        )
        self.assertEqual(quant_prod_2.adjustment_cost, 40000)

    def test_inventory_report_adjustment_cost(self):
        quants = self.env["stock.quant"].create(
            [
                {
                    "product_id": product.id,
                    "location_id": self.env.ref("stock.stock_location_stock").id,
                    "inventory_quantity": quantity,
                }
                for product, quantity in ((self.product_1, 10), (self.product_2, 20))
            ]
        )
        content, _ = (
            self.env["ir.actions.report"]
            .with_context(lang="en_US")
            ._render_qweb_html("stock.report_inventory", quants.ids)
        )
        document = html.fromstring(content)
        self.assertTrue(document.xpath("//th[normalize-space(.)='Adjustment Cost']"))
        for quant in quants:
            with self.subTest(product=quant.product_id.display_name):
                rows = [
                    row
                    for row in document.xpath("//tbody/tr[td]")
                    if quant.product_id.display_name in row.text_content()
                ]
                self.assertEqual(len(rows), 1)
                expected = format_amount(
                    self.env,
                    quant.adjustment_cost,
                    quant.adjustment_currency_id,
                    lang_code="en_US",
                )
                self.assertEqual(
                    " ".join(rows[0].xpath("./td[last()]")[0].text_content().split()),
                    " ".join(expected.split()),
                )

    def _count_quant(self, product, on_hand, counted, company=None):
        model = self.env["stock.quant"]
        if company:
            model = model.with_company(company)
        location = model.env["stock.location"].create(
            {
                "name": "Adjustment cost test",
                "usage": "internal",
                "company_id": model.env.company.id,
            }
        )
        if on_hand:
            model._update_available_quantity(product, location, on_hand)
        else:
            model.create({"product_id": product.id, "location_id": location.id})
        quant = model.search(
            [("product_id", "=", product.id), ("location_id", "=", location.id)]
        )
        self.assertEqual(len(quant), 1)
        if counted is not None:
            quant.inventory_quantity = counted
        return quant

    def _other_company(self):
        currency = self.env.ref("base.EUR")
        if currency == self.env.company.currency_id:
            currency = self.env.ref("base.USD")
        currency.active = True
        return self.env["res.company"].create(
            {"name": "Other quant cost company", "currency_id": currency.id}
        )

    def test_inventory_difference_boundaries(self):
        for on_hand, counted, price, expected in (
            (5, 8, 10, 30),
            (5, 2, 10, -30),
            (5, 5, 10, 0),
            (5, 8, 0, 0),
            (5, None, 10, 0),
            (5, False, 10, -50),
        ):
            with self.subTest(on_hand=on_hand, counted=counted, price=price):
                self.product_1.standard_price = price
                quant = self._count_quant(self.product_1, on_hand, counted)
                self.assertEqual(quant.adjustment_cost, expected)
                if counted is False:
                    quant.action_clear_inventory_quantity()
                    self.assertFalse(quant.inventory_quantity_set)
                    self.assertEqual(quant.adjustment_cost, 0)

    def test_fractional_cost_currency_precision(self):
        self.product_1.standard_price = 12.345
        quant = self._count_quant(self.product_1, 1.25, 2.75)
        expected = quant.adjustment_currency_id.round(1.5 * 12.345)
        self.assertEqual(quant.adjustment_cost, expected)

    def test_count_and_product_cost_recompute(self):
        self.product_1.standard_price = 10
        quant = self._count_quant(self.product_1, 5, 8)
        self.assertEqual(quant.adjustment_cost, 30)
        quant.inventory_quantity = 2
        self.assertEqual(quant.adjustment_cost, -30)
        self.product_1.standard_price = 20
        self.assertEqual(quant.adjustment_cost, -60)
        quant.action_clear_inventory_quantity()
        self.assertEqual(quant.adjustment_cost, 0)

    def test_multi_company_batch_uses_each_company_cost(self):
        first = self.env.company
        second = self._other_company()
        self.product_1.with_company(first).standard_price = 10
        self.product_1.with_company(second).standard_price = 30
        for caller in (first, second):
            with self.subTest(caller=caller.name):
                locations = self.env["stock.location"].create(
                    [
                        {
                            "name": "Company cost location",
                            "usage": "internal",
                            "company_id": company.id,
                        }
                        for company in (first, second)
                    ]
                )
                quants = (
                    self.env["stock.quant"]
                    .with_company(caller)
                    .create(
                        [
                            {
                                "product_id": self.product_1.id,
                                "location_id": location.id,
                                "inventory_quantity": 2,
                            }
                            for location in locations
                        ]
                    )
                )
                for quant, company, expected in zip(
                    quants, (first, second), (20, 60), strict=True
                ):
                    with self.subTest(company=company.name):
                        self.assertEqual(
                            quant.adjustment_currency_id, company.currency_id
                        )
                        self.assertEqual(quant.adjustment_cost, expected)

    def test_company_price_change_does_not_change_other_company_cost(self):
        first = self.env.company
        second = self._other_company()
        product = self.product_1
        product.with_company(first).standard_price = 10
        product.with_company(second).standard_price = 30
        quant_first = self._count_quant(
            product.with_company(first), 0, 2, company=first
        )
        self.assertEqual(quant_first.adjustment_cost, 20)
        quant_second = self._count_quant(
            product.with_company(second), 0, 2, company=second
        )
        self.assertEqual(quant_second.adjustment_cost, 60)
        product.with_company(first).standard_price = 15
        with self.subTest(changed_company=first.name):
            self.assertEqual(quant_first.adjustment_cost, 30)
            self.assertEqual(quant_second.adjustment_cost, 60)
        product.with_company(second).standard_price = 40
        with self.subTest(changed_company=second.name):
            self.assertEqual(quant_first.adjustment_cost, 30)
            self.assertEqual(quant_second.adjustment_cost, 80)

    def test_inventory_users_list_totals_and_protected_access(self):
        first = self._count_quant(self.product_1, 0, 2)
        second = self._count_quant(self.product_2, 0, 3)
        quants = first | second
        for role in ("user", "manager"):
            with self.subTest(role=role):
                user = new_test_user(
                    self.env,
                    login="quant_cost_" + role,
                    groups="stock.group_stock_" + role,
                    company_id=self.env.company.id,
                )
                records = quants.with_user(user)
                self.assertEqual(
                    records._fields["adjustment_cost"].currency_field,
                    "adjustment_currency_id",
                )
                if "value" in records._fields:
                    if role == "user":
                        for native_field in ("value", "currency_id"):
                            with self.assertRaises(AccessError):
                                records.read([native_field])
                    else:
                        records.read(["value", "currency_id"])
                self.assertEqual(
                    [
                        r["adjustment_cost"]
                        for r in records.read(
                            ["adjustment_cost", "adjustment_currency_id"]
                        )
                    ],
                    [2000, 6000],
                )
                view = records.get_view(
                    view_id=self.env.ref(
                        "stock.view_stock_quant_tree_inventory_editable"
                    ).id,
                    view_type="list",
                )
                arch = html.fromstring(view["arch"])
                self.assertTrue(
                    arch.xpath("//field[@name='adjustment_cost'][@sum='Total']")
                )
                self.assertTrue(arch.xpath("//field[@name='adjustment_currency_id']"))
                totals = records._read_group(
                    [("id", "in", records.ids)], aggregates=["adjustment_cost:sum"]
                )
                self.assertEqual(totals, [(8000,)])
        portal = new_test_user(
            self.env, login="quant_cost_portal", groups="base.group_portal"
        )
        with self.assertRaises(AccessError):
            quants.with_user(portal).read(["adjustment_cost"])

    def test_company_restricted_user_cannot_read_foreign_quant_cost(self):
        quant = self._count_quant(self.product_1, 0, 2)
        company = self._other_company()
        manager = new_test_user(
            self.env,
            login="quant_cost_other_company",
            groups="stock.group_stock_manager",
            company_id=company.id,
            company_ids=[Command.set(company.ids)],
        )
        foreign = quant.with_user(manager).with_context(allowed_company_ids=company.ids)
        self.assertFalse(foreign.search([("id", "=", quant.id)]))
        with self.assertRaises(AccessError):
            foreign.read(["adjustment_cost"])

    def test_apply_inventory_resets_difference_and_cost(self):
        manager = new_test_user(
            self.env,
            login="quant_cost_apply_manager",
            groups="stock.group_stock_manager",
            company_id=self.env.company.id,
        )
        self.product_1.standard_price = 10
        for counted in (8, 2, 0):
            with self.subTest(counted=counted):
                quant = self._count_quant(self.product_1, 5, counted)
                self.assertEqual(quant.adjustment_cost, (counted - 5) * 10)
                action = quant.with_user(manager).action_apply_inventory()
                self.assertFalse(action)
                self.assertEqual(quant.quantity, counted)
                self.assertEqual(quant.inventory_diff_quantity, 0)
                self.assertEqual(quant.adjustment_cost, 0)
