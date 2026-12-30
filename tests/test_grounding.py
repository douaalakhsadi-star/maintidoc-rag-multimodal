import unittest

from maintidoc.grounding import UNKNOWN, validate_answer


class GroundingTests(unittest.TestCase):
    def test_grouped_references_keep_every_source(self):
        answer, rows = validate_answer("Fait [S2, S3]. Suite [S1].", [{}, {}, {}])
        self.assertEqual(answer, "Fait [S2] [S3]. Suite [S1].")
        self.assertEqual([row["label"] for row in rows], ["S1", "S2", "S3"])

    def test_group_without_single_citation(self):
        answer, rows = validate_answer("Fait [ S1,S2, S1 ]", [{}, {}])
        self.assertEqual(answer, "Fait [S1] [S2] [S1]")
        self.assertEqual(len(rows), 2)

    def test_invalid_group_fails_even_with_valid_single(self):
        for group in ("[S2, S3]", "[S1, S9]", "[S1,]", "[S1, S2", "[S0, S1]"):
            with self.subTest(group=group):
                self.assertEqual(validate_answer(f"Fait [S1] {group}", [{}]), (UNKNOWN, []))

    def test_group_alone_is_not_an_answer(self):
        self.assertEqual(validate_answer("[S1, S2].", [{}, {}]), (UNKNOWN, []))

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
