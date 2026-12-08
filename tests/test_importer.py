import unittest

from inventory_tracker.importer import (
    import_products_csv_text,
    is_valid_sku,
    validate_sku,
)


class TestValidateSku(unittest.TestCase):
    def test_valid_skus(self):
        self.assertEqual(validate_sku("abc-123"), "ABC-123")
        self.assertEqual(validate_sku(" SKU_001 "), "SKU_001")
        self.assertTrue(is_valid_sku("A12"))

    def test_invalid_skus(self):
        for bad in ["", "AB", "-ABC", "A B C", "中文SKU", "A" * 33]:
            self.assertFalse(is_valid_sku(bad), bad)
            with self.assertRaises(ValueError):
                validate_sku(bad)


class TestImportCsv(unittest.TestCase):
    def test_import_ok(self):
        text = (
            "sku,name,safety_stock,initial_stock,unit_cost,category\n"
            "SKU-001,无线鼠标,20,100,49.9,外设\n"
            "SKU-002,机械键盘,10,50,199,外设\n"
        )
        result = import_products_csv_text(text)
        self.assertTrue(result.ok)
        self.assertEqual(set(result.products), {"SKU-001", "SKU-002"})
        self.assertEqual(result.products["SKU-001"].safety_stock, 20)
        self.assertEqual(result.products["SKU-002"].unit_cost, 199.0)

    def test_optional_columns_default(self):
        text = "sku,name\nSKU-001,无线鼠标\n"
        result = import_products_csv_text(text)
        self.assertTrue(result.ok)
        p = result.products["SKU-001"]
        self.assertEqual((p.safety_stock, p.initial_stock, p.unit_cost, p.category), (0, 0, 0.0, ""))

    def test_bad_rows_collected_not_fatal(self):
        text = (
            "sku,name,safety_stock,initial_stock\n"
            "SKU-001,无线鼠标,20,100\n"
            "bad sku!,坏行,5,5\n"
            "SKU-001,重复SKU,5,5\n"
            "SKU-003,负库存,-1,5\n"
            "SKU-004,,5,5\n"
            "SKU-005,正常品,3,7\n"
        )
        result = import_products_csv_text(text)
        self.assertEqual(set(result.products), {"SKU-001", "SKU-005"})
        self.assertEqual(len(result.errors), 4)
        self.assertEqual([e.line_number for e in result.errors], [3, 4, 5, 6])

    def test_missing_required_column(self):
        result = import_products_csv_text("sku,price\nSKU-001,10\n")
        self.assertEqual(result.products, {})
        self.assertEqual(len(result.errors), 1)
        self.assertIn("name", result.errors[0].reason)

    def test_empty_text(self):
        result = import_products_csv_text("")
        self.assertEqual(result.products, {})
        self.assertEqual(len(result.errors), 1)

    def test_non_integer_stock_rejected(self):
        text = "sku,name,initial_stock\nSKU-001,鼠标,1.5\n"
        result = import_products_csv_text(text)
        self.assertEqual(len(result.errors), 1)
        self.assertIn("initial_stock", result.errors[0].reason)


if __name__ == "__main__":
    unittest.main()
