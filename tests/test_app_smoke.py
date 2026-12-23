"""Smoke tests das páginas com fontes fictícias, sem acessar o Google Sheets."""

from __future__ import annotations

import json
import unittest
from collections.abc import Callable
from pathlib import Path
from unittest.mock import patch

import pandas as pd
import streamlit as st
from streamlit.testing.v1 import AppTest

ROOT = Path(__file__).resolve().parents[1]
HOJE_TESTE = pd.Timestamp("2026-12-18")

PRODUCAO = pd.DataFrame(
    {
        "DATA": [
            "2026-12-01",
            "2026-12-05",
            "2026-12-10",
            "2026-12-10",
            "2026-12-18",
            "2026-12-18",
        ],
        "LOGIN": ["Z1", "Z1", "Z1", "Z2", "Z1", "Z2"],
        "TECNICO": [
            "Pessoa Um",
            "Pessoa Um",
            "Pessoa Um",
            "Pessoa Dois",
            "Pessoa Um",
            "Pessoa Dois",
        ],
        "PONTOS": [100.0, 50.0, 25.0, 40.0, 75.0, 20.0],
        "ORIGEM": ["PROD", "GPON", "PROD", "PROD", "GPON", "PROD"],
        "PROJETO": ["NET-ABCDM"] * 6,
        "EQUIPE": [
            "Equipe A",
            "Equipe A",
            "Equipe A",
            "Equipe B",
            "Equipe A",
            "Equipe B",
        ],
        "SUPERVISOR": ["Sup A", "Sup A", "Sup A", "Sup B", "Sup A", "Sup B"],
    }
)
CONSULTIVO = pd.DataFrame(
    {
        "DATA": ["2026-12-10"],
        "LOGIN": ["Z1"],
        "NOME TÉCNICO": ["Pessoa Um"],
        "PLANO TV": ["TV BOX"],
        "PLANO INTERNET": ["GIGA"],
        "OBSERVACAO": ["123456789"],
        "VALOR": [100.0],
        "PROJETO": ["NET-ABCDM"],
        "SUPERVISOR": ["Sup"],
        "BASE": ["Base 1"],
    }
)
ATIVOS = pd.DataFrame(
    {
        "LOGIN": ["Z1", "Z2"],
        "EQUIPE": ["Equipe A com nome comprido", "Equipe B com nome comprido"],
        "DESCRICAO": ["Ativo fictício para teste"] * 2,
    }
)


class RespostaFake:
    status_code = 200

    def __init__(self, dados: pd.DataFrame) -> None:
        self.content = dados.to_csv(index=False).encode("utf-8")


class RespostaVazia:
    status_code = 404
    content = b""


class DBFake:
    def get_users_dataframe(self) -> pd.DataFrame:
        return pd.DataFrame(
            columns=["Técnico", "Login TOA", "Login RE", "User", "Pass", "Perfil"]
        )

    def get_access_log_dataframe(self) -> pd.DataFrame:
        return pd.DataFrame()


def historico_fake(file_id: str, parcial: bool = False) -> pd.DataFrame:
    dados = PRODUCAO.copy()
    if file_id == "current":
        return dados
    if file_id == "previous":
        datas = [
            "2026-11-01",
            "2026-11-05",
            "2026-11-10",
            "2026-11-10",
            "2026-11-18",
            "2026-11-18",
        ]
    else:
        datas = [
            "2026-10-01",
            "2026-10-05",
            "2026-10-10",
            "2026-10-10",
            "2026-10-18",
            "2026-10-18",
        ]
    dados["DATA"] = datas
    if parcial and file_id == "previous":
        dados = dados[dados["DATA"] <= "2026-11-10"].copy()
    return dados


