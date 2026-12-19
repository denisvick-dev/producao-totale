"""Testes da migração e do inventário de credenciais legadas."""

from __future__ import annotations

import unittest

import bcrypt
import pandas as pd

from utils._passwords import (
    FIRST_LOGIN_PREFIX,
    e_senha_legada,
    extrair_hash_bcrypt,
    listar_contas_com_senha_legada,
    validar_senha_legada,
)


class TestPasswordMigration(unittest.TestCase):
    def setUp(self) -> None:
        self.hash = bcrypt.hashpw(b"teste123", bcrypt.gensalt(rounds=4)).decode()

    def test_recognizes_bcrypt_with_or_without_first_login_prefix(self) -> None:
        self.assertEqual(extrair_hash_bcrypt(self.hash), self.hash)
        self.assertEqual(extrair_hash_bcrypt(FIRST_LOGIN_PREFIX + self.hash), self.hash)
        self.assertFalse(e_senha_legada(self.hash))
        self.assertFalse(e_senha_legada(FIRST_LOGIN_PREFIX + self.hash))

    def test_plaintext_is_legacy_but_malformed_bcrypt_is_not(self) -> None:
        self.assertTrue(e_senha_legada("teste123"))
        self.assertTrue(e_senha_legada(FIRST_LOGIN_PREFIX + "teste123"))
        self.assertFalse(e_senha_legada("$2b$hash-invalido"))
        self.assertFalse(e_senha_legada(""))

    def test_rejects_invalid_bcrypt_cost_and_length(self) -> None:
        custo_03 = self.hash.replace("$04$", "$03$", 1)
        custo_32 = self.hash.replace("$04$", "$32$", 1)

        self.assertIsNone(extrair_hash_bcrypt(custo_03))
        self.assertIsNone(extrair_hash_bcrypt(custo_32))
        self.assertIsNone(extrair_hash_bcrypt(self.hash[:-1]))
        self.assertFalse(e_senha_legada(custo_32))

    def test_legacy_comparison_supports_unicode_and_rejects_wrong_password(
        self,
    ) -> None:
        self.assertTrue(validar_senha_legada("senhaçã", "senhaçã"))
        self.assertFalse(validar_senha_legada("senhaçã", "outra"))

    def test_inventory_never_exposes_password_column(self) -> None:
        usuarios = pd.DataFrame(
            [
                {
                    "Técnico": "Pessoa Legada",
                    "Login RE": "1",
                    "User": "PESSOA.LEGADA",
                    "Pass": "texto puro",
                    "Perfil": "TÉCNICO",
                },
                {
                    "Técnico": "Pessoa Migrada",
                    "Login RE": "2",
                    "User": "PESSOA.MIGRADA",
                    "Pass": self.hash,
                    "Perfil": "TÉCNICO",
                },
            ]
        )

        pendentes = listar_contas_com_senha_legada(usuarios)

        self.assertEqual(len(pendentes), 1)
        self.assertEqual(pendentes.loc[0, "User"], "PESSOA.LEGADA")
        self.assertNotIn("Pass", pendentes.columns)
        self.assertNotIn("texto puro", set(pendentes.astype(str).to_numpy().ravel()))


if __name__ == "__main__":
    unittest.main()
