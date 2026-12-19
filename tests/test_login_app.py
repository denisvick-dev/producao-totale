"""Teste da tela de migração legada, sem abrir o portal nem usar Sheets real."""

from __future__ import annotations

import unittest
from pathlib import Path
from unittest.mock import patch

import bcrypt
import pandas as pd
from streamlit.testing.v1 import AppTest

from utils._config import normalizar_identificador_usuario
from utils._passwords import FIRST_LOGIN_PREFIX

ROOT = Path(__file__).resolve().parents[1]


class DBLegacyFake:
    def __init__(self) -> None:
        self.users = pd.DataFrame(
            [
                {
                    "Técnico": "Pessoa Teste",
                    "Login TOA": "Z1",
                    "Login RE": "8427",
                    "User": "PESSOA.TESTE",
                    "Pass": "teste123",
                    "Perfil": "TÉCNICO",
                }
            ]
        )
        self.access_logs: list[dict[str, object]] = []

    def get_users_dataframe(self) -> pd.DataFrame:
        return self.users

    def registrar_acesso(self, info: dict[str, object]) -> None:
        self.access_logs.append(info)

    def update_user_password(self, identifier: str, novo_hash: str) -> bool:
        ident = normalizar_identificador_usuario(identifier)
        for coluna in ("Login RE", "User"):
            mascara = self.users[coluna].map(normalizar_identificador_usuario).eq(ident)
            if mascara.any():
                self.users.loc[mascara, "Pass"] = novo_hash
                return True
        return False


def campo(at: AppTest, label: str) -> object:
    return next(item for item in at.text_input if item.label == label)


def botao(at: AppTest, label: str) -> object:
    return next(item for item in at.form_submit_button if item.label == label)


class TestLoginAppMigration(unittest.TestCase):
    def test_legacy_login_requires_change_before_portal_access(self) -> None:
        db = DBLegacyFake()
        with patch("utils._auth.get_db", return_value=db):
            at = AppTest.from_file(str(ROOT / "streamlit_app.py")).run(timeout=20)
            campo(at, "User ou Login RE").set_value("8427")
            campo(at, "Senha").set_value("teste123")
            botao(at, "AUTENTICAR").click().run(timeout=20)

            self.assertEqual([item.value for item in at.exception], [])
            self.assertFalse(at.session_state["authenticated"])
            self.assertTrue(at.session_state["force_password_change"])
            self.assertEqual(at.session_state["auth_view"], "trocar_senha")
            self.assertTrue(campo(at, "Conta autenticada").disabled)
            hash_migrado = db.users.loc[0, "Pass"]
            self.assertTrue(hash_migrado.startswith(FIRST_LOGIN_PREFIX))
            self.assertTrue(
                bcrypt.checkpw(
                    b"teste123",
                    hash_migrado.removeprefix(FIRST_LOGIN_PREFIX).encode("utf-8"),
                )
            )
            self.assertEqual(db.access_logs, [])

            campo(at, "Senha Atual").set_value("teste123")
            campo(at, "Nova Senha").set_value("novaSenha123")
            campo(at, "Confirme a Nova Senha").set_value("novaSenha123")
            botao(at, "SALVAR NOVA SENHA").click().run(timeout=20)

        self.assertEqual([item.value for item in at.exception], [])
        self.assertFalse(at.session_state["authenticated"])
        self.assertFalse(at.session_state["force_password_change"])
        self.assertEqual(at.session_state["user_info"], {})
        self.assertEqual(at.session_state["auth_view"], "login")
        hash_final = db.users.loc[0, "Pass"]
        self.assertFalse(hash_final.startswith(FIRST_LOGIN_PREFIX))
        self.assertTrue(bcrypt.checkpw(b"novaSenha123", hash_final.encode("utf-8")))
        self.assertEqual(db.access_logs, [])


if __name__ == "__main__":
    unittest.main()
