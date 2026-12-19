"""Tests for sign-in identifiers in the portal user schema."""

from __future__ import annotations

import unittest
from unittest.mock import Mock, patch

import bcrypt
import pandas as pd

from utils._auth import FIRST_LOGIN_PREFIX, LEGACY_PASSWORD_MESSAGE, AuthManager
from utils._config import (
    HEADERS_USERS,
    USERS_SPREADSHEET_ID,
    USERS_WORKSHEET_NAME,
    normalizar_identificador_usuario,
)
from utils._database import GoogleSheetsDB, _normalizar_colunas_usuarios


class FakeUserDatabase:
    def __init__(self, users: pd.DataFrame) -> None:
        self.users = users
        self.access_logs: list[dict[str, object]] = []

    def get_users_dataframe(self) -> pd.DataFrame:
        return self.users

    def registrar_acesso(self, user_info: dict[str, object]) -> None:
        self.access_logs.append(user_info)

    def update_user_password(self, identifier: str, novo_hash: str) -> bool:
        ident = normalizar_identificador_usuario(identifier)
        for coluna in ("Login RE", "User"):
            mascara = self.users[coluna].map(normalizar_identificador_usuario).eq(ident)
            if mascara.any():
                self.users.loc[mascara, "Pass"] = novo_hash
                return True
        return False


