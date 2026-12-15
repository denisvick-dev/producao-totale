"""Página de consulta da escala de folgas do time."""

from __future__ import annotations

import calendar as month_calendar
import html
import textwrap
from datetime import date
from zoneinfo import ZoneInfo

import pandas as pd
import streamlit as st

from utils._folgas import CODIGOS, FOLGAS, carregar_escala, normalizar

st.set_page_config(
    page_title="Folgas e Escala | TOTALE",
    page_icon="🗓️",
    layout="wide",
    initial_sidebar_state="expanded",
)

if not st.session_state.get("authenticated", False):
    st.switch_page("streamlit_app.py")

info_logado = st.session_state.get("user_info", {}) or {}
nome_logado = str(info_logado.get("tecnico", "")).strip()
login_logado = str(info_logado.get("login", "")).strip().upper()
user_logado = str(info_logado.get("user", "")).strip()
perfil_logado = str(info_logado.get("perfil", "")).strip()
is_admin = bool(st.session_state.get("is_admin", False)) or normalizar(perfil_logado) in {
    "ADMIN", "ADM", "ADMINISTRADOR", "GESTOR", "MANAGER", "SUPERVISOR", "COORDENADOR"
}

from components.componentes import (
    aplicar_estilo,
    aplicar_tema_claro,
    injetar_css_menu_nomes,
    render_hero_totale_1,
    render_kpi,
    render_section_header,
    render_sidebar_portal,
)

aplicar_estilo()
aplicar_tema_claro()
injetar_css_menu_nomes()
render_sidebar_portal(
    nome=nome_logado,
    login=login_logado,
    user=user_logado,
    perfil=perfil_logado,
    pagina_logout="streamlit_app.py",
)

st.markdown(
    textwrap.dedent(
        """
    <style>
      .folgas-dev-banner {
        display:flex; align-items:center; gap:11px; padding:11px 16px; margin:4px 0 18px;
        border:1px solid #F4D7A5; border-left:4px solid #F37C04; border-radius:12px;
        background:linear-gradient(105deg,#FFF9EF 0%,#FFFFFF 100%); color:#70410D;
        font-size:13px; line-height:1.5; box-shadow:0 4px 14px rgba(112,65,13,.04);
      }
      .folgas-dev-icon { display:grid; place-items:center; flex:0 0 30px; width:30px; height:30px;
        border-radius:9px; background:#FFF0D9; font-size:16px; }
      .folgas-period {
        display:flex; justify-content:space-between; align-items:center; gap:16px; flex-wrap:wrap;
        margin:0 0 24px; padding:16px 19px; border:1px solid #DCE5ED; border-radius:14px;
        background:linear-gradient(115deg,#FFFFFF 0%,#F2F7FC 100%); box-shadow:0 7px 20px rgba(15,43,71,.045);
      }
      .folgas-period-label { color:#64748B; font-size:11px; font-weight:800; letter-spacing:.09em; text-transform:uppercase; }
      .folgas-period-date { color:#012869; font-size:20px; font-weight:850; margin-top:3px; font-variant-numeric:tabular-nums; }
      .folgas-period-meta { display:flex; flex-wrap:wrap; gap:8px; align-items:center; }
      .folgas-pill { display:inline-flex; align-items:center; gap:6px; padding:7px 11px; border-radius:999px;
        border:1px solid #DCE5ED; background:#FFFFFF; color:#475569; font-size:12px; font-weight:700; }
      .folgas-pill strong { color:#012869; }
      .folgas-block-title { display:flex; align-items:center; gap:9px; margin:23px 0 13px; color:#012869;
        font-size:16px; font-weight:850; letter-spacing:-.01em; }
      .folgas-block-title:before { content:''; height:20px; width:4px; border-radius:6px; background:#F37C04; }
      .folgas-calendar-head { display:flex; justify-content:space-between; align-items:center; gap:12px; margin:26px 0 14px; }
      .folgas-month-title { color:#012869; font-size:20px; font-weight:850; letter-spacing:-.02em; }
      .folgas-month-caption { color:#64748B; font-size:12px; margin-top:3px; }
      .folgas-calendar { display:grid; grid-template-columns:repeat(7,minmax(0,1fr)); gap:8px; }
      .folgas-weekday { padding:3px 2px 7px; color:#64748B; text-align:center; font-size:10px; font-weight:850; letter-spacing:.06em; text-transform:uppercase; }
      .folgas-day { min-height:100px; padding:10px 9px; border:1px solid #E2E8F0; border-radius:12px; background:#FFFFFF; }
      .folgas-day.blank { min-height:1px; padding:0; border:0; background:transparent; }
      .folgas-day.muted { background:#F8FAFC; border-color:#EEF2F6; }
      .folgas-day.muted .folgas-day-num { color:#A7B3C1; }
      .folgas-day.muted .folgas-day-label { color:#B0BAC6; }
      .folgas-day.today { outline:2px solid #F37C04; outline-offset:1px; }
      .folgas-day.work { background:linear-gradient(145deg,#F5F9FF,#FFFFFF); border-color:#D9E5F3; }
      .folgas-day.off { background:linear-gradient(145deg,#EAF8F1,#FFFFFF); border-color:#B9E6D1; }
      .folgas-day.comp { background:linear-gradient(145deg,#FFF4E7,#FFFFFF); border-color:#F8D8AE; }
      .folgas-day.holiday { background:linear-gradient(145deg,#F3F0FF,#FFFFFF); border-color:#D8CEFA; }
      .folgas-day.other { background:linear-gradient(145deg,#F8FAFC,#FFFFFF); border-color:#E2E8F0; }
      .folgas-day-num { color:#012869; font-size:20px; line-height:1; font-weight:850; font-variant-numeric:tabular-nums; }
      .folgas-day-code { display:inline-block; margin-top:9px; padding:3px 7px; border-radius:6px;
        background:#E8EEF5; color:#37516F; font-size:10px; font-weight:900; }
      .folgas-day.off .folgas-day-code { background:#D5F1E2; color:#0F6B4A; }
      .folgas-day.comp .folgas-day-code { background:#FFE9CC; color:#92520C; }
      .folgas-day.holiday .folgas-day-code { background:#E8E0FF; color:#59409B; }
      .folgas-day-label { margin-top:5px; color:#64748B; font-size:10px; line-height:1.25; }
      .folgas-legend { display:flex; flex-wrap:wrap; gap:8px; margin:13px 0 3px; }
      .folgas-legend span { padding:6px 10px; border:1px solid #E2E8F0; border-radius:8px;
        background:#FFFFFF; color:#475569; font-size:11px; }
      .folgas-legend b { color:#012869; margin-right:4px; }
      @media(max-width:700px) {
        .folgas-period { padding:14px; }
        .folgas-period-date { font-size:17px; }
        .folgas-calendar { gap:4px; }
        .folgas-day { min-height:70px; padding:7px 4px; border-radius:9px; }
        .folgas-day-num { font-size:16px; }
        .folgas-day-code { margin-top:7px; padding:2px 5px; }
        .folgas-day-label { overflow:hidden; display:-webkit-box; -webkit-line-clamp:2; -webkit-box-orient:vertical; font-size:8px; }
      }
    </style>
        """
    ).strip(),
    unsafe_allow_html=True,
)

