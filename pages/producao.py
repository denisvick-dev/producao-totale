# pages/producao.py
import calendar
import datetime
import io
import locale
import textwrap
from datetime import timedelta
from typing import Any, cast

import numpy as np
import pandas as pd
import plotly.express as px
import plotly.graph_objects as go
import requests
import streamlit as st

from components.filtros import render_filtro_periodo
from utils._config import (
    get_producao_dois_meses_atras_spreadsheet_id,
    get_producao_mes_anterior_spreadsheet_id,
    get_producao_spreadsheet_id,
)
from utils._datasources import carregar_base_producao as carregar_base_producao_fonte
from utils._periods import (
    PERSONALIZADO,
    TODOS,
    Periodo,
    filtrar_mes_anterior_equivalente,
    filtrar_periodo,
    formatar_periodo,
    limites_periodo,
    ultimas_competencias,
)
from utils._periods import converter_data as converter_data_compartilhada
from utils._production_processing import (
    calcular_cenarios_metas as calcular_cenarios_metas_compartilhado,
)
from utils._production_processing import (
    calcular_contexto_geral as calcular_contexto_geral_compartilhado,
)

# ====================================================
# 1. CONFIGURAÇÃO DA PÁGINA
# ====================================================
st.set_page_config(
    page_title="Visão Produção | TOTALE",
    page_icon="📊",
    layout="wide",
    initial_sidebar_state="expanded",
)

# ====================================================
# 2. PROTEÇÃO DE ACESSO (AUTENTICAÇÃO)
# ====================================================
if not st.session_state.get("authenticated", False):
    st.switch_page("streamlit_app.py")

info_logado = st.session_state.get("user_info", {}) or {}
nome_logado = str(info_logado.get("tecnico", "")).strip().upper()
login_logado = str(info_logado.get("login", "")).strip().upper()
user_logado = str(info_logado.get("user", "")).strip().upper()

# ====================================================
# 3. IMPORTAÇÃO DO DESIGN SYSTEM CORPORATIVO
# ====================================================
try:
    from components.componentes import (
        aplicar_estilo,
        aplicar_tema_claro,
        injetar_css_menu_nomes,
        kpi_card_html,
        render_hero_totale_1,
        render_insight,
        render_kpi,
        render_section_header,
        render_sidebar_portal,
    )
except ImportError:
    st.error("⚠️ Módulo 'componentes.py' não encontrado.")
    st.stop()


def configurar_locale() -> None:
    for loc in ("pt_BR.UTF-8", "Portuguese_Brazil.1252", "pt_BR"):
        try:
            locale.setlocale(locale.LC_TIME, loc)
            return
        except locale.Error:
            continue


configurar_locale()


# ====================================================
# 4. CSS ESPECÍFICO DA PÁGINA DE PRODUÇÃO
# ====================================================
def injetar_css_producao() -> None:
    st.markdown(
        textwrap.dedent(
            """
        <style>
        .card-premium { position: relative; cursor: help; }
        .tooltip-premium {
            visibility: hidden; background-color: #1E293B; color: #F8FAFC;
            text-align: center; border-radius: 8px; padding: 8px 12px;
            position: absolute; z-index: 999; bottom: 115%; left: 50%;
            transform: translateX(-50%); opacity: 0;
            transition: opacity 0.3s ease, bottom 0.3s ease;
            font-size: 11px; font-weight: 500; min-width: 180px;
            box-shadow: 0 10px 40px rgba(0,0,0,0.2); pointer-events: none;
        }
        .tooltip-premium::after {
            content: ""; position: absolute; top: 100%; left: 50%;
            margin-left: -6px; border-width: 6px; border-style: solid;
            border-color: #1E293B transparent transparent transparent;
        }
        .card-premium:hover .tooltip-premium { visibility: visible; opacity: 1; bottom: 105%; }

        [data-testid="stMain"] [data-baseweb="input"],
        [data-testid="stMain"] [data-testid="stDateInput"] > div > div,
        [data-testid="stMain"] div[data-baseweb="select"] > div {
            background-color: #FFFFFF !important;
            border: 1px solid #CBD5E1 !important;
            border-radius: 8px !important;
            box-shadow: 0 1px 3px rgba(0, 0, 0, 0.04) !important;
        }
        [data-testid="stMain"] input {
            color: #0F172A !important;
            font-weight: 600 !important;
            font-size: 14px !important;
            background-color: #FFFFFF !important;
        }
        .loading-totale {
            background: #F8FAFC; border: 1px solid #E2E8F0; border-left: 4px solid #F37C04;
            padding: 16px 20px; border-radius: 10px; margin-bottom: 20px;
            display: flex; align-items: center; justify-content: space-between;
        }
        </style>
        """
        ).strip(),
        unsafe_allow_html=True,
    )


def render_sidebar_perfil() -> None:
    render_sidebar_portal(
        nome=nome_logado,
        login=login_logado,
        user=user_logado,
        pagina_logout="streamlit_app.py",
        perfil=str(info_logado.get("perfil", "")),
    )


# ====================================================
# 5. CARREGAMENTO DAS BASES (GOOGLE SHEETS)
# ====================================================
SPREADSHEET_ID_PRODUCAO = "11Dp9WdZYUrT_LBvfo07Mi8muKXZykU7v"
SPREADSHEET_ID_ATIVOS = "1LQKDcLshC6XSXLBVWaEYSpxrro6uydyU9pwDLc38pEg"
SPREADSHEET_ID_PRODUCAO_MES_ANTERIOR = "1bW7MIzITKAztuJw7IdRpLL0JvatGNXAS"


@st.cache_data(ttl=600, show_spinner=False)
def carregar_base_producao() -> pd.DataFrame:
    """Base atual (Prod + Gpon), compartilhada com a Visão Geral."""
    return carregar_base_producao_fonte(get_producao_spreadsheet_id())


@st.cache_data(ttl=3600, show_spinner=False)
def carregar_base_producao_mes_anterior() -> pd.DataFrame:
    """Base do mês anterior, com os mesmos fallbacks de leitura da base atual."""
    return carregar_base_producao_fonte(
        get_producao_mes_anterior_spreadsheet_id()
    )


@st.cache_data(ttl=3600, show_spinner=False)
def carregar_base_producao_dois_meses_atras() -> pd.DataFrame:
    """Carrega a competência histórica de dois meses atrás (Secret/config)."""
    return carregar_base_producao_fonte(get_producao_dois_meses_atras_spreadsheet_id())


@st.cache_data(ttl=600, show_spinner=False)
def carregar_base_ativos() -> pd.DataFrame:
    """Carrega a planilha Lista Ativos."""
    urls = [
        f"https://docs.google.com/spreadsheets/d/{SPREADSHEET_ID_ATIVOS}/export?format=xlsx",
        f"https://docs.google.com/spreadsheets/d/{SPREADSHEET_ID_ATIVOS}/export?format=csv",
        f"https://drive.google.com/uc?export=download&id={SPREADSHEET_ID_ATIVOS}",
    ]
    for url in urls:
        try:
            resp = requests.get(url, timeout=(5, 30))
        except requests.RequestException:
            continue
        if resp.status_code != 200 or len(resp.content) <= 100:
            continue

        content = resp.content
        if url.endswith("format=xlsx"):
            try:
                abas = pd.read_excel(
                    io.BytesIO(content), sheet_name=None, engine="openpyxl"
                )
                for df_aba in abas.values():
                    if not df_aba.empty and df_aba.shape[1] > 1:
                        return df_aba
            except Exception:
                pass

        for csv_kwargs in (
            {"sep": None, "engine": "python", "encoding": "utf-8"},
            {"sep": ";", "encoding": "latin-1"},
            {"sep": ",", "encoding": "utf-8"},
        ):
            csv_kwargs: dict[str, Any] = dict(csv_kwargs)
            try:
                df = pd.read_csv(io.BytesIO(content), **csv_kwargs)
                if not df.empty and df.shape[1] > 1:
                    return df
            except Exception:
                continue

        try:
            df = pd.read_excel(io.BytesIO(content), engine="openpyxl")
            if not df.empty and df.shape[1] > 1:
                return df
        except Exception:
            continue
    return pd.DataFrame()


