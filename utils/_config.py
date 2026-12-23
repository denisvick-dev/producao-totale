# utils/_config.py
from typing import Any

import streamlit as st

USERS_SPREADSHEET_ID: str = "1MolnI0nY4SHWsuqqpa0QTKJ9Phuq1RH5YB2caWKuyVE"
PRODUCAO_SPREADSHEET_ID: str = "11Dp9WdZYUrT_LBvfo07Mi8muKXZykU7v"
PRODUCAO_MES_ANTERIOR_SPREADSHEET_ID: str = "1bW7MIzITKAztuJw7IdRpLL0JvatGNXAS"
# Competência anterior = novembro/2026 ("Produção Novembro 26.xlsx").
# Arquivo histórico de outubro/2026 para completar a janela atual de 3 meses.
# O Secret producao_dois_meses_atras_spreadsheet_id permite atualizar a competência.
PRODUCAO_DOIS_MESES_ATRAS_SPREADSHEET_ID: str = "1vGWZaUL9AHLKHSr5gD0yoOx4dqYaAyHf"
ATIVOS_SPREADSHEET_ID: str = "1LQKDcLshC6XSXLBVWaEYSpxrro6uydyU9pwDLc38pEg"
CONSULTIVO_SPREADSHEET_ID: str = "1YOWJ0HuGcEP2vJaZwl2kcgrtNgsoMBDs"
FOLGAS_SPREADSHEET_ID: str = "1M4PURv2GlzpZkDu3_gfmIsU7hXxlzUwdgA3b91assiM"

# Planilha (Excel/Google Sheets) com as abas operacionais de indicadores:
# Geoloc_Os, OS_Digital, Aderencia_Ura, Nr35, Tec1 e Baixa_Pda.
# Informe o ID aqui ou, preferencialmente, nos Secrets do Streamlit com a
# chave "indicadores_spreadsheet_id".
INDICADORES_SPREADSHEET_ID: str = "1k6NrvdZzdSV_sGOQkMKIssEhh7p7wyO0"

USERS_WORKSHEET_NAME: str = "LOGINS"  # Aba de acesso da planilha de usuários
ACCESS_LOG_WORKSHEET_NAME: str = "ACESSOS"
WORKSHEET_NAME: int = 0  # Primeira aba usada como padrão nas demais planilhas

HEADERS_USERS = [
    "Técnico",
    "Login TOA",
    "Login RE",
    "User",
    "Pass",
    "Perfil",
]

# Somente dados de identificação e auditoria: senhas nunca entram neste log.
HEADERS_ACCESS_LOG = [
    "Data/Hora UTC",
    "Técnico",
    "Login RE",
    "User",
    "Login TOA",
    "Perfil",
    "Evento",
]


def normalizar_identificador_usuario(valor: Any) -> str:
    """Normaliza User/RE numérico para comparação sem perder zeros textuais."""
    if valor is None:
        return ""
    texto = str(valor).strip().upper()
    if texto in {"", "-", "NAN", "NONE", "NULL", "<NA>"}:
        return ""
    if texto.endswith(".0") and texto[:-2].isdigit():
        texto = texto[:-2]
    return texto


def get_credentials_dict() -> dict[str, Any] | None:
    """Retorna credenciais do Streamlit Secrets (se disponível)."""
    if "gcp_service_account" in st.secrets:
        return dict(st.secrets["gcp_service_account"])
    return None


def _segredo(chave: str) -> str:
    """Lê uma chave de ``st.secrets`` sem quebrar quando não há secrets.toml."""
    try:
        valor = st.secrets.get(chave, "")
    except Exception:  # noqa: BLE001 - sem secrets.toml em ambiente local
        return ""
    return str(valor or "").strip()


def get_producao_spreadsheet_id() -> str:
    """ID da base de produção atual (Secret > ``utils/_config.py``)."""
    return _segredo("producao_spreadsheet_id") or PRODUCAO_SPREADSHEET_ID


def get_producao_mes_anterior_spreadsheet_id() -> str:
    """ID da base de produção do mês anterior (Secret > configuração)."""
    return (
        _segredo("producao_mes_anterior_spreadsheet_id")
        or PRODUCAO_MES_ANTERIOR_SPREADSHEET_ID
    )


def get_producao_dois_meses_atras_spreadsheet_id() -> str:
    """ID histórico de produção de duas competências atrás (Secret > config)."""
    return (
        _segredo("producao_dois_meses_atras_spreadsheet_id")
        or PRODUCAO_DOIS_MESES_ATRAS_SPREADSHEET_ID
    )


def get_consultivo_spreadsheet_id() -> str:
    """ID da base consultiva (Secret > ``utils/_config.py``)."""
    return _segredo("consultivo_spreadsheet_id") or CONSULTIVO_SPREADSHEET_ID


def get_indicadores_spreadsheet_id() -> str:
    """ID da planilha de indicadores (Secret > ``utils/_config.py``)."""
    return _segredo("indicadores_spreadsheet_id") or INDICADORES_SPREADSHEET_ID


def get_ativos_spreadsheet_id() -> str:
    """ID da planilha Lista Ativos (Secret > ``utils/_config.py``)."""
    return _segredo("ativos_spreadsheet_id") or ATIVOS_SPREADSHEET_ID


def get_folgas_spreadsheet_id() -> str:
    """ID da escala de folgas (Secret > ``utils/_config.py``)."""
    return _segredo("folgas_spreadsheet_id") or FOLGAS_SPREADSHEET_ID