render_hero_totale_1(
    titulo="Folgas e Escala",
    subtitulo="Consulte seus dias de descanso e acompanhe a escala do período.",
    icone="calendar_month",
    badge="Escala atualizada a partir da planilha operacional",
)
st.markdown(
    "<div class='folgas-dev-banner'><span class='folgas-dev-icon'>🚧</span>"
    "<span><b>Página em desenvolvimento</b> · Estamos aprimorando esta consulta. "
    "Confira a escala e valide eventuais divergências com a liderança.</span></div>",
    unsafe_allow_html=True,
)

with st.spinner("Carregando a escala de folgas…"):
    escala = carregar_escala()

if not escala:
    st.error("Não foi possível acessar a planilha da escala neste momento.")
    st.info(
        "Confira se a planilha está disponível para exportação ou compartilhada com a "
        "service account configurada no portal. Depois, tente novamente."
    )
    if st.button("Tentar novamente", type="primary"):
        carregar_escala.clear()
        st.rerun()
    st.stop()

records = escala["records"]
datas = escala["dates"]
periodo = f"{datas[0].strftime('%d/%m/%Y')} a {datas[-1].strftime('%d/%m/%Y')}"
hoje = pd.Timestamp.now(tz=ZoneInfo("America/Sao_Paulo")).date()
st.markdown(
    f"<div class='folgas-period'><div><div class='folgas-period-label'>Período da escala</div>"
    f"<div class='folgas-period-date'>{html.escape(periodo)}</div></div><div class='folgas-period-meta'>"
    f"<span class='folgas-pill'><strong>{len(records)}</strong> colaboradores</span>"
    "<span class='folgas-pill'>⟳ Atualização automática · 10 min</span></div></div>",
    unsafe_allow_html=True,
)


def status_label(code: str) -> str:
    return CODIGOS.get(code.upper(), code or "Sem informação")


