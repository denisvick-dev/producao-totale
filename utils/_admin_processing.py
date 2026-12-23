"""Regras de processamento e isolamento de fontes do painel Admin.

Este módulo não depende do Streamlit: as regras podem ser testadas e reutilizadas
sem executar a página. Falhas de uma fonte são registradas e convertidas em um
resultado vazio para que as demais fontes continuem disponíveis.
"""

from __future__ import annotations

import logging
from collections.abc import Callable
from dataclasses import dataclass
from typing import ClassVar, Generic, TypeVar

import numpy as np
import pandas as pd

from utils._periods import converter_data, ultimas_competencias

logger = logging.getLogger(__name__)
T = TypeVar("T")


def buscar_coluna(df: pd.DataFrame, palavras_chave: list[str]) -> str | None:
    cols_upper = {str(c).upper().strip(): str(c) for c in df.columns}
    for palavra in palavras_chave:
        key = palavra.upper().strip()
        if key in cols_upper:
            return cols_upper[key]
    for palavra in palavras_chave:
        key = palavra.upper().strip()
        for col_up, col_real in cols_upper.items():
            if key in col_up:
                return col_real
    return None


def normalizar_pontos(series: pd.Series) -> pd.Series:
    if series is None or series.empty:
        return pd.Series(dtype=float)
    if pd.api.types.is_numeric_dtype(series):
        return series.fillna(0.0).astype(float)
    s = series.astype(str).str.strip().str.replace(r"[^\d.,\-]", "", regex=True)
    has_dot_and_comma = s.str.contains(r"\.") & s.str.contains(",")
    has_only_comma = s.str.contains(",") & ~s.str.contains(r"\.")
    s = s.where(
        ~has_dot_and_comma,
        s.str.replace(".", "", regex=False).str.replace(",", ".", regex=False),
    )
    s = s.where(~has_only_comma, s.str.replace(",", ".", regex=False))
    return pd.to_numeric(s, errors="coerce").fillna(0.0).astype(float)


@dataclass(frozen=True)
class ResultadoFonte:
    """Resultado de uma fonte; ``erro`` é seguro para exibição na interface."""

    nome: str
    dados: pd.DataFrame
    erro: str | None = None

    @property
    def disponivel(self) -> bool:
        return self.erro is None and not self.dados.empty


def carregar_fonte_segura(
    nome: str, operacao: Callable[[], pd.DataFrame]
) -> ResultadoFonte:
    """Executa carga/processamento sem propagar a falha para as outras fontes."""
    try:
        dados = operacao()
        if dados is None:
            return ResultadoFonte(nome, pd.DataFrame(), "A fonte não retornou dados.")
        if not isinstance(dados, pd.DataFrame):
            logger.error(
                "Fonte %s retornou tipo inválido: %s", nome, type(dados).__name__
            )
            return ResultadoFonte(
                nome, pd.DataFrame(), "A fonte retornou um formato inválido."
            )
        if dados.empty:
            return ResultadoFonte(nome, dados, "A fonte está vazia ou indisponível.")
        return ResultadoFonte(nome, dados)
    except Exception:
        logger.exception("Falha ao carregar ou processar a fonte %s.", nome)
        return ResultadoFonte(
            nome,
            pd.DataFrame(),
            "Não foi possível carregar ou processar esta fonte. Verifique a conexão e o compartilhamento.",
        )


class Configuracoes:
    VAZIOS: ClassVar[set[str]] = {"", "NAN", "NAT", "NONE", "NULL", "-", "N/A"}


