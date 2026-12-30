"""Controle du chargement prive de la configuration Docker, sans daemon Docker."""

import json
import tempfile
import unittest
from pathlib import Path

from scripts.run_container import command_for, environment_for, load_settings


class ContainerSettingsTests(unittest.TestCase):
    def setUp(self):
        self.temp = tempfile.TemporaryDirectory()
        self.addCleanup(self.temp.cleanup)
        self.path = Path(self.temp.name) / "session.json"
        self.settings = {
            "web_key": "w" * 43,
            "bot_key": "b" * 43,
            "user_id": "operateur-test",
            "external_user_id": 1,
            "discord_guild_id": 1587000000000000001,
            "messaging_platform": "discord",
        }

    def save(self, settings):
        self.path.write_text(json.dumps(settings), encoding="utf-8")
        return load_settings(self.path)

    def test_identifiants_ambigus_et_cles_incompletes_refuses(self):
        for key, value in (
            ("external_user_id", True),
            ("discord_guild_id", "1587000000000000001"),
            ("discord_guild_id", 0),
            ("discord_guild_id", 2**63),
            ("web_key", "courte"),
            ("bot_key", " " * 43),
            ("user_id", "administrateur,autre"),
            ("messaging_platform", "telegram"),
        ):
            with self.subTest(key=key, value=value), self.assertRaises(ValueError):
                self.save({**self.settings, key: value})

    def test_session_non_objet_refusee(self):
        with self.assertRaisesRegex(TypeError, "Session locale invalide"):
            self.save([])

    def test_erreurs_ne_reproduisent_pas_les_secrets(self):
        secret = "NE-PAS-AFFICHER-CE-JETON" * 3
        with self.assertRaises(ValueError) as caught:
            self.save({**self.settings, "web_key": secret + " "})
        self.assertNotIn(secret, str(caught.exception))
        self.path.write_text(secret)
        with self.assertRaises(ValueError) as caught:
            load_settings(self.path)
        self.assertNotIn(secret, str(caught.exception))

    def test_api_conserve_l_identite_et_encode_le_mot_de_passe(self):
        settings = self.save(self.settings)
        before = {"POSTGRES_PASSWORD": "a@b:c /%", "MAINTIDOC_ETAPE4_DATA": "/app/data/etape4"}
        env = environment_for("api", settings, before)
        self.assertEqual(env["DATABASE_URL"], "postgresql://maintidoc:a%40b%3Ac%20%2F%25@db:5432/maintidoc")
        self.assertEqual(env["MAINTIDOC_DISCORD_GUILD_ID"], str(self.settings["discord_guild_id"]))
        self.assertEqual(env["MAINTIDOC_DOCUMENT_ADMINS"], self.settings["user_id"])
        self.assertEqual(env["MAINTIDOC_WEB_BACKEND_KEY"], settings["web_key"])
        self.assertNotIn("POSTGRES_PASSWORD", env)
        self.assertIn("POSTGRES_PASSWORD", before)

    def test_web_ne_recoit_pas_la_cle_bot_dans_son_environnement(self):
        env = environment_for("web", self.settings, {"MAINTIDOC_BACKEND_URL": "http://api:8004"})
        self.assertEqual(env["MAINTIDOC_WEB_USER_ID"], "1")
        self.assertEqual(env["MAINTIDOC_WEB_BACKEND_KEY"], self.settings["web_key"])
        self.assertNotIn("MAINTIDOC_BOT_BACKEND_KEY", env)
        self.assertEqual(env["MAINTIDOC_BACKEND_URL"], "http://api:8004")

    def test_role_inconnu_refuse_et_commandes_sans_secret(self):
        with self.assertRaises(ValueError):
            environment_for("administrateur", self.settings, {})
        with self.assertRaises(ValueError):
            command_for("administrateur")
        for role in ("api", "web", "bot"):
            command = " ".join(command_for(role))
            self.assertNotIn(self.settings["web_key"], command)
            self.assertNotIn(self.settings["bot_key"], command)


if __name__ == "__main__":
    unittest.main()