def fmt_date(value: date) -> str:
    dias = ["segunda-feira", "terça-feira", "quarta-feira", "quinta-feira", "sexta-feira", "sábado", "domingo"]
    meses = ["janeiro", "fevereiro", "março", "abril", "maio", "junho", "julho", "agosto", "setembro", "outubro", "novembro", "dezembro"]
    return f"{dias[value.weekday()]}, {value.day} de {meses[value.month - 1]}"


def nome_mes(year: int, month: int) -> str:
    meses = ["janeiro", "fevereiro", "março", "abril", "maio", "junho", "julho", "agosto", "setembro", "outubro", "novembro", "dezembro"]
    return f"{meses[month - 1].title()} {year}"


def schedule_frame(record: dict) -> pd.DataFrame:
    linhas = []
    for work_date in sorted(record["dias"]):
        code = record["dias"][work_date]
        linhas.append({
            "Data": work_date,
            "Dia": fmt_date(work_date).title(),
            "Escala": code,
            "Descrição": status_label(code),
            "Situação": "Folga" if code in FOLGAS else ("Trabalho" if code == "T" else "Outro"),
        })
    return pd.DataFrame(linhas)


def render_calendar(record: dict, year: int, month: int) -> None:
    """Renderiza um mês completo em grade de calendário, iniciando na segunda."""
    dias_semana = ["Seg", "Ter", "Qua", "Qui", "Sex", "Sáb", "Dom"]
    html_parts = ["<div class='folgas-calendar'>"]
    html_parts.extend(f"<div class='folgas-weekday'>{dia}</div>" for dia in dias_semana)

    primeiro_dia_semana, total_dias = month_calendar.monthrange(year, month)
    html_parts.extend("<div class='folgas-day blank'></div>" for _ in range(primeiro_dia_semana))
    for numero_dia in range(1, total_dias + 1):
        work_date = date(year, month, numero_dia)
        code_value = record["dias"].get(work_date)
        code = str(code_value or "").upper()
        css_class = {
            "T": "work", "F": "off", "FC": "comp", "FF": "holiday",
            "PD": "other", "PF": "other",
        }.get(code, "muted" if not code else "other")
        if work_date == hoje:
            css_class += " today"
        label = html.escape(status_label(code)) if code else "Sem escala"
        badge = f"<span class='folgas-day-code'>{html.escape(code)}</span>" if code else ""
        html_parts.append(
            f"<div class='folgas-day {css_class}' title='{html.escape(fmt_date(work_date))} · {label}'>"
            f"<div class='folgas-day-num'>{numero_dia:02d}</div>{badge}"
            f"<div class='folgas-day-label'>{label}</div></div>"
        )
    while (len(html_parts) - 1) % 7:
        html_parts.append("<div class='folgas-day blank'></div>")
    html_parts.append("</div>")
    st.markdown("".join(html_parts), unsafe_allow_html=True)


if is_admin:
    modo = st.radio(
        "Visualização",
        ["Minha escala", "Equipe inteira"],
        horizontal=True,
        help="A visão da equipe é restrita a perfis administrativos.",
    )
else:
    modo = "Minha escala"

if modo == "Equipe inteira":
    render_section_header("groups", "Resumo da equipe", badge=f"{len(records)} colaboradores")
    data_inicial = next((d for d in datas if d >= hoje), datas[0])
    data_selecionada = st.selectbox(
        "Dia da escala",
        datas,
        index=datas.index(data_inicial),
        format_func=lambda d: f"{fmt_date(d).title()} ({d.strftime('%d/%m/%Y')})",
    )
    linhas = []
    for record in records:
        code = record["dias"].get(data_selecionada, "—")
        linhas.append({
            "Colaborador": record["nome"],
            "Login": record["login"],
            "Escala": code,
            "Situação": status_label(code),
        })
    equipe_df = pd.DataFrame(linhas)
    folgando = int(equipe_df["Escala"].isin(FOLGAS).sum())
    trabalhando = int(equipe_df["Escala"].eq("T").sum())
    c1, c2, c3 = st.columns(3)
    render_kpi(c1, "Na escala", str(len(equipe_df)), "Colaboradores no dia", tema="azul", colorida=True)
    render_kpi(c2, "De folga", str(folgando), "F · FC · FF", tema="verde", colorida=True)
    render_kpi(c3, "Trabalhando", str(trabalhando), "Código T", tema="laranja", colorida=True)

    st.markdown(
        f"<div class='folgas-block-title'>Escala de {html.escape(fmt_date(data_selecionada).title())}</div>",
        unsafe_allow_html=True,
    )
    with st.container(border=True):
        busca = st.text_input("Filtrar colaborador", placeholder="Digite nome ou login…")
        if busca.strip():
            alvo = normalizar(busca)
            equipe_df = equipe_df[
                equipe_df["Colaborador"].map(normalizar).str.contains(alvo, regex=False)
                | equipe_df["Login"].map(normalizar).str.contains(alvo, regex=False)
            ]
        filtro_status = st.multiselect(
            "Filtrar situação",
            options=sorted(equipe_df["Situação"].dropna().unique().tolist()),
            default=[],
        )
        if filtro_status:
            equipe_df = equipe_df[equipe_df["Situação"].isin(filtro_status)]
        st.dataframe(
            equipe_df.sort_values(["Situação", "Colaborador"], kind="stable"),
            use_container_width=True,
            hide_index=True,
            height=min(680, max(180, 38 * (len(equipe_df) + 1))),
        )
    st.markdown(
        "<div class='folgas-legend'><span><b>T</b> Trabalho</span><span><b>F</b> Folga</span>"
        "<span><b>FC</b> Folga compensatória</span><span><b>FF</b> Feriado/descanso</span>"
        "<span><b>PD/PF</b> Plantão</span></div>",
        unsafe_allow_html=True,
    )
    st.stop()

