"""Leitura e normalização da escala de folgas do Google Sheets."""

from __future__ import annotations

import io
import logging
import re
import unicodedata
from datetime import date, datetime
from typing import Any

import pandas as pd
import requests
import streamlit as st

from utils._config import get_credentials_dict, get_folgas_spreadsheet_id

logger = logging.getLogger(__name__)


FOLGAS = {"F", "FC", "FF"}
CODIGOS_TRABALHO = {"T", "FT", "PD", "PF"}
CODIGOS_AFASTAMENTO = {"ATEST.", "FALTA", "INOP.", "FÉRIAS", "SUSP.", "LIC PAT."}
CODIGOS = {
    "T": "Trabalho",
    "F": "Folga",
    "FC": "Folga compensatória",
    "FF": "Feriado / descanso",
    "FT": "Folga trabalhada",
    "PD": "Plantão de domingo",
    "PF": "Plantão de feriado",
    "ATEST.": "Atestado",
    "FALTA": "Falta",
    "INOP.": "Inoperante / afastamento",
    "FÉRIAS": "Férias",
    "SUSP.": "Suspensão",
    "LIC PAT.": "Licença paternidade",
}


def normalizar_codigo(codigo: Any) -> str:
    """Uniformiza abreviações sem perder a grafia exibida na escala."""
    valor = " ".join(str(codigo if codigo is not None else "").upper().split())
    return {
        "ATEST": "ATEST.",
        "ATESTADO": "ATEST.",
        "FALTA.": "FALTA",
        "SUSP": "SUSP.",
        "LIC PAT": "LIC PAT.",
        "LIC. PAT": "LIC PAT.",
        "LIC. PAT.": "LIC PAT.",
    }.get(valor, valor)


def normalizar(texto: Any) -> str:
    valor = str(texto or "").strip().upper()
    return "".join(
        caractere
        for caractere in unicodedata.normalize("NFKD", valor)
        if not unicodedata.combining(caractere)
    )


# Alguns acessos acompanham uma escala nominal diferente. A associação se
# aplica somente à consulta de folgas; não altera a identidade nem os demais
# dados do usuário autenticado.
VINCULOS_ESCALA_POR_TECNICO: dict[str, str] = {
    "AIRON HENRIQUE FERREIRA MINA": "JOSE CASSIO ALVES SAMPAIO",
}


def buscar_registro_pessoal(
    records: list[dict[str, Any]], nome: str, login: str
) -> dict[str, Any] | None:
    """Localiza a escala pessoal, respeitando vínculos de escala configurados.

    Quando há um vínculo explícito, ele tem precedência sobre o login da
    planilha e não cai silenciosamente na escala de outra pessoa caso o destino
    esteja ausente. Para os demais usuários, preserva a busca por login e o
    fallback existente por nome.
    """
    nome_normalizado = normalizar(nome)
    nome_vinculado = VINCULOS_ESCALA_POR_TECNICO.get(nome_normalizado)
    if nome_vinculado:
        return next(
            (
                record
                for record in records
                if normalizar(record.get("nome")) == nome_vinculado
            ),
            None,
        )

    login_normalizado = str(login or "").strip().upper()
    if login_normalizado:
        registro_por_login = next(
            (
                record
                for record in records
                if str(record.get("login", "")).strip().upper() == login_normalizado
            ),
            None,
        )
        if registro_por_login is not None:
            return registro_por_login

    if nome_normalizado:
        return next(
            (
                record
                for record in records
                if normalizar(record.get("nome")) == nome_normalizado
            ),
            None,
        )
    return None


def proxima_folga(record: dict[str, Any], a_partir_de: date) -> tuple[date, str] | None:
    """Devolve a próxima data de descanso (F, FC ou FF), incluindo hoje."""
    dias = record.get("dias", {})
    candidatos = sorted(
        (dia, normalizar_codigo(codigo))
        for dia, codigo in dias.items()
        if dia >= a_partir_de and normalizar_codigo(codigo) in FOLGAS
    )
    return candidatos[0] if candidatos else None