# ====================================================
# 6. UTILITÁRIOS
# ====================================================
class Utilitarios:
    @staticmethod
    def buscar_coluna(df: pd.DataFrame, palavras_chave: list[str]) -> str | None:
        cols_upper = {str(c).upper().strip(): str(c) for c in df.columns}
        for palavra in palavras_chave:
            key = palavra.upper().strip()
            if key in cols_upper:
                return cols_upper[key]
        return None

    @staticmethod
    def encontrar_coluna_data(df: pd.DataFrame) -> str | None:
        return Utilitarios.buscar_coluna(
            df,
            ["Data Agendamento", "Data Conclusão", "Data", "Date", "Data_Execucao"],
        )

    @staticmethod
    def normalizar_chave_string(series: pd.Series) -> pd.Series:
        """Limpa floats (.0), tira espaços extras e coloca em caixa alta para dar match exato."""
        return (
            series.astype(str)
            .str.strip()
            .str.replace(r"\.0$", "", regex=True)
            .str.upper()
        )

    @staticmethod
    def calcular_variacao(vf: float, vg: float) -> tuple[str, str]:
        if vg == 0 or pd.isna(vg):
            return "neutra", "S/D"
        if abs(vf - vg) < 0.0001:
            return "neutra", "Visão Geral"
        p = ((vf - vg) / vg) * 100
        if p > 0:
            return "positiva", f"+{Utilitarios.formatar_numero(p, 1)}%"
        if p < 0:
            return "negativa", f"{Utilitarios.formatar_numero(p, 1)}%"
        return "neutra", "0%"

    @staticmethod
    def calcular_share(vf: float, vg: float) -> tuple[str, str]:
        if vg == 0 or pd.isna(vg):
            return "neutra", "0% do Total"
        if abs(vf - vg) < 0.0001:
            return "neutra", "Visão Geral"
        share = (vf / vg) * 100
        return "share", f"{Utilitarios.formatar_numero(share, 1)}% do Total"

    @staticmethod
    def formatar_numero(v: float, casas_decimais: int = 2) -> str:
        if pd.isna(v):
            return "0," + "0" * casas_decimais if casas_decimais else "0"
        return (
            f"{v:,.{casas_decimais}f}".replace(",", "X")
            .replace(".", ",")
            .replace("X", ".")
        )

    @staticmethod
    def formatar_posicao(valor: Any) -> str:
        try:
            v = int(valor)
            return {1: f"🥇 {v}º", 2: f"🥈 {v}º", 3: f"🥉 {v}º"}.get(v, f"{v}º")
        except (ValueError, TypeError):
            return str(valor)

    @staticmethod
    def colorir_metas(valor: Any) -> str:
        try:
            v = float(valor)
        except (ValueError, TypeError):
            return ""
        if v >= 400:
            return (
                "background-color:#1E3A8A;color:#FFFFFF;font-weight:800;"
                "border-left:3px solid #0F172A;text-align:center;"
            )
        if v >= 375:
            return (
                "background-color:#DBEAFE;color:#1E40AF;font-weight:800;"
                "border-left:3px solid #3B82F6;text-align:center;"
            )
        if v >= 350:
            return (
                "background-color:#DCFCE7;color:#166534;font-weight:700;"
                "border-left:3px solid #22C55E;text-align:center;"
            )
        if v >= 300:
            return (
                "background-color:#FEF9C3;color:#854D0E;font-weight:700;"
                "border-left:3px solid #EAB308;text-align:center;"
            )
        return "font-weight:700;border-left:3px solid #EF4444;text-align:center;"

    @staticmethod
    def obter_feriados_nacionais(ano: int) -> list[datetime.date]:
        """
        Calcula os feriados nacionais fixos e móveis brasileiros para o ano informado.
        Inclui Carnaval, Sexta-feira Santa, Corpus Christi e Consciência Negra.
        """
        # Algoritmo de Butcher (Computus) para o Domingo de Páscoa
        a = ano % 19
        b = ano // 100
        c = ano % 100
        d = b // 4
        e = b % 4
        f = (b + 8) // 25
        g = (b - f + 1) // 3
        h = (19 * a + b - d - g + 15) % 30
        i = c // 4
        k = c % 4
        l_val = (32 + 2 * e + 2 * i - h - k) % 7
        m = (a + 11 * h + 22 * l_val) // 451
        mes = (h + l_val - 7 * m + 114) // 31
        dia = ((h + l_val - 7 * m + 114) % 31) + 1
        pascoa = datetime.date(ano, mes, dia)

        feriados = [
            datetime.date(ano, 1, 1),  # Confraternização Universal
            pascoa - timedelta(days=48),  # Segunda-feira de Carnaval
            pascoa - timedelta(days=47),  # Terça-feira de Carnaval
            pascoa - timedelta(days=2),  # Sexta-feira Santa (Paixão de Cristo)
            datetime.date(ano, 4, 21),  # Tiradentes
            datetime.date(ano, 5, 1),  # Dia Mundial do Trabalho
            pascoa + timedelta(days=60),  # Corpus Christi
            datetime.date(ano, 9, 7),  # Independência do Brasil
            datetime.date(ano, 10, 12),  # Nossa Senhora Aparecida
            datetime.date(ano, 11, 2),  # Finados
            datetime.date(ano, 11, 15),  # Proclamação da República
            datetime.date(ano, 11, 20),  # Dia Nacional de Zumbi e da Consciência Negra
            datetime.date(ano, 12, 25),  # Natal
        ]
        return feriados

    @staticmethod
    def calcular_dias_uteis(
        df: pd.DataFrame, col_data: str | None = None
    ) -> tuple[int, int, Any, int]:
        """
        Calcula os dias úteis do mês (Segunda a Sábado, exceto Domingos e Feriados).
        """
        col = col_data or Utilitarios.encontrar_coluna_data(df)
        data_referencia: Any = (
            pd.to_datetime(df[col].max()).date()
            if col and pd.notna(df[col].max())
            else datetime.date.today()
        )
        ano, mes = data_referencia.year, data_referencia.month
        primeiro = datetime.date(ano, mes, 1)
        _, ult = calendar.monthrange(ano, mes)
        ultimo = datetime.date(ano, mes, ult)

        p_np = np.datetime64(primeiro)
        m_np = np.datetime64(data_referencia)
        u_np = np.datetime64(ultimo)

        weekmask = "1111110"  # seg-sáb = 1 | dom = 0

        # Lista de feriados nacionais do ano
        feriados = Utilitarios.obter_feriados_nacionais(ano)
        feriados_np = np.array(feriados, dtype="datetime64[D]")

        total = int(
            np.busday_count(
                p_np,
                u_np + np.timedelta64(1, "D"),
                weekmask=weekmask,
                holidays=feriados_np,
            )
        )
        passados = int(
            np.busday_count(
                p_np,
                m_np + np.timedelta64(1, "D"),
                weekmask=weekmask,
                holidays=feriados_np,
            )
        )
        brutos = max(0, total - passados)
        seguros = max(1, brutos)
        return brutos, seguros, data_referencia, passados

    @staticmethod
    def converter_data(series: pd.Series) -> pd.Series:
        return converter_data_compartilhada(series)

    @staticmethod
    def normalizar_pontos(series: pd.Series) -> pd.Series:
        if series is None or series.empty:
            return pd.Series(dtype=float)
        if pd.api.types.is_numeric_dtype(series):
            return series.fillna(0.0).astype(float)
        s = series.astype(str).str.strip().str.replace(r"[^\d.,\-]", "", regex=True)
        has_comma = s.str.contains(",")
        has_dot = s.str.contains(r"\.")
        s = s.where(
            ~(has_comma & has_dot),
            s.str.replace(".", "", regex=False).str.replace(",", ".", regex=False),
        )
        s = s.where(~has_comma | has_dot, s.str.replace(",", ".", regex=False))
        return pd.to_numeric(s, errors="coerce").fillna(0.0).astype(float)


# ====================================================
# 7. FUNÇÃO DE MERGE PRODUÇÃO (CódAuxEquip) X ATIVOS (Login)
# ====================================================
def realizar_merge_producao_ativos(
    df_prod: pd.DataFrame, df_ativos: pd.DataFrame
) -> pd.DataFrame:
    """
    Realiza LEFT JOIN da Produção com a Lista Ativos:
    Unindo CódAuxEquip (Produção) == Login (Lista Ativos).
    """
    if df_prod.empty or df_ativos.empty:
        return df_prod

    col_prod_key = Utilitarios.buscar_coluna(
        df_prod,
        [
            "CódAuxEquipe",
        ],
    )

    col_ativos_key = Utilitarios.buscar_coluna(
        df_ativos, ["Login", "LOGIN", "CodAuxEquipe", "RE", "MATRICULA"]
    )

    if not col_prod_key or not col_ativos_key:
        return df_prod

    df_p = df_prod.copy()
    df_a = df_ativos.copy()

    df_p["__chave_merge__"] = Utilitarios.normalizar_chave_string(df_p[col_prod_key])
    df_a["__chave_merge__"] = Utilitarios.normalizar_chave_string(df_a[col_ativos_key])

    df_a = df_a.drop_duplicates(subset=["__chave_merge__"], keep="first")

    df_merged = df_p.merge(
        df_a, on="__chave_merge__", how="left", suffixes=("", "_ativos")
    )
    df_merged = df_merged.drop(columns=["__chave_merge__"])

    return df_merged


class Graficos:
    @staticmethod
    def grafico_combo_raiox(
        df: pd.DataFrame,
        x_col: str,
        y_bar: str,
        y_line: str,
        meta_dia: float | None = None,
    ) -> go.Figure:
        df_plot = df.copy()

        # Garante eixo X só com data (sem hora)
        df_plot[x_col] = pd.to_datetime(df_plot[x_col]).dt.normalize()

        fig = go.Figure()

        # Barras — Volume de O.S. (eixo esquerdo)
        fig.add_trace(
            go.Bar(
                x=df_plot[x_col],
                y=df_plot[y_bar],
                name="Volume O.S.",
                marker_color="rgba(148, 163, 184, 0.45)",
                marker_line=dict(color="#94A3B8", width=1),
                opacity=1,
                hovertemplate="<b>%{x|%d/%m/%Y}</b><br>O.S.: %{y}<extra></extra>",
            )
        )

        # Linha — Pontos (eixo direito)
        fig.add_trace(
            go.Scatter(
                x=df_plot[x_col],
                y=df_plot[y_line],
                name="Pontos",
                mode="lines+markers+text",
                line=dict(color="#012869", width=3),
                marker=dict(
                    size=9, color="#F37C04", line=dict(width=2, color="#012869")
                ),
                text=[Utilitarios.formatar_numero(v, 2) for v in df_plot[y_line]],
                textposition="top center",
                textfont=dict(size=11, color="#012869"),
                yaxis="y2",
                hovertemplate="<b>%{x|%d/%m/%Y}</b><br>Pontos: %{y:.2f}<extra></extra>",
            )
        )

        # Meta diária no EIXO DE PONTOS (y2) — correção principal
        if meta_dia and meta_dia > 0:
            fig.add_hline(
                y=meta_dia,
                yref="y2",  # ← eixo direito (Pontos)
                line_dash="dash",
                line_color="#F37C04",
                line_width=2,
                annotation_text=f"Meta/dia: {Utilitarios.formatar_numero(meta_dia, 2)} pts",
                annotation_position="top left",
                annotation=dict(
                    font=dict(size=11, color="#C2410C"),
                    bgcolor="rgba(255,247,237,0.9)",
                    bordercolor="#FDBA74",
                    borderwidth=1,
                    borderpad=4,
                ),
            )

        fig.update_layout(
            margin=dict(l=10, r=60, t=40, b=10),
            legend=dict(
                orientation="h",
                yanchor="bottom",
                y=1.08,
                xanchor="right",
                x=1,
                bgcolor="rgba(0,0,0,0)",
            ),
            hovermode="x unified",
            bargap=0.25,
            yaxis=dict(
                title="Quantidade O.S.",
                showgrid=True,
                gridcolor="rgba(0,0,0,0.05)",
                zeroline=False,
                side="left",
            ),
            yaxis2=dict(
                title="Pontos",
                overlaying="y",
                side="right",
                showgrid=False,
                zeroline=False,
                tickformat=".2f",
                # Garante que a meta e os pontos caibam com folga
                rangemode="tozero",
            ),
            xaxis=dict(
                title="",
                showgrid=False,
                tickformat="%d/%m",  # só dia/mês
                dtick="D1",  # 1 tick por dia
                tickangle=0,
                type="date",
            ),
            plot_bgcolor="rgba(0,0,0,0)",
            paper_bgcolor="rgba(0,0,0,0)",
        )
        return fig


