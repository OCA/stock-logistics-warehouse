# Copyright 2023 ACSONE SA/NV
# License AGPL-3.0 or later (https://www.gnu.org/licenses/agpl).

from odoo.tests import tagged

from odoo.addons.base.tests.common import BaseCommon


@tagged("post_install", "-at_install")
class TestStockStorageCategoryCapacity(BaseCommon):
    @classmethod
    def setUpClass(cls):
        super().setUpClass()
        cls.product = cls.env["product.product"].create(
            {
                "name": "Product Test",
            }
        )

    def test_storage_capacity_display_package(self):
        package_type = self.env["stock.package.type"].create(
            {
                "name": "Super Pallet",
            }
        )
        stor_category = self.env["stock.storage.category"].create(
            {
                "name": "Super Storage Category",
                "max_weight": 100,
            }
        )
        stor_capacity = self.env["stock.storage.category.capacity"].create(
            {
                "storage_category_id": stor_category.id,
                "package_type_id": package_type.id,
                "quantity": 1,
            }
        )

        self.assertEqual(
            stor_capacity.display_name,
            "Super Storage Category x 1.0 (Package: Super Pallet)",
        )

    def test_storage_capacity_display_product(self):
        stor_category = self.env["stock.storage.category"].create(
            {
                "name": "Super Storage Category",
                "max_weight": 100,
            }
        )
        stor_capacity = self.env["stock.storage.category.capacity"].create(
            {
                "storage_category_id": stor_category.id,
                "product_id": self.product.id,
                "quantity": 1,
            }
        )

        self.assertEqual(
            stor_capacity.display_name,
            "Super Storage Category x 1.0 (Product: Product Test)",
        )

    def test_storage_capacity_display_both(self):
        package_type = self.env["stock.package.type"].create(
            {
                "name": "Super Pallet",
            }
        )
        stor_category = self.env["stock.storage.category"].create(
            {
                "name": "Super Storage Category",
                "max_weight": 100,
            }
        )
        stor_capacity = self.env["stock.storage.category.capacity"].create(
            {
                "storage_category_id": stor_category.id,
                "product_id": self.product.id,
                "package_type_id": package_type.id,
                "quantity": 1,
            }
        )

        self.assertEqual(
            stor_capacity.display_name,
            (
                "Super Storage Category x 1.0 "
                "(Product: Product Test - Package: Super Pallet)"
            ),
        )

    def test_display_name_uses_requested_language(self):
        """Switch languages on the same capacity without clearing its cache."""
        italian = self.env["res.lang"]._activate_lang("it_IT")
        self.assertTrue(italian, "Italian must be available for this regression.")
        package_type = self.env["stock.package.type"].create(
            {"name": "Language Pallet"}
        )
        cases = (
            (
                "product",
                {"product_id": self.product.id},
                ["Product: Product Test"],
                ["Prodotto: Product Test"],
            ),
            (
                "package",
                {"package_type_id": package_type.id},
                ["Package: Language Pallet"],
                ["Collo: Language Pallet"],
            ),
            (
                "combined",
                {
                    "product_id": self.product.id,
                    "package_type_id": package_type.id,
                },
                ["Product: Product Test", "Package: Language Pallet"],
                ["Prodotto: Product Test", "Collo: Language Pallet"],
            ),
        )
        for case, values, english_attributes, italian_attributes in cases:
            with self.subTest(case=case):
                category = self.env["stock.storage.category"].create(
                    {"name": "Language Storage", "max_weight": 100}
                )
                capacity = self.env["stock.storage.category.capacity"].create(
                    {
                        "storage_category_id": category.id,
                        "quantity": 1,
                        **values,
                    }
                )
                english_capacity = capacity.with_context(lang="en_US")
                italian_capacity = capacity.with_context(lang="it_IT")
                self.assertEqual(
                    italian_capacity._get_display_name_attributes(),
                    italian_attributes,
                    "Italian labels must work before checking the display-name cache.",
                )
                english_name = (
                    f"Language Storage x 1.0 ({' - '.join(english_attributes)})"
                )
                italian_name = (
                    f"Language Storage x 1.0 ({' - '.join(italian_attributes)})"
                )
                self.assertEqual(english_capacity.display_name, english_name)
                self.assertEqual(
                    italian_capacity.display_name,
                    italian_name,
                    "Switching to Italian must not reuse the cached English name.",
                )
                self.assertEqual(
                    english_capacity.display_name,
                    english_name,
                    "Switching back must preserve the English name.",
                )
