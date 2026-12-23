"""Períodos, atalhos e recortes de data compartilhados pelas páginas."""

from __future__ import annotations

import calendar
from dataclasses import dataclass
from datetime import date, timedelta
from typing import Any

import pandas as pd

PERSONALIZADO = "Personalizado"
TODOS = "Todos"
HOJE = "Hoje"
ULTIMOS_7_DIAS = "Últimos 7 dias"
ULTIMOS_30_DIAS = "Últimos 30 dias"
MES_ATUAL = "Mês atual"
MES_ANTERIOR = "Mês anterior"


@dataclass(frozen=True)
class Periodo:
    inicio: date
    fim: date
    atalho: str = PERSONALIZADO

    def __post_init__(self) -> None:
        if self.inicio > self.fim:
            raise ValueError("A data inicial não pode ser posterior à data final.")

    @property
    def dias_inclusivos(self) -> int:
        return (self.fim - self.inicio).days + 1


def converter_data(series: pd.Series) -> pd.Series:
    """Converte ISO ou datas brasileiros, com fallback para formatos ambíguos."""
    if pd.api.types.is_datetime64_any_dtype(series):
        return series
    texto = series.astype(str).str.strip()
    validos = texto[~texto.str.lower().isin(["", "nan", "nat", "none", "<na>"])]
    if validos.empty:
        return pd.to_datetime(series, errors="coerce")
    if validos.str.match(r"^\d{4}-\d{1,2}-\d{1,2}").mean() > 0.6:
        return pd.to_datetime(texto, errors="coerce")

    partes = validos.str.extract(r"^(\d{1,2})[/\-.](\d{1,2})[/\-.](\d{2,4})$")
    if partes.empty or partes[0].isna().all():
        return pd.to_datetime(texto, errors="coerce", dayfirst=True)
    primeira = pd.to_numeric(partes[0], errors="coerce")
    segunda = pd.to_numeric(partes[1], errors="coerce")
    if (primeira > 12).any():
        return pd.to_datetime(texto, errors="coerce", dayfirst=True)
    if (segunda > 12).any():
        return pd.to_datetime(texto, errors="coerce", dayfirst=False)
    return pd.to_datetime(texto, errors="coerce", dayfirst=True)


def ultimas_competencias(
    datas: pd.Series, quantidade: int | None = 3
) -> list[pd.Period]:
    """Competências (mês/ano) mais recentes presentes em ``datas``, em ordem.

    A janela de "últimos 3 meses" deve acompanhar as bases efetivamente
    carregadas, e não o calendário: se a competência mais recente da fonte é
    novembro e hoje é dezembro, ancorar em ``today`` descartaria outubro e
    novembro mostraria só dois meses. Datas inválidas são ignoradas.
    ``quantidade=None`` devolve todas as competências encontradas.
    """
    if datas is None or len(datas) == 0:
        return []
    validas = converter_data(pd.Series(datas)).dropna()
    if validas.empty:
        return []
    encontradas = sorted(set(validas.dt.to_period("M")))
    if quantidade is None:
        return encontradas
    if quantidade <= 0:
        return []
    return encontradas[-quantidade:]


def limites_periodo(
    df: pd.DataFrame, coluna_data: str | None
) -> tuple[date, date] | None:
    if df is None or df.empty or not coluna_data or coluna_data not in df.columns:
        return None
    datas = converter_data(df[coluna_data]).dropna()
    if datas.empty:
        return None
    return datas.min().date(), datas.max().date()


def filtrar_periodo(
    df: pd.DataFrame,
    coluna_data: str | None,
    inicio: date,
    fim: date,
) -> pd.DataFrame:
    """Filtra datas válidas; nunca devolve uma base sem data como se filtrada."""
    periodo = Periodo(inicio, fim)
    if df is None or df.empty:
        return pd.DataFrame() if df is None else df.copy()
    if not coluna_data or coluna_data not in df.columns:
        raise ValueError("Coluna de data não encontrada para aplicar o período.")
    datas = converter_data(df[coluna_data])
    inicio_ts = pd.Timestamp(periodo.inicio)
    fim_ts = pd.Timestamp(periodo.fim) + pd.Timedelta(days=1)
    mascara = datas.notna() & (datas >= inicio_ts) & (datas < fim_ts)
    return df.loc[mascara].copy()