# ====================================================
# 8. PROCESSAMENTO (METAS E CONTEXTO)
# ====================================================
METAS_MENSAIS = (300, 350, 375, 400)
META_PRINCIPAL = 400


class ProcessamentoDados:
    @staticmethod
    def calcular_cenarios_metas(
        serie_diaria: pd.Series,
        pontos_atuais: float,
        dias_restantes: int,
        periodo: Periodo | None = None,
    ) -> dict[str, float]:
        return calcular_cenarios_metas_compartilhado(
            serie_diaria, pontos_atuais, dias_restantes, periodo
        )

    @staticmethod
    def projetar_por_cenario(
        pontos_atuais: float, taxa_diaria: float, dias_restantes: int
    ) -> float:
        return float(pontos_atuais) + float(taxa_diaria) * max(0, int(dias_restantes))

    @staticmethod
    def classificar_chance(
        pontos_atuais: float,
        meta: float,
        projecao: float,
        necessario: float,
        taxa_provavel: float,
    ) -> str:
        """Probabilidade simplificada: Alta / Média / Baixa."""
        if pontos_atuais >= meta:
            return "Alta"
        if projecao >= meta:
            return "Alta" if necessario <= taxa_provavel * 1.05 else "Média"
        if projecao >= meta * 0.90:
            return "Média"
        return "Baixa"

    @staticmethod
    def calcular_painel_metas(
        pontos_atuais: float,
        dias_restantes: int,
        cenarios: dict[str, float] | None = None,
    ) -> pd.DataFrame:
        seguros = max(1, dias_restantes)
        taxas = cenarios or {"provavel": 0.0, "conservador": 0.0, "otimista": 0.0}
        linhas: list[dict[str, Any]] = []
        for meta in METAS_MENSAIS:
            falta = max(0.0, float(meta) - pontos_atuais)
            pct = min(100.0, (pontos_atuais / meta) * 100) if meta else 0.0
            necessario = falta / seguros
            _, txt_var = Utilitarios.calcular_variacao(pontos_atuais, float(meta))

            if pontos_atuais >= meta:
                situacao = "✅ Atingida"
            elif necessario <= 100:
                situacao = "🎯 Em busca"
            else:
                situacao = "🔴 Exige ritmo alto"

            projecao = ProcessamentoDados.projetar_por_cenario(
                pontos_atuais, taxas.get("provavel", 0.0), dias_restantes
            )
            chance = ProcessamentoDados.classificar_chance(
                pontos_atuais,
                float(meta),
                projecao,
                necessario,
                taxas.get("provavel", 0.0),
            )

            linhas.append(
                {
                    "Meta": meta,
                    "Pontos Atuais": round(pontos_atuais, 2),
                    "Progresso": round(pct, 1),
                    "Faltam": round(falta, 1),
                    "Pontos/Dia Necessário": round(necessario, 2),
                    "Projeção": round(projecao, 2),
                    "Chance": chance,
                    "Vs Meta": txt_var,
                    "Situação": situacao,
                }
            )
        return pd.DataFrame(linhas)

    @staticmethod
    def calcular_contexto_geral(
        df_global: pd.DataFrame,
        col_pontos: str,
        col_tec: str | None,
        identidade: str | None,
    ) -> tuple[float, int, int | None]:
        return calcular_contexto_geral_compartilhado(
            df_global, col_pontos, col_tec, identidade
        )


_TEMAS_CARD = {
    "azul": {
        "fundo": "#F0F9FF",
        "texto": "#012869",
        "borda": "#0EA5E9",
        "titulo": "#075985",
    },
    "verde": {
        "fundo": "#F0FDF4",
        "texto": "#15803D",
        "borda": "#22C55E",
        "titulo": "#166534",
    },
    "laranja": {
        "fundo": "#FFF7ED",
        "texto": "#F37C04",
        "borda": "#F97316",
        "titulo": "#9A3412",
    },
    "cinza": {
        "fundo": "#F8FAFC",
        "texto": "#334155",
        "borda": "#94A3B8",
        "titulo": "#64748B",
    },
    "escuro": {
        "fundo": "#0F172A",
        "texto": "#F8FAFC",
        "borda": "#64748B",
        "titulo": "#94A3B8",
    },
    "roxo": {
        "fundo": "#FAF5FF",
        "texto": "#7E22CE",
        "borda": "#A855F7",
        "titulo": "#6B21A8",
    },
}


def _criar_card_tooltip(
    titulo: str,
    valor: str,
    tema: str = "azul",
    subtitulo: str = "",
    icone: str = "",
    tooltip: str = "",
) -> str:
    return kpi_card_html(
        titulo,
        valor,
        subtitulo,
        tema,
        colorida=True,
        icone=icone,
        tooltip=tooltip,
    )


# ====================================================
# 9. INICIALIZAÇÃO DA INTERFACE & EXECUÇÃO DO MERGE
# ====================================================
aplicar_estilo()
aplicar_tema_claro()
injetar_css_producao()
injetar_css_menu_nomes()
render_sidebar_perfil()

nome_exibicao = nome_logado.title() if nome_logado else (user_logado or login_logado)

render_hero_totale_1(
    titulo="Prévia de Produtividade",
    subtitulo=f"Auditoria de O.S., Pontos e Metas para o técnico(a) {nome_exibicao.upper()}",
    icone="bar_chart",
    badge="Painel do Técnico",
    usar_material=True,
)

loader = st.empty()
loader.markdown(
    """<div class="loading-totale">
        <span style="color:#012869; font-weight:700;">⚡ Sincronizando produção, ativos e histórico...</span>
        <span style="color:#F37C04; font-weight:800; font-size:13px;">Aguarde</span>
    </div>""",
    unsafe_allow_html=True,
)

df_prod_raw = carregar_base_producao()
df_ativos_raw = carregar_base_ativos()
df_prod_mes_ant_raw = carregar_base_producao_mes_anterior()
df_prod_dois_meses_raw = carregar_base_producao_dois_meses_atras()

# A base completa é mantida sem o merge para os indicadores globais. O
# cruzamento com a Lista de Ativos é feito somente depois do recorte do
# técnico (abaixo), evitando copiar a base inteira a cada interação.
df_raw = df_prod_raw
df_raw_mes_ant = df_prod_mes_ant_raw

loader.empty()

if df_raw.empty:
    render_insight(
        "Não foi possível carregar a base de produção do Google Sheets. Verifique o compartilhamento da planilha.",
        "critico",
    )
    st.stop()


# ====================================================
# 10. FILTRAGEM DO TÉCNICO LOGADO
# ====================================================
def filtrar_tecnico(df: pd.DataFrame) -> pd.DataFrame:
    mask = pd.Series(False, index=df.index)
    colunas_identidade = {
        "LOGIN",
        "MATRICULA",
        "MATRÍCULA",
        "RE",
        "NETSALES",
        "ID",
        "CODIGO",
        "CÓDIGO",
        "USER",
        "USUARIO",
        "USUÁRIO",
        "USERNAME",
        "CODAUXEQUIP",
        "CODAUXEQUIPE",
        "CÓDAUXEQUIPE",
        "COD_AUX_EQUIPE",
        "LOGIN NETSALES",
        "LOGIN_NETSALES",
    }
    colunas_nome = {
        "TECNICO",
        "TÉCNICO",
        "VENDEDOR",
        "NOME",
        "NOME EQUIPE",
        "NOME TÉCNICO",
        "NOME_TECNICO",
        "COLABORADOR",
    }

    for col in df.columns:
        col_name = str(col).strip().upper()
        identificar = col_name in colunas_identidade
        comparar_nome = col_name in colunas_nome and bool(nome_logado)
        if not (identificar or comparar_nome):
            continue

        # Só normaliza as colunas candidatas: antes, todas as dezenas de
        # colunas da base eram convertidas para texto em cada rerun.
        col_series = df[col].astype(str).str.strip().str.upper()

        if identificar:
            for valor in (login_logado, user_logado):
                if valor:
                    mask |= col_series.eq(valor)

        if comparar_nome:
            mask |= col_series.eq(nome_logado)
    return df[mask].copy()


def preparar_recorte_tecnico(
    df_base: pd.DataFrame, df_ativos: pd.DataFrame
) -> pd.DataFrame:
    """Filtra o técnico antes do merge e só cruza a base inteira se preciso.

    Em bases nas quais a identificação do técnico só aparece depois do merge
    com a Lista de Ativos, o fallback mantém o comportamento anterior.
    """
    recorte = filtrar_tecnico(df_base)
    if recorte.empty and not df_base.empty:
        return filtrar_tecnico(realizar_merge_producao_ativos(df_base, df_ativos))
    return realizar_merge_producao_ativos(recorte, df_ativos)


