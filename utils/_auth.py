"""
utils/_auth.py
==============
Módulo de Gerenciamento de Autenticação do Portal TOTALE.
Processa validação de login, hash Bcrypt e alteração de senhas.
"""

from __future__ import annotations

import logging
from typing import Any

import bcrypt
import streamlit as st

from utils._config import normalizar_identificador_usuario
from utils._database import get_db

logger = logging.getLogger(__name__)
FIRST_LOGIN_PREFIX = "FIRST_LOGIN:"


def _mascara_por_login_re_ou_user(df_users: Any, identifier: str) -> Any:
    """Compara apenas Login RE e User; Login TOA não é credencial de acesso."""
    mascara = None
    for coluna in ("Login RE", "User"):
        if coluna not in df_users.columns:
            continue
        encontrada = (
            df_users[coluna].map(normalizar_identificador_usuario) == identifier
        )
        mascara = encontrada if mascara is None else mascara | encontrada
    return mascara


def _texto_campo(row: Any, *colunas: str) -> str:
    """Retorna o primeiro valor preenchido, tratando vazios e marcadores comuns."""
    for coluna in colunas:
        valor = row.get(coluna, "")
        texto = "" if valor is None else str(valor).strip()
        if texto.upper() not in {"", "NAN", "NONE", "NULL", "<NA>", "-"}:
            return texto
    return ""


