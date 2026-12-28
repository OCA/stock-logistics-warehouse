# License AGPL-3.0 or later (https://www.gnu.org/licenses/agpl).

from datetime import timedelta

from lxml import etree

from odoo import Command, fields
from odoo.exceptions import AccessError
from odoo.tests import TransactionCase, new_test_user, tagged

from odoo.addons.base.tests.common import DISABLED_MAIL_CONTEXT


@tagged("post_install", "-at_install")
class TestInventoryZeroScenarios(TransactionCase):
    @classmethod
    def setUpClass(cls):
        super().setUpClass()
        cls.env = cls.env(context=dict(cls.env.context, **DISABLED_MAIL_CONTEXT))
        cls.warehouse = cls.env.ref("stock.warehouse0")
        cls.location = cls.warehouse.lot_stock_id
        cls.product = cls.env["product.product"].create(
            {"name": "Count scenario product", "is_storable": True}
        )
        cls.quant = cls.env["stock.quant"].create(
            {
                "product_id": cls.product.id,
                "location_id": cls.location.id,
                "quantity": 10.0,
            }
        )
        cls.other_location = cls.env["stock.location"].create(
            {
                "name": "Other count location",
                "usage": "internal",
                "location_id": cls.location.id,
                "company_id": cls.env.company.id,
            }
        )
        cls.manager = new_test_user(
            cls.env,
            login="zero_count_manager",
            groups="stock.group_stock_manager,stock.group_production_lot,stock.group_stock_multi_locations",
        )
        cls.operator = new_test_user(
            cls.env,
            login="zero_count_operator",
            groups="stock.group_stock_user,stock.group_production_lot",
        )
        cls.outsider = new_test_user(
            cls.env, login="zero_count_outsider", groups="base.group_user"
        )

    def _quant(self, quantity, product=None, location=None, **values):
        if product is None:
            product = self.env["product.product"].create(
                {"name": "Independent count product", "is_storable": True}
            )
        return self.env["stock.quant"].create(
            {
                "product_id": product.id,
                "location_id": (location or self.location).id,
                "quantity": quantity,
                **values,
            }
        )

    def _request(self, quants, mode="zero", actor=None, **values):
        return (
            self.env["stock.request.count"]
            .with_user(actor or self.manager)
            .create(
                {"quant_ids": [Command.set(quants.ids)], "set_count": mode, **values}
            )
        )

    def _assert_zero_count(self, quant, original_quantity):
        self.assertTrue(quant.inventory_quantity_set)
        self.assertEqual(quant.inventory_quantity, 0.0)
        self.assertAlmostEqual(
            quant.inventory_diff_quantity, -original_quantity, places=6
        )
        self.assertAlmostEqual(quant.quantity, original_quantity, places=6)

    def _warning(self, quants):
        action = quants.with_user(
            self.manager
        ).action_set_inventory_quantity_recount_to_zero()
        self.assertEqual(action["res_model"], "stock.inventory.warning")
        self.assertEqual(action["target"], "new")
        self.assertEqual(set(action["context"]["default_quant_ids"]), set(quants.ids))
        return (
            self.env["stock.inventory.warning"]
            .with_user(self.manager)
            .with_context(**action["context"])
            .create({})
        )

    def test_zero_and_negative_quantities(self):
        for quantity in (0.0, -3.0):
            with self.subTest(quantity=quantity):
                quant = self._quant(quantity)
                self._request(quant).action_request_count()
                self._assert_zero_count(quant, quantity)

    def test_decimal_quantities_preserve_native_precision(self):
        for quantity in (1.25, -2.75, 0.01):
            with self.subTest(quantity=quantity):
                quant = self._quant(quantity)
                self._request(quant).action_request_count()
                self.env.flush_all()
                quant.invalidate_recordset()
                self._assert_zero_count(quant, quantity)

    def test_default_request_keeps_native_empty_count(self):
        wizard = (
            self.env["stock.request.count"]
            .with_user(self.manager)
            .create({"quant_ids": [Command.set(self.quant.ids)]})
        )
        self.assertEqual(wizard.set_count, "empty")
        wizard.action_request_count()
        self.assertFalse(self.quant.inventory_quantity_set)
        self.assertEqual(self.quant.quantity, 10.0)

    def test_normal_request_preserves_existing_count(self):
        self.quant.inventory_quantity = 4.0
        self._request(self.quant, mode="empty").action_request_count()
        self.assertTrue(self.quant.inventory_quantity_set)
        self.assertEqual(self.quant.inventory_quantity, 4.0)
        self.assertEqual(self.quant.quantity, 10.0)

    def test_entered_zero_count_is_not_treated_as_empty(self):
        self.quant.inventory_quantity = 0.0
        self.assertTrue(self.quant.inventory_quantity_set)
        self._request(self.quant).action_request_count()
        self._assert_zero_count(self.quant, 10.0)

    def test_mixed_request_keeps_entered_counts(self):
        self.quant.inventory_quantity = 4.0
        unentered = self._quant(5.0)
        self._request(self.quant | unentered).action_request_count()
        self.assertEqual(self.quant.inventory_quantity, 4.0)
        self._assert_zero_count(unentered, 5.0)

    def test_warning_action_and_cancellation_preserve_counts(self):
        self.quant.inventory_quantity = 4.0
        unentered = self._quant(5.0)
        self._warning(self.quant | unentered)
        self.assertEqual(self.quant.inventory_quantity, 4.0)
        self.assertFalse(unentered.inventory_quantity_set)
        arch = etree.fromstring(
            self.env.ref("stock.inventory_warning_set_view").arch_db.encode()
        )
        self.assertTrue(arch.xpath("//button[@special='cancel']"))
        self.assertTrue(arch.xpath("//button[@name='action_set']"))

    def test_warning_confirmation_retains_zero_count_semantics(self):
        self.quant.inventory_quantity = 4.0
        unentered = self._quant(5.0)
        warning = self._warning(self.quant | unentered)
        warning.action_set()
        self.assertEqual(self.quant.inventory_quantity, 4.0)
        self._assert_zero_count(unentered, 5.0)

    def test_warning_confirmation_with_all_counts_entered(self):
        self.quant.inventory_quantity = 4.0
        warning = self._warning(self.quant)
        warning.action_set()
        self.assertEqual(self.quant.inventory_quantity, 4.0)
        self.assertEqual(self.quant.quantity, 10.0)

    def test_normal_warning_confirmation_retains_current_stock_count(self):
        self.quant.inventory_quantity = 4.0
        unentered = self._quant(5.0)
        action = (
            (self.quant | unentered)
            .with_user(self.manager)
            .action_set_inventory_quantity()
        )
        warning = (
            self.env["stock.inventory.warning"]
            .with_user(self.manager)
            .with_context(**action["context"])
            .create({})
        )
        warning.action_set()
        self.assertEqual(self.quant.inventory_quantity, 4.0)
        self.assertEqual(unentered.inventory_quantity, 5.0)
        self.assertTrue(unentered.inventory_quantity_set)
        self.assertEqual(unentered.quantity, 5.0)

    def test_empty_selection_does_not_modify_other_quants(self):
        self._request(self.env["stock.quant"]).action_request_count()
        self.assertFalse(self.quant.inventory_quantity_set)
        self.assertEqual(self.quant.quantity, 10.0)

    def test_blank_assignee_preserves_assigned_counter(self):
        native_quant = self._quant(10, user_id=self.operator.id)
        zero_quant = self._quant(10, user_id=self.operator.id)
        self._request(native_quant, mode="empty", user_id=False).action_request_count()
        self._request(zero_quant, mode="zero", user_id=False).action_request_count()
        self.assertEqual(native_quant.user_id, self.operator)
        self.assertEqual(
            zero_quant.user_id,
            native_quant.user_id,
            "Blank Assign to must preserve the existing counter, as Leave Empty does.",
        )
        self._assert_zero_count(zero_quant, 10)

    def test_blank_assignee_matches_native_unassigned_counter(self):
        native_quant = self._quant(10, user_id=False)
        zero_quant = self._quant(10, user_id=False)
        self._request(native_quant, mode="empty", user_id=False).action_request_count()
        self._request(zero_quant, mode="zero", user_id=False).action_request_count()
        self.assertFalse(native_quant.user_id)
        self.assertEqual(
            zero_quant.user_id,
            native_quant.user_id,
            "Blank Assign to must leave an unassigned counter unchanged.",
        )
        self._assert_zero_count(zero_quant, 10)

    def test_explicit_replacement_counter_applies(self):
        for assigned in (self.manager, self.env["res.users"]):
            with self.subTest(initial_counter=assigned.id):
                quant = self._quant(10, user_id=assigned.id)
                self._request(
                    quant, mode="zero", user_id=self.operator.id
                ).action_request_count()
                self.assertEqual(quant.user_id, self.operator)
                self._assert_zero_count(quant, 10)

    def test_requested_count_date_and_assignee(self):
        date = fields.Date.today() + timedelta(days=5)
        for mode in ("empty", "zero"):
            with self.subTest(mode=mode):
                quant = self._quant(3.0)
                self._request(
                    quant, mode=mode, user_id=self.operator.id, inventory_date=date
                ).action_request_count()
                self.assertEqual(quant.inventory_date, date)
                self.assertEqual(quant.user_id, self.operator)
                self.assertEqual(quant.quantity, 3.0)
                self.assertEqual(quant.inventory_quantity_set, mode == "zero")

    def test_repeated_requests_do_not_duplicate_stock_records(self):
        quant_ids = (
            self.env["stock.quant"].search([("product_id", "=", self.product.id)]).ids
        )
        move_count = self.env["stock.move"].search_count(
            [("product_id", "=", self.product.id)]
        )
        self._request(self.quant).action_request_count()
        self._request(self.quant).action_request_count()
        self._assert_zero_count(self.quant, 10.0)
        self.assertEqual(
            self.env["stock.quant"].search([("product_id", "=", self.product.id)]).ids,
            quant_ids,
        )
        self.assertEqual(
            self.env["stock.move"].search_count([("product_id", "=", self.product.id)]),
            move_count,
        )

    def test_products_and_locations_remain_scoped(self):
        other_product = self._quant(5.0)
        other_location = self._quant(
            3.0, product=self.product, location=self.other_location
        )
        self._request(self.quant | other_product).action_request_count()
        self._assert_zero_count(self.quant, 10.0)
        self._assert_zero_count(other_product, 5.0)
        self.assertFalse(other_location.inventory_quantity_set)
        self.assertEqual(other_location.quantity, 3.0)

    def _assert_tracked_sibling_behaviour(self, tracking):
        product = self.env["product.product"].create(
            {
                "name": "Tracked count " + tracking,
                "is_storable": True,
                "tracking": tracking,
            }
        )
        lots = self.env["stock.lot"].create(
            [
                {
                    "name": name,
                    "product_id": product.id,
                    "company_id": self.env.company.id,
                }
                for name in ("Count A", "Count B")
            ]
        )
        quantity = 1.0 if tracking == "serial" else 3.0
        selected = self._quant(quantity, product=product, lot_id=lots[0].id)
        sibling = self._quant(quantity, product=product, lot_id=lots[1].id)
        different_location = self._quant(
            1.0, product=product, location=self.other_location, lot_id=lots[0].id
        )
        wizard = self._request(selected)
        self.assertTrue(self.manager.has_group("stock.group_production_lot"))
        self.assertEqual(
            set(wizard._get_quants_to_count().ids), set((selected | sibling).ids)
        )
        wizard.action_request_count()
        self._assert_zero_count(selected, quantity)
        self._assert_zero_count(sibling, quantity)
        self.assertFalse(different_location.inventory_quantity_set)

    def test_lot_request_uses_native_sibling_quants(self):
        self._assert_tracked_sibling_behaviour("lot")

    def test_serial_request_uses_native_sibling_quants(self):
        self._assert_tracked_sibling_behaviour("serial")

    def test_package_and_owner_quants_remain_distinct(self):
        owners = self.env["res.partner"].create(
            [{"name": "Count Owner A"}, {"name": "Count Owner B"}]
        )
        packages = self.env["stock.package"].create(
            [{"name": "Count Package A"}, {"name": "Count Package B"}]
        )
        selected = self._quant(
            2.0, product=self.product, package_id=packages[0].id, owner_id=owners[0].id
        )
        unselected = self._quant(
            4.0, product=self.product, package_id=packages[1].id, owner_id=owners[1].id
        )
        self._request(selected).action_request_count()
        self._assert_zero_count(selected, 2.0)
        self.assertEqual(selected.package_id, packages[0])
        self.assertEqual(selected.owner_id, owners[0])
        self.assertFalse(unselected.inventory_quantity_set)
        self.assertFalse(self.quant.inventory_quantity_set)

    def _foreign_quant(self):
        company = self.env["res.company"].create({"name": "Other Count Company"})
        location = self.env["stock.location"].create(
            {
                "name": "Foreign count stock",
                "usage": "internal",
                "company_id": company.id,
            }
        )
        return company, self._quant(6.0, location=location)

    def test_restricted_company_quants_cannot_be_modified(self):
        _company, foreign = self._foreign_quant()
        for selected in (foreign, self.quant | foreign):
            with self.subTest(quants=selected.ids), self.assertRaises(AccessError):
                self._request(selected).action_request_count()
            self.assertFalse(foreign.inventory_quantity_set)
            self.assertEqual(foreign.quantity, 6.0)
            self.assertFalse(self.quant.inventory_quantity_set)

    def test_enabled_company_quants_can_be_counted(self):
        company, quant = self._foreign_quant()
        self.manager.company_ids = [Command.link(company.id)]
        wizard = (
            self.env["stock.request.count"]
            .with_user(self.manager)
            .with_context(allowed_company_ids=[self.env.company.id, company.id])
            .create({"quant_ids": [Command.set(quant.ids)], "set_count": "zero"})
        )
        wizard.action_request_count()
        self._assert_zero_count(quant, 6.0)
        self.assertEqual(quant.company_id, company)

    def test_manager_can_request_without_superuser(self):
        wizard = self._request(self.quant)
        self.assertFalse(wizard.env.su)
        wizard.action_request_count()
        self._assert_zero_count(self.quant, 10.0)

    def test_inventory_user_can_count_but_cannot_create_manager_wizard(self):
        self.assertFalse(self.operator.has_group("stock.group_stock_manager"))
        self.quant.with_user(
            self.operator
        ).action_set_inventory_quantity_recount_to_zero()
        self._assert_zero_count(self.quant, 10.0)
        with self.assertRaises(AccessError):
            self._request(self.quant, actor=self.operator)

    def test_unprivileged_user_cannot_count_or_request(self):
        with self.assertRaises(AccessError):
            self.quant.with_user(
                self.outsider
            ).action_set_inventory_quantity_recount_to_zero()
        self.assertFalse(self.quant.inventory_quantity_set)
        with self.assertRaises(AccessError):
            self._request(self.quant, actor=self.outsider)

    def test_request_does_not_apply_stock_adjustment(self):
        before = self.env["stock.move"].search_count(
            [("product_id", "=", self.product.id)]
        )
        self._request(self.quant).action_request_count()
        self._assert_zero_count(self.quant, 10.0)
        self.assertEqual(
            self.env["stock.move"].search_count([("product_id", "=", self.product.id)]),
            before,
        )

    def test_applying_zero_count_produces_correct_stock(self):
        for quantity in (10.0, -3.0, 1.25):
            with self.subTest(quantity=quantity):
                quant = self._quant(quantity)
                self._request(quant).action_request_count()
                self._assert_zero_count(quant, quantity)
                result = quant.with_user(self.manager).action_apply_inventory()
                self.assertFalse(result)
                self.assertAlmostEqual(quant.quantity, 0.0, places=6)
                self.assertFalse(quant.inventory_quantity_set)
                moves = self.env["stock.move"].search(
                    [
                        ("product_id", "=", quant.product_id.id),
                        ("is_inventory", "=", True),
                        ("state", "=", "done"),
                    ]
                )
                self.assertEqual(len(moves), 1)

    def test_batch_requests_follow_each_wizard_option(self):
        normal_quant = self._quant(5.0)
        zero = self._request(self.quant)
        normal = self._request(normal_quant, mode="empty")
        (zero | normal).action_request_count()
        self._assert_zero_count(self.quant, 10.0)
        self.assertFalse(normal_quant.inventory_quantity_set)
        self.assertEqual(normal_quant.quantity, 5.0)