def wrapper_pagina(nome: str, perfil: str, prefixo: str) -> str:
    path = ROOT / "pages" / f"{nome}.py"
    admin = perfil == "ADMIN"
    return f'''
import streamlit as st
st.session_state["authenticated"] = True
st.session_state["user_info"] = {{
    "tecnico": "{"Admin" if admin else "PESSOA UM"}",
    "login": "{"ADM1" if admin else "Z1"}",
    "login_re": "1",
    "user": "{"ADMIN" if admin else "PESSOA.UM"}",
    "perfil": "{perfil}",
}}
st.session_state["is_admin"] = {admin}
st.query_params["{prefixo}_de"] = "2026-12-01"
st.query_params["{prefixo}_ate"] = "2026-12-18"
st.query_params["{prefixo}_atalho"] = "Personalizado"
path = {str(path)!r}
with open(path, encoding="utf-8") as arquivo:
    source = arquivo.read()
exec(compile(source, path, "exec"), {{"__name__": "__main__", "__file__": path}})
st.json({{
    "query": st.query_params.to_dict(),
    "projeto": st.session_state.get("admin_filtro_projeto"),
}})
'''


def textos(at: AppTest) -> str:
    return "\n".join(str(item.value) for item in at.markdown)


class TestAdminAppSmoke(unittest.TestCase):
    def setUp(self) -> None:
        st.cache_data.clear()
        self.addCleanup(st.cache_data.clear)

    def executar(
        self,
        producao_disponivel: bool = True,
        interacao: Callable[[AppTest], None] | None = None,
    ) -> AppTest:
        producao_atual = (
            PRODUCAO if producao_disponivel else pd.DataFrame({"vazia": []})
        )

        def get_fake(url: str, **kwargs: object) -> RespostaFake:
            if "current" in url:
                return RespostaFake(producao_atual)
            if "1LQKDcLshC6XSXLBVWaEYSpxrro6uydyU9pwDLc38pEg" in url:
                return RespostaFake(ATIVOS)
            return RespostaFake(PRODUCAO)

        def session_get_fake(self: object, url: str, **kwargs: object) -> RespostaFake:
            return RespostaFake(CONSULTIVO)

        with (
            patch("utils._config.get_producao_spreadsheet_id", return_value="current"),
            patch(
                "utils._config.get_producao_mes_anterior_spreadsheet_id",
                return_value="previous",
            ),
            patch(
                "utils._config.get_producao_dois_meses_atras_spreadsheet_id",
                return_value="two",
            ),
            patch(
                "utils._datasources.carregar_base_producao", side_effect=historico_fake
            ),
            patch("utils._database.get_db", return_value=DBFake()),
            patch("requests.get", side_effect=get_fake),
            patch("requests.Session.get", session_get_fake),
            patch.object(pd.Timestamp, "today", return_value=HOJE_TESTE),
        ):
            at = AppTest.from_string(wrapper_pagina("admin", "ADMIN", "admin")).run(
                timeout=30
            )
            if interacao is not None:
                interacao(at)
                at.run(timeout=30)
        self.assertEqual([item.value for item in at.exception], [])
        self.assertEqual([item.value for item in at.error], [])
        return at

    def test_admin_renders_all_sources(self) -> None:
        at = self.executar()
        texto = textos(at)

        self.assertIn("Vendas Consultivas & Produtos", texto)
        self.assertIn("Gerenciamento de Logins", texto)
        self.assertIn("Sidebar administrativo compartilhado", texto)
        self.assertTrue(any('data-tema="escuro"' in item.value for item in at.get("html")))
        self.assertEqual(len(at.tabs), 10)
        self.assertTrue(
            any(
                metric.label == "Pontos no mês atual" and metric.value == "310,00"
                for metric in at.metric
            )
        )
        # 310 pts em cada uma das competências out/nov/dez das bases fictícias.
        self.assertTrue(
            any(
                metric.label == "Pontos nos 3 meses" and metric.value == "930,00"
                for metric in at.metric
            )
        )

    def test_admin_kpi_subtitles_stay_inside_the_html_block(self) -> None:
        at = self.executar()
        cards = [item.value for item in at.markdown if 'class="kpi-card' in item.value]

        self.assertGreaterEqual(len(cards), 10)
        self.assertTrue(all("\n\n" not in card for card in cards))
        self.assertTrue(any('<div class="kpi-sub">Apenas atendimentos de Produção</div>' in card for card in cards))
        self.assertTrue(any('<div class="kpi-sub">Total de linhas na base</div>' in card for card in cards))
        self.assertTrue(any('<div class="kpi-sub">Serviços (TV + NET) contratados</div>' in card for card in cards))

    def test_project_all_survives_rerun_and_is_present_in_shared_url(self) -> None:
        def selecionar_todos(at: AppTest) -> None:
            projeto = next(
                item for item in at.selectbox if item.key == "admin_filtro_projeto"
            )
            projeto.select("Todos")

        at = self.executar(interacao=selecionar_todos)
        dados = json.loads(at.json[0].value)

        self.assertEqual(dados["projeto"], "Todos")
        self.assertEqual(dados["query"]["admin_projeto"], "Todos")

    def test_admin_keeps_consultivo_history_and_logins_without_production(self) -> None:
        at = self.executar(producao_disponivel=False)
        texto = textos(at)

        self.assertIn("Vendas Consultivas & Produtos", texto)
        self.assertIn("Gerenciamento de Logins", texto)
        self.assertTrue(any("Produção atual" in item.value for item in at.warning))
        self.assertTrue(
            any(
                "Comparativo do mês atual indisponível" in item.value
                for item in at.info
            )
        )
        self.assertFalse(
            any(
                metric.label.startswith("Variação vs. mesmo número")
                for metric in at.metric
            )
        )

    def test_acessos_admin_uses_dark_sidebar(self) -> None:
        with patch("utils._database.get_db", return_value=DBFake()):
            at = AppTest.from_string(wrapper_pagina("acessos", "ADMIN", "acessos")).run(timeout=30)
        self.assertEqual([item.value for item in at.exception], [])
        self.assertEqual([item.value for item in at.error], [])
        self.assertIn("Sidebar administrativo compartilhado", textos(at))
        self.assertTrue(any('data-tema="escuro"' in item.value for item in at.get("html")))


