"""Filtros de período reutilizáveis, com estado na URL do Streamlit."""

from __future__ import annotations

from datetime import date
from typing import Any

import streamlit as st

from utils._periods import (
    HOJE,
    MES_ATUAL,
    PERSONALIZADO,
    TODOS,
    ULTIMOS_7_DIAS,
    ULTIMOS_30_DIAS,
    Periodo,
    calcular_atalho,
    data_da_query,
    data_para_query,
    formatar_periodo,
)

ATALHOS_PADRAO = (HOJE, ULTIMOS_7_DIAS, ULTIMOS_30_DIAS, MES_ATUAL)


def ler_filtro_query(nome: str, padrao: Any) -> Any:
    """Lê um filtro adicional sem remover os demais parâmetros da URL."""
    return st.query_params.get(nome, padrao)


def gravar_filtro_query(nome: str, valor: Any) -> None:
    """Sincroniza um filtro adicional; somente valores vazios saem da URL."""
    if valor is None or valor == "":
        st.query_params.pop(nome, None)
    else:
        st.query_params[nome] = str(valor)


def render_filtro_periodo(
    chave: str,
    minimo: date,
    maximo: date,
    *,
    prefixo_query: str,
    valor_inicial: Periodo | None = None,
    atalhos: tuple[str, ...] = ATALHOS_PADRAO,
    incluir_todos: bool = False,
    mostrar_resumo: bool = True,
) -> Periodo:
    """Renderiza datas e atalhos padronizados e devolve o período efetivamente usado."""
    if minimo > maximo:
        raise ValueError("Os limites do filtro de período são inválidos.")

    chave_inicio = f"{chave}_inicio"
    chave_fim = f"{chave}_fim"
    chave_atalho = f"{chave}_atalho"
    query_inicio = f"{prefixo_query}_de"
    query_fim = f"{prefixo_query}_ate"
    query_atalho = f"{prefixo_query}_atalho"
    inicial = valor_inicial or Periodo(
        minimo, maximo, TODOS if incluir_todos else PERSONALIZADO
    )

    opcoes = [PERSONALIZADO]
    if incluir_todos:
        opcoes.append(TODOS)
    for atalho in atalhos:
        try:
            calcular_atalho(atalho, minimo, maximo)
        except ValueError:
            continue
        opcoes.append(atalho)
    opcoes = list(dict.fromkeys(opcoes))

    def sincronizar(periodo: Periodo) -> None:
        st.query_params[query_inicio] = data_para_query(periodo.inicio)
        st.query_params[query_fim] = data_para_query(periodo.fim)
        st.query_params[query_atalho] = periodo.atalho

    def ao_mudar_data() -> None:
        inicio = st.session_state[chave_inicio]
        fim = st.session_state[chave_fim]
        st.session_state[chave_atalho] = PERSONALIZADO
        if isinstance(inicio, date) and isinstance(fim, date):
            # Inclusive em um intervalo invertido: a próxima execução poderá
            # validar a URL e exibir o erro em vez de restaurá-la silenciosamente.
            st.query_params[query_inicio] = data_para_query(inicio)
            st.query_params[query_fim] = data_para_query(fim)
            st.query_params[query_atalho] = PERSONALIZADO

    def ao_mudar_atalho() -> None:
        atalho = st.session_state[chave_atalho]
        if atalho == PERSONALIZADO:
            inicio = st.session_state[chave_inicio]
            fim = st.session_state[chave_fim]
            if isinstance(inicio, date) and isinstance(fim, date) and inicio <= fim:
                sincronizar(Periodo(inicio, fim, PERSONALIZADO))
            return
        try:
            periodo = calcular_atalho(atalho, minimo, maximo)
        except ValueError:
            st.session_state[chave_atalho] = PERSONALIZADO
            return
        st.session_state[chave_inicio] = periodo.inicio
        st.session_state[chave_fim] = periodo.fim
        sincronizar(periodo)

    # Um link pode compartilhar somente o atalho; nesse caso, calculamos as
    # datas antes de aplicar a precedência normal da URL.
    tem_datas_query = query_inicio in st.query_params or query_fim in st.query_params
    if query_atalho in st.query_params and not tem_datas_query:
        atalho_query = str(st.query_params.get(query_atalho, PERSONALIZADO))
        try:
            periodo_query = calcular_atalho(atalho_query, minimo, maximo)
        except ValueError:
            periodo_query = Periodo(inicial.inicio, inicial.fim, PERSONALIZADO)
        st.query_params[query_inicio] = data_para_query(periodo_query.inicio)
        st.query_params[query_fim] = data_para_query(periodo_query.fim)
        tem_datas_query = True

    # A URL tem precedência quando presente, permitindo abrir links compartilhados.
    if tem_datas_query:
        inicio = data_da_query(st.query_params.get(query_inicio), inicial.inicio)
        fim = data_da_query(st.query_params.get(query_fim), inicial.fim)
        inicio = max(minimo, min(inicio, maximo))
        fim = max(minimo, min(fim, maximo))
        atalho = str(st.query_params.get(query_atalho, PERSONALIZADO))
    else:
        inicio = st.session_state.get(chave_inicio, inicial.inicio)
        fim = st.session_state.get(chave_fim, inicial.fim)
        atalho = st.session_state.get(chave_atalho, inicial.atalho)

    if not isinstance(inicio, date) or not isinstance(fim, date):
        inicio, fim = inicial.inicio, inicial.fim
        atalho = PERSONALIZADO
    inicio = max(minimo, min(inicio, maximo))
    fim = max(minimo, min(fim, maximo))
    if atalho not in opcoes:
        atalho = PERSONALIZADO
    if atalho == TODOS and (inicio, fim) != (minimo, maximo):
        atalho = PERSONALIZADO
    if atalho not in {PERSONALIZADO, TODOS} and inicio <= fim:
        try:
            esperado = calcular_atalho(atalho, minimo, maximo)
            if (inicio, fim) != (esperado.inicio, esperado.fim):
                atalho = PERSONALIZADO
        except ValueError:
            atalho = PERSONALIZADO

    if inicio > fim:
        st.error(
            "A data inicial não pode ser posterior à data final. "
            "O período inicial válido será usado; ajuste as datas para aplicar um novo recorte."
        )
        inicio, fim = inicial.inicio, inicial.fim
        inicio = max(minimo, min(inicio, maximo))
        fim = max(minimo, min(fim, maximo))
        if inicio > fim:
            inicio, fim = minimo, maximo
        atalho = PERSONALIZADO

    st.session_state[chave_inicio] = inicio
    st.session_state[chave_fim] = fim
    st.session_state[chave_atalho] = atalho

    col_atalho, col_inicio, col_fim = st.columns([1.4, 1, 1])
    with col_atalho:
        st.selectbox(
            "⚡ Atalho",
            opcoes,
            key=chave_atalho,
            on_change=ao_mudar_atalho,
        )
    with col_inicio:
        st.date_input(
            "📅 De",
            min_value=minimo,
            max_value=maximo,
            format="DD/MM/YYYY",
            key=chave_inicio,
            on_change=ao_mudar_data,
        )
    with col_fim:
        st.date_input(
            "📅 Até",
            min_value=minimo,
            max_value=maximo,
            format="DD/MM/YYYY",
            key=chave_fim,
            on_change=ao_mudar_data,
        )

    inicio_selecionado = st.session_state[chave_inicio]
    fim_selecionado = st.session_state[chave_fim]
    atalho_selecionado = st.session_state[chave_atalho]
    periodo = Periodo(inicio_selecionado, fim_selecionado, atalho_selecionado)
    sincronizar(periodo)
    if mostrar_resumo:
        st.caption(
            f"Recorte: **{formatar_periodo(periodo)}**. Os filtros ficam na URL para compartilhamento."
        )
    return periodo