df_prod = preparar_recorte_tecnico(df_raw, df_ativos_raw)
df_prod_mes_ant = preparar_recorte_tecnico(df_raw_mes_ant, df_ativos_raw)
df_prod_dois_meses = preparar_recorte_tecnico(df_prod_dois_meses_raw, df_ativos_raw)

if df_prod.empty:
    render_insight(
        f"Nenhum registro de produção localizado para <b>{nome_exibicao}</b> "
        f"(Login: <b>{login_logado or '—'}</b> · User: <b>{user_logado or '—'}</b>).",
        "alerta",
    )
    st.stop()

col_tec_global = Utilitarios.buscar_coluna(
    df_raw, ["TECNICO", "TÉCNICO", "NOME", "COLABORADOR", "NOME EQUIPE"]
)
if not col_tec_global and not df_ativos_raw.empty:
    # Bases antigas podem identificar o técnico apenas na Lista de Ativos.
    # Nesse caso o merge completo (feito uma única vez) alimenta o ranking.
    df_raw = realizar_merge_producao_ativos(df_raw, df_ativos_raw)
    col_tec_global = Utilitarios.buscar_coluna(
        df_raw, ["TECNICO", "TÉCNICO", "NOME", "COLABORADOR", "NOME EQUIPE"]
    )

identidade_tec: str | None = None
if col_tec_global and col_tec_global in df_prod.columns:
    try:
        moda = df_prod[col_tec_global].dropna().astype(str).str.strip().mode()
        if not moda.empty:
            identidade_tec = str(moda.iloc[0])
    except Exception:
        identidade_tec = None

col_data = Utilitarios.buscar_coluna(
    df_prod, ["DATA", "DATA AGENDAMENTO", "DATA CONCLUSÃO", "DATA_EXECUCAO", "DATE"]
)
if col_data:
    df_prod[col_data] = Utilitarios.converter_data(df_prod[col_data]).dt.date

col_data_ant = Utilitarios.buscar_coluna(
    df_prod_mes_ant,
    ["DATA", "DATA AGENDAMENTO", "DATA CONCLUSÃO", "DATA_EXECUCAO", "DATE"],
)
if col_data_ant:
    df_prod_mes_ant[col_data_ant] = Utilitarios.converter_data(
        df_prod_mes_ant[col_data_ant]
    ).dt.date

# ====================================================
# 11. FILTROS DE PERÍODO
# ====================================================
limites_atuais = limites_periodo(df_prod, col_data)
if limites_atuais is None:
    render_insight(
        "A base de produção não possui uma coluna de data válida. "
        "Os comparativos por período ficam indisponíveis até corrigir a fonte.",
        "alerta",
    )
    st.stop()

min_date = limites_atuais[0]
max_date = max(limites_atuais[1], datetime.date.today())
inicio_inicial = st.session_state.get("filtro_data_inicio", min_date)
fim_inicial = st.session_state.get("filtro_data_fim", max_date)
inicio_inicial = max(min_date, min(inicio_inicial, max_date))
fim_inicial = max(min_date, min(fim_inicial, max_date))
if inicio_inicial > fim_inicial:
    inicio_inicial, fim_inicial = min_date, max_date
atalho_inicial = (
    TODOS
    if (inicio_inicial, fim_inicial) == (min_date, max_date)
    else PERSONALIZADO
)

with st.container(border=True):
    render_section_header("🎯", "Filtro de Período")
    periodo_atual = render_filtro_periodo(
        "producao_periodo",
        min_date,
        max_date,
        prefixo_query="producao",
        valor_inicial=Periodo(inicio_inicial, fim_inicial, atalho_inicial),
        incluir_todos=True,
    )

st.session_state["filtro_data_inicio"] = periodo_atual.inicio
st.session_state["filtro_data_fim"] = periodo_atual.fim
df_tec_prod = filtrar_periodo(
    df_prod, col_data, periodo_atual.inicio, periodo_atual.fim
)

if df_tec_prod.empty:
    st.info("💡 Nenhuma produção encontrada para o período selecionado.")
    st.stop()

st.divider()

# ====================================================
# 12. PROCESSAMENTO DE PONTOS, DIAS ÚTEIS E MÉTRICAS
# ====================================================
col_pontos = Utilitarios.buscar_coluna(
    df_tec_prod, ["PONTOS", "PONTO", "PTS", "PONTUACAO", "PREVIA"]
)
col_origem = Utilitarios.buscar_coluna(
    df_tec_prod, ["ORIGEM", "TIPO", "SISTEMA", "FONTE", "TIPO_OS", "__ORIGEM__"]
)
col_prod_especifica = Utilitarios.buscar_coluna(
    df_tec_prod, ["PONTOS_PROD", "PROD_PONTOS", "PONTOS PROD"]
)
col_gpon_especifica = Utilitarios.buscar_coluna(
    df_tec_prod, ["PONTOS_GPON", "GPON_PONTOS", "PONTOS GPON"]
)

if col_pontos:
    df_tec_prod[col_pontos] = Utilitarios.normalizar_pontos(df_tec_prod[col_pontos])

pontos_prod = 0.0
pontos_gpon = 0.0

if col_prod_especifica and col_gpon_especifica:
    df_tec_prod[col_prod_especifica] = Utilitarios.normalizar_pontos(
        df_tec_prod[col_prod_especifica]
    )
    df_tec_prod[col_gpon_especifica] = Utilitarios.normalizar_pontos(
        df_tec_prod[col_gpon_especifica]
    )
    pontos_prod = float(df_tec_prod[col_prod_especifica].sum())
    pontos_gpon = float(df_tec_prod[col_gpon_especifica].sum())
elif col_origem and col_pontos:
    origem_series = df_tec_prod[col_origem].astype(str).str.upper()
    mask_prod = origem_series.str.contains("PROD", na=False)
    mask_gpon = origem_series.str.contains("GPON", na=False)
    pontos_prod = float(df_tec_prod.loc[mask_prod, col_pontos].sum())
    pontos_gpon = float(df_tec_prod.loc[mask_gpon, col_pontos].sum())
    outros = float(df_tec_prod.loc[~(mask_prod | mask_gpon), col_pontos].sum())
    pontos_gpon += outros
elif col_pontos:
    pontos_gpon = float(df_tec_prod[col_pontos].sum())

t_os = len(df_tec_prod)
t_pontos = pontos_prod + pontos_gpon

df_mes_ant_comparacao, periodo_mes_anterior = filtrar_mes_anterior_equivalente(
    df_prod_mes_ant, col_data_ant, periodo_atual
)
comparacao_anterior_disponivel = (
    periodo_mes_anterior is not None and not df_mes_ant_comparacao.empty
)
comparacao_anterior_completa = bool(
    comparacao_anterior_disponivel
    and periodo_mes_anterior is not None
    and periodo_mes_anterior.dias_inclusivos == periodo_atual.dias_inclusivos
)
if comparacao_anterior_completa and periodo_mes_anterior is not None:
    texto_comparacao_anterior = (
        f"Período comparado: {formatar_periodo(periodo_mes_anterior)} "
        f"({periodo_mes_anterior.dias_inclusivos} dias, equivalente ao filtro atual)."
    )
elif comparacao_anterior_disponivel and periodo_mes_anterior is not None:
    texto_comparacao_anterior = (
        f"Comparação parcial: {formatar_periodo(periodo_mes_anterior)} cobre "
        f"{periodo_mes_anterior.dias_inclusivos} de {periodo_atual.dias_inclusivos} "
        "dias do recorte equivalente; a variação percentual não é exibida."
    )
elif df_prod_mes_ant.empty:
    texto_comparacao_anterior = "Base do mês anterior indisponível para comparação."
else:
    texto_comparacao_anterior = (
        "A base do mês anterior não possui dados no período equivalente ao filtro atual."
    )

# Cálculo de pontos do mês anterior (Prod + Gpon)
pontos_prod_mes_ant = 0.0
pontos_gpon_mes_ant = 0.0
pontos_mes_anterior = 0.0
t_os_mes_anterior = 0

if not df_mes_ant_comparacao.empty:
    col_pontos_ant = Utilitarios.buscar_coluna(
        df_mes_ant_comparacao, ["PONTOS", "PONTO", "PTS", "PONTUACAO", "PREVIA"]
    )
    if col_pontos_ant:
        df_mes_ant_comparacao[col_pontos_ant] = Utilitarios.normalizar_pontos(
            df_mes_ant_comparacao[col_pontos_ant]
        )

    t_os_mes_anterior = len(df_mes_ant_comparacao)

    col_prod_ant = Utilitarios.buscar_coluna(
        df_mes_ant_comparacao, ["PONTOS_PROD", "PROD_PONTOS", "PONTOS PROD"]
    )
    col_gpon_ant = Utilitarios.buscar_coluna(
        df_mes_ant_comparacao, ["PONTOS_GPON", "GPON_PONTOS", "PONTOS GPON"]
    )
    col_origem_ant = Utilitarios.buscar_coluna(
        df_mes_ant_comparacao, ["ORIGEM", "TIPO", "SISTEMA", "FONTE", "TIPO_OS", "__ORIGEM__"]
    )

    if col_prod_ant and col_gpon_ant:
        df_mes_ant_comparacao[col_prod_ant] = Utilitarios.normalizar_pontos(
            df_mes_ant_comparacao[col_prod_ant]
        )
        df_mes_ant_comparacao[col_gpon_ant] = Utilitarios.normalizar_pontos(
            df_mes_ant_comparacao[col_gpon_ant]
        )
        pontos_prod_mes_ant = float(df_mes_ant_comparacao[col_prod_ant].sum())
        pontos_gpon_mes_ant = float(df_mes_ant_comparacao[col_gpon_ant].sum())
        pontos_mes_anterior = pontos_prod_mes_ant + pontos_gpon_mes_ant
    elif col_origem_ant and col_pontos_ant:
        origem_series_ant = df_mes_ant_comparacao[col_origem_ant].astype(str).str.upper()
        mask_prod_ant = origem_series_ant.str.contains("PROD", na=False)
        mask_gpon_ant = origem_series_ant.str.contains("GPON", na=False)
        pontos_prod_mes_ant = float(
            df_mes_ant_comparacao.loc[mask_prod_ant, col_pontos_ant].sum()
        )
        pontos_gpon_mes_ant = float(
            df_mes_ant_comparacao.loc[mask_gpon_ant, col_pontos_ant].sum()
        )
        outros_ant = float(
            df_mes_ant_comparacao.loc[~(mask_prod_ant | mask_gpon_ant), col_pontos_ant].sum()
        )
        pontos_gpon_mes_ant += outros_ant
        pontos_mes_anterior = pontos_prod_mes_ant + pontos_gpon_mes_ant
    elif col_pontos_ant:
        pontos_mes_anterior = float(df_mes_ant_comparacao[col_pontos_ant].sum())

