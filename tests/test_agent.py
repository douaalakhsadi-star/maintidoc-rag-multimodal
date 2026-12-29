"""Vraie boucle LangChain, modèle et recherche remplacés pour un test sans services."""

import unittest
from unittest.mock import patch

from langchain_core.language_models.chat_models import BaseChatModel
from langchain_core.messages import AIMessage, ToolMessage
from langchain_core.outputs import ChatGeneration, ChatResult

from maintidoc.agent import ask
from maintidoc.grounding import UNKNOWN


class ScriptedModel(BaseChatModel):
    empty: bool = False

    @property
    def _llm_type(self):
        return "test-scripted"

    def bind_tools(self, tools, **kwargs):
        return self

    def _generate(self, messages, stop=None, run_manager=None, **kwargs):
        if messages[0].content.startswith("Réponds en français"):
            message = AIMessage(content="La valeur dans le tableau est 28.4 [S1].")
        elif self.empty or any(isinstance(m, ToolMessage) for m in messages):
            message = AIMessage(content="Recherche terminée.")
        else:
            message = AIMessage(
                content="",
                tool_calls=[
                    {
                        "name": "search_tables",
                        "args": {"query": "résultats BLEU"},
                        "id": "call-test",
                    }
                ],
            )
        return ChatResult(generations=[ChatGeneration(message=message)])


class FakeStore:
    def search(self, vector, document_id, **kwargs):
        assert document_id == "selected-pdf"
        assert kwargs["kind"] == "table"
        return [
            {
                "id": "table-2",
                "content": "BLEU 28.4",
                "score": 0.8,
                "metadata": {"source": "article.pdf", "page": 8, "kind": "table"},
            }
        ]


class FakeEmbeddings:
    def get_query_embedding(self, query):
        return [0.0] * 384


class AgentTests(unittest.TestCase):
    @patch("maintidoc.agent.text_model", return_value=FakeEmbeddings())
    @patch("maintidoc.agent.ChatOllama", return_value=ScriptedModel())
    def test_real_agent_calls_table_tool_and_cites_selected_document(
        self, model, embed
    ):
        result = ask("Quel résultat BLEU ?", "selected-pdf", FakeStore())
        self.assertIn("[S1]", result["answer"])
        self.assertEqual(result["sources"][0]["metadata"]["page"], 8)
        self.assertEqual(result["trace"][0]["tool"], "search_tables")

    @patch("maintidoc.agent.ChatOllama", return_value=ScriptedModel(empty=True))
    def test_no_retrieved_source_means_abstention(self, model):
        result = ask("Une question inconnue", "selected-pdf", FakeStore())
        self.assertEqual(result["answer"], UNKNOWN)
        self.assertEqual(result["sources"], [])