def _as_sheets_from_xlsx(content: bytes) -> list[tuple[str, list[list[Any]]]]:
    """Lê todas as abas sem cabeçalho para preservar as linhas de título."""
    workbook = pd.ExcelFile(io.BytesIO(content), engine="openpyxl")
    sheets = []
    for sheet_name in workbook.sheet_names:
        frame = pd.read_excel(workbook, header=None, sheet_name=sheet_name)
        sheets.append((sheet_name, frame.where(pd.notna(frame), "").values.tolist()))
    return sheets


def _parse_date(value: Any, default_year: int | None = None) -> date | None:
    if value is None or str(value).strip() == "":
        return None
    if isinstance(value, pd.Timestamp):
        return value.date()
    if isinstance(value, datetime):
        return value.date()
    if isinstance(value, date):
        return value
    if isinstance(value, (int, float)) and 1 <= value <= 100000:
        try:
            return (pd.Timestamp("1899-12-30") + pd.to_timedelta(float(value), unit="D")).date()
        except (OverflowError, ValueError):
            return None
    text = str(value).strip()
    if default_year and re.fullmatch(r"\d{1,2}[/-]\d{1,2}", text):
        try:
            if "/" in text:
                return datetime.strptime(f"{text}/{default_year}", "%d/%m/%Y").date()
            return datetime.strptime(f"{text}-{default_year}", "%d-%m-%Y").date()
        except ValueError:
            return None
    try:
        parsed = pd.to_datetime(text, dayfirst=True, errors="coerce")
        return None if pd.isna(parsed) else parsed.date()
    except (TypeError, ValueError):
        return None


def parse_rows(rows: list[list[Any]]) -> dict[str, Any]:
    """Converte linhas de escala (cabeçalhos em duas linhas) em registros."""
    header_index = next(
        (
            index
            for index, row in enumerate(rows)
            if any(normalizar(cell) == "COLABORADOR" for cell in row)
        ),
        None,
    )
    if header_index is None or header_index + 1 >= len(rows):
        raise ValueError("Não encontrei o cabeçalho de colaboradores na escala.")

    header = rows[header_index]
    header_map = {normalizar(value): index for index, value in enumerate(header) if str(value).strip()}
    row_dates = rows[header_index + 1]
    year_matches = [
        int(year)
        for row in rows[: header_index + 1]
        for value in row
        for year in re.findall(r"(?:19|20)\d{2}", str(value))
    ]
    year = year_matches[0] if year_matches else date.today().year
    dates: dict[int, date] = {}
    previous_month: int | None = None
    for index, value in enumerate(row_dates):
        date_text = str(value).strip()
        if not date_text:
            continue
        parsed = _parse_date(value, year)
        if parsed is None:
            continue
        # CSV exports often omit the year from day labels (e.g. 30/12, 01/01).
        # Move to the next year when the header crosses December → January.
        if re.fullmatch(r"\d{1,2}[/-]\d{1,2}", date_text) and previous_month and parsed.month < previous_month:
            year += 1
            parsed = _parse_date(value, year)
        dates[index] = parsed
        previous_month = parsed.month
    if not dates:
        raise ValueError("A escala não contém datas reconhecíveis na linha de cabeçalho.")

    name_index = header_map["COLABORADOR"]
    login_index = header_map.get("LOGIN")
    registration_index = header_map.get("RE")
    records: list[dict[str, Any]] = []

    for row in rows[header_index + 2 :]:
        def cell(index: int | None) -> str:
            if index is None or index >= len(row):
                return ""
            value = row[index]
            return "" if value is None else str(value).strip()

        name = cell(name_index)
        login = cell(login_index)
        if not name or not login or normalizar(name) in {"TECNICOS TRABALHANDO NO DIA", "PERCENTUAL DE TECNICOS FOLGANDO NO DIA", "TECNICOS FOLGANDO NO DIA", "TOTAL EQUIPE CONSIDERADA", "LEGENDA"}:
            continue
        if normalizar(name) in {"NAN", "NONE"} or normalizar(login) in {"NAN", "NONE"}:
            continue

        days = {}
        for column, work_date in dates.items():
            code = normalizar_codigo(cell(column))
            if code:
                days[work_date] = code
        if not days:
            continue
        identity_columns = {name_index, login_index, registration_index}
        resumo = {
            str(label).strip(): cell(column)
            for column, label in enumerate(header)
            if column not in dates
            and column not in identity_columns
            and str(label).strip()
            and cell(column)
        }
        records.append({
            "registro": cell(registration_index),
            "login": login.upper(),
            "nome": name,
            "dias": days,
            "resumo": resumo,
        })

    if not records:
        raise ValueError("Não encontrei colaboradores com dias de escala na planilha.")
    # Keep every date from the sheet header, including a day with no code entered
    # for any employee, so the dashboard can surface missing coverage explicitly.
    all_dates = sorted(set(dates.values()))
    return {"records": records, "dates": all_dates}


