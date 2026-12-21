"""Painéis de análise da escala para perfis administrativos."""

from __future__ import annotations

from datetime import date, datetime
from math import ceil
from typing import Any
from zoneinfo import ZoneInfo

import pandas as pd
import plotly.express as px
import plotly.graph_objects as go
import streamlit as st
from plotly.subplots import make_subplots

from components.componentes import render_kpi, render_section_header
from utils._folgas import (
    CODIGOS,
    CODIGOS_AFASTAMENTO,
    CODIGOS_TRABALHO,
    FOLGAS,
    normalizar,
    normalizar_codigo,
)

CODIGOS_VALIDOS = CODIGOS_TRABALHO | FOLGAS | CODIGOS_AFASTAMENTO
CORES_SITUACAO = {
    "Trabalho": "#94A3B8",
    "Folga": "#11613D",
    "Compensatória": "#F59E0B",
    "Feriado/descanso": "#86EFAC",
    "Plantão": "#FDE68A",
    "Afastamento": "#CBD5E1",
    "Sem informação": "#E2E8F0",
}
DIAS_SEMANA = ["segunda-feira", "terça-feira", "quarta-feira", "quinta-feira", "sexta-feira", "sábado", "domingo"]
MESES_CURTOS = ["JAN", "FEV", "MAR", "ABR", "MAI", "JUN", "JUL", "AGO", "SET", "OUT", "NOV", "DEZ"]


def _codigo(record: dict[str, Any], data: date) -> str:
    return normalizar_codigo(record.get("dias", {}).get(data, ""))


def _status_label(code: str) -> str:
    return CODIGOS.get(normalizar_codigo(code), "Sem informação")


def _status_fonte(record: dict[str, Any]) -> str:
    resumo = record.get("resumo", {}) or {}
    for coluna, valor in resumo.items():
        if "STATUS" in normalizar(coluna):
            return str(valor).strip()
    return ""


def _status_indica_afastamento(record: dict[str, Any]) -> bool:
    status = " ".join(normalizar(_status_fonte(record)).split()).replace(".", "")
    return any(
        termo in status
        for termo in ("AFASTADO", "ATEST", "FERIAS", "INOPERANTE", "SUSP", "PATERNIDADE", "LIC PAT")
    ) or status == "FALTA" or status.startswith("FALTA ")


def _afastado(record: dict[str, Any], dates: list[date]) -> bool:
    if _status_indica_afastamento(record):
        return True
    codes = [_codigo(record, data) for data in dates]
    return bool(codes) and all(code in CODIGOS_AFASTAMENTO for code in codes)


def _resumo_diario(records: list[dict[str, Any]], dates: list[date]) -> pd.DataFrame:
    linhas = []
    for dia in dates:
        codes = []
        afastamento = 0
        for record in records:
            code = _codigo(record, dia)
            status_afastado = _status_indica_afastamento(record)
            if status_afastado or code in CODIGOS_AFASTAMENTO:
                afastamento += 1
            else:
                codes.append(code)
        contagem = {code: codes.count(code) for code in set(codes)}
        trabalho = contagem.get("T", 0) + contagem.get("FT", 0)
        folga = contagem.get("F", 0)
        compensatoria = contagem.get("FC", 0)
        feriado = contagem.get("FF", 0)
        plantao = contagem.get("PD", 0) + contagem.get("PF", 0)
        sem_informacao = sum(code not in CODIGOS_VALIDOS for code in codes)
        elegiveis = trabalho + folga + compensatoria + feriado + plantao
        presentes = trabalho + plantao
        linhas.append({
            "Data": dia,
            "Eixo": dia.strftime("%d/%m"),
            "Trabalho": trabalho,
            "Folga": folga,
            "Compensatória": compensatoria,
            "Feriado/descanso": feriado,
            "Plantão": plantao,
            "Afastamento": afastamento,
            "Sem informação": sem_informacao,
            "Elegíveis": elegiveis,
            "Presentes": presentes,
            "Folgas": folga + compensatoria + feriado,
            "Cobertura (%)": round(100 * presentes / elegiveis, 1) if elegiveis else 0.0,
        })
    return pd.DataFrame(linhas)


