"""Página de consulta da escala de folgas do time."""

from __future__ import annotations

from datetime import date
from zoneinfo import ZoneInfo

import pandas as pd
import streamlit as st

from utils._config import get_folgas_spreadsheet_id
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
    """
    <style>
      .folgas-note { background:linear-gradient(120deg,#EFF6FF,#FFF7ED); border:1px solid #D8E3F0;
        border-left:4px solid #F37C04; border-radius:12px; padding:14px 18px; margin:8px 0 20px; color:#334155; }
      .folga-chip { display:inline-block; background:#FFF7ED; color:#9A4D00; border:1px solid #FED7AA;
        border-radius:999px; padding:3px 9px; font-weight:700; font-size:12px; }
    </style>
    """,
    unsafe_allow_html=True,
)

render_hero_totale_1(
    titulo="Folgas e Escala",
    subtitulo="Consulte seus dias de descanso e acompanhe a escala do período.",
    icone="calendar_month",
    badge="Escala atualizada a partir da planilha operacional",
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
    f'<div class="folgas-note"><b>Período da escala:</b> {periodo} &nbsp;·&nbsp; '
    f'<b>{len(records)}</b> colaboradores na base. Os dados são atualizados automaticamente a cada 10 minutos. '
    f'<a href="https://docs.google.com/spreadsheets/d/{get_folgas_spreadsheet_id()}/edit" target="_blank" rel="noopener noreferrer">Abrir planilha original ↗</a></div>',
    unsafe_allow_html=True,
)


def status_label(code: str) -> str:
    return CODIGOS.get(code.upper(), code or "Sem informação")


def fmt_date(value: date) -> str:
    dias = ["segunda-feira", "terça-feira", "quarta-feira", "quinta-feira", "sexta-feira", "sábado", "domingo"]
    meses = ["janeiro", "fevereiro", "março", "abril", "maio", "junho", "julho", "agosto", "setembro", "outubro", "novembro", "dezembro"]
    return f"{dias[value.weekday()]}, {value.day} de {meses[value.month - 1]}"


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
    c1.metric("Na escala", f"{len(equipe_df)}", help="Colaboradores com registro na planilha")
    c2.metric("De folga", f"{folgando}", help="F, FC ou FF")
    c3.metric("Trabalhando", f"{trabalhando}", help="Código T")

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
    st.caption("Legenda: F = folga · FC = folga compensatória · FF = feriado/descanso · PD/PF = plantão.")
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

render_section_header("event_available", f"Olá, {registro_pessoal['nome'].split()[0].title()}", badge=f"Login {registro_pessoal['login']}")
k1, k2, k3 = st.columns(3)
k1.metric("Folgas no período", str(len(folgas)), help="Inclui folga (F), compensatória (FC) e feriado/descanso (FF).")
k2.metric("Próximas folgas", str(len(proximas)), help="Folgas a partir de hoje.")
k3.metric("Domingos de folga", str(domingos))

render_section_header("beach_access", "Próximos dias de descanso")
if proximas.empty:
    st.info("Não há dias de descanso futuros cadastrados nesta escala.")
else:
    display = proximas.copy()
    display["Data"] = display["Data"].map(lambda d: d.strftime("%d/%m/%Y"))
    display = display[["Data", "Dia", "Escala", "Descrição"]]
    st.dataframe(display, use_container_width=True, hide_index=True)

with st.expander("Ver escala completa do período", expanded=False):
    escala_pessoal = agenda.copy()
    escala_pessoal["Data"] = escala_pessoal["Data"].map(lambda d: d.strftime("%d/%m/%Y"))
    st.dataframe(escala_pessoal, use_container_width=True, hide_index=True)

st.markdown(
    "<div class='folgas-note'><b>Legenda:</b> T trabalho · F folga · FC folga compensatória · "
    "FF feriado/descanso · PD plantão de domingo · PF plantão de feriado. "
    "Atestados, férias e afastamentos aparecem conforme registrados na planilha.</div>",
    unsafe_allow_html=True,
)
st.caption("Fonte: escala compartilhada no Google Drive. Em caso de divergência, confirme com a liderança.")