# Dias úteis (Segunda a Sábado, sem domingos e sem feriados)
dias_brutos, dias_seguros, data_ref, dias_passados = Utilitarios.calcular_dias_uteis(
    df_tec_prod, col_data=col_data
)

dias_com_os = 1
if (
    col_data
    and col_data in df_tec_prod.columns
    and not df_tec_prod[col_data].dropna().empty
):
    datas_validas = pd.to_datetime(df_tec_prod[col_data]).dropna()
    dias_com_os = max(datas_validas.dt.normalize().nunique(), 1)

media_diaria = t_pontos / dias_com_os
t_projecao = t_pontos + (media_diaria * dias_brutos)

sub_proj = f"Média {Utilitarios.formatar_numero(media_diaria, 2)} pts/dia × {dias_brutos} dias restantes"
tip_proj = (
    f"Projeção = {Utilitarios.formatar_numero(t_pontos, 2)} pts atuais + "
    f"({Utilitarios.formatar_numero(media_diaria, 2)} pts/dia × {dias_brutos} dias úteis restantes, sem domingos e feriados). "
    f"Referência: {pd.Timestamp(data_ref).strftime('%d/%m/%Y')}."
)

media_pontos = t_pontos / t_os if t_os > 0 else 0.0

pontos_globais = 0.0
t_os_global = 0
posicao_geral: int | None = None
total_tecnicos = 0

col_projeto = Utilitarios.buscar_coluna(
    df_raw, ["PROJETO", "CAMPANHA", "OPERAÇÃO", "OPERACAO", "CONTRATO_PROJETO"]
)

projeto_tecnico: str | None = None
if col_projeto and col_projeto in df_tec_prod.columns:
    try:
        moda_proj = df_tec_prod[col_projeto].dropna().astype(str).str.strip().mode()
        if not moda_proj.empty:
            projeto_tecnico = str(moda_proj.iloc[0])
    except Exception:
        projeto_tecnico = None

pontos_projeto = 0.0
contexto_global_disponivel = False

if col_pontos and col_pontos in df_raw.columns:
    col_data_global = Utilitarios.buscar_coluna(
        df_raw,
        ["DATA", "DATA AGENDAMENTO", "DATA CONCLUSÃO", "DATA_EXECUCAO", "DATE"],
    )
    try:
        df_global = filtrar_periodo(
            df_raw,
            col_data_global,
            periodo_atual.inicio,
            periodo_atual.fim,
        )
        contexto_global_disponivel = True
    except ValueError:
        df_global = df_raw.iloc[0:0].copy()
        render_insight(
            "A base completa não possui data válida; ranking, share e média da "
            "operação ficam indisponíveis neste recorte.",
            "alerta",
        )
    df_global[col_pontos] = Utilitarios.normalizar_pontos(df_global[col_pontos])
    pontos_globais = float(df_global[col_pontos].sum())
    t_os_global = len(df_global)
    pontos_globais, total_tecnicos, posicao_geral = (
        ProcessamentoDados.calcular_contexto_geral(
            df_global, col_pontos, col_tec_global, identidade_tec
        )
    )

    if col_projeto and projeto_tecnico and col_projeto in df_global.columns:
        proj_series = df_global[col_projeto].astype(str).str.strip().str.upper()
        mask_proj = proj_series == projeto_tecnico.strip().upper()
        pontos_projeto = float(df_global.loc[mask_proj, col_pontos].sum())
    else:
        pontos_projeto = pontos_globais

classe_share, txt_share = Utilitarios.calcular_share(t_pontos, pontos_projeto)
media_os_geral = pontos_globais / t_os_global if t_os_global > 0 else 0.0
classe_var, txt_var = Utilitarios.calcular_variacao(media_pontos, media_os_geral)
if not contexto_global_disponivel:
    txt_share = "—"
    txt_var = "S/D"
icone_var = {"positiva": "⬆️", "negativa": "⬇️"}.get(classe_var, "➖")

# Variação somente quando os dois recortes têm a mesma cobertura temporal.
if not comparacao_anterior_disponivel:
    classe_var_mes, txt_var_mes, icone_var_mes = "neutra", "Sem base", "—"
elif not comparacao_anterior_completa:
    classe_var_mes, txt_var_mes, icone_var_mes = "neutra", "Parcial", "⚠️"
else:
    classe_var_mes, txt_var_mes = Utilitarios.calcular_variacao(
        t_pontos, pontos_mes_anterior
    )
    icone_var_mes = {"positiva": "⬆️", "negativa": "⬇️"}.get(
        classe_var_mes, "➖"
    )
texto_pontos_anterior = (
    Utilitarios.formatar_numero(pontos_mes_anterior, 2)
    if comparacao_anterior_disponivel
    else "—"
)
texto_os_anterior = (
    f"{t_os_mes_anterior} O.S." if comparacao_anterior_disponivel else "—"
)

serie_diaria_metas = (
    df_tec_prod.groupby(col_data)[col_pontos].sum().sort_index()
    if col_data and col_pontos and col_data in df_tec_prod.columns
    else pd.Series(dtype=float)
)
cenarios_metas = ProcessamentoDados.calcular_cenarios_metas(
    serie_diaria_metas, t_pontos, dias_brutos, periodo=periodo_atual
)
df_metas = ProcessamentoDados.calcular_painel_metas(
    t_pontos, dias_brutos, cenarios=cenarios_metas
)
meta_dia_principal = (
    float(
        df_metas.loc[df_metas["Meta"] == META_PRINCIPAL, "Pontos/Dia Necessário"].iloc[
            0
        ]
    )
    if not df_metas.empty
    else 0.0
)

# Prepara janela histórica pessoal de 3 competências sem misturar o cálculo
# mensal das metas: mês atual + as duas bases históricas configuradas.
# As competências exibidas são as 3 mais recentes presentes nas bases
# brutas (não as do calendário): ancorar em hoje descartaria a base de dois
# meses atrás sempre que a competência atual estivesse defasada.
_fontes_3m = [df_prod, df_prod_mes_ant, df_prod_dois_meses]
_fontes_brutas_3m = [df_raw, df_raw_mes_ant, df_prod_dois_meses_raw]
_competencias_esperadas_3m: set[pd.Period] = set()
for _fonte_bruta_3m in _fontes_brutas_3m:
    if _fonte_bruta_3m is None or _fonte_bruta_3m.empty:
        continue
    _col_bruta_3m = Utilitarios.buscar_coluna(
        _fonte_bruta_3m, ["DATA", "DATA AGENDAMENTO", "DATA CONCLUSÃO", "DATA_EXECUCAO", "DATE"]
    )
    if _col_bruta_3m:
        _competencias_esperadas_3m.update(
            ultimas_competencias(
                Utilitarios.converter_data(_fonte_bruta_3m[_col_bruta_3m]), None
            )
        )

_registros_3m: list[pd.DataFrame] = []
for _fonte_3m in _fontes_3m:
    if _fonte_3m.empty:
        continue
    _col_data_3m = Utilitarios.buscar_coluna(
        _fonte_3m, ["DATA", "DATA AGENDAMENTO", "DATA CONCLUSÃO", "DATA_EXECUCAO", "DATE"]
    )
    _col_pontos_3m = Utilitarios.buscar_coluna(
        _fonte_3m, ["PONTOS", "PONTO", "PTS", "PONTUACAO", "PREVIA"]
    )
    if not _col_data_3m or not _col_pontos_3m:
        continue
    _normalizada_3m = pd.DataFrame({
        "Data": Utilitarios.converter_data(_fonte_3m[_col_data_3m]),
        "Pontos": Utilitarios.normalizar_pontos(_fonte_3m[_col_pontos_3m]),
    }).dropna(subset=["Data"])
    _normalizada_3m["Data"] = pd.to_datetime(_normalizada_3m["Data"])
    if not _normalizada_3m.empty:
        _registros_3m.append(_normalizada_3m)

df_historico_3m = (
    pd.concat(_registros_3m, ignore_index=True)
    if _registros_3m else pd.DataFrame(columns=["Data", "Pontos"])
)
if not _competencias_esperadas_3m and not df_historico_3m.empty:
    _competencias_esperadas_3m.update(
        ultimas_competencias(df_historico_3m["Data"], None)
    )
_competencias_3m = sorted(_competencias_esperadas_3m)[-3:]
if not df_historico_3m.empty and _competencias_3m:
    df_historico_3m = df_historico_3m[
        df_historico_3m["Data"].dt.to_period("M").isin(_competencias_3m)
    ].copy()