def parse_sheets(sheets: list[tuple[str, list[list[Any]]]]) -> dict[str, Any]:
    """Combina registros e datas das abas de escala de uma planilha."""
    records_by_login: dict[str, dict[str, Any]] = {}
    all_dates: set[date] = set()
    valid_sheets = 0

    for sheet_name, rows in sheets:
        try:
            escala = parse_rows(rows)
        except ValueError as exc:
            logger.info("Aba %s ignorada ao carregar escala: %s", sheet_name, exc)
            continue

        valid_sheets += 1
        all_dates.update(escala["dates"])
        for record in escala["records"]:
            login = record["login"]
            existing = records_by_login.get(login)
            if existing is None:
                records_by_login[login] = {
                    **record,
                    "dias": dict(record["dias"]),
                    "resumo": dict(record["resumo"]),
                }
                continue

            existing["dias"].update(record["dias"])
            for coluna, valor in record["resumo"].items():
                existing["resumo"].setdefault(coluna, valor)

    if not valid_sheets:
        raise ValueError("Não encontrei abas com escalas válidas na planilha.")
    return {"records": list(records_by_login.values()), "dates": sorted(all_dates)}


@st.cache_data(ttl=600, show_spinner=False)
def carregar_escala(sheet_id: str | None = None) -> dict[str, Any] | None:
    """Tenta exportação pública e depois acesso via service account."""
    spreadsheet_id = sheet_id or get_folgas_spreadsheet_id()
    if not spreadsheet_id:
        return None

    url = f"https://docs.google.com/spreadsheets/d/{spreadsheet_id}/export?format=xlsx"
    try:
        response = requests.get(url, timeout=(5, 25))
        if response.status_code == 200 and response.content.startswith(b"PK"):
            try:
                return parse_sheets(_as_sheets_from_xlsx(response.content))
            except Exception:
                logger.warning("Exportação XLSX da escala não pôde ser interpretada; tentando CSV.", exc_info=True)
    except requests.RequestException:
        logger.warning("Falha ao baixar exportação pública da escala.", exc_info=True)

    try:
        credentials = get_credentials_dict()
        if credentials:
            import gspread

            worksheets = gspread.service_account_from_dict(credentials).open_by_key(spreadsheet_id).worksheets()
            return parse_sheets([
                (worksheet.title, worksheet.get_all_values())
                for worksheet in worksheets
            ])
    except Exception:
        logger.exception("Não foi possível abrir a escala via service account.")

    # A exportação CSV contém apenas a aba padrão; por isso é o último recurso.
    try:
        response = requests.get(
            f"https://docs.google.com/spreadsheets/d/{spreadsheet_id}/export?format=csv",
            timeout=(5, 25),
        )
        if response.status_code == 200 and len(response.content) > 100:
            try:
                frame = pd.read_csv(io.BytesIO(response.content), header=None, dtype=str, keep_default_na=False)
                return parse_rows(frame.values.tolist())
            except Exception:
                logger.warning("Exportação CSV da escala não pôde ser interpretada.", exc_info=True)
    except requests.RequestException:
        logger.warning("Falha ao baixar CSV público da escala.", exc_info=True)
    return None