# Usuários comuns recebem exclusivamente o registro vinculado ao login da sessão.
registro_pessoal = next((r for r in records if login_logado and r["login"].upper() == login_logado), None)
if registro_pessoal is None and nome_logado:
    nome_norm = normalizar(nome_logado)
    registro_pessoal = next((r for r in records if normalizar(r["nome"]) == nome_norm), None)

if registro_pessoal is None:
    st.warning("Não localizei sua escala pelo login ou nome do seu perfil.")
    st.caption("Peça à liderança para conferir o login cadastrado na planilha ou a atualização do arquivo.")
    st.stop()

agenda = schedule_frame(registro_pessoal)
folgas = agenda[agenda["Escala"].isin(FOLGAS)].copy()
proximas = folgas[folgas["Data"] >= hoje].copy()
domingos = int(folgas[folgas["Data"].map(lambda d: d.weekday() == 6)].shape[0])

render_section_header(
    "event_available",
    f"Olá, {registro_pessoal['nome'].split()[0].title()}",
    badge=f"Login {registro_pessoal['login']}",
)
k1, k2, k3 = st.columns(3)
render_kpi(k1, "Folgas no período", str(len(folgas)), "F · FC · FF", tema="azul", colorida=True)
render_kpi(k2, "Próximas folgas", str(len(proximas)), "A partir de hoje", tema="verde", colorida=True)
render_kpi(k3, "Domingos de folga", str(domingos), "No período da escala", tema="laranja", colorida=True)

st.markdown("<div class='folgas-block-title'>Calendário da escala</div>", unsafe_allow_html=True)
meses_disponiveis = sorted({(data.year, data.month) for data in datas})
mes_atual = (hoje.year, hoje.month)
indice_mes = next(
    (i for i, item in enumerate(meses_disponiveis) if item >= mes_atual),
    len(meses_disponiveis) - 1,
)
if len(meses_disponiveis) > 1:
    mes_escolhido = st.selectbox(
        "Mês",
        meses_disponiveis,
        index=indice_mes,
        format_func=lambda item: nome_mes(*item),
        label_visibility="collapsed",
    )
else:
    mes_escolhido = meses_disponiveis[0]

ano_escolhido, numero_mes = mes_escolhido
dias_cobertos = sum(1 for data in datas if (data.year, data.month) == mes_escolhido)
st.markdown(
    f"<div class='folgas-calendar-head'><div><div class='folgas-month-title'>"
    f"{html.escape(nome_mes(ano_escolhido, numero_mes))}</div>"
    f"<div class='folgas-month-caption'>{dias_cobertos} dias com escala neste mês · semana de segunda a domingo</div></div></div>",
    unsafe_allow_html=True,
)
render_calendar(registro_pessoal, ano_escolhido, numero_mes)
st.markdown(
    "<div class='folgas-legend'><span><b>T</b> Trabalho</span><span><b>F</b> Folga</span>"
    "<span><b>FC</b> Folga compensatória</span><span><b>FF</b> Feriado/descanso</span>"
    "<span><b>PD/PF</b> Plantão</span><span><b>Outros</b> Atestado, férias ou afastamento</span>"
    "<span><b>Cinza</b> Fora da cobertura da escala</span></div>",
    unsafe_allow_html=True,
)

with st.expander("Ver escala em tabela", expanded=False):
    escala_pessoal = agenda.copy()
    escala_pessoal["Data"] = escala_pessoal["Data"].map(lambda d: d.strftime("%d/%m/%Y"))
    st.dataframe(escala_pessoal, use_container_width=True, hide_index=True)

st.caption("Fonte: escala compartilhada no Google Drive. Em caso de divergência, confirme com a liderança.")