class ProcessadorDeDados:
    @staticmethod
    def _normalizar(serie: pd.Series) -> pd.Series:
        s = serie.fillna("").astype(str).str.strip().str.upper()
        return s.where(~s.isin(Configuracoes.VAZIOS), "")

    @staticmethod
    def tratar_planos(df: pd.DataFrame) -> pd.DataFrame:
        if not {"PLANO TV", "PLANO INTERNET"}.issubset(df.columns):
            df["QTDE_CONSULTIVO"] = 0
            df["TIPO SERVIÇO"] = "Sem Tipo"
            return df

        internet_bruta = df["PLANO INTERNET"].astype(str).str.strip()
        partes = internet_bruta.str.split(".", n=1, expand=True)
        internet_limpa = ProcessadorDeDados._normalizar(partes[0])
        tv_embutida = (
            ProcessadorDeDados._normalizar(partes[1])
            if partes.shape[1] > 1
            else pd.Series("", index=df.index, dtype=str)
        )
        tv_original = ProcessadorDeDados._normalizar(df["PLANO TV"]).replace(
            "SERVIÇOS AVANÇADOS", "CLARO TV+ BOX"
        )
        tv_final = pd.Series(
            np.where(tv_original != "", tv_original, tv_embutida),
            index=df.index,
            dtype=str,
        )
        tem_tv = tv_final != ""
        tem_net = internet_limpa != ""
        df["QTDE_CONSULTIVO"] = tem_tv.astype(int) + tem_net.astype(int)
        cond = [tem_tv & tem_net, tem_tv & ~tem_net, ~tem_tv & tem_net]
        opts = [tv_final + " & " + internet_limpa, tv_final, internet_limpa]
        df["TIPO SERVIÇO"] = np.select(cond, opts, default="Sem Tipo")
        df["PLANO TV"] = tv_final
        df["PLANO INTERNET"] = internet_limpa
        return df

    @staticmethod
    def processar_quantidades(cons: pd.DataFrame) -> pd.DataFrame:
        col_obs = buscar_coluna(
            cons, ["OBSERVACAO", "OBSERVAÇÃO", "OBS", "OBSERVACOES", "OBSERVAÇÕES"]
        )
        if col_obs and col_obs in cons.columns:
            cons["LISTA_PRODUTOS"] = (
                cons[col_obs].fillna("").astype(str).str.findall(r"\b\d{9,12}\b")
            )
            cons["QTDE_PRODUTOS"] = cons["LISTA_PRODUTOS"].str.len()
        else:
            cons["LISTA_PRODUTOS"] = [[] for _ in range(len(cons))]
            cons["QTDE_PRODUTOS"] = 0

        tipo_servico = (
            cons.get("TIPO SERVIÇO", pd.Series("", index=cons.index))
            .fillna("")
            .astype(str)
        )
        qtde_prod = cons["QTDE_PRODUTOS"].fillna(0).astype(int)
        is_combinado = tipo_servico.str.contains("&", case=False, regex=False)
        tem_tv = tipo_servico.str.contains("TV", case=False, regex=False)
        tem_virtua = tipo_servico.str.contains(r"MEGA|GIGA", case=False, regex=True)

        cons["QTDE_TV"] = np.where(
            is_combinado, tem_tv.astype(int), tem_tv.astype(int) * qtde_prod
        )
        cons["QTDE_VIRTUA"] = np.where(
            is_combinado, tem_virtua.astype(int), tem_virtua.astype(int) * qtde_prod
        )
        cons["QTDE_MESH"] = (qtde_prod - cons["QTDE_TV"] - cons["QTDE_VIRTUA"]).clip(
            lower=0
        )
        return cons

    @staticmethod
    def processar_completo(df: pd.DataFrame) -> pd.DataFrame:
        if df is None or df.empty:
            return df
        df_out = df.copy()
        df_out = ProcessadorDeDados.tratar_planos(df_out)
        df_out = ProcessadorDeDados.processar_quantidades(df_out)
        return df_out


