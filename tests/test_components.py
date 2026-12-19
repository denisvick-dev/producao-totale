"""Testes dos componentes visuais compartilhados."""

from __future__ import annotations

import unittest
from unittest.mock import Mock

from components.componentes import kpi_card_html, render_kpi, render_kpi_sm


class TestKpiComponent(unittest.TestCase):
    def test_card_has_accessible_name_and_keyboard_tooltip(self) -> None:
        html = kpi_card_html(
            "Pontos",
            "120,0",
            "No período",
            "azul",
            icone="📊",
            tooltip="Soma das O.S. filtradas",
        )

        self.assertIn('role="group"', html)
        self.assertIn('aria-label="Pontos — 120,0 — No período"', html)
        self.assertIn('tabindex="0"', html)
        self.assertIn('role="tooltip"', html)
        self.assertIn("Soma das O.S. filtradas", html)

    def test_dynamic_content_is_escaped(self) -> None:
        html = kpi_card_html(
            '<img src=x onerror="algo">',
            "<script>alert(1)</script>",
            "<b>não é HTML</b>",
            tooltip='<img src=x onerror="tooltip">',
        )

        self.assertNotIn("<script>", html)
        self.assertNotIn('<img src=x onerror="algo">', html)
        self.assertIn("&lt;script&gt;alert(1)&lt;/script&gt;", html)
        self.assertIn("&lt;b&gt;não é HTML&lt;/b&gt;", html)

    def test_legacy_themes_use_the_same_generator(self) -> None:
        escuro = kpi_card_html("Total", "10", tema="escuro", colorida=True)
        roxo = kpi_card_html("Total", "10", tema="roxo", colorida=True)

        self.assertIn("#E2E8F0", escuro)
        self.assertIn("#F3E8FF", roxo)
        self.assertIn('class="kpi-card"', escuro)
        self.assertIn('class="kpi-card"', roxo)

    def test_render_kpi_delegates_to_shared_html(self) -> None:
        coluna = Mock()
        render_kpi(coluna, "O.S.", "12", "Filtradas", tooltip="Detalhe")

        coluna.html.assert_called_once()
        html = coluna.html.call_args.args[0]
        self.assertIn("O.S.", html)
        self.assertIn("Detalhe", html)

    def test_small_kpi_uses_the_same_accessible_generator(self) -> None:
        coluna = Mock()
        render_kpi_sm(coluna, "Total", "10", "Filtrado", tooltip="Ajuda")

        html = coluna.html.call_args.args[0]
        self.assertIn("kpi-card kpi-card-compact", html)
        self.assertIn('role="group"', html)
        self.assertIn('tabindex="0"', html)
        self.assertIn("Ajuda", html)


if __name__ == "__main__":
    unittest.main()
