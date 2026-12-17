import unittest

from experiments.take_attributes import questions, stable, verdict


class AttributeTests(unittest.TestCase):
    def test_invert(self):
        self.assertEqual(stable(["A", "B"]), 0)
        self.assertEqual(stable(["B", "A"]), 1)
        for v in ("A", "B"):
            self.assertIsNone(stable([v, v]))
        for labels in ([], ["A"], ["A", "C"], ["B", "A", "B"]):
            with self.assertRaises(ValueError):
                stable(labels)

    def test_order(self):
        a, b = questions("Red", "Blue")
        self.assertIn("A. Red\nB. Blue", a)
        self.assertIn("A. Blue\nB. Red", b)
        self.assertNotIn("Brief:", a)
        self.assertIn("Brief: A truck", questions("Red", "Blue", "A truck")[0])
        with self.assertRaises(ValueError):
            questions("Red", "Red")

    def test_undecided(self):
        from experiments.take_attributes import reconcile

        self.assertEqual(reconcile(["A", "A", "No", "Yes"]), 1)
        self.assertIsNone(reconcile(["A", "B", "No", "Yes"]))
        self.assertEqual(reconcile(["A", "B", "Yes", "Yes"]), 0)
        self.assertIsNone(reconcile(["B", "B", "No", "No"]))
        with self.assertRaises(ValueError):
            reconcile(["A", "B", "No"])
        self.assertEqual(verdict(0, 0), "match")
        self.assertEqual(verdict(0, 1), "conflict")
        for a, b in ((None, None), (None, 1), (0, None)):
            self.assertEqual(verdict(a, b), "abstain")
