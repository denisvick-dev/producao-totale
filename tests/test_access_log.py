"""Testes do histórico persistente de acessos ao portal."""

from __future__ import annotations

import unittest
from datetime import UTC, datetime
from unittest.mock import Mock, patch

import pandas as pd
from gspread.exceptions import WorksheetNotFound

from utils._access_log import (
    COLUNAS_RESUMO_ACESSOS,
    criar_registro_acesso,
    preparar_historico,
    resumir_acessos_usuarios,
)
from utils._config import (
    ACCESS_LOG_WORKSHEET_NAME,
    HEADERS_ACCESS_LOG,
    USERS_SPREADSHEET_ID,
)
from utils._database import GoogleSheetsDB


def _login(
    data: str,
    login_re: str = "8427",
    user: str = "AIRON.HENRIQUE",
    evento: str = "LOGIN",
) -> dict[str, str]:
    return {
        "Data/Hora UTC": data,
        "Técnico": "AIRON HENRIQUE",
        "Login RE": login_re,
        "User": user,
        "Login TOA": "Z652293",
        "Perfil": "TÉCNICO",
        "Evento": evento,
    }


class TestAccessLogData(unittest.TestCase):
    def test_registro_usa_utc_e_nao_copia_senha_da_sessao(self) -> None:
        registro = criar_registro_acesso(
            {
                "tecnico": "Airon Henrique",
                "login_re": 8427.0,
                "user": "airon.henrique",
                "login": "z652293",
                "perfil": "técnico",
                "Pass": "não deve ser copiada",
            },
            agora=datetime(2026, 12, 18, 23, 30, tzinfo=UTC),
        )

        self.assertEqual(set(registro), set(HEADERS_ACCESS_LOG))
        self.assertEqual(registro["Data/Hora UTC"], "2026-12-18T23:30:00+00:00")
        self.assertEqual(registro["Login RE"], "8427")
        self.assertEqual(registro["User"], "AIRON.HENRIQUE")
        self.assertEqual(registro["Login TOA"], "Z652293")
        self.assertNotIn("Pass", registro)
        self.assertNotIn("não deve ser copiada", registro.values())

    def test_registro_exige_datetime_com_fuso(self) -> None:
        with self.assertRaises(ValueError):
            criar_registro_acesso({}, agora=datetime(2026, 12, 18, 23, 30))

    def test_historico_converte_para_brt_e_coloca_mais_recente_primeiro(self) -> None:
        historico = preparar_historico(
            pd.DataFrame(
                [
                    _login("2026-12-18T12:00:00+00:00"),
                    _login("2026-12-18T23:30:00+00:00"),
                    _login("2026-12-18T23:45:00+00:00", evento="LOGOUT"),
                ]
            )
        )

        self.assertEqual(
            historico["Data/Hora (BRT)"].tolist(),
            ["18/12/2026 20:30:00", "18/12/2026 09:00:00"],
        )
        self.assertNotIn("Data/Hora UTC", historico.columns)

    def test_resumo_distingue_quem_acessou_e_quem_nunca_acessou(self) -> None:
        usuarios = pd.DataFrame(
            [
                {
                    "Técnico": "Airon Henrique",
                    "Login RE": "8427",
                    "User": "AIRON.HENRIQUE",
                    "Perfil": "TÉCNICO",
                    "Pass": "segredo",
                },
                {
                    "Técnico": "Beatriz Chaves",
                    "Login RE": "8666",
                    "User": "BEATRIZ.CHAVES",
                    "Perfil": "TÉCNICO",
                    "Pass": "outro segredo",
                },
            ]
        )
        acessos = pd.DataFrame(
            [
                _login("2026-12-18T12:00:00+00:00"),
                # A correspondência por User preserva o histórico mesmo sem RE.
                _login("2026-12-18T23:30:00+00:00", login_re="", user="airon.henrique"),
                _login(
                    "2026-12-18T23:45:00+00:00",
                    login_re="8666",
                    user="BEATRIZ.CHAVES",
                    evento="LOGOUT",
                ),
            ]
        )

        resumo = resumir_acessos_usuarios(usuarios, acessos).set_index("User")

        self.assertEqual(resumo.loc["AIRON.HENRIQUE", "Status"], "Já acessou")
        self.assertEqual(resumo.loc["AIRON.HENRIQUE", "Total de acessos"], 2)
        self.assertEqual(
            resumo.loc["AIRON.HENRIQUE", "Primeiro acesso (BRT)"],
            "18/12/2026 09:00:00",
        )
        self.assertEqual(
            resumo.loc["AIRON.HENRIQUE", "Último acesso (BRT)"],
            "18/12/2026 20:30:00",
        )
        self.assertEqual(resumo.loc["BEATRIZ.CHAVES", "Status"], "Nunca acessou")
        self.assertEqual(resumo.loc["BEATRIZ.CHAVES", "Total de acessos"], 0)
        self.assertNotIn("Pass", resumo.columns)

    def test_bases_vazias_retornam_esquema_estavel(self) -> None:
        vazio = pd.DataFrame()
        resumo = resumir_acessos_usuarios(vazio, vazio)
        historico = preparar_historico(vazio)

        self.assertTrue(resumo.empty)
        self.assertEqual(list(resumo.columns), COLUNAS_RESUMO_ACESSOS)
        self.assertTrue(historico.empty)
        self.assertIn("Data/Hora (BRT)", historico.columns)

        um_cadastro = pd.DataFrame(
            [{"Técnico": "Pessoa Teste", "Login RE": "1", "User": "PESSOA.TESTE"}]
        )
        sem_logins = resumir_acessos_usuarios(um_cadastro, vazio)
        self.assertEqual(sem_logins.loc[0, "Status"], "Nunca acessou")
        self.assertEqual(sem_logins.loc[0, "Total de acessos"], 0)