def _render_cobertura(daily: pd.DataFrame) -> None:
    render_section_header("📊", "Cobertura diária", badge=f"{len(daily)} dias")
    minimo = st.slider(
        "Cobertura mínima de referência (%)",
        min_value=0,
        max_value=100,
        value=80,
        step=5,
        key="folgas_admin_cobertura_minima",
    )
    abaixo = daily[daily["Cobertura (%)"] < minimo].copy()
    media = float(daily["Cobertura (%)"].mean()) if not daily.empty else 0.0
    pior = float(daily["Cobertura (%)"].min()) if not daily.empty else 0.0
    a, b, c = st.columns(3)
    render_kpi(a, "Média de cobertura", f"{media:.1f}%", "T + FT + PD/PF ÷ escala válida", tema="azul", colorida=True)
    render_kpi(b, "Dias abaixo do mínimo", str(len(abaixo)), f"Referência: {minimo}%", tema="vermelho" if len(abaixo) else "verde", colorida=True)
    render_kpi(c, "Menor cobertura", f"{pior:.1f}%", "No período exibido", tema="laranja", colorida=True)

    if not daily.empty:
        fig = make_subplots(specs=[[{"secondary_y": True}]])
        categorias = ["Trabalho", "Folga", "Compensatória", "Feriado/descanso", "Plantão", "Afastamento", "Sem informação"]
        for categoria in categorias:
            fig.add_trace(
                go.Bar(
                    x=daily["Eixo"],
                    y=daily[categoria],
                    name=categoria,
                    marker_color=CORES_SITUACAO[categoria],
                    hovertemplate=f"%{{x}}<br>{categoria}: %{{y}} técnicos<extra></extra>",
                ),
                secondary_y=False,
            )
        fig.add_trace(
            go.Scatter(
                x=daily["Eixo"],
                y=daily["Cobertura (%)"],
                name="Cobertura",
                mode="lines+markers",
                line={"color": "#0B3B5B", "width": 3},
                marker={"size": 8},
                hovertemplate="%{x}<br>Cobertura: %{y:.1f}%<extra></extra>",
            ),
            secondary_y=True,
        )
        fig.add_trace(
            go.Scatter(
                x=daily["Eixo"],
                y=[minimo] * len(daily),
                name=f"Mínimo {minimo}%",
                mode="lines",
                line={"color": "#F37C04", "width": 2, "dash": "dash"},
                hoverinfo="skip",
            ),
            secondary_y=True,
        )
        fig.update_layout(
            barmode="stack",
            height=440,
            margin={"l": 8, "r": 16, "t": 20, "b": 8},
            legend={"orientation": "h", "y": -0.24},
            hovermode="x unified",
            plot_bgcolor="white",
            paper_bgcolor="white",
        )
        fig.update_xaxes(title_text="Data", categoryorder="array", categoryarray=daily["Eixo"].tolist())
        fig.update_yaxes(title_text="Técnicos", rangemode="tozero", secondary_y=False)
        fig.update_yaxes(title_text="Cobertura (%)", range=[0, 105], secondary_y=True)
        st.plotly_chart(fig, width="stretch")

    if abaixo.empty:
        st.success("Todos os dias atingem o limite de cobertura configurado.")
    else:
        st.warning(f"{len(abaixo)} dia(s) estão abaixo do mínimo de cobertura.")
        excecoes = abaixo[["Data", "Presentes", "Elegíveis", "Cobertura (%)"]].copy()
        excecoes["Déficit para o mínimo"] = excecoes.apply(
            lambda row: max(0, ceil(minimo * row["Elegíveis"] / 100) - row["Presentes"]),
            axis=1,
        )
        excecoes["Data"] = excecoes["Data"].map(lambda value: value.strftime("%d/%m/%Y"))
        st.dataframe(excecoes, width="stretch", hide_index=True)
    st.caption("Cobertura calculada como técnicos em T/FT/PD/PF dividido pelos registros válidos em T/FT/F/FC/FF/PD/PF; afastamentos ficam fora do denominador.")


