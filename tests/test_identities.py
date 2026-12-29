"""Tests d'identites locaux ; aucun appel Telegram ni modele de langage."""

import tempfile
import unittest
from pathlib import Path

from maintidoc.security.identities import IdentityDirectory


class IdentityTests(unittest.TestCase):
    def setUp(self):
        temporary = tempfile.TemporaryDirectory(prefix="maintidoc_id_test_")
        self.addCleanup(temporary.cleanup)
        self.directory = IdentityDirectory(Path(temporary.name) / "test.sqlite3")
        self.directory.register("alice", 111111, can_create=True)
        self.directory.register("bob", 222222)
        self.document = "a" * 64

    def test_compte_inconnu_refuse(self):
        with self.assertRaises(PermissionError):
            self.directory.resolve(333333)

    def test_identite_et_role_cote_serveur(self):
        alice = self.directory.resolve(111111)
        bob = self.directory.resolve(222222)
        self.assertEqual(alice.user_id, "alice")
        self.assertTrue(alice.can_create)
        self.assertFalse(bob.can_create)
        self.assertNotIn(alice.credential, repr(alice))
        with (
            self.directory.authorization.connect() as conn,
            self.assertRaises(PermissionError),
        ):
            self.directory.authorization.principal(
                conn, bob.credential, bob.equipment_id, creation=True
            )

    def test_documents_prives_et_revocation(self):
        self.directory.grant_document("alice", self.document)
        self.assertEqual(self.directory.allowed_documents(111111), [self.document])
        self.assertEqual(self.directory.allowed_documents(222222), [])
        self.assertEqual(
            self.directory.require_document(111111, self.document).user_id, "alice"
        )
        with self.assertRaises(PermissionError):
            self.directory.require_document(222222, self.document)
        self.directory.revoke_document("alice", self.document)
        with self.assertRaises(PermissionError):
            self.directory.require_document(111111, self.document)

    def test_desactivation_immediate(self):
        self.directory.grant_document("alice", self.document)
        self.directory.deactivate("alice")
        with self.assertRaises(PermissionError):
            self.directory.resolve(111111)
        with self.assertRaises(PermissionError):
            self.directory.require_document(111111, self.document)

    def test_usurpation_par_nom_ou_id_invalide(self):
        for value in ("alice", "@alice", "111111", True, -111111, 0, 2**63):
            with self.subTest(value=value), self.assertRaises(ValueError):
                self.directory.resolve(value)

    def test_reassociation_refusee_sans_modification(self):
        with self.assertRaises(ValueError):
            self.directory.register("mallory", 111111, can_create=True)
        self.assertEqual(self.directory.resolve(111111).user_id, "alice")
        with self.assertRaises(ValueError):
            self.directory.register("alice", 444444)
        with self.assertRaises(PermissionError):
            self.directory.resolve(444444)


if __name__ == "__main__":
    unittest.main(verbosity=2)