class TestLoginIdentifiers(unittest.TestCase):
    def setUp(self) -> None:
        self.password_hash = bcrypt.hashpw(
            b"teste123", bcrypt.gensalt(rounds=4)
        ).decode("utf-8")
        self.users = pd.DataFrame(
            [
                {
                    "Técnico": "AIRON HENRIQUE FERREIRA MINA",
                    "Login TOA": "Z652293",
                    "Login RE": 8427.0,
                    "User": "AIRON.HENRIQUE",
                    "Pass": self.password_hash,
                    "Perfil": "TÉCNICO",
                }
            ]
        )
        self.db = FakeUserDatabase(self.users)

    def test_migrates_legacy_login_to_toa_without_treating_it_as_re(self) -> None:
        legacy = pd.DataFrame(
            [
                {
                    "Técnico": "Pessoa de Teste",
                    "Login": "Z123456",
                    "User": "PESSOA.TESTE",
                    "Pass": "hash",
                    "Perfil": "TÉCNICO",
                }
            ]
        )
        normalizado = _normalizar_colunas_usuarios(legacy)
        self.assertEqual(list(normalizado.columns), HEADERS_USERS)
        self.assertEqual(normalizado.loc[0, "Login TOA"], "Z123456")
        self.assertEqual(normalizado.loc[0, "Login RE"], "")

        legado_com_coluna_nova = legacy.assign(**{"Login TOA": ""})
        normalizado = _normalizar_colunas_usuarios(legado_com_coluna_nova)
        self.assertEqual(normalizado.loc[0, "Login TOA"], "Z123456")
        self.assertEqual(normalizado.loc[0, "Login RE"], "")

    def test_accepts_re_from_the_sheet_column_named_re(self) -> None:
        users_from_sheet = _normalizar_colunas_usuarios(
            pd.DataFrame(
                [
                    {
                        "RE": 8060,
                        "User": "PESSOA.TESTE",
                        "Pass": self.password_hash,
                        "Perfil": "TÉCNICO",
                    }
                ]
            )
        )
        with patch(
            "utils._auth.get_db", return_value=FakeUserDatabase(users_from_sheet)
        ):
            sucesso_re, _, linha = AuthManager()._validar_credenciais(
                "8060", "teste123"
            )
            sucesso_user, _, _ = AuthManager()._validar_credenciais(
                "PESSOA.TESTE", "teste123"
            )

        self.assertTrue(sucesso_re)
        self.assertTrue(sucesso_user)
        self.assertEqual(linha["Login RE"], "8060")

    def test_uses_gspread_ignore_all_as_a_list(self) -> None:
        worksheet = Mock()
        worksheet.get_all_records.return_value = [{"RE": "6588"}]
        database = GoogleSheetsDB.__new__(GoogleSheetsDB)
        database._get_worksheet = Mock(return_value=worksheet)

        records = database._ler_usuarios()

        database._get_worksheet.assert_called_once_with(
            USERS_SPREADSHEET_ID, USERS_WORKSHEET_NAME
        )
        worksheet.get_all_records.assert_called_once_with(numericise_ignore=["all"])
        self.assertEqual(records.loc[0, "RE"], "6588")

    def test_resolves_the_requested_worksheet_title(self) -> None:
        worksheet = Mock()
        spreadsheet = Mock()
        spreadsheet.worksheet.return_value = worksheet
        database = GoogleSheetsDB.__new__(GoogleSheetsDB)
        database.client = Mock()
        database.client.open_by_key.return_value = spreadsheet

        result = database._get_worksheet(USERS_SPREADSHEET_ID, USERS_WORKSHEET_NAME)

        self.assertIs(result, worksheet)
        database.client.open_by_key.assert_called_once_with(USERS_SPREADSHEET_ID)
        spreadsheet.worksheet.assert_called_once_with("LOGINS")

    def test_saves_users_back_to_the_logins_worksheet(self) -> None:
        worksheet = Mock()
        database = GoogleSheetsDB.__new__(GoogleSheetsDB)
        database._get_worksheet = Mock(return_value=worksheet)
        users = pd.DataFrame(
            [
                {
                    "Técnico": "Pessoa de Teste",
                    "Login TOA": "Z123456",
                    "Login RE": "6588",
                    "User": "PESSOA.TESTE",
                    "Pass": "hash",
                    "Perfil": "TÉCNICO",
                }
            ]
        )

        self.assertTrue(database.save_users_dataframe(users))

        database._get_worksheet.assert_called_once_with(
            USERS_SPREADSHEET_ID, USERS_WORKSHEET_NAME
        )
        worksheet.clear.assert_called_once_with()
        worksheet.update.assert_called_once()

    def _validate(self, identifier: str) -> tuple[bool, str, object]:
        with patch("utils._auth.get_db", return_value=self.db):
            return AuthManager()._validar_credenciais(identifier, "teste123")

    def test_accepts_login_re_even_if_sheet_numericises_it_as_float(self) -> None:
        sucesso, _, linha = self._validate("8427")
        self.assertTrue(sucesso)
        self.assertEqual(linha["User"], "AIRON.HENRIQUE")

    def test_accepts_user(self) -> None:
        sucesso, _, linha = self._validate("airon.henrique")
        self.assertTrue(sucesso)
        self.assertEqual(linha["Login RE"], 8427.0)

    def test_rejects_login_toa_as_sign_in_identifier(self) -> None:
        sucesso, mensagem, linha = self._validate("Z652293")
        self.assertFalse(sucesso)
        self.assertEqual(mensagem, "Usuário ou senha incorretos.")
        self.assertIsNone(linha)

    def test_strict_validation_rejects_plaintext_password(self) -> None:
        legacy_users = self.users.copy()
        legacy_users["Pass"] = "teste123"
        with patch(
            "utils._auth.get_db", return_value=FakeUserDatabase(legacy_users)
        ):
            sucesso, mensagem, linha = AuthManager()._validar_credenciais(
                "8427", "teste123"
            )

        self.assertFalse(sucesso)
        self.assertEqual(mensagem, LEGACY_PASSWORD_MESSAGE)
        self.assertIsNone(linha)

    def test_password_validation_does_not_migrate_legacy_by_default(self) -> None:
        legacy_users = self.users.copy()
        legacy_users["Pass"] = "teste123"
        legacy_db = FakeUserDatabase(legacy_users)
        with patch("utils._auth.get_db", return_value=legacy_db):
            valido, mensagem = AuthManager().validar_senha("8427", "teste123")

        self.assertFalse(valido)
        self.assertEqual(mensagem, LEGACY_PASSWORD_MESSAGE)
        self.assertEqual(legacy_db.users.loc[0, "Pass"], "teste123")
        self.assertEqual(legacy_db.access_logs, [])

    def test_login_migrates_legacy_password_and_requires_change(self) -> None:
        legacy_users = self.users.copy()
        legacy_users["Pass"] = "teste123"
        legacy_db = FakeUserDatabase(legacy_users)
        session: dict[str, object] = {}
        with (
            patch("utils._auth.get_db", return_value=legacy_db),
            patch("utils._auth.st.session_state", session),
        ):
            sucesso, _ = AuthManager().login("8427", "teste123")

        self.assertTrue(sucesso)
        self.assertFalse(session["authenticated"])
        self.assertTrue(session["force_password_change"])
        self.assertEqual(legacy_db.access_logs, [])
        hash_migrado = legacy_db.users.loc[0, "Pass"]
        self.assertTrue(hash_migrado.startswith(FIRST_LOGIN_PREFIX))
        self.assertTrue(
            bcrypt.checkpw(
                b"teste123", hash_migrado[len(FIRST_LOGIN_PREFIX) :].encode("utf-8")
            )
        )

        with patch("utils._auth.get_db", return_value=legacy_db):
            valido_depois, _, _ = AuthManager()._validar_credenciais(
                "8427", "teste123"
            )
        self.assertTrue(valido_depois)

    def test_wrong_legacy_password_is_not_migrated(self) -> None:
        legacy_users = self.users.copy()
        legacy_users["Pass"] = "teste123"
        legacy_db = FakeUserDatabase(legacy_users)
        with patch("utils._auth.get_db", return_value=legacy_db):
            sucesso, _ = AuthManager().login("8427", "senha errada")

        self.assertFalse(sucesso)
        self.assertEqual(legacy_db.users.loc[0, "Pass"], "teste123")
        self.assertEqual(legacy_db.access_logs, [])

    def test_new_password_completes_legacy_migration(self) -> None:
        legacy_users = self.users.copy()
        legacy_users["Pass"] = "teste123"
        legacy_db = FakeUserDatabase(legacy_users)
        with patch("utils._auth.get_db", return_value=legacy_db):
            valido, _ = AuthManager().validar_senha(
                "8427", "teste123", migrar_legado=True
            )
            self.assertTrue(valido)
            atualizado, _ = AuthManager().update_password("8427", "novaSenha123")

        self.assertTrue(atualizado)
        hash_final = legacy_db.users.loc[0, "Pass"]
        self.assertFalse(hash_final.startswith(FIRST_LOGIN_PREFIX))
        self.assertTrue(bcrypt.checkpw(b"novaSenha123", hash_final.encode("utf-8")))

    def test_keeps_toa_and_re_separate_in_the_session(self) -> None:
        session: dict[str, object] = {}
        with patch("utils._auth.st.session_state", session):
            AuthManager._abrir_sessao(self.users.iloc[0])

        info = session["user_info"]
        self.assertEqual(info["login"], "Z652293")
        self.assertEqual(info["login_re"], "8427")

    def test_successful_login_records_only_public_session_data(self) -> None:
        session: dict[str, object] = {}
        with (
            patch("utils._auth.get_db", return_value=self.db),
            patch("utils._auth.st.session_state", session),
        ):
            sucesso, _ = AuthManager().login("8427", "teste123")

        self.assertTrue(sucesso)
        self.assertEqual(len(self.db.access_logs), 1)
        registro = self.db.access_logs[0]
        self.assertEqual(registro["user"], "AIRON.HENRIQUE")
        self.assertEqual(registro["login_re"], "8427")
        self.assertNotIn("Pass", registro)

    def test_failed_login_is_not_recorded_as_portal_access(self) -> None:
        with patch("utils._auth.get_db", return_value=self.db):
            sucesso, _ = AuthManager().login("8427", "senha errada")

        self.assertFalse(sucesso)
        self.assertEqual(self.db.access_logs, [])

    def test_temporary_password_validation_is_not_portal_access(self) -> None:
        linha = self.users.iloc[0].copy()
        linha["Pass"] = FIRST_LOGIN_PREFIX + "hash temporário"
        session: dict[str, object] = {}
        with (
            patch.object(
                AuthManager,
                "_validar_credenciais",
                return_value=(True, "Login efetuado com sucesso!", linha),
            ),
            patch("utils._auth.get_db") as get_db_mock,
            patch("utils._auth.st.session_state", session),
        ):
            sucesso, _ = AuthManager().login("8427", "temporária")

        self.assertTrue(sucesso)
        self.assertFalse(session["authenticated"])
        self.assertTrue(session["force_password_change"])
        get_db_mock.assert_not_called()

    def test_access_log_failure_does_not_block_valid_login(self) -> None:
        self.db.registrar_acesso = Mock(
            side_effect=RuntimeError("Sheets indisponível")
        )
        session: dict[str, object] = {}
        with (
            patch("utils._auth.get_db", return_value=self.db),
            patch("utils._auth.st.session_state", session),
            self.assertLogs("utils._auth", level="ERROR"),
        ):
            sucesso, _ = AuthManager().login("8427", "teste123")

        self.assertTrue(sucesso)
        self.assertTrue(session["authenticated"])


if __name__ == "__main__":
    unittest.main()
