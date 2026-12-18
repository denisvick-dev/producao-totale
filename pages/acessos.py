"""Auditoria administrativa dos logins realizados no Portal TOTALE."""

from __future__ import annotations

import pandas as pd
import streamlit as st

from components.componentes import (
    aplicar_estilo,
    aplicar_tema_claro,
    injetar_css_menu_nomes,
    render_hero_totale_1,
    render_section_header,
    render_sidebar_portal,
)
from utils._access_log import preparar_historico, resumir_acessos_usuarios
from utils._database import get_db

st.set_page_config(
    page_title="Acessos | TOTALE",
    page_icon="📋",
    layout="wide",
    initial_sidebar_state="expanded",
)

# ====================================================
# PROTEÇÃO DE ACESSO
# ====================================================
if not st.session_state.get("authenticated", False):
    st.switch_page("streamlit_app.py")

info_logado = st.session_state.get("user_info", {}) or {}
nome_logado = str(info_logado.get("tecnico", "")).strip()
login_logado = str(info_logado.get("login", "")).strip()
user_logado = str(info_logado.get("user", "")).strip()
perfil_logado = str(info_logado.get("perfil", "")).strip().upper()
perfis_admin = {
    "ADMIN",
    "ADM",
    "ADMINISTRADOR",
    "GESTOR",
    "MANAGER",
    "SUPERVISOR",
    "COORDENADOR",
}
is_admin = (
    bool(st.session_state.get("is_admin", False))
    or perfil_logado in perfis_admin
    or login_logado.upper().startswith("ADM")
)

if not is_admin:
    st.error(
        "🔒 **Acesso Negado** — O histórico de acessos é restrito à administração."
    )
    if st.button("⬅️ Voltar ao Início", type="primary"):
        st.switch_page("pages/home.py")
    st.stop()

aplicar_estilo()
aplicar_tema_claro()
injetar_css_menu_nomes()
render_sidebar_portal(
    nome=nome_logado,
    login=login_logado,
    user=user_logado,
    perfil=perfil_logado,
    pagina_logout="streamlit_app.py",
    tema="escuro",
)
render_hero_totale_1(
    titulo="Histórico de Acessos",
    subtitulo="Veja quem entrou no portal, quando acessou e quais cadastros ainda não acessaram",
    icone="shield",
    badge="Administração · Auditoria",
    usar_material=True,
)


def _filtrar_por_texto(
    df: pd.DataFrame, texto: str, colunas: list[str]
) -> pd.DataFrame:
    busca = texto.strip()
    if not busca or df.empty:
        return df
    mascara = pd.Series(False, index=df.index)
    for coluna in colunas:
        if coluna in df.columns:
            mascara |= (
                df[coluna]
                .fillna("")
                .astype(str)
                .str.contains(busca, case=False, regex=False, na=False)
            )
    return df[mascara]


try:
    db = get_db()
    with st.spinner("Carregando histórico de acessos..."):
        usuarios = db.get_users_dataframe()
        acessos = db.get_access_log_dataframe()
except Exception as exc:  # noqa: BLE001 - fronteira de erros da interface
    st.error(f"Não foi possível carregar o histórico de acessos: {exc}")
    st.info(
        "Confirme se a service account tem permissão de edição na planilha de "
        "usuários. A aba ACESSOS é criada automaticamente no primeiro login."
    )
    st.stop()

resumo = resumir_acessos_usuarios(usuarios, acessos)
historico = preparar_historico(acessos)
ja_acessaram = int(resumo["Status"].eq("Já acessou").sum())
nunca_acessaram = int(resumo["Status"].eq("Nunca acessou").sum())

st.caption(
    "Horários exibidos em Brasília (BRT) e persistidos em UTC. Somente logins "
    "válidos que liberam o portal são contados; senhas e tentativas incorretas "
    "não são registradas."
)
if st.button("🔄 Atualizar histórico", key="atualizar_historico_acessos"):
    st.rerun()

kpi1, kpi2, kpi3, kpi4 = st.columns(4)
kpi1.metric("Cadastros atuais", str(len(resumo)))
kpi2.metric("Já acessaram", str(ja_acessaram))
kpi3.metric("Nunca acessaram", str(nunca_acessaram))
kpi4.metric("Logins registrados", str(len(historico)))

st.divider()
tab_usuarios, tab_historico = st.tabs(["👥 Por usuário", "🕒 Histórico de logins"])

with tab_usuarios:
    render_section_header("👥", "Acessos por cadastro")
    st.caption(
        "A associação usa Login RE ou User. Cadastros sem nenhum login aparecem como “Nunca acessou”."
    )
    filtro_col, busca_col = st.columns([1, 2])
    with filtro_col:
        status = st.selectbox(
            "Situação",
            ["Todos", "Já acessou", "Nunca acessou"],
            key="filtro_status_acessos",
        )
    with busca_col:
        busca_usuario = st.text_input(
            "Buscar por nome, Login RE ou User",
            key="busca_resumo_acessos",
        )

    resumo_filtrado = resumo
    if status != "Todos":
        resumo_filtrado = resumo_filtrado[resumo_filtrado["Status"].eq(status)]
    resumo_filtrado = _filtrar_por_texto(
        resumo_filtrado,
        busca_usuario,
        ["Técnico", "Login RE", "User"],
    )
    if not resumo_filtrado.empty:
        resumo_filtrado = resumo_filtrado.sort_values(
            ["Status", "Técnico", "User"], kind="stable"
        )

    if resumo_filtrado.empty:
        st.info("Nenhum cadastro encontrado para os filtros selecionados.")
    else:
        st.dataframe(
            resumo_filtrado,
            width="stretch",
            hide_index=True,
            height=480,
            column_config={
                "Total de acessos": st.column_config.NumberColumn(format="%d"),
            },
        )
    st.download_button(
        "⬇️ Exportar resumo filtrado (CSV)",
        resumo_filtrado.to_csv(index=False).encode("utf-8-sig"),
        file_name="acessos_por_usuario.csv",
        mime="text/csv",
        key="exportar_resumo_acessos",
    )

with tab_historico:
    render_section_header("🕒", "Todos os logins")
    if not historico.empty:
        st.caption(f"Acesso mais recente: **{historico.iloc[0]['Data/Hora (BRT)']}**")
    busca_historico = st.text_input(
        "Buscar no histórico por nome, Login RE, User ou Login TOA",
        key="busca_historico_acessos",
    )
    historico_filtrado = _filtrar_por_texto(
        historico,
        busca_historico,
        ["Técnico", "Login RE", "User", "Login TOA"],
    )
    if historico_filtrado.empty:
        st.info(
            "Nenhum login encontrado. Os registros aparecem após o primeiro acesso válido."
        )
    else:
        st.dataframe(
            historico_filtrado,
            width="stretch",
            hide_index=True,
            height=520,
        )
    st.download_button(
        "⬇️ Exportar histórico filtrado (CSV)",
        historico_filtrado.to_csv(index=False).encode("utf-8-sig"),
        file_name="historico_acessos_totale.csv",
        mime="text/csv",
        key="exportar_historico_acessos",
    )