if _competencias_3m:
    df_historico_3m["Competência"] = (
        df_historico_3m["Data"].dt.to_period("M").dt.to_timestamp()
        if not df_historico_3m.empty
        else pd.Series(dtype="datetime64[ns]")
    )
    if not df_historico_3m.empty:
        _resumo_3m = df_historico_3m.groupby("Competência", sort=True).agg(
            **{"Pontos": ("Pontos", "sum"), "O.S.": ("Pontos", "size"), "Dias com produção": ("Data", lambda serie: serie.dt.normalize().nunique())}
        )
    else:
        _resumo_3m = pd.DataFrame(
            columns=["Pontos", "O.S.", "Dias com produção"], dtype=float
        )
        _resumo_3m.index = pd.DatetimeIndex([], name="Competência")
    _competencias_ts_3m = pd.DatetimeIndex(
        [periodo.start_time.normalize() for periodo in _competencias_3m],
        name="Competência",
    )
    resumo_3m = (
        _resumo_3m.reindex(_competencias_ts_3m)
        .fillna({"Pontos": 0.0, "O.S.": 0, "Dias com produção": 0})
        .reset_index()
    )
    resumo_3m["Competência"] = resumo_3m["Competência"].dt.strftime("%m/%Y")
else:
    resumo_3m = pd.DataFrame(columns=["Competência", "Pontos", "O.S.", "Dias com produção"])

# ====================================================
# 13. NAVEGAÇÃO ORGANIZADA POR ASSUNTO
# ====================================================
st.caption(
    "Os cards, tabelas e gráficos principais usam o filtro acima. "
    "Competências históricas e comparações semanais possuem recortes próprios, "
    "sempre identificados no próprio bloco."
)
tab_resumo, tab_metas, tab_evolucao, tab_historico, tab_mix_servicos, tab_ultimos_meses = st.tabs(
    ["📊 Resumo", "🎯 Metas e Cenários", "📈 Minha Evolução", "🧾 Histórico das minhas O.S.", "🧰 Mix de Serviços", "🗓️ Últimos 3 meses"]
)

with tab_resumo:
    # ====================================================
    # 13. DASHBOARD OPERACIONAL & CARDS
    # ====================================================
    render_section_header(
        "⚙️", "Resumo do Período Selecionado", badge="Produção individual"
    )
    kr1, kr2, kr3, kr4 = st.columns(4)

    with kr1:
        st.markdown(
            _criar_card_tooltip(
                "O.S. Realizadas",
                str(t_os),
                "cinza",
                "Visitas executadas",
                "📋",
                "Total O.S. no período",
            ),
            unsafe_allow_html=True,
        )
    with kr2:
        st.markdown(
            _criar_card_tooltip(
                "Prévia de Pontos",
                Utilitarios.formatar_numero(t_pontos, 2),
                "azul",
                f"Prod: {Utilitarios.formatar_numero(pontos_prod, 2)} | Gpon: {Utilitarios.formatar_numero(pontos_gpon, 2)}",
                "🎯",
                "Prévia total (Prod + Gpon)",
            ),
            unsafe_allow_html=True,
        )
    with kr3:
        st.markdown(
            _criar_card_tooltip(
                "Projeção Fim do Mês",
                Utilitarios.formatar_numero(t_projecao, 2),
                "escuro",
                sub_proj,
                "📈",
                tip_proj,
            ),
            unsafe_allow_html=True,
        )
    with kr4:
        st.markdown(
            _criar_card_tooltip(
                "Média por O.S.",
                Utilitarios.formatar_numero(media_pontos, 2),
                "verde",
                f"{icone_var} {txt_var} vs média da operação",
                "📊",
                f"Média da operação: {Utilitarios.formatar_numero(media_os_geral, 2)} pts/O.S.",
            ),
            unsafe_allow_html=True,
        )

    st.divider()
    render_section_header("🧩", "Contexto e Ritmo", badge="Operação")
    kr6, kr7, kr8 = st.columns(3)

    with kr6:
        sub_share = (
            f"Participação no projeto {projeto_tecnico}"
            if projeto_tecnico
            else "Participação no total"
        )
        tip_share = (
            f"Seus pontos ÷ pontos totais do projeto {projeto_tecnico}. "
            f"Total do projeto: {Utilitarios.formatar_numero(pontos_projeto, 2)} pts."
            if projeto_tecnico
            else "Seus pontos ÷ pontos totais da operação"
        )
        st.markdown(
            _criar_card_tooltip(
                "Share de Pontos",
                txt_share,
                "azul",
                sub_share,
                "🧩",
                tip_share,
            ),
            unsafe_allow_html=True,
        )
    with kr7:
        st.markdown(
            _criar_card_tooltip(
                "Média Pontos/Dia",
                Utilitarios.formatar_numero(media_diaria, 2),
                "verde",
                f"Em {dias_com_os} dia(s) com produção",
                "⚡",
                "Pontos totais ÷ dias efetivamente com O.S.",
            ),
            unsafe_allow_html=True,
        )
    with kr8:
        st.markdown(
            _criar_card_tooltip(
                "Dias Úteis Restantes",
                str(dias_brutos),
                "cinza",
                f"Mês de referência: {pd.Timestamp(data_ref).strftime('%m/%Y')}",
                "📆",
                "Segunda a sábado (exceto domingos e feriados), até o fim do mês",
            ),
            unsafe_allow_html=True,
        )
    st.markdown("##### ↔️ Comparativo com o mês anterior")
    comp_kpi, comp_detalhe = st.columns([1, 2])
    tema_comparacao = (
        "verde"
        if classe_var_mes == "positiva"
        else "vermelho"
        if classe_var_mes == "negativa"
        else "cinza"
    )
    render_kpi(
        comp_kpi,
        "Variação de pontos",
        f"{icone_var_mes} {txt_var_mes}",
        f"{Utilitarios.formatar_numero(t_pontos, 2)} vs "
        f"{texto_pontos_anterior} pts",
        tema_comparacao,
        colorida=True,
        tooltip=texto_comparacao_anterior,
    )
    with comp_detalhe:
        st.markdown(f"**Recorte atual:** {formatar_periodo(periodo_atual)}")
        st.markdown(
            (
                f"**Pontos no recorte anterior:** {texto_pontos_anterior} pts "
                f"em {texto_os_anterior}"
            )
            if comparacao_anterior_disponivel
            else "**Pontos no recorte anterior:** —"
        )
        st.caption(texto_comparacao_anterior)

    # ====================================================
    # HISTÓRICO OPERACIONAL DOS ÚLTIMOS 3 MESES
    # ====================================================
    st.write("")
    with st.container(border=True):
        render_section_header("📅", "Histórico Operacional — Últimos 3 Meses")
        st.caption(
            "Recorte próprio: as três competências mais recentes presentes nas bases "
            "carregadas (atual, mês anterior e dois meses atrás), sem aplicar as datas "
            "do filtro principal. A mais recente é acumulada até a última data da base; "
            "meses sem registros seus aparecem zerados."
        )
        if not resumo_3m.empty:
            colunas_mes = st.columns(min(len(resumo_3m), 3))
            for coluna_mes, (_, linha_mes) in zip(colunas_mes, resumo_3m.tail(3).iterrows()):
                with coluna_mes:
                    st.markdown(
                        _criar_card_tooltip(
                            f"Produção {linha_mes['Competência']}",
                            Utilitarios.formatar_numero(linha_mes["Pontos"], 2),
                            "azul",
                            f"{int(linha_mes['O.S.'])} O.S. · {int(linha_mes['Dias com produção'])} dias com produção",
                            "📊",
                            "Total de pontos pessoais na competência, filtrado para o técnico autenticado.",
                        ),
                        unsafe_allow_html=True,
                    )
            fig_historico_resumo = go.Figure(
                go.Bar(
                    x=resumo_3m["Competência"],
                    y=resumo_3m["Pontos"],
                    text=resumo_3m["Pontos"].map(lambda valor: Utilitarios.formatar_numero(valor, 2)),
                    textposition="outside",
                    marker_color="#7C3AED",
                )
            )
            fig_historico_resumo.update_layout(
                height=280,
                margin=dict(l=10, r=10, t=20, b=10),
                xaxis_title="Competência",
                yaxis_title="Pontos",
                showlegend=False,
            )
            st.plotly_chart(
                fig_historico_resumo,
                use_container_width=True,
                config={"displayModeBar": False},
            )
        else:
            st.info("Não foram encontrados dados pessoais para as três competências carregadas.")

    st.write("---")

