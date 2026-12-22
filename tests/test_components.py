"""Testes dos componentes visuais compartilhados."""

from __future__ import annotations

import unittest
from unittest.mock import Mock

from streamlit.testing.v1 import AppTest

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
        self.assertIn("não é HTML", html)

    def test_compact_card_keeps_subtitle_in_one_card(self) -> None:
        html = kpi_card_html(
            "Total",
            "10",
            "No período",
            compacto=True,
        )

        self.assertIn('class="kpi-card kpi-card-compact"', html)
        self.assertIn('<div class="kpi-sub">No período</div>', html)

    def test_card_removes_residual_kpi_sub_html(self) -> None:
        html = kpi_card_html(
            "Total",
            "10",
            '<div class="kpi-sub">Prod: 12 | Gpon: 4</div>',
        )

        self.assertNotIn("&lt;div class=", html)
        self.assertIn("Prod: 12 | Gpon: 4", html)

    def test_subtitle_stays_in_the_same_html_block_without_delta(self) -> None:
        html = kpi_card_html("Total de Pontos", "16.088,40", "Prod: 10 | Gpon: 6")

        self.assertNotIn("\n\n", html)
        self.assertNotIn("kpi-delta", html)
        self.assertIn('<div class="kpi-sub">Prod: 10 | Gpon: 6</div>', html)
        self.assertTrue(all(linha.strip() for linha in html.splitlines()))

    def test_subtitle_stays_in_the_same_html_block_with_delta(self) -> None:
        html = kpi_card_html("Pontos", "120", "No período", delta="10%", delta_tipo="up")

        self.assertNotIn("\n\n", html)
        self.assertIn("▲ 10%", html)
        self.assertLess(html.index("kpi-delta"), html.index("kpi-sub"))
        self.assertIn('<div class="kpi-sub">No período</div>', html)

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


class TestSidebarTheme(unittest.TestCase):
    def executar(self, perfil: str = "TÉCNICO", login: str = "Z1", flag: bool = False, tema: str = "claro") -> AppTest:
        at = AppTest.from_string(f"""
import streamlit as st
from components.componentes import aplicar_tema_claro, injetar_css_menu_nomes, render_sidebar_portal
st.session_state["is_admin"] = {flag!r}
st.session_state["user_info"] = {{"perfil": {perfil!r}, "login": {login!r}}}
aplicar_tema_claro()
injetar_css_menu_nomes()
render_sidebar_portal(nome="Pessoa", perfil={perfil!r}, login={login!r}, tema={tema!r})
""").run(timeout=30)
        self.assertEqual([item.value for item in at.exception], [])
        return at

    def test_todos_os_perfis_administrativos_recebem_sidebar_escuro(self) -> None:
        for perfil in ("ADMIN", "ADM", "ADMINISTRADOR", "GESTOR", "MANAGER", "SUPERVISOR", "COORDENADOR"):
            with self.subTest(perfil=perfil):
                at = self.executar(perfil=perfil)
                estilos = [item.value for item in at.markdown if "<style>" in item.value]
                self.assertEqual(len(estilos), 3)
                self.assertNotIn("linear-gradient(180deg, #FFFFFF 0%, #E8EEF2 100%)", estilos[0])
                self.assertIn("Sidebar administrativo compartilhado", estilos[-1])
                self.assertIn("#0F172A 0%, #1E293B 100%", estilos[-1])
                self.assertIn("a:hover", estilos[-1])
                self.assertIn("a[aria-current=\"page\"]", estilos[-1])
                self.assertNotIn("background: #F8FAFC", estilos[1])
                perfil_html = at.get("html")[0].value
                self.assertIn('data-tema="escuro"', perfil_html)
                self.assertIn("Sessão Admin", perfil_html)
                self.assertIn("#CBD5E1", at.markdown[-1].value)

    def test_flag_da_sessao_e_login_adm_tambem_ativam_tema_escuro(self) -> None:
        for flag, login in ((True, "Z1"), (False, "adm123")):
            with self.subTest(flag=flag, login=login):
                at = self.executar(login=login, flag=flag)
                self.assertIn('data-tema="escuro"', at.get("html")[0].value)
                self.assertTrue(any("Sidebar administrativo compartilhado" in item.value for item in at.markdown))

    def test_tecnico_mantem_sidebar_claro_e_tema_escuro_explicito_funciona(self) -> None:
        at = self.executar()
        self.assertIn('data-tema="claro"', at.get("html")[0].value)
        self.assertIn("Online", at.get("html")[0].value)
        self.assertFalse(any("Sidebar administrativo compartilhado" in item.value for item in at.markdown))
        self.assertIn("linear-gradient(180deg, #FFFFFF 0%, #E8EEF2 100%)", at.markdown[0].value)
        self.assertTrue(any("background: #F8FAFC" in item.value for item in at.markdown))
        self.assertIn("#64748B", at.markdown[-1].value)

        at = self.executar(tema="escuro")
        self.assertIn('data-tema="escuro"', at.get("html")[0].value)
        self.assertTrue(any("Sidebar administrativo compartilhado" in item.value for item in at.markdown))


if __name__ == "__main__":
    unittest.main()
