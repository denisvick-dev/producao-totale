"""Cálculos puros da visão de Produção, testáveis sem executar o Streamlit."""

from __future__ import annotations

import logging

import numpy as np
import pandas as pd

from utils._periods import Periodo

logger = logging.getLogger(__name__)


def calcular_cenarios_metas(
    serie_diaria: pd.Series,
    pontos_atuais: float,
    dias_restantes: int,
    periodo: Periodo | None = None,
) -> dict[str, float]:
    """Calcula as taxas atuais sem completar com zeros datas fora do filtro.

    ``pontos_atuais`` e ``dias_restantes`` permanecem na assinatura por
    compatibilidade; a projeção é feita por ``projetar_por_cenario`` na página.
    """
    del pontos_atuais, dias_restantes
    if serie_diaria is None or serie_diaria.empty:
        return {"provavel": 0.0, "conservador": 0.0, "otimista": 0.0}

    serie = pd.Series(serie_diaria, dtype=float).dropna()
    serie.index = pd.to_datetime(serie.index)
    serie = serie.sort_index()
    if serie.empty:
        return {"provavel": 0.0, "conservador": 0.0, "otimista": 0.0}

    if periodo is not None:
        serie = serie.reindex(
            pd.date_range(periodo.inicio, periodo.fim, freq="D"), fill_value=0.0
        )
        limite_inferior = pd.Timestamp(periodo.inicio)
        fim = pd.Timestamp(periodo.fim)
    else:
        limite_inferior = None
        fim = serie.index.max().normalize()

    com_producao = serie[serie > 0]
    provavel = float(com_producao.mean()) if not com_producao.empty else 0.0

    inicio_14 = fim - pd.Timedelta(days=13)
    if limite_inferior is not None:
        inicio_14 = max(inicio_14, limite_inferior)
    janela_14 = serie.loc[(serie.index >= inicio_14) & (serie.index <= fim)]
    janela_14 = janela_14.reindex(
        pd.date_range(inicio_14, fim, freq="D"), fill_value=0.0
    )
    conservador = float(janela_14.median()) if not janela_14.empty else 0.0

    inicio_28 = fim - pd.Timedelta(days=27)
    if limite_inferior is not None:
        inicio_28 = max(inicio_28, limite_inferior)
    janela_28 = serie.loc[(serie.index >= inicio_28) & (serie.index <= fim)]
    janela_28 = janela_28.reindex(
        pd.date_range(inicio_28, fim, freq="D"), fill_value=0.0
    )
    if len(janela_28) >= 7:
        melhor_semana = float(janela_28.rolling(7).sum().max())
    else:
        # Mantém o divisor histórico de 7 mesmo em um filtro mais curto.
        melhor_semana = float(janela_28.sum())
    otimista = melhor_semana / 7.0

    return {
        "provavel": provavel,
        "conservador": conservador,
        "otimista": otimista,
    }


def calcular_contexto_geral(
    df_global: pd.DataFrame,
    col_pontos: str,
    col_tec: str | None,
    identidade: str | None,
) -> tuple[float, int, int | None]:
    """Soma e ranking da operação sobre a base já filtrada recebida."""
    pontos_globais = float(df_global[col_pontos].sum())
    if not col_tec or col_tec not in df_global.columns or not identidade:
        return pontos_globais, 0, None
    try:
        serie_tec = df_global[col_tec].astype(str).str.strip().str.upper()
        ranking = (
            df_global.assign(__tec=serie_tec)
            .groupby("__tec")[col_pontos]
            .sum()
            .sort_values(ascending=False)
        )
        total_tecnicos = len(ranking)
        ident = identidade.strip().upper()
        posicao: int | None = None
        if ident in ranking.index:
            loc = ranking.index.get_loc(ident)
            if isinstance(loc, (int, np.integer)):
                posicao = int(loc) + 1
        return pontos_globais, total_tecnicos, posicao
    except Exception:
        # O contexto auxiliar não deve indisponibilizar o restante da página.
        logger.exception("Falha ao calcular o ranking contextual da operação.")
        return pontos_globais, 0, None
