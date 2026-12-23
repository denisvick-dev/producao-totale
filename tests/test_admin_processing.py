"""Regressão das regras e do isolamento de fontes do painel Admin."""

from __future__ import annotations

import unittest
from datetime import date

import pandas as pd
from pandas.testing import assert_frame_equal

from utils._admin_processing import (
    ProcessadorDeDados,
    ProcessamentoAdmin,
    carregar_fonte_segura,
    janela_ultimas_3_competencias,
    montar_historico_admin,
    normalizar_pontos,
    preparar_consultivo,
    preparar_producao_admin,
    processar_fonte_segura,
)


class TestAdminSourceIsolation(unittest.TestCase):
    def test_one_failed_source_does_not_block_the_next_source(self) -> None:
        def indisponivel() -> pd.DataFrame:
            raise RuntimeError("detalhe interno que não deve ir para a UI")

        esperado = pd.DataFrame({"Pontos": [10.0]})
        with self.assertLogs("utils._admin_processing", level="ERROR"):
            falha = carregar_fonte_segura("Produção", indisponivel)
        disponivel = carregar_fonte_segura("Consultivos", lambda: esperado)

        self.assertTrue(falha.dados.empty)
        self.assertIsNotNone(falha.erro)
        self.assertNotIn("detalhe interno", falha.erro or "")
        self.assertFalse(falha.disponivel)
        self.assertIsNone(disponivel.erro)
        assert_frame_equal(disponivel.dados, esperado)
        self.assertTrue(disponivel.disponivel)

    def test_empty_and_invalid_sources_are_reported_without_raising(self) -> None:
        vazia = carregar_fonte_segura("Vazia", pd.DataFrame)
        invalida = carregar_fonte_segura("Inválida", lambda: None)

        self.assertIn("vazia", vazia.erro or "")
        self.assertIn("não retornou", invalida.erro or "")

    def test_processing_failure_returns_the_independent_fallback(self) -> None:
        fallback = pd.DataFrame({"origem": ["fallback"]})

        def falha() -> pd.DataFrame:
            raise ValueError("coluna malformada")

        with self.assertLogs("utils._admin_processing", level="ERROR"):
            resultado = processar_fonte_segura("Regra", falha, fallback)

        self.assertIs(resultado.valor, fallback)
        self.assertIsNotNone(resultado.erro)