with tab_metas:
    # ====================================================
    # 14. PAINEL DE METAS
    # ====================================================
    render_section_header("🏆", "Painel de Metas Mensais")
    st.caption(
        f"🗓️ {dias_brutos} dias úteis restantes (referência: "
        f"{pd.Timestamp(data_ref).strftime('%d/%m/%Y')}) · "
        "projeções consideram o ritmo atual até o fim do mês. As janelas dos "
        "cenários são limitadas ao filtro e reduzidas quando ele tem menos dias."
    )

    # ── Cenários de fechamento ──
    colunas_cenario = st.columns(3)
    cenario_tipos = (
        ("🟦 Conservador", "conservador", "cinza",
         "Mediana de até 14 dias corridos dentro do filtro (dias sem O.S. = zero)"),
        ("🟩 Provável", "provavel", "verde",
         "Média dos dias com O.S. dentro do filtro, mesmo critério do card do topo"),
        ("🟧 Otimista", "otimista", "laranja",
         "Melhor janela de até 7 dias dentro do filtro e das últimas 4 semanas; divisor 7"),
    )
    for coluna, (rotulo, chave, tema, tooltip) in zip(colunas_cenario, cenario_tipos):
        with coluna:
            projecao_cenario = ProcessamentoDados.projetar_por_cenario(
                t_pontos, cenarios_metas.get(chave, 0.0), dias_brutos
            )
            st.markdown(
                _criar_card_tooltip(
                    rotulo,
                    Utilitarios.formatar_numero(projecao_cenario, 2),
                    tema,
                    f"{Utilitarios.formatar_numero(cenarios_metas.get(chave, 0.0), 2)} pts/dia",
                    "🔮",
                    tooltip,
                ),
                unsafe_allow_html=True,
            )


    def _aplicar_styler(df: pd.DataFrame, func: Any, coluna: str) -> Any:
        subset = cast(Any, [coluna])
        if hasattr(df.style, "map"):
            return df.style.map(func, subset=subset)
        estilo_antigo = getattr(df.style, "applymap", None)
        if estilo_antigo is not None:
            return estilo_antigo(func, subset=subset)
        return df.style


    def _cor_chance(valor: Any) -> str:
        estilos = {
            "Alta": ("#DCFCE7", "#166534"),
            "Média": ("#FEF9C3", "#854D0E"),
            "Baixa": ("#FEE2E2", "#991B1B"),
        }
        fundo, texto = estilos.get(str(valor), ("#F1F5F9", "#475569"))
        return (
            f"background-color:{fundo};color:{texto};font-weight:800;"
            "text-align:center;border-radius:4px;"
        )


    if not df_metas.empty and col_pontos:
        styler_metas = _aplicar_styler(
            df_metas, Utilitarios.colorir_metas, "Pontos/Dia Necessário"
        )
        try:
            styler_metas = styler_metas.map(_cor_chance, subset=["Chance"])
        except Exception:
            pass

        st.dataframe(
            styler_metas,
            width="stretch",
            hide_index=True,
            column_config={
                "Meta": st.column_config.NumberColumn("🎯 Meta Mensal", format="%.0f"),
                "Pontos Atuais": st.column_config.NumberColumn(
                    "📌 Pontos Atuais", format="%.2f"
                ),
                "Progresso": st.column_config.ProgressColumn(
                    "📊 Progresso", min_value=0.0, max_value=100.0, format="%.1f%%"
                ),
                "Faltam": st.column_config.NumberColumn("➖ Faltam", format="%.2f"),
                "Pontos/Dia Necessário": st.column_config.NumberColumn(
                    "📅 Pontos/Dia Necessário",
                    format="%.2f",
                    help="Faltam ÷ dias úteis restantes (sem domingos e feriados)",
                ),
                "Projeção": st.column_config.NumberColumn(
                    "🔮 Projeção Provável", format="%.2f",
                    help="Pontos atuais + média dos dias com O.S. × dias úteis restantes",
                ),
                "Chance": st.column_config.TextColumn(
                    "🎲 Chance", help="Alta / Média / Baixa conforme o cenário provável",
                ),
                "Vs Meta": st.column_config.TextColumn("📈 Vs Meta"),
                "Situação": st.column_config.TextColumn("Status"),
            },
        )
        st.caption(
            "🎯 **Marcos de pontos**: 300 · 350 · 375 · 400. "
            "**Chance** é uma leitura simplificada do cenário provável, "
            "não uma probabilidade estatística."
        )

        # ── Drill-down: O.S. que compõem os pontos ──
        st.markdown("##### 🔍 Detalhar as O.S. de uma meta")
        botoes = st.columns(len(df_metas))
        for coluna_botao, (_, linha_meta) in zip(botoes, df_metas.iterrows()):
            with coluna_botao:
                meta_atual = int(linha_meta["Meta"])
                if st.button(
                    f"Meta {meta_atual}",
                    key=f"drill_meta_{meta_atual}",
                    width="stretch",
                ):
                    st.session_state["meta_detalhe"] = meta_atual

        meta_selecionada = st.session_state.get("meta_detalhe")
        if meta_selecionada is not None:
            col_os_detalhe = Utilitarios.buscar_coluna(
                df_tec_prod,
                ["OS", "O.S.", "ORDEM", "CONTRATO", "NUM_OS", "ID_OS", "Nº OS"],
            )
            col_tec_detalhe = Utilitarios.buscar_coluna(
                df_tec_prod, ["TECNICO", "TÉCNICO", "NOME", "NOME EQUIPE"]
            )
            tamanho = len(df_tec_prod)
            df_detalhe = pd.DataFrame(
                {
                    "Data": (
                        pd.to_datetime(df_tec_prod[col_data]).dt.strftime("%d/%m/%Y").to_numpy()
                        if col_data and col_data in df_tec_prod.columns
                        else ["—"] * tamanho
                    ),
                    "O.S.": (
                        df_tec_prod[col_os_detalhe].astype(str).to_numpy()
                        if col_os_detalhe
                        else [f"Registro {i + 1}" for i in range(tamanho)]
                    ),
                    "Origem": (
                        df_tec_prod[col_origem].astype(str).to_numpy()
                        if col_origem
                        else ["—"] * tamanho
                    ),
                    "Pontos": df_tec_prod[col_pontos].to_numpy(),
                    "Técnico": (
                        df_tec_prod[col_tec_detalhe].astype(str).to_numpy()
                        if col_tec_detalhe
                        else [nome_exibicao] * tamanho
                    ),
                }
            ).sort_values("Pontos", ascending=False, ignore_index=True)

            with st.container(border=True):
                cab, fechar = st.columns([5, 1])
                with cab:
                    st.markdown(
                        f"**O.S. consideradas no acumulado da meta {meta_selecionada}** "
                        f"— {tamanho} registro(s), {Utilitarios.formatar_numero(t_pontos, 2)} pts"
                    )
                with fechar:
                    if st.button("✖ Fechar", key="fechar_detalhe_meta"):
                        st.session_state["meta_detalhe"] = None
                        st.rerun()
                st.dataframe(
                    df_detalhe,
                    width="stretch",
                    hide_index=True,
                    height=320,
                    column_config={
                        "Pontos": st.column_config.NumberColumn("Pontos", format="%.2f"),
                    },
                )
                st.download_button(
                    "⬇️ Baixar detalhe (CSV)",
                    data=df_detalhe.to_csv(index=False).encode("utf-8-sig"),
                    file_name=f"os_meta_{meta_selecionada}.csv",
                    mime="text/csv",
                )
    else:
        st.info("💡 Coluna de pontos não identificada — Painel de Metas indisponível.")

    st.write("---")


with tab_evolucao:
    # ====================================================
    # 15. EVOLUÇÃO TEMPORAL
    # ====================================================
    if col_data and col_data in df_tec_prod.columns and col_pontos:
        render_section_header("📊", "Evolução Diária vs Meta")

        df_tempo = (
            df_tec_prod.groupby(col_data)
            .agg(Pontos=(col_pontos, "sum"), Qtd_OS=(col_pontos, "count"))
            .reset_index()
            .sort_values(col_data)
        )

        # Inclui datas sem movimento para diferenciá-las de produção baixa.
        df_tempo[col_data] = pd.to_datetime(df_tempo[col_data]).dt.normalize()
        calendario = pd.DataFrame(
            {
                col_data: pd.date_range(
                    periodo_atual.inicio, periodo_atual.fim, freq="D"
                )
            }
        )
        df_tempo = calendario.merge(df_tempo, on=col_data, how="left")
        df_tempo["Qtd_OS"] = df_tempo["Qtd_OS"].fillna(0).astype(int)
        df_tempo["Pontos"] = df_tempo["Pontos"].fillna(0.0)

        # Este bloco tem um recorte próprio de 14 dias, explicitamente rotulado,
        # e não deve ser confundido com o filtro principal aplicado ao gráfico.
        fim_semana = pd.Timestamp(periodo_atual.fim)
        inicio_atual = fim_semana - pd.Timedelta(days=6)
        inicio_anterior = fim_semana - pd.Timedelta(days=13)
        fim_anterior = fim_semana - pd.Timedelta(days=7)
        historico_7d = df_prod.copy()
        if col_pontos in historico_7d.columns:
            historico_7d[col_pontos] = Utilitarios.normalizar_pontos(
                historico_7d[col_pontos]
            )
            datas_hist = pd.to_datetime(historico_7d[col_data], errors="coerce")
            atual = float(
                historico_7d.loc[
                    datas_hist.between(inicio_atual, fim_semana), col_pontos
                ].sum()
            )
            anterior = float(
                historico_7d.loc[
                    datas_hist.between(inicio_anterior, fim_anterior), col_pontos
                ].sum()
            )
            variacao_7d = (
                ((atual - anterior) / abs(anterior) * 100) if anterior else None
            )
            v1, v2, v3 = st.columns(3)
            v1.metric("Pontos · últimos 7 dias", f"{atual:.2f}")
            v2.metric("Pontos · 7 dias anteriores", f"{anterior:.2f}")
            v3.metric(
                "Variação semanal",
                f"{variacao_7d:+.1f}%" if variacao_7d is not None else "Sem base anterior",
            )
            st.caption(
                "Recorte próprio: comparação dos 7 dias até a data final selecionada "
                "com os 7 dias imediatamente anteriores; não usa o início do filtro principal."
            )

        st.plotly_chart(
            Graficos.grafico_combo_raiox(
                df_tempo, col_data, "Qtd_OS", "Pontos", meta_dia=meta_dia_principal
            ),
            width="stretch",
            config={"displayModeBar": False},
        )
        st.caption(
            f"➖ Linha tracejada = ritmo diário necessário para alcançar a meta de "
            f"**{Utilitarios.formatar_numero(META_PRINCIPAL, 0)} pontos** no mês "
            f"({Utilitarios.formatar_numero(meta_dia_principal, 2)} pts/dia · "
            f"sem domingos e feriados)."
        )
        dias_sem_registro = df_tempo.loc[df_tempo["Qtd_OS"] == 0, col_data]
        if not dias_sem_registro.empty:
            st.info("Dias sem registro: " + ", ".join(dia.strftime("%d/%m") for dia in dias_sem_registro))
        st.caption("Dia sem registro significa ausência de linha na fonte; não permite concluir que o técnico não trabalhou.")

    st.write("---")
