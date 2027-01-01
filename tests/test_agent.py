"""Tests de la boucle LangChain sans services externes."""

import json
import unittest
from unittest.mock import patch

from langchain_core.language_models.chat_models import BaseChatModel
from langchain_core.messages import AIMessage, ToolMessage
from langchain_core.outputs import ChatGeneration, ChatResult

from maintidoc.agent import ask
from maintidoc.grounding import ABSENT, CLARIFY, UNKNOWN


class ScriptedModel(BaseChatModel):
    """Modèle simulé pour tester les différentes étapes du RAG."""

    empty: bool = False
    missing: bool = False
    wrong_price: bool = False

    @property
    def _llm_type(self):
        return "test-scripted"

    def bind_tools(self, tools, **kwargs):
        return self

    def _generate(
        self,
        messages,
        stop=None,
        run_manager=None,
        **kwargs,
    ):
        payload = {}

        # Identifier la phase à partir des données JSON.
        if messages and isinstance(messages[-1].content, str):
            try:
                data = json.loads(messages[-1].content)

                if isinstance(data, dict):
                    payload = data

            except json.JSONDecodeError:
                pass

        # Vérification sémantique.
        if "preuves" in payload and "reponse" in payload:
            message = AIMessage(content="OUI")

        # Génération de la réponse documentaire.
        elif "sources" in payload and "question" in payload:
            if self.missing:
                message = AIMessage(content="INFORMATION ABSENTE")

            elif self.wrong_price:
                message = AIMessage(content="La puissance du moteur est de 15 kW [S1].")

            else:
                message = AIMessage(content="La valeur dans le tableau est 28.4 [S1].")

        # Fin de la recherche documentaire.
        elif self.empty or any(isinstance(m, ToolMessage) for m in messages):
            message = AIMessage(content="Recherche terminée.")

        # Appel de l'outil de recherche dans les tableaux.
        else:
            message = AIMessage(
                content="",
                tool_calls=[
                    {
                        "name": "search_tables",
                        "args": {
                            "query": "résultats BLEU",
                        },
                        "id": "call-test",
                    }
                ],
            )

        return ChatResult(generations=[ChatGeneration(message=message)])


class FakeStore:
    """Simulation du stockage vectoriel."""

    def search(self, vector, document_id, **kwargs):
        assert document_id == "selected-pdf"
        assert kwargs["kind"] == "table"

        return [
            {
                "id": "selected-pdf:table-2",
                "content": "BLEU 28.4",
                "score": 0.8,
                "metadata": {
                    "source": "article.pdf",
                    "page": 8,
                    "kind": "table",
                },
            }
        ]


class FakeEmbeddings:
    """Simulation des embeddings textuels."""

    def get_query_embedding(self, query):
        return [0.0] * 384


class AgentTests(unittest.TestCase):
    @patch(
        "maintidoc.agent.text_model",
        return_value=FakeEmbeddings(),
    )
    @patch(
        "maintidoc.agent.ChatOllama",
        return_value=ScriptedModel(),
    )
    def test_real_agent_calls_table_tool_and_cites_selected_document(
        self,
        model,
        embed,
    ):
        """Vérifier la recherche et les citations."""

        result = ask(
            "Quel résultat BLEU ?",
            "selected-pdf",
            FakeStore(),
        )

        self.assertIn("[S1]", result["answer"])

        self.assertIn("28.4", result["answer"])

        self.assertEqual(
            result["sources"][0]["metadata"]["page"],
            8,
        )

        self.assertEqual(
            result["trace"][0]["tool"],
            "search_tables",
        )

    @patch(
        "maintidoc.agent.ChatOllama",
        return_value=ScriptedModel(empty=True),
    )
    def test_no_retrieved_source_means_abstention(
        self,
        model,
    ):
        """Aucune source retrouvée."""

        result = ask(
            "Une question inconnue",
            "selected-pdf",
            FakeStore(),
        )

        self.assertEqual(result["answer"], UNKNOWN)
        self.assertEqual(result["sources"], [])

    @patch(
        "maintidoc.agent.text_model",
        return_value=FakeEmbeddings(),
    )
    @patch(
        "maintidoc.agent.ChatOllama",
        return_value=ScriptedModel(missing=True),
    )
    def test_missing_information(self, model, embed):
        """Refuser une information absente."""

        result = ask(
            "Quelle est la garantie du moteur ?",
            "selected-pdf",
            FakeStore(),
        )

        self.assertEqual(result["answer"], ABSENT)
        self.assertEqual(result["sources"], [])

        self.assertFalse(
            any(item["tool"] == "citation_repair" for item in result["trace"])
        )

    def test_ambiguous_question(self):
        """Demander une clarification sans appeler le LLM."""

        with patch("maintidoc.agent.ChatOllama") as model:
            result = ask(
                "Combien ?",
                "selected-pdf",
                FakeStore(),
            )

            self.assertEqual(result["answer"], CLARIFY)
            self.assertEqual(result["sources"], [])

            model.assert_not_called()

    @patch(
        "maintidoc.agent.text_model",
        return_value=FakeEmbeddings(),
    )
    @patch(
        "maintidoc.agent.ChatOllama",
        return_value=ScriptedModel(wrong_price=True),
    )
    def test_reject_power_as_price(self, model, embed):
        """Refuser une puissance électrique comme réponse à un prix."""

        result = ask(
            "Quel est le prix du moteur ?",
            "selected-pdf",
            FakeStore(),
        )

        self.assertEqual(result["answer"], ABSENT)
        self.assertEqual(result["sources"], [])

        self.assertTrue(
            any(item["tool"] == "price_verification" for item in result["trace"])
        )


if __name__ == "__main__":
    unittest.main()
