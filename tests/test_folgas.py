"""Testes do parser da escala de folgas."""

from __future__ import annotations

import unittest
from datetime import date, timedelta
from io import BytesIO
from pathlib import Path
from unittest.mock import patch

import pandas as pd
from streamlit.testing.v1 import AppTest

from utils._folgas import (
    CODIGOS,
    CODIGOS_AFASTAMENTO,
    CODIGOS_TRABALHO,
    FOLGAS,
    _as_sheets_from_xlsx,
    buscar_registro_pessoal,
    normalizar_codigo,
    parse_sheets,
    parse_rows,
    proxima_folga,
)
from utils._folgas_dashboard import _conformidade, _distribuicao_folgas, _resumo_diario, _status_label


class TestParserEscalaFolgas(unittest.TestCase):
    def test_carrega_e_combina_abas_mensais_do_xlsx(self) -> None:
        abas = {
            "Dezembro 2026": [
                ["Escala dezembro 2026"],
                ["RE", "LOGIN", "Colaborador", "Qui", "Sex"],
                ["", "", "", "31/12", "01/01"],
                ["1", "Z123456", "Pessoa de Teste", "T", "F"],
            ],
            "Janeiro 2027": [
                ["Escala janeiro 2027"],
                ["RE", "LOGIN", "Colaborador", "Sex", "Sáb"],
                ["", "", "", "01/01", "02/01"],
                ["1", "Z123456", "Pessoa de Teste", "T", "F"],
                ["2", "Z654321", "Outra Pessoa", "F", "T"],
            ],
        }
        conteudo = BytesIO()
        with pd.ExcelWriter(conteudo, engine="openpyxl") as writer:
            for nome, linhas in abas.items():
                largura = max(len(linha) for linha in linhas)
                linhas_preenchidas = [
                    linha + [""] * (largura - len(linha))
                    for linha in linhas
                ]
                pd.DataFrame(linhas_preenchidas).to_excel(
                    writer,
                    sheet_name=nome,
                    header=False,
                    index=False,
                )

        escala = parse_sheets(_as_sheets_from_xlsx(conteudo.getvalue()))
        registros = {registro["login"]: registro for registro in escala["records"]}
        self.assertEqual(
            escala["dates"],
            [date(2026, 12, 31), date(2027, 1, 1), date(2027, 1, 2)],
        )
        self.assertEqual(registros["Z123456"]["dias"][date(2026, 12, 31)], "T")
        self.assertEqual(registros["Z123456"]["dias"][date(2027, 1, 1)], "T")
        self.assertEqual(registros["Z123456"]["dias"][date(2027, 1, 2)], "F")
        self.assertEqual(registros["Z654321"]["dias"][date(2027, 1, 1)], "F")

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

    def test_novos_codigos_sao_reconhecidos_e_normalizados(self) -> None:
        rows = [
            ["Escala 2026"],
            ["RE", "LOGIN", "Colaborador", "Seg", "Ter", "Qua", "Qui", "Sex"],
            ["", "", "", "14/12", "15/12", "16/12", "17/12", "18/12"],
            ["1", "Z123456", "Pessoa de Teste", " ft ", "susp.", " lic   pat. ", "SUSP", "LIC. PAT"],
        ]
        dias = parse_rows(rows)["records"][0]["dias"]
        self.assertEqual(list(dias.values()), ["FT", "SUSP.", "LIC PAT.", "SUSP.", "LIC PAT."])
        self.assertEqual(CODIGOS["FT"], "Folga trabalhada")
        self.assertEqual(CODIGOS["SUSP."], "Suspensão")
        self.assertEqual(CODIGOS["LIC PAT."], "Licença paternidade")
        self.assertEqual(normalizar_codigo("lic pat"), "LIC PAT.")
        self.assertEqual(_status_label("lic. pat."), "Licença paternidade")
        self.assertIn("FT", CODIGOS_TRABALHO)
        self.assertNotIn("FT", FOLGAS)
        self.assertTrue({"SUSP.", "LIC PAT."} <= CODIGOS_AFASTAMENTO)
        self.assertTrue({"SUSP.", "LIC PAT."}.isdisjoint(FOLGAS))

    def test_atestado_e_falta_sao_reconhecidos_na_planilha(self) -> None:
        rows = [
            ["Escala 2026"],
            ["RE", "LOGIN", "Colaborador", "Seg", "Ter", "Qua", "Qui", "Sex"],
            ["", "", "", "14/12", "15/12", "16/12", "17/12", "18/12"],
            ["1", "Z123456", "Pessoa de Teste", "ATEST.", "FALTA", " atest ", "Falta.", "Atestado"],
        ]
        dias = parse_rows(rows)["records"][0]["dias"]
        self.assertEqual(list(dias.values()), ["ATEST.", "FALTA", "ATEST.", "FALTA", "ATEST."])
        self.assertEqual(CODIGOS["ATEST."], "Atestado")
        self.assertEqual(CODIGOS["FALTA"], "Falta")
        self.assertEqual(_status_label("atest"), "Atestado")
        self.assertEqual(_status_label("falta."), "Falta")
        self.assertTrue({"ATEST.", "FALTA"} <= CODIGOS_AFASTAMENTO)
        self.assertTrue({"ATEST.", "FALTA"}.isdisjoint(FOLGAS | CODIGOS_TRABALHO))

    def test_proxima_folga_ignora_folga_trabalhada_e_afastamentos(self) -> None:
        inicio = date(2026, 12, 14)
        record = {"dias": {
            inicio: "FT",
            inicio + timedelta(days=1): "SUSP.",
            inicio + timedelta(days=2): "LIC PAT.",
            inicio + timedelta(days=3): "ATEST.",
            inicio + timedelta(days=4): "FALTA",
            inicio + timedelta(days=5): "F",
        }}
        self.assertEqual(proxima_folga(record, inicio), (inicio + timedelta(days=5), "F"))
        self.assertIsNone(proxima_folga(record, inicio + timedelta(days=6)))

    def test_cobertura_conta_ft_como_trabalho_e_novos_afastamentos_fora(self) -> None:
        dia = date(2026, 12, 16)
        records = [
            {"nome": "Trabalho", "dias": {dia: "T"}, "resumo": {}},
            {"nome": "Folga trabalhada", "dias": {dia: "FT"}, "resumo": {}},
            {"nome": "Folga", "dias": {dia: "F"}, "resumo": {}},
            {"nome": "Suspensão", "dias": {dia: "SUSP."}, "resumo": {}},
            {"nome": "Licença", "dias": {dia: "LIC PAT."}, "resumo": {}},
            {"nome": "Atestado", "dias": {dia: "ATEST."}, "resumo": {}},
            {"nome": "Falta", "dias": {dia: "FALTA"}, "resumo": {}},
            {"nome": "Sem código", "dias": {}, "resumo": {}},
        ]
        daily = _resumo_diario(records, [dia]).iloc[0]
        self.assertEqual(daily["Trabalho"], 2)
        self.assertEqual(daily["Folga"], 1)
        self.assertEqual(daily["Folgas"], 1)
        self.assertEqual(daily["Afastamento"], 4)
        self.assertEqual(daily["Sem informação"], 1)
        self.assertEqual(daily["Elegíveis"], 3)
        self.assertEqual(daily["Presentes"], 2)
        self.assertEqual(daily["Cobertura (%)"], 66.7)

    def test_status_de_suspensao_licenca_atestado_e_falta_indica_afastamento(self) -> None:
        dia = date(2026, 12, 16)
        records = [
            {"nome": "Suspensão", "dias": {dia: "T"}, "resumo": {"Status": "Suspensão"}},
            {"nome": "Licença", "dias": {dia: "T"}, "resumo": {"Status": "Licença paternidade"}},
            {"nome": "Licença abreviada", "dias": {dia: "T"}, "resumo": {"Status": "LIC. PAT."}},
            {"nome": "Atestado", "dias": {dia: "T"}, "resumo": {"Status": "ATEST."}},
            {"nome": "Falta", "dias": {dia: "T"}, "resumo": {"Status": "FALTA"}},
            {"nome": "Falta justificada", "dias": {dia: "T"}, "resumo": {"Status": "Falta justificada"}},
            {"nome": "Sem falta", "dias": {dia: "T"}, "resumo": {"Status": "Sem falta"}},
        ]
        daily = _resumo_diario(records, [dia]).iloc[0]
        self.assertEqual(daily["Afastamento"], 6)
        self.assertEqual(daily["Elegíveis"], 1)
        self.assertEqual(daily["Presentes"], 1)

    def test_ft_conta_como_trabalho_na_conformidade_e_novos_afastados_sao_excluidos(self) -> None:
        datas = [date(2026, 12, 14) + timedelta(days=i) for i in range(7)]
        records = [
            {"nome": "Ativo", "login": "A", "resumo": {}, "dias": dict(zip(datas, ["T", "T", "FT", "T", "T", "F", "F"]))},
            {"nome": "Suspensão", "login": "B", "resumo": {}, "dias": dict.fromkeys(datas, "SUSP.")},
            {"nome": "Licença", "login": "C", "resumo": {}, "dias": dict.fromkeys(datas, "LIC PAT.")},
            {"nome": "Atestado", "login": "D", "resumo": {}, "dias": dict.fromkeys(datas, "ATEST.")},
            {"nome": "Falta", "login": "E", "resumo": {}, "dias": dict.fromkeys(datas, "FALTA")},
        ]
        resultado = _conformidade(records, datas).set_index("Login")
        self.assertEqual(list(resultado.index), ["A"])
        self.assertTrue(resultado.loc["A", "Blocos conformes"])
        self.assertEqual(resultado.loc["A", "Máx. dias seguidos"], 5)
        self.assertEqual(resultado.loc["A", "Horas previstas"], 42.0)
        self.assertEqual(resultado.loc["A", "Domingos de folga"], 1)
        distribuicao = _distribuicao_folgas(records, datas).set_index("Login")
        self.assertEqual(list(distribuicao.index), ["A"])
        self.assertEqual(distribuicao.loc["A", "Descansos"], 2)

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


