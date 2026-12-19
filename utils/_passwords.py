"""Validação Bcrypt e migração controlada de credenciais legadas.

A comparação com texto puro existe somente para migrar uma credencial legada.
Ela nunca abre uma sessão diretamente: o chamador recebe um hash marcado com
``FIRST_LOGIN_PREFIX`` e precisa concluir a troca de senha antes de acessar.
"""

from __future__ import annotations

import hmac
import re
from typing import Any

import bcrypt
import pandas as pd

FIRST_LOGIN_PREFIX = "FIRST_LOGIN:"
_BCRYPT_RE = re.compile(r"^\$2[aby]\$(?:0[4-9]|[12][0-9]|3[01])\$[./A-Za-z0-9]{53}$")
_COLUNAS_PUBLICAS = ["Técnico", "Login RE", "User", "Perfil"]


def _texto(valor: Any) -> str:
    if valor is None:
        return ""
    try:
        if pd.isna(valor):
            return ""
    except (TypeError, ValueError):
        pass
    return str(valor).strip()


def _sem_prefixo(valor: Any) -> str:
    texto = _texto(valor)
    return texto.removeprefix(FIRST_LOGIN_PREFIX)


def extrair_hash_bcrypt(valor: Any) -> str | None:
    """Retorna somente um hash Bcrypt estruturalmente válido."""
    texto = _sem_prefixo(valor)
    return texto if _BCRYPT_RE.fullmatch(texto) else None


def e_senha_legada(valor: Any) -> bool:
    """Identifica texto puro, sem confundir hash Bcrypt inválido com legado."""
    texto = _sem_prefixo(valor)
    if not texto or texto.lower() in {"nan", "none", "null", "<na>", "-"}:
        return False
    return extrair_hash_bcrypt(texto) is None and not texto.startswith("$2")


def validar_senha_legada(valor_armazenado: Any, password: str) -> bool:
    """Confere uma credencial legada apenas para permitir sua migração."""
    if not e_senha_legada(valor_armazenado):
        return False
    return hmac.compare_digest(
        _sem_prefixo(valor_armazenado).encode("utf-8"),
        password.strip().encode("utf-8"),
    )


def gerar_hash_senha(password: str, *, exigir_troca: bool = False) -> str:
    """Gera Bcrypt com custo 12 e, opcionalmente, exige troca no próximo login."""
    hash_bcrypt = bcrypt.hashpw(
        password.strip().encode("utf-8"), bcrypt.gensalt(rounds=12)
    ).decode("utf-8")
    return FIRST_LOGIN_PREFIX + hash_bcrypt if exigir_troca else hash_bcrypt


def listar_contas_com_senha_legada(usuarios: pd.DataFrame) -> pd.DataFrame:
    """Inventaria contas pendentes sem expor a coluna ``Pass``."""
    if "Pass" not in usuarios.columns:
        return pd.DataFrame(columns=_COLUNAS_PUBLICAS)
    mascara = usuarios["Pass"].map(e_senha_legada)
    return (
        usuarios.loc[mascara]
        .reindex(columns=_COLUNAS_PUBLICAS, fill_value="")
        .fillna("")
        .reset_index(drop=True)
    )