class TestProducaoAppSmoke(unittest.TestCase):
    def setUp(self) -> None:
        st.cache_data.clear()
        self.addCleanup(st.cache_data.clear)

    def executar(self, parcial: bool = False) -> AppTest:
        with (
            patch("utils._config.get_producao_spreadsheet_id", return_value="current"),
            patch(
                "utils._config.get_producao_mes_anterior_spreadsheet_id",
                return_value="previous",
            ),
            patch(
                "utils._config.get_producao_dois_meses_atras_spreadsheet_id",
                return_value="two",
            ),
            patch(
                "utils._datasources.carregar_base_producao",
                side_effect=lambda file_id: historico_fake(file_id, parcial),
            ),
            patch("requests.get", return_value=RespostaVazia()),
            patch.object(pd.Timestamp, "today", return_value=HOJE_TESTE),
        ):
            at = AppTest.from_string(
                wrapper_pagina("producao", "TÉCNICO", "producao")
            ).run(timeout=30)
        self.assertEqual([item.value for item in at.exception], [])
        self.assertEqual([item.value for item in at.error], [])
        return at

    def test_production_uses_aligned_previous_period(self) -> None:
        at = self.executar()
        legendas = [item.value for item in at.caption]

        self.assertTrue(
            any(
                "Período comparado: 01/11/2026 a 18/11/2026 (18 dias" in valor
                for valor in legendas
            )
        )
        self.assertIn("Comparativo com o mês anterior", textos(at))
        self.assertIn("Minha produção · últimos 3 meses", textos(at))
        self.assertTrue(
            any(
                "três competências mais recentes presentes nas bases" in valor
                for valor in legendas
            )
        )

    def test_production_labels_partial_previous_coverage(self) -> None:
        at = self.executar(parcial=True)
        legendas = [item.value for item in at.caption]

        self.assertTrue(any("Comparação parcial" in valor for valor in legendas))
        self.assertTrue(
            any("a variação percentual não é exibida" in valor for valor in legendas)
        )


if __name__ == "__main__":
    unittest.main()