class TestLegendaEscalaFolgas(unittest.TestCase):
    def executar(self, admin: bool = False) -> AppTest:
        datas = [date(2026, 12, 14) + timedelta(days=i) for i in range(6)]
        records = [{
            "nome": "PESSOA UM", "login": "Z1", "resumo": {},
            "dias": dict(zip(datas, ["FT", "SUSP.", "LIC PAT.", "F", "ATEST.", "FALTA"])),
        }]
        records.extend({
            "nome": f"Pessoa {i}", "login": f"Z{i}", "resumo": {},
            "dias": dict.fromkeys(datas, "T"),
        } for i in range(2, 7))
        path = Path(__file__).resolve().parents[1] / "pages" / "folgas.py"
        at = AppTest.from_file(str(path))
        at.session_state["authenticated"] = True
        at.session_state["is_admin"] = admin
        at.session_state["user_info"] = {
            "tecnico": "PESSOA UM", "login": "Z1", "user": "PESSOA.UM",
            "perfil": "ADMIN" if admin else "TÉCNICO",
        }
        with patch("utils._folgas.carregar_escala", return_value={"records": records, "dates": datas}):
            at.run(timeout=30)
            if admin:
                at.radio[0].set_value("Equipe inteira")
                at.run(timeout=30)
        self.assertEqual([item.value for item in at.exception], [])
        self.assertEqual([item.value for item in at.error], [])
        return at

    def assert_legendas(self, texto: str) -> None:
        self.assertIn("<b>FT</b> Folga trabalhada", texto)
        self.assertIn("<b>SUSP.</b> Suspensão", texto)
        self.assertIn("<b>LIC PAT.</b> Licença paternidade", texto)
        self.assertIn("<b>ATEST.</b> Atestado", texto)
        self.assertIn("<b>FALTA</b> Falta", texto)
        self.assertIn("<b>Outros</b> Férias ou afastamento", texto)

    def test_legenda_e_calendario_pessoal_exibem_novos_codigos(self) -> None:
        at = self.executar()
        texto = "\n".join(item.value for item in at.markdown)
        self.assert_legendas(texto)
        self.assertNotIn("Sidebar administrativo compartilhado", texto)
        self.assertTrue(any('data-tema="claro"' in item.value for item in at.get("html")))
        self.assertIn("folgas-day work", texto)
        self.assertIn("<span class='folgas-day-code'>FT</span>", texto)
        self.assertIn("<span class='folgas-day-code'>SUSP.</span>", texto)
        self.assertIn("<span class='folgas-day-code'>LIC PAT.</span>", texto)
        self.assertIn("<span class='folgas-day-code'>ATEST.</span>", texto)
        self.assertIn("<span class='folgas-day-code'>FALTA</span>", texto)
        for descricao in ("Folga trabalhada", "Suspensão", "Licença paternidade", "Atestado", "Falta"):
            self.assertIn(f"<div class='folgas-day-label'>{descricao}</div>", texto)

    def test_seletor_alterna_entre_dezembro_2026_e_janeiro_2027(self) -> None:
        inicio = date(2026, 12, 16)
        datas = [inicio + timedelta(days=offset) for offset in range(47)]
        records = [{
            "nome": "PESSOA UM", "login": "Z1", "resumo": {},
            "dias": dict.fromkeys(datas, "T"),
        }]
        path = Path(__file__).resolve().parents[1] / "pages" / "folgas.py"
        at = AppTest.from_file(str(path))
        at.session_state["authenticated"] = True
        at.session_state["is_admin"] = False
        at.session_state["user_info"] = {
            "tecnico": "PESSOA UM", "login": "Z1", "user": "PESSOA.UM", "perfil": "TÉCNICO",
        }
        with patch("utils._folgas.carregar_escala", return_value={"records": records, "dates": datas}):
            at.run(timeout=30)
            self.assertEqual(at.selectbox[0].options, ["Dezembro 2026", "Janeiro 2027"])
            texto_dezembro = "\n".join(item.value for item in at.markdown)
            self.assertIn("16 de dezembro de 2026 a 31 de dezembro de 2026", texto_dezembro)
            self.assertIn("16 dias de escala", texto_dezembro)
            self.assertNotIn("<div class='folgas-day-month'>JAN 2027</div>", texto_dezembro)

            at.selectbox[0].set_value("Janeiro 2027")
            at.run(timeout=30)
            texto_janeiro = "\n".join(item.value for item in at.markdown)
            self.assertIn("1 de janeiro de 2027 a 31 de janeiro de 2027", texto_janeiro)
            self.assertIn("31 dias de escala", texto_janeiro)
            self.assertIn("<div class='folgas-day-num'>31</div>", texto_janeiro)

            at.selectbox[0].set_value("Dezembro 2026")
            at.run(timeout=30)
            texto_dezembro = "\n".join(item.value for item in at.markdown)
            self.assertIn("16 de dezembro de 2026 a 31 de dezembro de 2026", texto_dezembro)
        self.assertEqual([item.value for item in at.exception], [])

    def test_legenda_tambem_aparece_na_visao_da_equipe(self) -> None:
        at = self.executar(admin=True)
        texto = "\n".join(item.value for item in at.markdown)
        self.assert_legendas(texto)
        self.assertIn("Sidebar administrativo compartilhado", texto)
        self.assertTrue(any('data-tema="escuro"' in item.value for item in at.get("html")))
        self.assertIn("T/FT 6", texto)
        self.assertTrue(any("T/FT/PD/PF" in item.value for item in at.caption))


if __name__ == "__main__":
    unittest.main()