class AuthManager:
    """Gerenciador central de autenticação e sessão dos colaboradores."""

    def validar_senha(self, identifier: str, password: str) -> tuple[bool, str]:
        """Confere login/senha **sem abrir sessão**.

        Use esta função em fluxos que apenas precisam confirmar a identidade
        (por exemplo, validar a senha atual antes de alterá-la). O ``login()``
        continua sendo a única porta de entrada autenticada no portal.
        """
        valido, mensagem, _ = self._validar_credenciais(identifier, password)
        return valido, mensagem

    def login(self, identifier: str, password: str) -> tuple[bool, str]:
        """
        Autentica o colaborador comparando a senha informada com o Hash Bcrypt.
        Em caso de sucesso, abre a sessão do portal.

        Parâmetros:
            identifier: User (ex: DENIS.ADMIN) ou Login RE (ex: 7959)
            password: Senha em texto plano informada no formulário

        Retorna:
            tuple[bool, str]: (Sucesso booleano, Mensagem para interface)
        """
        valido, mensagem, linha = self._validar_credenciais(identifier, password)
        if not valido or linha is None:
            return False, mensagem

        senha_salva = str(linha.get("Pass", "")).strip()
        primeiro_acesso = senha_salva.startswith(FIRST_LOGIN_PREFIX)
        self._abrir_sessao(linha, exigir_troca=primeiro_acesso)

        # A validação da senha temporária ainda não libera o portal; somente
        # um login que conclui a autenticação entra no histórico de acessos.
        if not primeiro_acesso:
            try:
                get_db().registrar_acesso(st.session_state.get("user_info", {}))
            except Exception:
                # Auditoria é importante, mas uma indisponibilidade do Sheets
                # não deve transformar um login válido em uma falha de acesso.
                logger.exception("Não foi possível registrar o acesso no portal.")

        mensagem_login = (
            "É necessário trocar a senha no primeiro acesso."
            if primeiro_acesso
            else "Login efetuado com sucesso!"
        )
        return True, mensagem_login

    def _validar_credenciais(
        self, identifier: str, password: str
    ) -> tuple[bool, str, Any]:
        """Núcleo de validação: não altera ``st.session_state``."""
        if not identifier or not password:
            return False, "Preencha o usuário e a senha para acessar.", None

        try:
            db = get_db()
            df_users = db.get_users_dataframe()

            if df_users is None or df_users.empty:
                return False, "Não foi possível carregar a base de colaboradores.", None

            # Normalização ignora caixa/espaços e decimais artificiais do RE.
            identifier_clean = normalizar_identificador_usuario(identifier)
            if not identifier_clean:
                return False, "Informe seu User ou Login RE.", None

            user_mask = _mascara_por_login_re_ou_user(df_users, identifier_clean)
            if user_mask is None:
                return False, "A base não possui Login RE ou User cadastrado.", None

            matched_user = df_users[user_mask]

            if matched_user.empty:
                return False, "Usuário ou senha incorretos.", None

            # Extrai dados do usuário encontrado
            row = matched_user.iloc[0]
            hash_salvo = str(row.get("Pass", "")).strip()

            if not hash_salvo or hash_salvo.lower() in ("nan", "none", "null", ""):
                return False, "Usuário sem senha cadastrada no sistema.", None

            hash_validacao = (
                hash_salvo[len(FIRST_LOGIN_PREFIX):]
                if hash_salvo.startswith(FIRST_LOGIN_PREFIX)
                else hash_salvo
            )
            # Preparação dos bytes para validação Bcrypt
            password_bytes = password.strip().encode("utf-8")
            hash_bytes = hash_validacao.encode("utf-8")

            is_valid = False

            # Validação Bcrypt padrão ($2b$, $2a$, $2y$)
            if hash_validacao.startswith(("$2a$", "$2b$", "$2y$")):
                try:
                    is_valid = bcrypt.checkpw(password_bytes, hash_bytes)
                except Exception as exc:
                    logger.error("Falha ao checar Bcrypt: %s", exc)
                    return False, "Formato de senha inválido na base.", None
            else:
                # Fallback de segurança para senhas antigas sem hash (texto puro)
                is_valid = (password.strip() == hash_salvo)

            if is_valid:
                return True, "Login efetuado com sucesso!", row

            return False, "Usuário ou senha incorretos.", None

        except Exception as err:
            logger.exception("Erro crítico na validação de credenciais.")
            return False, f"Erro interno de autenticação: {err!s}", None

    @staticmethod
    def _abrir_sessao(row: Any, exigir_troca: bool = False) -> None:
        """Grava na sessão os dados do usuário já validado."""
        nome_tecnico = str(
            row.get("Técnico", row.get("TECNICO", row.get("Nome", "")))
        ).strip()
        login_toa = _texto_campo(row, "Login TOA", "Login")
        login_re = normalizar_identificador_usuario(_texto_campo(row, "Login RE"))
        user_nome = _texto_campo(row, "User")

        perfil_usuario = ""
        for coluna, valor in row.items():
            if str(coluna).strip().lower() in {"perfil", "role", "cargo"}:
                perfil_usuario = str(valor).strip()
                break

        perfil_normalizado = perfil_usuario.upper()
        is_admin = (
            perfil_normalizado in {
                "ADMIN",
                "ADM",
                "ADMINISTRADOR",
                "GESTOR",
                "MANAGER",
                "SUPERVISOR",
                "COORDENADOR",
            }
            or "ADMIN" in user_nome.upper()
            or login_toa.upper().startswith("ADM")
        )

        # Enquanto a troca obrigatória não for concluída, páginas protegidas
        # continuam inacessíveis; o usuário permanece apenas na tela de senha.
        st.session_state["authenticated"] = not exigir_troca
        st.session_state["force_password_change"] = exigir_troca
        st.session_state["auth_view"] = "trocar_senha" if exigir_troca else "login"
        st.session_state["is_admin"] = is_admin
        st.session_state["user_info"] = {
            "tecnico": nome_tecnico,  # coluna Técnico
            "login": login_toa,      # Login TOA usado nas bases operacionais
            "login_re": login_re,    # Login RE numérico aceito na autenticação
            "user": user_nome,       # coluna User (NOME.SOBRENOME)
            "perfil": perfil_usuario,
        }
        # Espelhos legados para páginas que leem os valores diretamente.
        st.session_state["tecnico"] = nome_tecnico
        st.session_state["login_code"] = login_toa
        st.session_state["login_re_code"] = login_re
        st.session_state["user_code"] = user_nome

        logger.info("Usuário %s (RE %s) logado com sucesso.", user_nome, login_re)

    def update_password(self, identifier: str, nova_senha: str) -> tuple[bool, str]:
        """
        Gera o Hash Bcrypt da nova senha e atualiza o cadastro no banco/planilha.

        Parâmetros:
            identifier: User (ex: DENIS.ADMIN) ou Login RE (ex: 7959)
            nova_senha: Nova senha em texto plano (mínimo 6 caracteres)

        Retorna:
            tuple[bool, str]: (Sucesso booleano, Mensagem para interface)
        """
        if not identifier or not nova_senha:
            return False, "Preencha todos os campos obrigatórios."

        if len(nova_senha.strip()) < 6:
            return False, "A nova senha deve possuir no mínimo 6 caracteres."

        try:
            db = get_db()
            df_users = db.get_users_dataframe()

            if df_users is None or df_users.empty:
                return False, "Base de colaboradores indisponível."

            identifier_clean = normalizar_identificador_usuario(identifier)
            if not identifier_clean:
                return False, "Informe seu User ou Login RE."

            user_mask = _mascara_por_login_re_ou_user(df_users, identifier_clean)
            if user_mask is None:
                return False, "A base não possui Login RE ou User cadastrado."

            matched_user = df_users[user_mask]

            if matched_user.empty:
                return False, "Usuário não encontrado na base de dados."

            # 1. Gera novo Hash Bcrypt com rounds=12
            bytes_senha = nova_senha.strip().encode("utf-8")
            salt = bcrypt.gensalt(rounds=12)
            hash_bcrypt = bcrypt.hashpw(bytes_senha, salt).decode("utf-8")

            # 2. Usa Login RE como chave; se estiver vazio, atualiza pelo User.
            linha = matched_user.iloc[0]
            identificador_real = normalizar_identificador_usuario(
                _texto_campo(linha, "Login RE", "User")
            )

            # 3. Atualiza no banco de dados / planilha
            sucesso = db.update_user_password(identificador_real, hash_bcrypt)

            if sucesso:
                logger.info("Senha do usuário %s atualizada com sucesso.", identificador_real)
                return True, "Senha alterada com sucesso! Você já pode realizar o login."

            return False, "Falha ao gravar a nova senha na base de dados."

        except Exception as err:
            logger.exception("Erro crítico no método update_password.")
            return False, f"Erro interno ao atualizar senha: {err!s}"

    def logout(self) -> None:
        """Encerra a sessão ativa do usuário no Streamlit."""
        st.session_state["authenticated"] = False
        st.session_state["user_info"] = {}
        st.session_state["is_admin"] = False
        st.session_state["force_password_change"] = False
        st.session_state["auth_view"] = "login"