class ProcessamentoAdmin:
    @staticmethod
    def construir_ranking(
        df: pd.DataFrame,
        col_tec: str,
        col_pontos: str,
        dias_brutos: int,
        dias_seguros: int,
        dias_passados: int,
        col_equipe: str | None = None,
        col_supervisor: str | None = None,
        col_origem: str | None = None,
    ) -> pd.DataFrame:
        group_cols = [col_tec]
        if col_equipe and col_equipe in df.columns and col_equipe not in group_cols:
            group_cols.append(col_equipe)
        if (
            col_supervisor
            and col_supervisor in df.columns
            and col_supervisor not in group_cols
        ):
            group_cols.append(col_supervisor)

        base = (
            df.groupby(group_cols, dropna=False)[col_pontos]
            .sum()
            .reset_index()
            .rename(columns={col_pontos: "Total Pontos"})
            .sort_values("Total Pontos", ascending=False)
            .reset_index(drop=True)
        )
        base.insert(0, "Posição", range(1, len(base) + 1))

        if col_origem and col_origem in df.columns:
            is_prod = (
                df[col_origem].astype(str).str.upper().str.contains("PROD", na=False)
            )
            os_count = df[is_prod].groupby(col_tec).size().reset_index(name="Qtd O.S.")
        else:
            os_count = df.groupby(col_tec).size().reset_index(name="Qtd O.S.")

        base = base.merge(os_count, on=col_tec, how="left").fillna({"Qtd O.S.": 0})

        if "Dias Trab Tecnico" in df.columns:
            dias_trab = (
                df.groupby(col_tec)["Dias Trab Tecnico"]
                .max()
                .fillna(dias_passados)
                .astype(int)
            )
        else:
            dias_trab = pd.Series(dias_passados, index=df[col_tec].unique())
        dias_trab = dias_trab.replace(0, 1)
        base["Dias Trab"] = (
            base[col_tec].map(dias_trab).fillna(dias_passados).astype(int)
        )
        base["Média/Dia"] = base["Total Pontos"] / base["Dias Trab"]
        base["Média/O.S."] = base["Total Pontos"] / base["Qtd O.S."].replace(0, 1)
        base["Projeção"] = base["Total Pontos"] + (base["Média/Dia"] * dias_brutos)
        return base

    @staticmethod
    def resumo_equipes(
        df_ranking: pd.DataFrame, col_equipe: str
    ) -> pd.DataFrame | None:
        if col_equipe not in df_ranking.columns:
            return None
        return (
            df_ranking.groupby(col_equipe)
            .agg(
                Técnicos=("Posição", "count"),
                **{
                    "Total Pontos": ("Total Pontos", "sum"),
                    "Média Pontos": ("Total Pontos", "mean"),
                    "Projeção Média": ("Projeção", "mean"),
                    "Qtd O.S. Total": ("Qtd O.S.", "sum"),
                },
            )
            .sort_values("Total Pontos", ascending=False)
            .reset_index()
        )


@dataclass(frozen=True)
class ConsultivoPreparado:
    """Base e metadados de colunas usados pela visão de Consultivos."""

    dados: pd.DataFrame
    colunas: dict[str, str | None]


@dataclass(frozen=True)
class ResultadoProcessamento(Generic[T]):
    """Resultado genérico de uma transformação isolada."""

    nome: str
    valor: T
    erro: str | None = None


def processar_fonte_segura(
    nome: str, operacao: Callable[[], T], valor_vazio: T
) -> ResultadoProcessamento[T]:
    """Isola falhas de transformação, não somente falhas de download."""
    try:
        return ResultadoProcessamento(nome, operacao())
    except Exception:
        logger.exception("Falha ao processar a fonte %s.", nome)
        return ResultadoProcessamento(
            nome,
            valor_vazio,
            "Não foi possível processar esta fonte. Os demais dados continuam disponíveis.",
        )


