"""Testes dos recortes e atalhos de período compartilhados."""

from __future__ import annotations

import unittest
from datetime import date

import pandas as pd

from utils._periods import (
    MES_ANTERIOR,
    ULTIMOS_7_DIAS,
    Periodo,
    calcular_atalho,
    filtrar_mes_anterior_equivalente,
    filtrar_periodo,
    periodo_anterior_equivalente,
    ultimas_competencias,
)


class TestPeriods(unittest.TestCase):
    def setUp(self) -> None:
        self.df = pd.DataFrame(
            {
                "Data": ["01/12/2026", "10/12/2026", "18/12/2026", "inválida"],
                "Técnico": ["A", "A", "B", "A"],
                "Pontos": [10.0, 20.0, 40.0, 999.0],
            }
        )

    def test_same_filter_can_be_applied_to_technician_and_operation(self) -> None:
        inicio, fim = date(2026, 12, 10), date(2026, 12, 18)
        operacao = filtrar_periodo(self.df, "Data", inicio, fim)
        tecnico = filtrar_periodo(
            operacao[operacao["Técnico"].eq("A")], "Data", inicio, fim
        )

        self.assertEqual(operacao["Pontos"].sum(), 60.0)
        self.assertEqual(tecnico["Pontos"].sum(), 20.0)
        self.assertEqual(len(operacao), 2)
        self.assertNotIn(999.0, operacao["Pontos"].tolist())

    def test_filter_rejects_missing_date_column_instead_of_using_all_rows(self) -> None:
        with self.assertRaises(ValueError):
            filtrar_periodo(self.df, None, date(2026, 12, 1), date(2026, 12, 18))

    def test_previous_period_preserves_inclusive_day_count(self) -> None:
        anterior = periodo_anterior_equivalente(date(2026, 12, 1), date(2026, 12, 18))
        self.assertEqual(anterior.inicio, date(2026, 11, 1))
        self.assertEqual(anterior.fim, date(2026, 11, 18))
        self.assertEqual(anterior.dias_inclusivos, 18)
        self.assertEqual(anterior.atalho, MES_ANTERIOR)

    def test_previous_period_handles_month_end_and_leap_year(self) -> None:
        anterior = periodo_anterior_equivalente(date(2024, 3, 30), date(2024, 3, 31))
        self.assertEqual(anterior.fim, date(2024, 2, 29))
        self.assertEqual(anterior.inicio, date(2024, 2, 28))
        self.assertEqual(anterior.dias_inclusivos, 2)

    def test_previous_filter_uses_effective_source_coverage(self) -> None:
        anterior_df = pd.DataFrame(
            {
                "Data": ["2026-11-01", "2026-11-10", "2026-11-18"],
                "Pontos": [5.0, 10.0, 20.0],
            }
        )
        filtrado, periodo = filtrar_mes_anterior_equivalente(
            anterior_df,
            "Data",
            Periodo(date(2026, 12, 10), date(2026, 12, 20)),
        )

        self.assertIsNotNone(periodo)
        self.assertEqual(periodo.inicio, date(2026, 11, 10))
        self.assertEqual(periodo.fim, date(2026, 11, 18))
        self.assertEqual(filtrado["Pontos"].sum(), 30.0)

    def test_shortcut_is_clamped_to_available_dates(self) -> None:
        periodo = calcular_atalho(
            ULTIMOS_7_DIAS, date(2026, 12, 15), date(2026, 12, 18)
        )
        self.assertEqual(periodo.inicio, date(2026, 12, 15))
        self.assertEqual(periodo.fim, date(2026, 12, 18))
        self.assertEqual(periodo.dias_inclusivos, 4)

    def test_shortcut_outside_source_is_rejected(self) -> None:
        with self.assertRaises(ValueError):
            calcular_atalho(MES_ANTERIOR, date(2026, 12, 1), date(2026, 12, 18))

    def test_ultimas_competencias_usa_as_datas_presentes_nao_o_calendario(self) -> None:
        datas = pd.Series(
            ["2026-09-10", "2026-10-05", "2026-11-18", "2026-11-01", "inválida"]
        )
        competencias = [str(p) for p in ultimas_competencias(datas, 3)]
        self.assertEqual(competencias, ["2026-09", "2026-10", "2026-11"])

    def test_ultimas_competencias_descarta_o_mês_mais_antigo_além_da_janela(self) -> None:
        datas = pd.Series(
            ["2026-08-10", "2026-09-10", "2026-10-05", "2026-11-18"]
        )
        competencias = [str(p) for p in ultimas_competencias(datas, 3)]
        self.assertEqual(competencias, ["2026-09", "2026-10", "2026-11"])
        todas = [str(p) for p in ultimas_competencias(datas, None)]
        self.assertEqual(todas, ["2026-08", "2026-09", "2026-10", "2026-11"])

    def test_ultimas_competencias_sem_datas_validas(self) -> None:
        self.assertEqual(ultimas_competencias(pd.Series([], dtype=object)), [])
        self.assertEqual(ultimas_competencias(pd.Series(["inválida", None])), [])


if __name__ == "__main__":
    unittest.main()