with tab_historico:
    render_section_header("🧾", "Histórico pessoal de O.S.")
    st.caption("Este histórico usa apenas registros filtrados para sua conta e para o período selecionado acima.")
    historico = df_tec_prod.copy()
    col_os_hist = Utilitarios.buscar_coluna(historico, ["OS", "O.S.", "ORDEM", "CONTRATO", "NUM_OS", "ID_OS", "Nº OS"])
    col_tipo_hist = Utilitarios.buscar_coluna(historico, ["TIPO OS", "TIPO", "SERVICO", "SERVIÇO", "ORIGEM", "FONTE"])
    col_status_hist = Utilitarios.buscar_coluna(historico, ["STATUS", "SITUACAO", "SITUAÇÃO", "STATUS OS"])
    f1, f2, f3 = st.columns(3)
    busca_hist = f1.text_input("Buscar O.S. / texto", key="busca_historico_os")
    tipos_hist = ["Todos"] + (sorted(historico[col_tipo_hist].dropna().astype(str).unique().tolist()) if col_tipo_hist else [])
    status_hist_opcoes = ["Todos"] + (sorted(historico[col_status_hist].dropna().astype(str).unique().tolist()) if col_status_hist else [])
    tipo_hist = f2.selectbox("Tipo", tipos_hist, key="tipo_historico_os")
    status_hist = f3.selectbox("Status", status_hist_opcoes, key="status_historico_os")
    if col_tipo_hist and tipo_hist != "Todos":
        historico = historico[historico[col_tipo_hist].astype(str) == tipo_hist]
    if col_status_hist and status_hist != "Todos":
        historico = historico[historico[col_status_hist].astype(str) == status_hist]
    if busca_hist.strip():
        mascara_busca = historico.astype(str).apply(
            lambda coluna: coluna.str.contains(busca_hist.strip(), case=False, na=False, regex=False)
        ).any(axis=1)
        historico = historico[mascara_busca]
    colunas_exibir = [col for col in [col_data, col_os_hist, col_tipo_hist, col_status_hist, col_pontos] if col and col in historico.columns]
    if colunas_exibir:
        saida_hist = historico[colunas_exibir].copy()
        if col_data and col_data in saida_hist.columns:
            saida_hist = saida_hist.sort_values(col_data, ascending=False, na_position="last")
        st.caption(f"{len(saida_hist)} registro(s) encontrado(s).")
        st.dataframe(saida_hist, hide_index=True, use_container_width=True)
        st.download_button(
            "⬇️ Exportar meus registros (CSV)",
            saida_hist.to_csv(index=False).encode("utf-8-sig"),
            file_name="meu_historico_os.csv",
            mime="text/csv",
            key="export_meu_historico_os",
        )
    else:
        st.warning("Não foram identificadas colunas adequadas para exibir o histórico.")
    if not col_os_hist:
        st.info("A fonte não possui identificador reconhecido de O.S.; a busca textual ainda filtra os campos disponíveis.")

with tab_ultimos_meses:
    render_section_header("🗓️", "Minha produção · últimos 3 meses")
    st.caption(
        "Recorte próprio: as três competências mais recentes presentes nas bases "
        "carregadas, sem aplicar as datas do filtro principal. A competência mais "
        "recente vai até a última data da base; meses sem registros seus aparecem "
        "zerados. Inclui apenas registros da sua conta."
    )
    if resumo_3m.empty:
        st.info("Não foram encontrados registros com data e pontos nas bases dos últimos três meses.")
    else:
        c1, c2 = st.columns([1.25, 1])
        with c1:
            grafico_mensal_3m = go.Figure(
                go.Bar(
                    x=resumo_3m["Competência"],
                    y=resumo_3m["Pontos"],
                    text=resumo_3m["Pontos"].map(lambda valor: f"{valor:,.2f}"),
                    textposition="outside",
                    marker_color="#F97316",
                    name="Pontos",
                )
            )
            grafico_mensal_3m.update_layout(
                title="Pontos por mês",
                xaxis_title="Competência",
                yaxis_title="Pontos",
                showlegend=False,
                height=360,
                margin=dict(l=20, r=20, t=55, b=20),
            )
            st.plotly_chart(grafico_mensal_3m, use_container_width=True)
        with c2:
            st.subheader("Resumo por competência")
            st.dataframe(
                resumo_3m,
                hide_index=True,
                use_container_width=True,
                column_config={
                    "Pontos": st.column_config.NumberColumn(format="%.2f"),
                    "O.S.": st.column_config.NumberColumn(format="%d"),
                    "Dias com produção": st.column_config.NumberColumn(format="%d"),
                },
            )
        diario_3m = (
            df_historico_3m.groupby("Data", as_index=False)["Pontos"].sum()
            .sort_values("Data")
        )
        serie_diaria_3m = go.Figure(
            go.Scatter(
                x=diario_3m["Data"],
                y=diario_3m["Pontos"],
                mode="lines+markers",
                line=dict(color="#012869", width=2),
                marker=dict(size=6),
                name="Pontos/dia",
            )
        )
        serie_diaria_3m.update_layout(
            title="Evolução diária nos últimos 3 meses",
            xaxis_title="Data",
            yaxis_title="Pontos",
            height=360,
            margin=dict(l=20, r=20, t=55, b=20),
        )
        st.plotly_chart(serie_diaria_3m, use_container_width=True)
        st.download_button(
            "⬇️ Exportar resumo dos últimos 3 meses (CSV)",
            resumo_3m.to_csv(index=False).encode("utf-8-sig"),
            file_name="minha_producao_ultimos_3_meses.csv",
            mime="text/csv",
            key="export_producao_3m",
        )
    st.caption("Fonte: competência atual, mês anterior e arquivo histórico de duas competências atrás. Para atualizar o terceiro mês, configure `producao_dois_meses_atras_spreadsheet_id` nos Secrets do Streamlit.")

with tab_mix_servicos:
    render_section_header("🧰", "Meu mix de serviços")
    st.caption("Pontos e quantidade de O.S. por categoria, apenas dos seus registros no período selecionado.")
    col_categoria_servico = Utilitarios.buscar_coluna(
        df_tec_prod,
        ["TIPO SERVIÇO", "TIPO SERVICO", "TIPO DE SERVIÇO", "TIPO DE SERVICO", "SERVIÇO", "SERVICO", "TIPO DE OS", "TIPO OS"],
    )
    if not col_categoria_servico:
        st.info("A base atual não possui uma coluna reconhecida de tipo/categoria de serviço.")
    elif not col_pontos or df_tec_prod.empty:
        st.info("Não há registros suficientes para montar o mix de serviços.")
    else:
        mix_servicos = df_tec_prod[[col_categoria_servico, col_pontos]].copy()
        mix_servicos["Categoria"] = (
            mix_servicos[col_categoria_servico]
            .fillna("Não informado")
            .astype(str)
            .str.strip()
            .replace("", "Não informado")
        )
        mix_servicos["Pontos"] = pd.to_numeric(mix_servicos[col_pontos], errors="coerce").fillna(0.0)
        resumo_mix = mix_servicos.groupby("Categoria", dropna=False).agg(
            **{"O.S.": ("Pontos", "size"), "Pontos": ("Pontos", "sum")}
        ).reset_index()
        resumo_mix["Pontos por O.S."] = resumo_mix["Pontos"] / resumo_mix["O.S."].replace(0, np.nan)
        resumo_mix["% das O.S."] = resumo_mix["O.S."] / max(int(resumo_mix["O.S."].sum()), 1) * 100
        resumo_mix["% dos pontos"] = resumo_mix["Pontos"] / max(float(resumo_mix["Pontos"].sum()), 1) * 100

        opcoes_ordem = {"Pontos": "Pontos", "Quantidade de O.S.": "O.S."}
        ordenar_por = st.radio("Ordenar categorias por", list(opcoes_ordem), horizontal=True, key="mix_servicos_ordenacao")
        limite_mix = st.slider("Categorias no gráfico", min_value=5, max_value=30, value=15, key="mix_servicos_limite")
        chave_ordem = opcoes_ordem[ordenar_por]
        destaque_mix = resumo_mix.sort_values(chave_ordem, ascending=False).head(limite_mix)

        m1, m2, m3 = st.columns(3)
        m1.metric("O.S. no período", f"{int(resumo_mix['O.S.'].sum()):,}".replace(",", "."))
        m2.metric("Categorias identificadas", str(int(resumo_mix["Categoria"].nunique())))
        if not destaque_mix.empty:
            destaque = destaque_mix.iloc[0]
            m3.metric("Maior categoria", str(destaque["Categoria"]))

        graf1, graf2 = st.columns(2)
        with graf1:
            fig_pontos_mix = px.bar(
                destaque_mix.sort_values("Pontos", ascending=True),
                x="Pontos", y="Categoria", orientation="h",
                title="Pontos por categoria", color="Pontos",
                color_continuous_scale=["#C4B5FD", "#6D28D9"],
            )
            fig_pontos_mix.update_layout(height=max(360, 28 * len(destaque_mix)), coloraxis_showscale=False)
            st.plotly_chart(fig_pontos_mix, use_container_width=True)
        with graf2:
            fig_os_mix = px.bar(
                destaque_mix.sort_values("O.S.", ascending=True),
                x="O.S.", y="Categoria", orientation="h",
                title="Quantidade de O.S. por categoria", color="O.S.",
                color_continuous_scale=["#93C5FD", "#1D4ED8"],
            )
            fig_os_mix.update_layout(height=max(360, 28 * len(destaque_mix)), coloraxis_showscale=False)
            st.plotly_chart(fig_os_mix, use_container_width=True)

        st.subheader("Detalhamento")
        st.dataframe(
            resumo_mix.sort_values(chave_ordem, ascending=False),
            hide_index=True,
            use_container_width=True,
            column_config={
                "Pontos": st.column_config.NumberColumn(format="%.2f"),
                "Pontos por O.S.": st.column_config.NumberColumn(format="%.2f"),
                "% das O.S.": st.column_config.NumberColumn(format="%.1f%%"),
                "% dos pontos": st.column_config.NumberColumn(format="%.1f%%"),
            },
        )
        st.download_button(
            "⬇️ Exportar meu mix de serviços (CSV)",
            resumo_mix.to_csv(index=False).encode("utf-8-sig"),
            file_name="meu_mix_servicos.csv",
            mime="text/csv",
            key="export_meu_mix_servicos",
        )
