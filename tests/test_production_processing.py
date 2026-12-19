"""Testes dos cálculos puros da visão de Produção."""

from __future__ import annotations

import unittest
from datetime import date

import pandas as pd

from utils._periods import Periodo
from utils._production_processing import (
    calcular_cenarios_metas,
    calcular_contexto_geral,
)


class TestProductionProcessing(unittest.TestCase):
    def test_short_filter_does_not_fill_days_outside_it_with_zero(self) -> None:
        serie = pd.Series(
            [1000.0, 10.0, 20.0],
            index=pd.to_datetime(["2026-12-01", "2026-12-16", "2026-12-18"]),
        )

        cenarios = calcular_cenarios_metas(
            serie,
            pontos_atuais=30.0,
            dias_restantes=0,
            periodo=Periodo(date(2026, 12, 16), date(2026, 12, 18)),
        )

        self.assertEqual(cenarios["provavel"], 15.0)
        self.assertEqual(cenarios["conservador"], 10.0)
        self.assertAlmostEqual(cenarios["otimista"], 30.0 / 7.0)

    def test_full_windows_keep_the_existing_formulas(self) -> None:
        serie = pd.Series(
            [10.0, 20.0, 30.0],
            index=pd.to_datetime(["2026-12-01", "2026-12-15", "2026-12-18"]),
        )

        cenarios = calcular_cenarios_metas(
            serie,
            pontos_atuais=60.0,
            dias_restantes=0,
            periodo=Periodo(date(2026, 12, 1), date(2026, 12, 18)),
        )

        self.assertEqual(cenarios["provavel"], 20.0)
        self.assertEqual(cenarios["conservador"], 0.0)
        self.assertAlmostEqual(cenarios["otimista"], 50.0 / 7.0)

    def test_operation_context_uses_only_the_dataframe_received(self) -> None:
        filtrado = pd.DataFrame(
            {
                "Técnico": ["A", "B", "A"],
                "Pontos": [100.0, 50.0, 25.0],
            }
        )
        fora_do_filtro = pd.DataFrame({"Técnico": ["C"], "Pontos": [9999.0]})

        total, tecnicos, posicao = calcular_contexto_geral(
            filtrado, "Pontos", "Técnico", "b"
        )

        self.assertEqual(total, 175.0)
        self.assertEqual(tecnicos, 2)
        self.assertEqual(posicao, 2)
        self.assertNotEqual(
            total, float(pd.concat([filtrado, fora_do_filtro])["Pontos"].sum())
        )


if __name__ == "__main__":
    unittest.main()