def _render_calendario_operacional(records: list[dict[str, Any]], daily: pd.DataFrame, dates: list[date], minimo: int) -> None:
    render_section_header("🗓️", "Calendário operacional", badge="Visão diária da equipe")
    linhas = {row["Data"]: row for row in daily.to_dict("records")}
    partes = ["<div style='display:grid;grid-template-columns:repeat(7,minmax(0,1fr));gap:8px;'>"]
    partes.extend(
        f"<div style='padding:7px 3px;text-align:center;color:#51657B;font-size:12px;font-weight:900;'>{dia[:3].upper()}</div>"
        for dia in DIAS_SEMANA
    )
    if dates:
        partes.extend("<div style='min-height:1px;'></div>" for _ in range(dates[0].weekday()))
    mes_anterior = None
    for dia in dates:
        row = linhas[dia]
        pct = float(row["Cobertura (%)"])
        classe_fundo = "#FFF1F2" if pct < minimo else "#E9F7EF"
        classe_borda = "#FDA4AF" if pct < minimo else "#A7E4C1"
        marcador_mes = ""
        if dia.month != mes_anterior:
            marcador_mes = f"<div style='color:#64748B;font-size:9px;font-weight:900;letter-spacing:.08em;'>{MESES_CURTOS[dia.month - 1]} {dia.year}</div>"
        partes.append(
            f"<div title='{dia.strftime('%A %d/%m/%Y')}' style='min-height:105px;padding:9px;"
            f"border:1px solid {classe_borda};border-radius:11px;background:{classe_fundo};'>"
            f"{marcador_mes}<div style='font-size:23px;font-weight:900;color:#012869;line-height:1.1;'>{dia.day:02d}</div>"
            f"<div style='font-size:11px;font-weight:850;color:{'#B42318' if pct < minimo else '#126346'};margin-top:5px;'>Cob. {pct:.0f}%</div>"
            f"<div style='font-size:10px;color:#475569;margin-top:4px;'>T/FT {row['Trabalho']} · F {row['Folgas']}</div>"
            f"<div style='font-size:10px;color:#475569;'>Plantão {row['Plantão']}</div></div>"
        )
        mes_anterior = dia.month
    while (len(partes) - 1) % 7:
        partes.append("<div style='min-height:1px;'></div>")
    partes.append("</div>")
    st.markdown("".join(partes), unsafe_allow_html=True)
    st.caption("Dias com cobertura abaixo do limite aparecem em vermelho; verde indica que alcançam o mínimo.")

    hoje = datetime.now(ZoneInfo("America/Sao_Paulo")).date()
    indice_default = next((i for i, dia in enumerate(dates) if dia >= hoje), 0)
    selected_date = st.selectbox(
        "Abrir detalhes do dia",
        dates,
        index=indice_default,
        format_func=lambda value: f"{DIAS_SEMANA[value.weekday()].title()}, {value.strftime('%d/%m/%Y')}",
    )
    row = linhas[selected_date]
    k1, k2, k3, k4 = st.columns(4)
    render_kpi(k1, "Trabalho", str(row["Trabalho"]), "Códigos T + FT", tema="cinza", colorida=True)
    render_kpi(k2, "Descansos", str(row["Folgas"]), "F + FC + FF", tema="verde", colorida=True)
    render_kpi(k3, "Plantões", str(row["Plantão"]), "PD + PF", tema="laranja", colorida=True)
    render_kpi(k4, "Cobertura", f"{row['Cobertura (%)']:.1f}%", f"Mínimo {minimo}%", tema="verde" if row["Cobertura (%)"] >= minimo else "vermelho", colorida=True)
    detalhamento = []
    for record in records:
        code = _codigo(record, selected_date)
        status_afastado = _status_indica_afastamento(record)
        situacao = (
            "Afastamento (status da planilha)"
            if status_afastado
            else _status_label(code) if code else "Sem informação"
        )
        detalhamento.append({
            "Colaborador": record.get("nome", ""),
            "Login": record.get("login", ""),
            "Código": code or "—",
            "Situação": situacao,
        })
    detalhes_df = pd.DataFrame(detalhamento)
    st.dataframe(
        detalhes_df.sort_values(["Código", "Colaborador"], kind="stable"),
        width="stretch",
        hide_index=True,
        height=min(650, max(220, 34 * (len(detalhes_df) + 1))),
    )