def preparar_consultivo(df: pd.DataFrame) -> ConsultivoPreparado:
    """Aplica as regras atuais de Consultivos sem depender da página Admin."""
    colunas: dict[str, str | None] = {
        "data": None,
        "tec": None,
        "nome": None,
        "produto": None,
        "qtd": None,
        "valor": None,
        "supervisor": None,
        "status": None,
        "base": None,
        "projeto": None,
    }
    if df is None or df.empty:
        return ConsultivoPreparado(pd.DataFrame(), colunas)

    preparado = df.copy()
    colunas["tec"] = buscar_coluna(
        preparado,
        [
            "LOGIN NETSALES",
            "LOGIN_NETSALES",
            "NETSALES",
            "LOGIN",
            "USUARIO",
            "MATRICULA",
        ],
    )
    if not colunas["tec"]:
        colunas["tec"] = buscar_coluna(
            preparado, ["TÉCNICO", "TECNICO", "VENDEDOR", "COLABORADOR", "NOME"]
        )
    colunas["nome"] = buscar_coluna(
        preparado,
        [
            "NOME TÉCNICO",
            "NOME_TECNICO",
            "NOME TECNICO",
            "TÉCNICO",
            "TECNICO",
            "NOME COLABORADOR",
            "COLABORADOR",
            "NOME VENDEDOR",
            "VENDEDOR",
            "NOME",
        ],
    )
    if colunas["nome"] and colunas["nome"] == colunas["tec"]:
        colunas["nome"] = None
    colunas["data"] = buscar_coluna(
        preparado,
        [
            "DATA",
            "DATA VENDA",
            "DATA_VENDA",
            "DATA CONSULTIVO",
            "DATA_CONSULTIVO",
            "DT",
        ],
    )
    colunas["produto"] = buscar_coluna(
        preparado,
        ["PRODUTO", "PRODUTOS", "ITEM", "SERVIÇO", "SERVICO", "OFERTA", "SKU"],
    )
    colunas["qtd"] = buscar_coluna(preparado, ["QUANTIDADE", "QTD", "QTDE", "QUANT"])
    colunas["valor"] = buscar_coluna(
        preparado, ["VALOR", "VLR", "PREÇO", "PRECO", "RECEITA", "TICKET", "TOTAL"]
    )
    colunas["supervisor"] = buscar_coluna(
        preparado, ["SUPERVISOR", "GESTOR", "COORDENADOR"]
    )
    colunas["status"] = buscar_coluna(
        preparado, ["STATUS", "SITUAÇÃO", "SITUACAO", "RESULTADO"]
    )
    colunas["base"] = buscar_coluna(preparado, ["BASE"])
    colunas["projeto"] = buscar_coluna(preparado, ["PROJETO", "CAMPANHA", "OPERAÇÃO"])

    if colunas["data"]:
        preparado[colunas["data"]] = converter_data(preparado[colunas["data"]]).dt.date
    if colunas["tec"]:
        preparado[colunas["tec"]] = preparado[colunas["tec"]].astype(str).str.strip()
    if colunas["nome"]:
        preparado[colunas["nome"]] = (
            preparado[colunas["nome"]].astype(str).str.strip().str.title()
        )
    if colunas["produto"]:
        preparado[colunas["produto"]] = (
            preparado[colunas["produto"]].astype(str).str.strip().str.upper()
        )
    if colunas["supervisor"]:
        preparado[colunas["supervisor"]] = (
            preparado[colunas["supervisor"]].astype(str).str.strip()
        )
    if colunas["status"]:
        preparado[colunas["status"]] = (
            preparado[colunas["status"]].astype(str).str.strip().str.upper()
        )
    if colunas["qtd"]:
        preparado[colunas["qtd"]] = normalizar_pontos(preparado[colunas["qtd"]])
    if colunas["valor"]:
        preparado[colunas["valor"]] = normalizar_pontos(preparado[colunas["valor"]])
    if colunas["base"]:
        preparado[colunas["base"]] = (
            preparado[colunas["base"]].astype(str).str.strip().str.upper()
        )
    if colunas["projeto"]:
        preparado[colunas["projeto"]] = (
            preparado[colunas["projeto"]].astype(str).str.strip().str.upper()
        )

    preparado = ProcessadorDeDados.processar_completo(preparado)
    return ConsultivoPreparado(preparado, colunas)


def janela_ultimas_3_competencias(
    fontes: list[pd.DataFrame],
) -> tuple[pd.Timestamp, pd.Timestamp]:
    """Janela das 3 competências mais recentes presentes nas fontes.

    As competências são as encontradas nas bases carregadas (atual, mês
    anterior e dois meses atrás), e não as últimas 3 do calendário: com a
    base mais recente defasada, ancorar em hoje descartaria a competência
    mais antiga carregada. Sem nenhuma data válida, volta-se à janela dos
    últimos 3 meses do calendário como fallback.
    """
    encontrados: set[pd.Period] = set()
    for fonte in fontes or []:
        if fonte is None or fonte.empty:
            continue
        col_data = buscar_coluna(
            fonte,
            ["DATA", "DATA AGENDAMENTO", "DATA CONCLUSÃO", "DATA_EXECUCAO", "DATE"],
        )
        if not col_data:
            continue
        encontrados.update(
            ultimas_competencias(converter_data(fonte[col_data]), None)
        )
    if not encontrados:
        hoje = pd.Timestamp.today().normalize()
        return (hoje.to_period("M") - 2).start_time.normalize(), hoje
    competencias = sorted(encontrados)[-3:]
    # Sem normalize() no fim: ele cortaria registros do último dia da janela.
    return (
        competencias[0].start_time.normalize(),
        competencias[-1].end_time,
    )