def _limitar(inicio: date, fim: date, minimo: date, maximo: date) -> tuple[date, date]:
    inicio_limitado = max(minimo, min(inicio, maximo))
    fim_limitado = max(minimo, min(fim, maximo))
    return inicio_limitado, fim_limitado


def calcular_atalho(
    atalho: str,
    minimo: date,
    maximo: date,
    *,
    referencia: date | None = None,
) -> Periodo:
    """Calcula um atalho e limita o resultado aos dados disponíveis."""
    if minimo > maximo:
        raise ValueError("Os limites do período são inválidos.")
    ref = referencia or maximo
    if atalho in {PERSONALIZADO, TODOS}:
        return Periodo(minimo, maximo, atalho)
    if atalho == HOJE:
        inicio, fim = ref, ref
    elif atalho == ULTIMOS_7_DIAS:
        inicio, fim = ref - timedelta(days=6), ref
    elif atalho == ULTIMOS_30_DIAS:
        inicio, fim = ref - timedelta(days=29), ref
    elif atalho == MES_ATUAL:
        inicio, fim = ref.replace(day=1), ref
    elif atalho == MES_ANTERIOR:
        fim = ref.replace(day=1) - timedelta(days=1)
        inicio = fim.replace(day=1)
    else:
        raise ValueError(f"Atalho de período desconhecido: {atalho}")

    if fim < minimo or inicio > maximo:
        raise ValueError(f"O atalho {atalho!r} está fora dos dados disponíveis.")
    inicio_limitado, fim_limitado = _limitar(inicio, fim, minimo, maximo)
    return Periodo(inicio_limitado, fim_limitado, atalho)


def _mes_anterior(valor: date) -> date:
    ano = valor.year - (1 if valor.month == 1 else 0)
    mes = 12 if valor.month == 1 else valor.month - 1
    dia = min(valor.day, calendar.monthrange(ano, mes)[1])
    return date(ano, mes, dia)


def periodo_anterior_equivalente(inicio: date, fim: date) -> Periodo:
    """Mantém a quantidade de dias inclusivos ao deslocar o fim por um mês."""
    periodo = Periodo(inicio, fim, MES_ANTERIOR)
    fim_anterior = _mes_anterior(periodo.fim)
    inicio_anterior = fim_anterior - timedelta(days=periodo.dias_inclusivos - 1)
    return Periodo(inicio_anterior, fim_anterior, MES_ANTERIOR)


def filtrar_mes_anterior_equivalente(
    df: pd.DataFrame,
    coluna_data: str | None,
    periodo_atual: Periodo,
) -> tuple[pd.DataFrame, Periodo | None]:
    """Aplica o período equivalente limitado à cobertura da base anterior."""
    if df is None or df.empty:
        return pd.DataFrame() if df is None else df.copy(), None
    candidato = periodo_anterior_equivalente(periodo_atual.inicio, periodo_atual.fim)
    limites = limites_periodo(df, coluna_data)
    if limites is None:
        return df.iloc[0:0].copy(), None
    minimo, maximo = limites
    inicio = max(candidato.inicio, minimo)
    fim = min(candidato.fim, maximo)
    if inicio > fim:
        return df.iloc[0:0].copy(), None
    periodo_efetivo = Periodo(inicio, fim, MES_ANTERIOR)
    return filtrar_periodo(df, coluna_data, inicio, fim), periodo_efetivo


def data_para_query(valor: date) -> str:
    return valor.isoformat()


def data_da_query(valor: Any, padrao: date) -> date:
    try:
        return date.fromisoformat(str(valor))
    except (TypeError, ValueError):
        return padrao


def formatar_periodo(periodo: Periodo) -> str:
    return f"{periodo.inicio.strftime('%d/%m/%Y')} a {periodo.fim.strftime('%d/%m/%Y')}"
