"""Tests du reclassement des passages documentaires."""

import unittest
from unittest.mock import patch

from maintidoc.reranker import rerank


class RerankerTests(unittest.TestCase):
    def setUp(self):
        self.rows = [
            {
                "id": "p1",
                "content": "Description générale du moteur.",
                "metadata": {"page": 1},
                "score": 0.9,
            },
            {
                "id": "p2",
                "content": "Procédure de remplacement du roulement.",
                "metadata": {"page": 4},
                "score": 0.8,
            },
            {
                "id": "p3",
                "content": "Caractéristiques électriques.",
                "metadata": {"page": 7},
                "score": 0.7,
            },
        ]

    def test_mode_off(self):
        with patch("maintidoc.reranker.score_passages") as scorer:
            result = rerank("Question", self.rows, mode="off", top_k=2)

        self.assertEqual(result, self.rows[:2])
        scorer.assert_not_called()

    @patch("maintidoc.reranker.score_passages")
    def test_mode_base(self, scorer):
        scorer.return_value = [0.2, 0.9, 0.4]

        result = rerank(
            "Comment remplacer le roulement ?",
            self.rows,
            mode="base",
            top_k=2,
        )

        self.assertEqual(
            [row["id"] for row in result],
            ["p2", "p3"],
        )

    @patch("maintidoc.reranker.score_passages")
    def test_mode_finetuned(self, scorer):
        scorer.return_value = [0.1, 0.95, 0.3]

        result = rerank(
            "Comment remplacer le roulement ?",
            self.rows,
            mode="finetuned",
            top_k=1,
            model_path="modele-test",
        )

        self.assertEqual(result[0]["id"], "p2")

    @patch("maintidoc.reranker.score_passages")
    def test_preservation_metadata(self, scorer):
        scorer.return_value = [0.1, 0.9, 0.3]

        result = rerank("Question", self.rows, mode="base")

        self.assertEqual(result[0]["metadata"]["page"], 4)
        self.assertEqual(result[0]["score"], 0.8)
        self.assertEqual(result[0]["reranker_score"], 0.9)

    @patch("maintidoc.reranker.score_passages")
    def test_original_rows_not_modified(self, scorer):
        scorer.return_value = [0.1, 0.9, 0.3]

        rerank("Question", self.rows, mode="base")

        self.assertNotIn("reranker_score", self.rows[0])
        self.assertEqual(self.rows[0]["id"], "p1")

    def test_empty_results(self):
        self.assertEqual(rerank("Question", [], mode="base"), [])

    def test_invalid_mode(self):
        with self.assertRaises(ValueError):
            rerank("Question", self.rows, mode="unknown")

    def test_invalid_top_k(self):
        with self.assertRaises(ValueError):
            rerank("Question", self.rows, top_k=0)

    @patch("maintidoc.reranker.score_passages")
    def test_invalid_score_count(self, scorer):
        scorer.return_value = [0.5]

        with self.assertRaises(ValueError):
            rerank("Question", self.rows, mode="base")

    @patch("maintidoc.reranker.score_passages")
    def test_invalid_score(self, scorer):
        scorer.return_value = [0.1, float("nan"), 0.3]

        with self.assertRaises(ValueError):
            rerank("Question", self.rows, mode="base")


if __name__ == "__main__":
    unittest.main()