def montar_historico_admin(
    fontes: list[pd.DataFrame], inicio: pd.Timestamp, fim: pd.Timestamp
) -> pd.DataFrame:
    """Monta o histórico rolling sem misturar seus recortes com o filtro global."""
    partes: list[pd.DataFrame] = []
    for fonte in fontes:
        if fonte is None or fonte.empty:
            continue
        col_tec = buscar_coluna(
            fonte,
            [
                "LOGIN NETSALES",
                "NOME EQUIPE",
                "NOME TÉCNICO",
                "TECNICO",
                "TÉCNICO",
                "NOME",
                "COLABORADOR",
                "LOGIN",
                "USER",
            ],
        )
        col_data = buscar_coluna(
            fonte,
            ["DATA", "DATA AGENDAMENTO", "DATA CONCLUSÃO", "DATA_EXECUCAO", "DATE"],
        )
        col_pontos = buscar_coluna(
            fonte, ["PONTOS", "PONTO", "PTS", "PONTUACAO", "PREVIA"]
        )
        col_equipe = buscar_coluna(
            fonte, ["EQUIPE", "NOME EQUIPE", "NOME_EQUIPE", "EQUIPE TÉCNICA"]
        )
        if not col_tec or not col_data or not col_pontos:
            continue
        parte = pd.DataFrame(
            {
                "Técnico": fonte[col_tec].astype(str).str.strip(),
                "Data": pd.to_datetime(
                    converter_data(fonte[col_data]), errors="coerce"
                ),
                "Pontos": normalizar_pontos(fonte[col_pontos]),
                "Equipe": fonte[col_equipe].astype(str).str.strip()
                if col_equipe
                else "Sem equipe",
            }
        ).dropna(subset=["Data"])
        parte = parte[parte["Data"].between(inicio, fim)]
        if not parte.empty:
            partes.append(parte)
    return (
        pd.concat(partes, ignore_index=True)
        if partes
        else pd.DataFrame(columns=["Técnico", "Data", "Pontos", "Equipe"])
    )


@dataclass(frozen=True)
class ProducaoPreparada:
    """Base operacional e os nomes das colunas reconhecida"""

    dados: pd.DataFrame
    colunas: dict[str, str | None]


def preparar_producao_admin(df: pd.DataFrame) -> ProducaoPreparada:
    """Normaliza Produção sem alterar as fórmulas posteriores do painel."""
    colunas: dict[str, str | None] = {
        "tec": buscar_coluna(
            df,
            [
                "LOGIN NETSALES",
                "LOGIN_NETSALES",
                "NETSALES",
                "NOME EQUIPE",
                "NOME_EQUIPE",
                "NOME TÉCNICO",
                "NOME_TECNICO",
                "TECNICO",
                "TÉCNICO",
                "NOME",
                "COLABORADOR",
                "VENDEDOR",
                "LOGIN",
                "USUARIO",
                "USER",
                "MATRICULA",
            ],
        ),
        "pontos": buscar_coluna(df, ["PONTOS", "PONTO", "PTS", "PONTUACAO", "PREVIA"]),
        "data": buscar_coluna(
            df, ["DATA", "DATA AGENDAMENTO", "DATA CONCLUSÃO", "DATA_EXECUCAO", "DATE"]
        ),
        "equipe": buscar_coluna(
            df, ["EQUIPE", "NOME EQUIPE", "NOME_EQUIPE", "EQUIPE TÉCNICA"]
        ),
        "supervisor": buscar_coluna(df, ["SUPERVISOR", "SUPERVISOR EQUIPE", "GESTOR"]),
        "origem": buscar_coluna(df, ["ORIGEM", "TIPO", "SISTEMA", "FONTE", "TIPO_OS"]),
        "projeto": buscar_coluna(df, ["PROJETO", "CAMPANHA", "OPERAÇÃO"]),
    }
    preparado = df.copy()
    for chave in ("tec", "equipe", "supervisor", "projeto", "origem"):
        coluna = colunas[chave]
        if coluna and coluna in preparado.columns:
            preparado[coluna] = preparado[coluna].astype(str).str.strip()
    if colunas["pontos"] and colunas["pontos"] in preparado.columns:
        preparado[colunas["pontos"]] = normalizar_pontos(preparado[colunas["pontos"]])
    if colunas["data"] and colunas["data"] in preparado.columns:
        preparado[colunas["data"]] = converter_data(preparado[colunas["data"]]).dt.date
    return ProducaoPreparada(preparado, colunas)
