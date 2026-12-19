"""Testes de integração do seletor de período com o runtime Streamlit."""

from __future__ import annotations

import json
import unittest
from datetime import date

from streamlit.testing.v1 import AppTest

from utils._periods import PERSONALIZADO, TODOS, ULTIMOS_7_DIAS

APP = """
from datetime import date
import streamlit as st
from components.filtros import render_filtro_periodo
from utils._periods import Periodo, TODOS

if not st.session_state.get("iniciado"):
    st.session_state["iniciado"] = True
    st.query_params.update(st.session_state.get("query_inicial", {}))
p = render_filtro_periodo(
    "teste",
    date(2026, 12, 1),
    date(2026, 12, 18),
    prefixo_query="teste",
    valor_inicial=Periodo(date(2026, 12, 1), date(2026, 12, 18), TODOS),
    incluir_todos=True,
)
st.json({
    "inicio": str(p.inicio),
    "fim": str(p.fim),
    "atalho": p.atalho,
    "query": st.query_params.to_dict(),
})
"""


def resultado(at: AppTest) -> dict[str, object]:
    return json.loads(at.json[0].value)


class TestFiltroPeriodoStreamlit(unittest.TestCase):
    def novo_app(self, query: dict[str, str] | None = None) -> AppTest:
        at = AppTest.from_string(APP)
        at.session_state["query_inicial"] = query or {}
        at.run()
        self.assertEqual([item.value for item in at.exception], [])
        return at

    def test_shared_link_preserves_dates_and_unrelated_query_params(self) -> None:
        at = self.novo_app(
            {
                "teste_de": "2026-12-10",
                "teste_ate": "2026-12-12",
                "teste_atalho": PERSONALIZADO,
                "outro_filtro": "manter",
            }
        )

        dados = resultado(at)
        self.assertEqual(dados["inicio"], "2026-12-10")
        self.assertEqual(dados["fim"], "2026-12-12")
        self.assertEqual(dados["query"]["outro_filtro"], "manter")

    def test_shortcut_only_link_calculates_and_persists_the_dates(self) -> None:
        at = self.novo_app({"teste_atalho": ULTIMOS_7_DIAS})

        dados = resultado(at)
        self.assertEqual(dados["inicio"], "2026-12-12")
        self.assertEqual(dados["fim"], "2026-12-18")
        self.assertEqual(dados["atalho"], ULTIMOS_7_DIAS)
        self.assertEqual(dados["query"]["teste_de"], "2026-12-12")
        self.assertEqual(dados["query"]["teste_ate"], "2026-12-18")

    def test_shortcut_custom_and_manual_dates_update_the_url(self) -> None:
        at = self.novo_app()
        at.selectbox[0].select(ULTIMOS_7_DIAS).run()
        self.assertEqual(resultado(at)["inicio"], "2026-12-12")
        self.assertEqual(resultado(at)["fim"], "2026-12-18")

        at.selectbox[0].select(PERSONALIZADO).run()
        dados = resultado(at)
        self.assertEqual(dados["atalho"], PERSONALIZADO)
        self.assertEqual(dados["query"]["teste_atalho"], PERSONALIZADO)
        self.assertEqual(dados["inicio"], "2026-12-12")

        at.date_input[0].set_value(date(2026, 12, 10)).run()
        dados = resultado(at)
        self.assertEqual(dados["inicio"], "2026-12-10")
        self.assertEqual(dados["query"]["teste_de"], "2026-12-10")
        self.assertEqual(dados["atalho"], PERSONALIZADO)

    def test_all_shortcut_cannot_mislabel_a_custom_url_range(self) -> None:
        at = self.novo_app(
            {
                "teste_de": "2026-12-10",
                "teste_ate": "2026-12-12",
                "teste_atalho": TODOS,
            }
        )

        dados = resultado(at)
        self.assertEqual(dados["atalho"], PERSONALIZADO)
        self.assertEqual(dados["inicio"], "2026-12-10")
        self.assertEqual(dados["query"]["teste_atalho"], PERSONALIZADO)

    def test_inverted_url_shows_error_and_uses_valid_fallback(self) -> None:
        at = self.novo_app(
            {
                "teste_de": "2026-12-18",
                "teste_ate": "2026-12-10",
                "teste_atalho": PERSONALIZADO,
            }
        )

        self.assertTrue(
            any("não pode ser posterior" in item.value for item in at.error)
        )
        dados = resultado(at)
        self.assertEqual(dados["inicio"], "2026-12-01")
        self.assertEqual(dados["fim"], "2026-12-18")
        self.assertEqual([item.value for item in at.exception], [])


if __name__ == "__main__":
    unittest.main()