class TestAccessLogDatabase(unittest.TestCase):
    def setUp(self) -> None:
        self.database = GoogleSheetsDB.__new__(GoogleSheetsDB)
        self.database.client = Mock()
        self.spreadsheet = Mock()
        self.worksheet = Mock()
        self.database.client.open_by_key.return_value = self.spreadsheet
        self.spreadsheet.worksheet.return_value = self.worksheet
        self.worksheet.row_values.return_value = HEADERS_ACCESS_LOG.copy()

    def test_cria_aba_quando_ela_ainda_nao_existe(self) -> None:
        self.spreadsheet.worksheet.side_effect = WorksheetNotFound("ACESSOS")
        self.spreadsheet.add_worksheet.return_value = self.worksheet
        registro = {coluna: "" for coluna in HEADERS_ACCESS_LOG}
        registro["User"] = "AIRON.HENRIQUE"

        with patch("utils._database.criar_registro_acesso", return_value=registro):
            self.database.registrar_acesso({"user": "AIRON.HENRIQUE"})

        self.database.client.open_by_key.assert_called_once_with(USERS_SPREADSHEET_ID)
        self.spreadsheet.add_worksheet.assert_called_once_with(
            title=ACCESS_LOG_WORKSHEET_NAME,
            rows=1,
            cols=len(HEADERS_ACCESS_LOG),
        )
        self.worksheet.update.assert_called_once_with(
            range_name="A1", values=[HEADERS_ACCESS_LOG], raw=True
        )
        self.worksheet.append_row.assert_called_once_with(
            [registro[coluna] for coluna in HEADERS_ACCESS_LOG],
            value_input_option="RAW",
        )

    def test_respeita_a_ordem_das_colunas_e_deixa_senha_vazia(self) -> None:
        demais_colunas = [coluna for coluna in HEADERS_ACCESS_LOG if coluna != "User"]
        cabecalho = ["User", "Pass", *demais_colunas]
        self.worksheet.row_values.return_value = cabecalho
        registro = _login("2026-12-18T23:30:00+00:00")

        with patch("utils._database.criar_registro_acesso", return_value=registro):
            self.database.registrar_acesso({"user": "AIRON.HENRIQUE"})

        valores = self.worksheet.append_row.call_args.args[0]
        self.assertEqual(
            valores,
            ["AIRON.HENRIQUE", ""] + [registro[coluna] for coluna in demais_colunas],
        )

    def test_leitura_retorna_somente_colunas_publicas(self) -> None:
        registro = _login("2026-12-18T23:30:00+00:00")
        registro["Pass"] = "segredo"
        self.worksheet.get_all_records.return_value = [registro]

        resultado = self.database.get_access_log_dataframe()

        self.assertEqual(list(resultado.columns), HEADERS_ACCESS_LOG)
        self.assertNotIn("Pass", resultado.columns)
        self.assertNotIn("segredo", resultado.astype(str).to_numpy())
        self.worksheet.get_all_records.assert_called_once_with(
            numericise_ignore=["all"]
        )

    def test_recusa_gravar_em_cabecalho_divergente(self) -> None:
        self.worksheet.row_values.return_value = ["Usuario", "Data"]

        with self.assertRaisesRegex(ValueError, "cabeçalho divergente"):
            self.database.registrar_acesso({"user": "AIRON.HENRIQUE"})

        self.worksheet.append_row.assert_not_called()


if __name__ == "__main__":
    unittest.main()
