"""Testes do parser da escala de folgas."""

from __future__ import annotations

import unittest
from datetime import date, timedelta

from utils._folgas import FOLGAS, buscar_registro_pessoal, parse_rows, proxima_folga
from utils._folgas_dashboard import _conformidade, _resumo_diario


class TestParserEscalaFolgas(unittest.TestCase):
    def test_parseia_dias_e_ajusta_virada_do_ano_no_csv(self) -> None:
        rows = [
            ["ESCALA CORRIGIDA | 16/12/2026 A 03/01/2027"],
            ["CICLO 5x2"],
            ["RE", "LOGIN", "Colaborador", "Qua", "Qui", "Sex", "Sáb"],
            ["", "", "", "16/12", "17/12", "18/12", "19/12"],
            ["8666", "Z693598", "BEATRIZ CHAVES", "T", "F", "T", ""],
            ["", "", "", "56", "56", "56"],
        ]
        escala = parse_rows(rows)
        record = escala["records"][0]
        self.assertEqual(record["login"], "Z693598")
        self.assertEqual(record["dias"][date(2026, 12, 17)], "F")
        self.assertEqual(
            escala["dates"],
            [date(2026, 12, 16), date(2026, 12, 17), date(2026, 12, 18), date(2026, 12, 19)],
        )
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

    def test_preserva_resumos_da_escala_para_uso_admin(self) -> None:
        rows = [
            ["Escala 2026"],
            ["RE", "LOGIN", "Colaborador", "Qua", "Horas 16-31", "Status"],
            ["", "", "", "16/12", "", ""],
            ["1", "Z123456", "Pessoa de Teste", "T", "08:24:00", "OK"],
        ]
        escala = parse_rows(rows)
        resumo = escala["records"][0]["resumo"]
        self.assertEqual(resumo["Horas 16-31"], "08:24:00")
        self.assertEqual(resumo["Status"], "OK")

    def test_vinculo_de_escala_tem_precedencia_sobre_o_login(self) -> None:
        escala_airon = {
            "nome": "AIRON HENRIQUE FERREIRA MINA",
            "login": "Z-AIRON",
            "dias": {},
        }
        escala_jose = {
            "nome": "José Cássio Alves Sampaio",
            "login": "Z-JOSE",
            "dias": {},
        }
        registro = buscar_registro_pessoal(
            [escala_airon, escala_jose],
            "AIRON HENRIQUE FERREIRA MINA",
            "Z-AIRON",
        )
        self.assertIs(registro, escala_jose)

    def test_vinculo_ausente_nao_cai_na_escala_da_conta(self) -> None:
        escala_airon = {
            "nome": "AIRON HENRIQUE FERREIRA MINA",
            "login": "Z-AIRON",
            "dias": {},
        }
        registro = buscar_registro_pessoal(
            [escala_airon],
            "AIRON HENRIQUE FERREIRA MINA",
            "Z-AIRON",
        )
        self.assertIsNone(registro)

    def test_busca_de_escala_padrao_prefere_login_e_faz_fallback_por_nome(self) -> None:
        escala = {"nome": "Pessoa de Teste", "login": "Z123", "dias": {}}
        self.assertIs(
            buscar_registro_pessoal([escala], "Outro Nome", "z123"),
            escala,
        )
        self.assertIs(
            buscar_registro_pessoal([escala], "Pessoa de Teste", "Z-ERRADO"),
            escala,
        )

    def test_proxima_folga_inclui_hoje_e_considera_ff(self) -> None:
        record = {
            "dias": {
                date(2026, 12, 15): "T",
                date(2026, 12, 16): "FF",
                date(2026, 12, 17): "F",
            }
        }
        self.assertEqual(
            proxima_folga(record, date(2026, 12, 16)),
            (date(2026, 12, 16), "FF"),
        )

    def test_proxima_folga_sem_dias_futuros_retorna_none(self) -> None:
        record = {"dias": {date(2026, 12, 15): "F", date(2026, 12, 16): "T"}}
        self.assertIsNone(proxima_folga(record, date(2026, 12, 16)))

    def test_cobertura_exclui_afastamentos_e_exibe_sem_informacao(self) -> None:
        dia = date(2026, 12, 16)
        records = [
            {"nome": "Ativo", "login": "A", "dias": {dia: "T"}, "resumo": {"Status": "Ativo"}},
            {"nome": "Férias", "login": "B", "dias": {dia: "T"}, "resumo": {"Status": "Férias"}},
            {"nome": "Sem código", "login": "C", "dias": {}, "resumo": {}},
        ]
        daily = _resumo_diario(records, [dia]).iloc[0]
        self.assertEqual(daily["Elegíveis"], 1)
        self.assertEqual(daily["Presentes"], 1)
        self.assertEqual(daily["Afastamento"], 1)
        self.assertEqual(daily["Sem informação"], 1)
        self.assertEqual(daily["Cobertura (%)"], 100.0)

    def test_conformidade_avalia_descansos_por_bloco_semanal(self) -> None:
        datas = [date(2026, 12, 14) + timedelta(days=i) for i in range(7)]
        regular = {"nome": "Regular", "login": "A", "resumo": {}, "dias": dict(zip(datas, ["T"] * 5 + ["F", "F"]))}
        irregular = {"nome": "Irregular", "login": "B", "resumo": {}, "dias": dict(zip(datas, ["T"] * 6 + ["F"]))}
        afastado = {"nome": "Férias", "login": "C", "resumo": {"Status": "Férias"}, "dias": dict(zip(datas, ["T"] * 7))}
        resultado = _conformidade([regular, irregular, afastado], datas).set_index("Login")
        self.assertEqual(len(resultado), 2)
        self.assertTrue(resultado.loc["A", "Blocos conformes"])
        self.assertFalse(resultado.loc["B", "Blocos conformes"])
        self.assertIn("6 dias seguidos", resultado.loc["B", "Exceção"])

    def test_falha_com_mensagem_clara_sem_cabecalho(self) -> None:
        with self.assertRaisesRegex(ValueError, "cabeçalho"):
            parse_rows([["planilha sem cabeçalho"]])


if __name__ == "__main__":
    unittest.main()
