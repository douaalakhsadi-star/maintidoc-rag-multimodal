import unittest

from maintidoc.grounding import UNKNOWN, validate_answer


class GroundingTests(unittest.TestCase):
    def test_invented_reference_is_rejected(self):
        self.assertEqual(
            validate_answer("Une réponse [S9]", [{"content": "preuve"}]), (UNKNOWN, [])
        )

    def test_unsourced_answer_is_rejected(self):
        self.assertEqual(validate_answer("Une réponse plausible", []), (UNKNOWN, []))

    def test_only_cited_sources_are_displayed(self):
        answer, sources = validate_answer(
            "Résultat [S2]", [{"content": "a"}, {"content": "b"}]
        )
        self.assertEqual(answer, "Résultat [S2]")
        self.assertEqual(sources, [{"content": "b", "label": "S2"}])

    def test_mixed_valid_invalid_reference_is_rejected(self):
        self.assertEqual(validate_answer("Résultat [S1] et [S0]", [{}]), (UNKNOWN, []))
