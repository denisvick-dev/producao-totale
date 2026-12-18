# utils/_database.py
import io
import os
from typing import Any

import gspread
import pandas as pd
import requests
import streamlit as st
from google.auth.transport.requests import Request
from google.oauth2.service_account import Credentials
from gspread.exceptions import APIError, WorksheetNotFound

# Importa as configurações do seu projeto
from ._access_log import criar_registro_acesso
from ._config import (
    ACCESS_LOG_WORKSHEET_NAME,
    HEADERS_ACCESS_LOG,
    HEADERS_USERS,
    PRODUCAO_SPREADSHEET_ID,
    USERS_SPREADSHEET_ID,
    USERS_WORKSHEET_NAME,
    WORKSHEET_NAME,
    get_credentials_dict,
    normalizar_identificador_usuario,
)


def _normalizar_colunas_usuarios(df: pd.DataFrame) -> pd.DataFrame:
    """Adapta registros antigos ao esquema atual sem confundir TOA com RE."""
    usuarios = df.copy()
    login_legado = usuarios["Login"] if "Login" in usuarios.columns else None

    if "Login TOA" in usuarios.columns:
        login_toa = usuarios["Login TOA"].astype(object).copy()
        if login_legado is not None:
            mascara_vazia = login_toa.map(normalizar_identificador_usuario).eq("")
            login_toa.loc[mascara_vazia] = login_legado.loc[mascara_vazia]
    elif login_legado is not None:
        login_toa = login_legado.copy()
    else:
        login_toa = pd.Series("", index=usuarios.index, dtype=object)

    usuarios["Login TOA"] = login_toa
    if "Login RE" in usuarios.columns:
        login_re = usuarios["Login RE"].astype(object).copy()
        if "RE" in usuarios.columns:
            mascara_vazia = login_re.map(normalizar_identificador_usuario).eq("")
            login_re.loc[mascara_vazia] = usuarios.loc[mascara_vazia, "RE"]
        usuarios["Login RE"] = login_re
    elif "RE" in usuarios.columns:
        usuarios["Login RE"] = usuarios["RE"]
    else:
        usuarios["Login RE"] = ""
    for coluna in HEADERS_USERS:
        if coluna not in usuarios.columns:
            usuarios[coluna] = ""
    for coluna in ("Login TOA", "Login RE", "User"):
        usuarios[coluna] = usuarios[coluna].map(normalizar_identificador_usuario)

    # Apaga a coluna legada após copiar seu valor para TOA e retorna um esquema
    # estável, assim salvamentos de senha não reintroduzem o cabeçalho antigo.
    return usuarios.reindex(columns=HEADERS_USERS, fill_value="")


@st.cache_data(ttl=300, show_spinner=False)
def _carregar_usuarios_cacheados(_db: "GoogleSheetsDB") -> pd.DataFrame:
    """Cache de 5 min da base de usuários (protege a cota do Google Sheets).

    O argumento ``_db`` começa com underscore para o Streamlit não tentar
    serializar o cliente gspread na chave do cache.
    """
    return _db._ler_usuarios()