def _maximo_consecutivos(record: dict[str, Any], dates: list[date]) -> int:
    atual = maximo = 0
    for dia in dates:
        if _codigo(record, dia) in CODIGOS_TRABALHO:
            atual += 1
            maximo = max(maximo, atual)
        else:
            atual = 0
    return maximo


def _horas_previstas(record: dict[str, Any], dates: list[date]) -> float:
    """Prevê horas a 8h24 por dia de trabalho, folga trabalhada ou plantão (regra 5x2)."""
    dias_trabalho = sum(_codigo(record, dia) in CODIGOS_TRABALHO for dia in dates)
    return dias_trabalho * 8.4


def _conformidade(records: list[dict[str, Any]], dates: list[date]) -> pd.DataFrame:
    blocos = [dates[index : index + 7] for index in range(0, len(dates), 7)]
    blocos_completos = [(i + 1, bloco) for i, bloco in enumerate(blocos) if len(bloco) == 7]
    linhas = []
    for record in records:
        if _afastado(record, dates):
            continue
        resultados_blocos = []
        flags_blocos = []
        flags_folga_casada = []
        for _, bloco in blocos_completos:
            codigos = [_codigo(record, dia) for dia in bloco]
            trabalho = sum(code in CODIGOS_TRABALHO for code in codigos)
            descanso = sum(code in FOLGAS for code in codigos)
            valido = trabalho + descanso == len(bloco)
            folga_casada = any(
                codigos[index] in FOLGAS and codigos[index + 1] in FOLGAS
                for index in range(len(codigos) - 1)
            )
            ok = valido and trabalho <= 5 and descanso >= 2 and folga_casada
            resultados_blocos.append(f"{trabalho} trab. / {descanso} desc.")
            flags_blocos.append(ok)
            flags_folga_casada.append(folga_casada)
        max_consecutivos = _maximo_consecutivos(record, dates)
        domingos = sum(dia.weekday() == 6 and _codigo(record, dia) in FOLGAS for dia in dates)
        horas = _horas_previstas(record, dates)
        status_sheet = _status_fonte(record)
        falhas = []
        if not blocos_completos:
            falhas.append("Sem bloco completo de 7 dias para avaliar")
        for index, bloco in enumerate(blocos_completos, start=1):
            codigos = [_codigo(record, dia) for dia in bloco[1]]
            trabalho = sum(code in CODIGOS_TRABALHO for code in codigos)
            descanso = sum(code in FOLGAS for code in codigos)
            valido = trabalho + descanso == len(codigos)
            if not valido:
                falhas.append(f"Bloco {index}: código inválido ou sem informação")
            if trabalho > 5:
                falhas.append(f"Bloco {index}: {trabalho} dias trabalhados (máximo 5)")
            if descanso < 2:
                falhas.append(f"Bloco {index}: apenas {descanso} descansos (mínimo 2)")
            if not flags_folga_casada[index - 1]:
                falhas.append(f"Bloco {index}: descansos não consecutivos")
        if max_consecutivos > 5:
            falhas.append(f"{max_consecutivos} dias seguidos")
        status_normalizado = normalizar(status_sheet)
        if any(termo in status_normalizado for termo in ("ERRO", "DIVERG", "PENDENTE", "INCONSIST", "ALERTA", "REVISAR", "NAO CONFORME")):
            falhas.append(status_sheet)
        linhas.append({
            "Colaborador": record.get("nome", ""),
            "Login": record.get("login", ""),
            "Blocos": " · ".join(resultados_blocos),
            "Blocos conformes": all(flags_blocos) if flags_blocos else False,
            "Máx. dias seguidos": max_consecutivos,
            "Folgas casadas por bloco": (
                f"{sum(flags_folga_casada)}/{len(flags_folga_casada)}"
                if flags_folga_casada
                else "Sem bloco completo"
            ),
            "Domingos de folga": domingos,
            "Horas previstas": horas,
            "Status da planilha": status_sheet or "—",
            "Exceção": "; ".join(dict.fromkeys(falhas)) or "—",
        })
    return pd.DataFrame(linhas)


