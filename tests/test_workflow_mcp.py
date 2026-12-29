"""Parcours LangGraph + vrai serveur MCP, sans Ollama ni donnees reelles."""

import tempfile
import unittest
from pathlib import Path

from maintidoc.maintenance.client import MaintenanceController
from maintidoc.security.authorization import AuthorizationStore


class EndToEndTests(unittest.TestCase):
    def setUp(self):
        self.tmp = tempfile.TemporaryDirectory(prefix="maintidoc_parcours_")
        self.addCleanup(self.tmp.cleanup)
        self.database = Path(self.tmp.name) / "maintenance.sqlite3"
        self.checkpoints = Path(self.tmp.name) / "workflow.sqlite3"
        self.authorization = AuthorizationStore(self.database)
        self.key = self.authorization.provision_user(
            "alice-test", "POMPE-DEMO-01", can_create=True
        )
        self.other = self.authorization.provision_user(
            "bob-test", "POMPE-DEMO-01", can_create=True
        )
        self.controller = self.controller_for(self.key)

    def controller_for(self, key):
        return MaintenanceController(self.database, self.checkpoints, key)

    def start(self):
        return self.controller.start(
            "POMPE-DEMO-01", "Nouvelles vibrations signalees ; controle demande."
        )

    def test_parcours_persistant_approbation_et_absence_de_doublon(self):
        workflow = self.start()
        state = self.controller.review(workflow)
        self.assertEqual(state["status"], "pending_human_approval")
        self.assertEqual(len(state["history"]["interventions"]), 2)
        self.assertEqual(state["open_tickets"]["tickets"], [])
        self.assertEqual(
            self.authorization.get_open_tickets(self.key, "POMPE-DEMO-01"), []
        )
        # Nouveau controleur : aucune dependance a une session memoire precedente.
        restored = self.controller_for(self.key)
        state = restored.resume(workflow, approved=True, reviewed_draft=state["draft"])
        self.assertEqual(state["status"], "created_demo")
        self.assertEqual(state["ticket"]["approved_by"], "alice-test")
        replay = restored.resume(workflow, approved=True, reviewed_draft=state["draft"])
        self.assertEqual(replay["ticket"]["id"], state["ticket"]["id"])
        opened = restored.call("get_open_tickets", {"equipment_id": "POMPE-DEMO-01"})
        self.assertEqual(len(opened["tickets"]), 1)

    def test_refus_et_protection_de_la_relecture(self):
        workflow = self.start()
        state = self.controller.review(workflow)
        with self.assertRaises(PermissionError):
            self.controller_for(self.other).review(workflow)
        changed = dict(state["draft"], title="Titre modifie apres relecture")
        with self.assertRaises(PermissionError):
            self.controller.resume(workflow, approved=True, reviewed_draft=changed)
        result = self.controller.resume(
            workflow, approved=False, reviewed_draft=state["draft"]
        )
        self.assertEqual(result["status"], "rejected")
        self.assertEqual(
            self.authorization.get_open_tickets(self.key, "POMPE-DEMO-01"), []
        )


if __name__ == "__main__":
    unittest.main(verbosity=2)
