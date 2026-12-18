"""Registro e consolidação do histórico de acessos ao Portal TOTALE.

Os timestamps são persistidos em UTC e apresentados no fuso de São Paulo.
Nenhuma função deste módulo recebe ou retorna a coluna de senha dos usuários.
"""

from __future__ import annotations

from datetime import UTC, datetime
from typing import Any
from zoneinfo import ZoneInfo

import pandas as pd

from utils._config import HEADERS_ACCESS_LOG, normalizar_identificador_usuario

FUSO_PORTAL = ZoneInfo("America/Sao_Paulo")
COLUNAS_RESUMO_ACESSOS = [
    "Técnico",
    "Login RE",
    "User",
    "Perfil",
    "Status",
    "Total de acessos",
    "Primeiro acesso (BRT)",
    "Último acesso (BRT)",
]


def _texto(valor: Any) -> str:
    """Converte valores da planilha em texto sem propagar ``NaN``/``pd.NA``."""
    if valor is None:
        return ""
    try:
        if pd.isna(valor):
            return ""
    except (TypeError, ValueError):
        pass
    return str(valor).strip()


def criar_registro_acesso(
    user_info: dict[str, Any], agora: datetime | None = None
) -> dict[str, str]:
    """Monta uma linha de login com os dados públicos da sessão autenticada."""
    momento = agora or datetime.now(UTC)
    if momento.tzinfo is None:
        raise ValueError("O horário do acesso deve incluir o fuso horário.")

    return {
        "Data/Hora UTC": momento.astimezone(UTC).isoformat(timespec="seconds"),
        "Técnico": _texto(user_info.get("tecnico")),
        "Login RE": normalizar_identificador_usuario(user_info.get("login_re")),
        "User": normalizar_identificador_usuario(user_info.get("user")),
        "Login TOA": normalizar_identificador_usuario(user_info.get("login")),
        "Perfil": _texto(user_info.get("perfil")).upper(),
        "Evento": "LOGIN",
    }


def _formatar_data(valor: Any) -> str:
    if valor is None or pd.isna(valor):
        return "—"
    data = pd.Timestamp(valor)
    if data.tzinfo is None:
        data = data.tz_localize("UTC")
    return data.tz_convert(FUSO_PORTAL).strftime("%d/%m/%Y %H:%M:%S")


def _somente_logins(acessos: pd.DataFrame) -> pd.DataFrame:
    """Mantém logins e linhas legadas sem evento, excluindo outros eventos."""
    eventos = acessos["Evento"].map(_texto).str.upper()
    return acessos[eventos.isin(["", "LOGIN"])].copy()


def preparar_historico(acessos: pd.DataFrame) -> pd.DataFrame:
    """Ordena os logins do mais recente ao mais antigo e converte o horário."""
    historico = acessos.reindex(columns=HEADERS_ACCESS_LOG, fill_value="").copy()
    historico = _somente_logins(historico)
    datas_utc = pd.to_datetime(historico["Data/Hora UTC"], errors="coerce", utc=True)
    historico["_ordem"] = datas_utc
    historico = historico.sort_values(
        "_ordem", ascending=False, na_position="last", kind="stable"
    )

    datas_locais = datas_utc.dt.tz_convert(FUSO_PORTAL).dt.strftime("%d/%m/%Y %H:%M:%S")
    historico["Data/Hora (BRT)"] = datas_locais.fillna(
        historico["Data/Hora UTC"].map(_texto)
    )
    colunas = ["Data/Hora (BRT)"] + [
        coluna for coluna in HEADERS_ACCESS_LOG if coluna != "Data/Hora UTC"
    ]
    return historico.reindex(columns=colunas).fillna("")


def resumir_acessos_usuarios(
    usuarios: pd.DataFrame, acessos: pd.DataFrame
) -> pd.DataFrame:
    """Cruza os cadastros atuais com os logins, incluindo quem nunca acessou.

    A associação aceita Login RE **ou** User. Assim, o histórico continua
    reconhecível quando um dos identificadores está vazio ou foi atualizado.
    """
    cadastros = usuarios.reindex(
        columns=["Técnico", "Login RE", "User", "Perfil"], fill_value=""
    )
    logins = acessos.reindex(columns=HEADERS_ACCESS_LOG, fill_value="").copy()

    # Outros eventos futuros não devem inflar a contagem de entradas no portal.
    logins = _somente_logins(logins)
    logins["_data_utc"] = pd.to_datetime(
        logins["Data/Hora UTC"], errors="coerce", utc=True
    )
    logins["_login_re"] = logins["Login RE"].map(normalizar_identificador_usuario)
    logins["_user"] = logins["User"].map(normalizar_identificador_usuario)

    linhas: list[dict[str, Any]] = []
    for _, usuario in cadastros.iterrows():
        login_re = normalizar_identificador_usuario(usuario.get("Login RE"))
        user = normalizar_identificador_usuario(usuario.get("User"))
        mascara = pd.Series(False, index=logins.index)
        if login_re:
            mascara |= logins["_login_re"].eq(login_re)
        if user:
            mascara |= logins["_user"].eq(user)

        acessos_usuario = logins[mascara]
        datas = acessos_usuario["_data_utc"].dropna()
        linhas.append(
            {
                "Técnico": _texto(usuario.get("Técnico")),
                "Login RE": login_re,
                "User": user,
                "Perfil": _texto(usuario.get("Perfil")).upper(),
                "Status": (
                    "Já acessou" if not acessos_usuario.empty else "Nunca acessou"
                ),
                "Total de acessos": len(acessos_usuario),
                "Primeiro acesso (BRT)": (
                    _formatar_data(datas.min()) if not datas.empty else "—"
                ),
                "Último acesso (BRT)": (
                    _formatar_data(datas.max()) if not datas.empty else "—"
                ),
            }
        )

    return pd.DataFrame(linhas, columns=COLUNAS_RESUMO_ACESSOS)