def _render_conformidade(records: list[dict[str, Any]], dates: list[date]) -> None:
    render_section_header("✅", "Conformidade 5x2", badge="Blocos, descanso e carga prevista")
    df = _conformidade(records, dates)
    if df.empty:
        st.info("Não há colaboradores ativos para avaliar neste período.")
        return
    conformes = int(df["Blocos conformes"].sum())
    excecoes = int(df["Exceção"].ne("—").sum())
    pico = int(df["Máx. dias seguidos"].max())
    horas_total = float(df["Horas previstas"].sum())
    a, b, c, d = st.columns(4)
    render_kpi(a, "Analisados", str(len(df)), "Colaboradores ativos", tema="azul", colorida=True)
    render_kpi(b, "Blocos conformes", str(conformes), f"de {len(df)} técnicos", tema="verde", colorida=True)
    render_kpi(c, "Exceções", str(excecoes), "Revisão necessária", tema="vermelho" if excecoes else "verde", colorida=True)
    render_kpi(d, "Horas previstas", f"{horas_total:,.0f} h".replace(",", "."), "8h24 por dia T/FT/PD/PF", tema="laranja", colorida=True)
    st.caption(f"Maior sequência consecutiva observada: {pico} dias. Cada bloco completo de 7 dias deve ter até 5 dias de trabalho, ao menos 2 descansos e os descansos em dias consecutivos; o bloco final parcial não entra nessa regra. Horas são estimadas a 8h24 por dia T/FT/PD/PF.")
    somente_excecoes = st.checkbox("Mostrar somente colaboradores com exceção", value=excecoes > 0, key="folgas_so_excecoes")
    exibicao = df[df["Exceção"].ne("—")] if somente_excecoes else df
    st.dataframe(
        exibicao.sort_values(["Exceção", "Colaborador"], kind="stable"),
        width="stretch",
        hide_index=True,
        height=min(700, max(240, 36 * (len(exibicao) + 1))),
        column_config={
            "Blocos conformes": st.column_config.CheckboxColumn("Blocos conformes"),
            "Horas previstas": st.column_config.NumberColumn("Horas previstas (h)", format="%.1f"),
        },
    )


def _distribuicao_folgas(records: list[dict[str, Any]], dates: list[date]) -> pd.DataFrame:
    linhas = []
    for record in records:
        if _afastado(record, dates):
            continue
        codigos = [_codigo(record, dia) for dia in dates]
        f = codigos.count("F")
        fc = codigos.count("FC")
        ff = codigos.count("FF")
        domingos = sum(dia.weekday() == 6 and _codigo(record, dia) in FOLGAS for dia in dates)
        plantao = sum(code in {"PD", "PF"} for code in codigos)
        linhas.append({
            "Colaborador": record.get("nome", ""),
            "Login": record.get("login", ""),
            "F": f,
            "FC": fc,
            "FF": ff,
            "Descansos": f + fc + ff,
            "Domingos de folga": domingos,
            "Plantões": plantao,
        })
    return pd.DataFrame(linhas)


