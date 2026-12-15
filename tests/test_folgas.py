"""Testes do parser da escala de folgas."""

from __future__ import annotations

import unittest
from datetime import date

from utils._folgas import FOLGAS, parse_rows


class TestParserEscalaFolgas(unittest.TestCase):
    def test_parseia_dias_e_ajusta_virada_do_ano_no_csv(self) -> None:
        rows = [
            ["ESCALA CORRIGIDA | 16/12/2026 A 03/01/2027"],
            ["CICLO 5x2"],
            ["RE", "LOGIN", "Colaborador", "Qua", "Qui", "Sex"],
            ["", "", "", "16/12", "17/12", "18/12"],
            ["8666", "Z693598", "BEATRIZ CHAVES", "T", "F", "T"],
            ["", "", "", "56", "56", "56"],
        ]
        escala = parse_rows(rows)
        record = escala["records"][0]
        self.assertEqual(record["login"], "Z693598")
        self.assertEqual(record["dias"][date(2026, 12, 17)], "F")
        self.assertEqual(escala["dates"], [date(2026, 12, 16), date(2026, 12, 17), date(2026, 12, 18)])
        self.assertIn("F", FOLGAS)

    def test_ignora_linhas_de_resumo_sem_login(self) -> None:
        rows = [
            ["Escala 2026"],
            ["RE", "LOGIN", "Colaborador", "Qua"],
            ["", "", "", "16/12"],
            ["1", "Z123456", "Pessoa de Teste", "FC"],
            ["", "", "TÉCNICOS TRABALHANDO NO DIA", "56"],
        ]
        escala = parse_rows(rows)
        self.assertEqual(len(escala["records"]), 1)
        self.assertEqual(escala["records"][0]["dias"][date(2026, 12, 16)], "FC")

    def test_falha_com_mensagem_clara_sem_cabecalho(self) -> None:
        with self.assertRaisesRegex(ValueError, "cabeçalho"):
            parse_rows([["planilha sem cabeçalho"]])


if __name__ == "__main__":
    unittest.main()