class GoogleSheetsDB:
    def __init__(self) -> None:
        self.client: gspread.Client
        self.credentials: Credentials
        self._connect()

    def _connect(self) -> None:
        # Escopos necessários para ler Sheets e baixar arquivos do Drive
        scopes = [
            "https://www.googleapis.com/auth/spreadsheets",
            "https://www.googleapis.com/auth/drive.readonly",
            "https://www.googleapis.com/auth/drive",
        ]

        creds_dict = get_credentials_dict()
        if creds_dict:
            self.credentials = Credentials.from_service_account_info(
                creds_dict, scopes=scopes
            )
        else:
            creds_file = "credentials.json"
            if not os.path.exists(creds_file):
                raise FileNotFoundError("❌ Arquivo 'credentials.json' não encontrado!")
            self.credentials = Credentials.from_service_account_file(
                creds_file, scopes=scopes
            )

        self.client = gspread.authorize(self.credentials)

    def _get_worksheet(
        self, spreadsheet_id: str, worksheet_name: int | str | None = None
    ):
        """Abre uma aba por índice ou título, com fallback ao padrão antigo."""
        spreadsheet = self.client.open_by_key(spreadsheet_id)
        selecionada = WORKSHEET_NAME if worksheet_name is None else worksheet_name
        if isinstance(selecionada, int):
            worksheet = spreadsheet.get_worksheet(selecionada)
            return worksheet if worksheet is not None else spreadsheet.sheet1
        if isinstance(selecionada, str):
            return spreadsheet.worksheet(selecionada)
        return spreadsheet.sheet1

    def _ler_usuarios(self) -> pd.DataFrame:
        ws = self._get_worksheet(USERS_SPREADSHEET_ID, USERS_WORKSHEET_NAME)
        # Mantém identificadores numéricos (principalmente Login RE) como texto.
        records = ws.get_all_records(numericise_ignore=["all"])
        return (
            pd.DataFrame(records)
            if records
            else pd.DataFrame(columns=HEADERS_USERS)
        )

    def get_users_dataframe(self) -> pd.DataFrame:
        """Base de usuários (geralmente é uma planilha Google Sheets nativa)."""
        try:
            return _normalizar_colunas_usuarios(_carregar_usuarios_cacheados(self))
        except Exception as e:
            st.error(f"Erro na base de usuários: {e}")
            return pd.DataFrame(columns=HEADERS_USERS)

    def save_users_dataframe(self, df: pd.DataFrame) -> bool:
        """Persiste o DataFrame de usuários de volta na planilha Google Sheets."""
        try:
            if df.empty:
                return False

            ws = self._get_worksheet(USERS_SPREADSHEET_ID, USERS_WORKSHEET_NAME)
            upload_df = df.copy().fillna("")
            rows: list[list[Any]] = [list(upload_df.columns.astype(str))]
            rows.extend(
                ["" if pd.isna(valor) else valor for valor in linha]
                for linha in upload_df.itertuples(index=False, name=None)
            )

            ws.clear()
            ws.update(range_name="A1", values=rows, raw=True)
            _carregar_usuarios_cacheados.clear()
            return True
        except Exception as e:
            st.error(f"Erro ao salvar base de usuários: {e}")
            return False

    def update_user_password(self, identifier: str, novo_hash_bcrypt: str) -> bool:
        """Atualiza a senha pela chave Login RE ou User."""
        try:
            df = self.get_users_dataframe()
            ident = normalizar_identificador_usuario(identifier)
            if not ident:
                return False
            for coluna in ("Login RE", "User"):
                if coluna not in df.columns:
                    continue
                mascara = df[coluna].fillna("").astype(str).str.strip().str.upper() == ident
                if bool(mascara.any()):
                    indice = df.index[mascara][0]
                    df.loc[indice, "Pass"] = novo_hash_bcrypt
                    return self.save_users_dataframe(df)
            return False
        except Exception as e:
            print(f"Erro no banco: {e}")
            return False

    def find_user_by_login_or_user(self, identifier: str) -> dict[str, Any] | None:
        df = self.get_users_dataframe()
        if df.empty:
            return None

        ident = normalizar_identificador_usuario(identifier)
        if not ident:
            return None
        for coluna in ("Login RE", "User"):
            if coluna not in df.columns:
                continue
            mascara = df[coluna].fillna("").astype(str).str.strip().str.upper() == ident
            if bool(mascara.any()):
                return {
                    str(key): value
                    for key, value in df.loc[mascara].iloc[0].to_dict().items()
                }
        return None

    def _get_access_worksheet(self) -> gspread.Worksheet:
        """Abre a aba de auditoria, criando-a e validando o cabeçalho."""
        spreadsheet = self.client.open_by_key(USERS_SPREADSHEET_ID)
        try:
            worksheet = spreadsheet.worksheet(ACCESS_LOG_WORKSHEET_NAME)
        except WorksheetNotFound:
            try:
                worksheet = spreadsheet.add_worksheet(
                    title=ACCESS_LOG_WORKSHEET_NAME,
                    rows=1,
                    cols=len(HEADERS_ACCESS_LOG),
                )
            except APIError:
                # Dois logins simultâneos podem tentar criar a aba ao mesmo
                # tempo. Se outro já a criou, basta reutilizá-la.
                worksheet = spreadsheet.worksheet(ACCESS_LOG_WORKSHEET_NAME)
            else:
                worksheet.update(
                    range_name="A1", values=[HEADERS_ACCESS_LOG], raw=True
                )
                return worksheet

        cabecalho = [str(valor).strip() for valor in worksheet.row_values(1)]
        if not any(cabecalho):
            worksheet.update(range_name="A1", values=[HEADERS_ACCESS_LOG], raw=True)
            return worksheet

        faltantes = [
            coluna for coluna in HEADERS_ACCESS_LOG if coluna not in cabecalho
        ]
        if faltantes:
            raise ValueError(
                "A aba ACESSOS está com cabeçalho divergente. Colunas ausentes: "
                + ", ".join(faltantes)
            )
        return worksheet

    def registrar_acesso(self, user_info: dict[str, Any]) -> None:
        """Acrescenta um login sem alterar nem ler a coluna de senhas."""
        registro = criar_registro_acesso(user_info)
        worksheet = self._get_access_worksheet()
        cabecalho = [str(valor).strip() for valor in worksheet.row_values(1)]
        valores = [registro.get(coluna, "") for coluna in cabecalho]
        worksheet.append_row(valores, value_input_option="RAW")

    def get_access_log_dataframe(self) -> pd.DataFrame:
        """Retorna somente as colunas públicas do histórico de acessos."""
        worksheet = self._get_access_worksheet()
        records = worksheet.get_all_records(numericise_ignore=["all"])
        return (
            pd.DataFrame(records)
            .reindex(columns=HEADERS_ACCESS_LOG, fill_value="")
            .fillna("")
        )

    # ========================================================
    # LOGICA ESPECIAL PARA PRODUÇÃO (EXCEL .XLSX)
    # ========================================================

    def _get_auth_headers(self) -> dict[str, str]:
        """Retorna cabe?alhos autenticados para requisi??es ao Google Drive."""
        if not self.credentials.valid or not getattr(self.credentials, "token", None):
            self.credentials.refresh(Request())

        token = getattr(self.credentials, "token", None)
        if not token:
            raise RuntimeError("Token de autentica??o do Google n?o dispon?vel.")

        return {"Authorization": f"Bearer {token}"}

    def _download_binary_excel(self, file_id: str) -> pd.DataFrame:
        """
        Faz o download de um arquivo que é EXCEL (.xlsx) dentro do Drive.
        Usa o parâmetro alt=media para baixar o arquivo binário original.
        """
        if not self.credentials.valid:
            self.credentials.refresh(Request())

        # URL para baixar arquivos binários (não-nativos do Google) do Drive
        url = f"https://www.googleapis.com/drive/v3/files/{file_id}?alt=media"

        headers = self._get_auth_headers()
        response = requests.get(url, headers=headers, timeout=60)

        if response.status_code == 200:
            # Lê o binário .xlsx usando engine openpyxl
            return pd.read_excel(io.BytesIO(response.content), engine="openpyxl")
        else:
            st.error(
                f"Erro no download binário: {response.status_code} - {response.text}"
            )
            return pd.DataFrame()

    def get_producao_dataframe(self) -> pd.DataFrame:
        """
        Carrega produção unificando as abas Prod + Gpon.
        Mantém coluna auxiliar __origem__ para auditoria.
        """
        df_prod = self._ler_aba_producao("Prod")
        df_gpon = self._ler_aba_producao("Gpon")

        frames = []
        if not df_prod.empty:
            df_prod = df_prod.copy()
            df_prod["__origem__"] = "Prod"
            frames.append(df_prod)
        if not df_gpon.empty:
            df_gpon = df_gpon.copy()
            df_gpon["__origem__"] = "Gpon"
            frames.append(df_gpon)

        if not frames:
            # fallback: primeira aba (comportamento antigo)
            try:
                ws = self._get_worksheet(PRODUCAO_SPREADSHEET_ID)
                if ws is not None:
                    records = ws.get_all_records()
                    df = pd.DataFrame(records) if records else pd.DataFrame()
                    if not df.empty:
                        df["__origem__"] = "Geral"
                    return df
            except Exception:
                pass
            return pd.DataFrame()

        return pd.concat(frames, ignore_index=True)

    def _ler_aba_producao(self, nome_aba: str) -> pd.DataFrame:
        """Lê uma aba específica da planilha de produção (Sheets nativo ou Excel)."""
        try:
            spreadsheet = self.client.open_by_key(PRODUCAO_SPREADSHEET_ID)
            try:
                ws = spreadsheet.worksheet(nome_aba)
                records = ws.get_all_records()
                return pd.DataFrame(records) if records else pd.DataFrame()
            except Exception:
                # Se for arquivo Excel (.xlsx), baixa e lê a aba pelo nome
                return self._download_excel_sheet(PRODUCAO_SPREADSHEET_ID, nome_aba)
        except Exception:
            try:
                return self._download_excel_sheet(PRODUCAO_SPREADSHEET_ID, nome_aba)
            except Exception:
                return pd.DataFrame()

    def _download_excel_sheet(self, file_id: str, sheet_name: str) -> pd.DataFrame:
        """Download binário do Excel e leitura de uma aba específica."""
        import io

        import requests
        from google.auth.transport.requests import Request

        if not self.credentials.valid:
            self.credentials.refresh(Request())

        url = f"https://www.googleapis.com/drive/v3/files/{file_id}?alt=media"
        headers = self._get_auth_headers()
        response = requests.get(url, headers=headers, timeout=60)

        if response.status_code != 200:
            return pd.DataFrame()

        try:
            return pd.read_excel(
                io.BytesIO(response.content),
                sheet_name=sheet_name,
                engine="openpyxl",
            )
        except Exception:
            # tenta nomes alternativos comuns
            try:
                xl = pd.ExcelFile(io.BytesIO(response.content), engine="openpyxl")
                sheet_name_str = str(sheet_name).strip().lower()
                for name in xl.sheet_names:
                    if str(name).strip().lower() == sheet_name_str:
                        return pd.read_excel(xl, sheet_name=name)
            except Exception:
                return pd.DataFrame()
            return pd.DataFrame()

    # exemplo de lógica esperada no _database.py
    def get_producao_by_tecnico(
        self, tecnico: str, login: str, user: str
    ) -> pd.DataFrame:
        df = self.get_producao_dataframe()  # base completa
        if df.empty:
            return df

        cols = {c.upper(): c for c in df.columns}
        mask = pd.Series(False, index=df.index)

        for key, val in [
            (["TÉCNICO", "TECNICO", "VENDEDOR", "NOME"], tecnico),
            (["LOGIN", "LOGIN NETSALES", "MATRICULA"], login),
            (["USER", "USUARIO", "USUÁRIO"], user),
        ]:
            if not val:
                continue
            col = next((cols[k] for k in key if k in cols), None)
            if col:
                mask |= df[col].astype(str).str.strip().str.upper() == val.upper()
                # fallback parcial no nome
                if (
                    "TEC" in (col or "").upper()
                    or "NOME" in (col or "").upper()
                    or "VEND" in (col or "").upper()
                ):
                    mask |= (
                        df[col]
                        .astype(str)
                        .str.upper()
                        .str.contains(val.upper(), na=False, regex=False)
                    )

        return df.loc[mask].copy()


@st.cache_resource(ttl=300)
def get_db() -> GoogleSheetsDB:
    return GoogleSheetsDB()