def _render_distribuicao(records: list[dict[str, Any]], dates: list[date]) -> None:
    render_section_header("⚖️", "Distribuição de folgas", badge="Equidade e concentração")
    df = _distribuicao_folgas(records, dates)
    if df.empty:
        st.info("Não há colaboradores ativos para comparar neste período.")
        return
    media = float(df["Descansos"].mean())
    amplitude = int(df["Descansos"].max() - df["Descansos"].min())
    total_plantao = int(df["Plantões"].sum())
    a, b, c = st.columns(3)
    render_kpi(a, "Média de descansos", f"{media:.1f}", "F + FC + FF", tema="azul", colorida=True)
    render_kpi(b, "Diferença entre extremos", str(amplitude), "Máximo − mínimo", tema="laranja", colorida=True)
    render_kpi(c, "Plantões distribuídos", str(total_plantao), "PD + PF", tema="verde", colorida=True)
    busca = st.text_input("Filtrar técnico", placeholder="Nome ou login", key="folgas_busca_distribuicao")
    filtrado = df.copy()
    if busca.strip():
        alvo = normalizar(busca)
        filtrado = filtrado[
            filtrado["Colaborador"].map(normalizar).str.contains(alvo, regex=False)
            | filtrado["Login"].map(normalizar).str.contains(alvo, regex=False)
        ]
    if filtrado.empty:
        st.info("Nenhum colaborador corresponde ao filtro.")
        return
    max_exibicao = min(50, len(filtrado))
    quantidade = st.slider(
        "Técnicos no gráfico",
        min_value=min(5, max_exibicao),
        max_value=max_exibicao,
        value=min(25, max_exibicao),
        step=1 if max_exibicao < 10 else 5,
        key="folgas_top_distribuicao",
    )
    top = filtrado.sort_values(["Descansos", "Colaborador"], kind="stable").tail(quantidade)
    longo = top.melt(
        id_vars=["Colaborador"],
        value_vars=["F", "FC", "FF"],
        var_name="Tipo de descanso",
        value_name="Dias",
    )
    fig = px.bar(
        longo,
        x="Dias",
        y="Colaborador",
        color="Tipo de descanso",
        orientation="h",
        barmode="stack",
        color_discrete_map={"F": "#11613D", "FC": "#F59E0B", "FF": "#86EFAC"},
        category_orders={"Colaborador": top["Colaborador"].tolist()},
    )
    fig.update_layout(
        height=max(420, 28 * len(top)),
        margin={"l": 8, "r": 12, "t": 55, "b": 8},
        legend={"orientation": "h", "y": -0.18},
        title="Descansos por tipo (F, FC e FF)",
    )
    domingos_top = top.sort_values(["Domingos de folga", "Colaborador"], kind="stable")
    fig_domingos = px.bar(
        domingos_top,
        x="Domingos de folga",
        y="Colaborador",
        orientation="h",
        color_discrete_sequence=["#0B3B5B"],
        category_orders={"Colaborador": domingos_top["Colaborador"].tolist()},
    )
    fig_domingos.update_layout(
        height=max(420, 28 * len(top)),
        margin={"l": 8, "r": 12, "t": 55, "b": 8},
        title="Domingos de folga",
    )
    esquerda, direita = st.columns(2)
    esquerda.plotly_chart(fig, width="stretch")
    direita.plotly_chart(fig_domingos, width="stretch")
    st.dataframe(
        filtrado.sort_values(["Descansos", "Colaborador"], ascending=[False, True], kind="stable"),
        width="stretch",
        hide_index=True,
        height=min(600, max(200, 34 * (len(filtrado) + 1))),
    )


def render_admin_dashboard(records: list[dict[str, Any]], dates: list[date]) -> None:
    daily = _resumo_diario(records, dates)
    abas = st.tabs([
        "📊 Cobertura diária",
        "🗓️ Calendário operacional",
        "✅ Conformidade 5x2",
        "⚖️ Distribuição de folgas",
    ])
    with abas[0]:
        _render_cobertura(daily)
    with abas[1]:
        limite = int(st.session_state.get("folgas_admin_cobertura_minima", 80))
        _render_calendario_operacional(records, daily, dates, limite)
    with abas[2]:
        _render_conformidade(records, dates)
    with abas[3]:
        _render_distribuicao(records, dates)