class TestAdminProcessingRules(unittest.TestCase):
    def test_point_normalization_is_unchanged(self) -> None:
        serie = pd.Series(["1.234,56", "20,5", "10.5", None, "abc"])
        self.assertEqual(
            normalizar_pontos(serie).tolist(), [1234.56, 20.5, 10.5, 0.0, 0.0]
        )

    def test_consultivo_plan_and_product_rules_are_unchanged(self) -> None:
        base = pd.DataFrame(
            {
                "PLANO TV": ["TV BOX"],
                "PLANO INTERNET": ["GIGA"],
                "OBSERVACAO": ["pedido 123456789"],
            }
        )

        processado = ProcessadorDeDados.processar_completo(base)

        self.assertEqual(processado.loc[0, "QTDE_CONSULTIVO"], 2)
        self.assertEqual(processado.loc[0, "TIPO SERVIÇO"], "TV BOX & GIGA")
        self.assertEqual(processado.loc[0, "QTDE_PRODUTOS"], 1)
        self.assertEqual(processado.loc[0, "QTDE_TV"], 1)
        self.assertEqual(processado.loc[0, "QTDE_VIRTUA"], 1)
        self.assertEqual(processado.loc[0, "QTDE_MESH"], 0)
        self.assertNotIn("QTDE_TV", base.columns, "A entrada não deve ser mutada")

    def test_ranking_formulas_are_unchanged(self) -> None:
        base = pd.DataFrame(
            {
                "Técnico": ["A", "B"],
                "Pontos": [100.0, 50.0],
                "Origem": ["PROD", "GPON"],
                "Equipe": ["X", "X"],
            }
        )

        ranking = ProcessamentoAdmin.construir_ranking(
            base,
            "Técnico",
            "Pontos",
            dias_brutos=5,
            dias_seguros=5,
            dias_passados=10,
            col_equipe="Equipe",
            col_origem="Origem",
        ).set_index("Técnico")

        self.assertEqual(ranking.loc["A", "Qtd O.S."], 1)
        self.assertEqual(ranking.loc["B", "Qtd O.S."], 0)
        self.assertEqual(ranking.loc["A", "Dias Trab"], 10)
        self.assertEqual(ranking.loc["A", "Média/Dia"], 10.0)
        self.assertEqual(ranking.loc["A", "Média/O.S."], 100.0)
        self.assertEqual(ranking.loc["A", "Projeção"], 150.0)
        self.assertEqual(ranking.loc["B", "Projeção"], 75.0)

    def test_production_preparation_preserves_columns_and_normalization(self) -> None:
        base = pd.DataFrame(
            {
                "DATA": ["18/12/2026"],
                "TECNICO": ["  Pessoa  "],
                "PONTOS": ["1.234,5"],
                "PROJETO": [" NET-ABCDM "],
            }
        )

        preparado = preparar_producao_admin(base)

        self.assertEqual(preparado.colunas["tec"], "TECNICO")
        self.assertEqual(preparado.colunas["pontos"], "PONTOS")
        self.assertEqual(preparado.dados.loc[0, "TECNICO"], "Pessoa")
        self.assertEqual(preparado.dados.loc[0, "PONTOS"], 1234.5)
        self.assertEqual(preparado.dados.loc[0, "DATA"], date(2026, 12, 18))
        self.assertEqual(base.loc[0, "PONTOS"], "1.234,5")

    def test_consultivo_preparation_returns_column_metadata(self) -> None:
        base = pd.DataFrame(
            {
                "DATA": ["2026-12-18"],
                "LOGIN": [" Z1 "],
                "PLANO TV": ["TV BOX"],
                "PLANO INTERNET": ["GIGA"],
                "OBSERVACAO": ["123456789"],
            }
        )

        preparado = preparar_consultivo(base)

        self.assertEqual(preparado.colunas["data"], "DATA")
        self.assertEqual(preparado.colunas["tec"], "LOGIN")
        self.assertEqual(preparado.dados.loc[0, "LOGIN"], "Z1")
        self.assertEqual(preparado.dados.loc[0, "QTDE_CONSULTIVO"], 2)
        self.assertEqual(preparado.dados.loc[0, "QTDE_PRODUTOS"], 1)

    def test_history_uses_its_own_full_competence_window(self) -> None:
        base = pd.DataFrame(
            {
                "DATA": ["2026-11-01", "2026-11-30", "2026-12-01"],
                "TECNICO": ["A", "A", "A"],
                "PONTOS": [10.0, 20.0, 30.0],
            }
        )

        historico = montar_historico_admin(
            [base], pd.Timestamp("2026-11-01"), pd.Timestamp("2026-11-30")
        )

        self.assertEqual(historico["Pontos"].sum(), 30.0)
        self.assertEqual(len(historico), 2)

    def test_janela_usa_as_competencias_presentes_nas_bases(self) -> None:
        def base(*datas: str) -> pd.DataFrame:
            return pd.DataFrame(
                {"DATA": list(datas), "TECNICO": ["A"] * len(datas), "PONTOS": [1.0] * len(datas)}
            )

        # Bases defasadas em relação ao calendário (novembro é a mais
        # recente): a janela cobre set–nov, sem descartar setembro.
        inicio, fim = janela_ultimas_3_competencias(
            [base("2026-11-18"), base("2026-10-10"), base("2026-09-15", "2026-08-20")]
        )
        self.assertEqual(inicio, pd.Timestamp("2026-09-01"))
        self.assertEqual(fim.normalize(), pd.Timestamp("2026-11-30"))
        self.assertGreater(fim, pd.Timestamp("2026-11-30"))

    def test_janela_sem_datas_usa_os_ultimos_3_meses_do_calendario(self) -> None:
        inicio, fim = janela_ultimas_3_competencias([pd.DataFrame()])
        hoje = pd.Timestamp.today().normalize()
        self.assertEqual(fim, hoje)
        self.assertEqual(inicio, (hoje.to_period("M") - 2).start_time.normalize())


if __name__ == "__main__":
    unittest.main()
