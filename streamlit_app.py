# streamlit_app.py
import textwrap
import time
import unicodedata

import streamlit as st

from utils._auth import AuthManager
from utils._config import normalizar_identificador_usuario
from utils._database import get_db

# ====================================================
# CONFIGURAÇÃO DA PÁGINA
# ====================================================
st.set_page_config(
    page_title="Totale | Login Técnico",
    page_icon="⚡",
    layout="wide",
    initial_sidebar_state="expanded",
)

PAGINA_INICIO = "pages/home.py"
PAGINA_ADMIN = "pages/admin.py"


def direcionar_pagina_inicial() -> None:
    """Abre o landing page compatível com o perfil da sessão autenticada."""
    destino = PAGINA_ADMIN if st.session_state.get("is_admin", False) else PAGINA_INICIO
    st.switch_page(destino)


# ====================================================
# ESTADO DA SESSÃO (ROTEAMENTO)
# ====================================================
if "authenticated" not in st.session_state:
    st.session_state["authenticated"] = False

if "auth_view" not in st.session_state:
    st.session_state["auth_view"] = "login"  # 'login' ou 'trocar_senha'

if st.session_state["authenticated"]:
    direcionar_pagina_inicial()

auth = AuthManager()


# ====================================================
# CSS — LOGIN + SIDEBAR PRATA/CINZA METÁLICO TOTALE
# ====================================================
def injetar_css_login():
    st.markdown(
        textwrap.dedent(
            """
        <style>
        /* Sidebar PRATA / CINZA METÁLICO CLARO */
        section[data-testid="stSidebar"] {
            background: linear-gradient(165deg, #F8F8FA 0%, #F0F0F5 14%, #E8E8ED 28%, #DEDEE6 44%, #D1D1D6 60%, #C7C7CC 76%, #B8B8C0 90%, #AEAEB2 100%) !important;
            border-right: 3px solid #012869 !important;
            box-shadow: inset 1px 0 0 rgba(255,255,255,0.85), 4px 0 24px rgba(1,40,105,0.12) !important;
            position: relative; overflow: hidden;
        }
        section[data-testid="stSidebar"]::before {
            content: ''; position: absolute; top: 0; left: 18%; width: 38%; height: 100%;
            background: linear-gradient(90deg, transparent 0%, rgba(255,255,255,0.20) 35%, rgba(255,255,255,0.45) 50%, rgba(255,255,255,0.20) 65%, transparent 100%);
            transform: skewX(-14deg); pointer-events: none; z-index: 0;
        }
        section[data-testid="stSidebar"]::after {
            content: ''; position: absolute; top: 0; left: 0; right: 0; height: 4px;
            background: linear-gradient(90deg, #012869 0%, #012869 45%, #F37C04 75%, #F37C04 100%); z-index: 99;
        }
        section[data-testid="stSidebar"] > div:first-child { position: relative; z-index: 1; }
        section[data-testid="stSidebar"] p, section[data-testid="stSidebar"] label, section[data-testid="stSidebar"] .stMarkdown, section[data-testid="stSidebar"] span { color: #1C1C1E !important; }
        section[data-testid="stSidebar"] h1, section[data-testid="stSidebar"] h2, section[data-testid="stSidebar"] h3 { color: #012869 !important; font-weight: 800 !important; }
        section[data-testid="stSidebar"] hr { border: none !important; height: 1px !important; background: linear-gradient(90deg, transparent, rgba(1,40,105,0.18), rgba(243,124,4,0.55), rgba(1,40,105,0.18), transparent) !important; }
        
        .sidebar-login-brand { background: linear-gradient(145deg, rgba(255,255,255,0.95), rgba(232,232,237,0.95)); border: 1px solid rgba(1,40,105,0.12); border-left: 4px solid #F37C04; border-radius: 14px; padding: 18px 16px; margin: 8px 0 12px 0; box-shadow: 0 8px 20px rgba(1,40,105,0.08), inset 0 1px 0 rgba(255,255,255,0.95); }
        .sidebar-login-brand .brand { font-size: 11px; font-weight: 800; letter-spacing: 2px; text-transform: uppercase; color: #F37C04; margin-bottom: 8px; }
        .sidebar-login-brand .title { color: #012869; font-weight: 800; font-size: 18px; margin: 0 0 6px 0; }
        .sidebar-login-brand .sub { color: #64748B; font-size: 12px; font-weight: 600; margin: 0; }
        .sidebar-login-footer { text-align: center; font-size: 10px; color: #636366; margin-top: 16px; letter-spacing: 1.2px; font-weight: 600; }
        .sidebar-login-footer b { color: #F37C04; }
        
        .login-header { text-align: center; padding: 1.5rem 0 2.2rem 0; }
        .login-header h1 { color: #012869; font-size: 2.5rem; font-weight: 900; letter-spacing: -1px; margin-bottom: 0; text-shadow: 2px 2px 4px rgba(0,0,0,0.06); }
        .login-header h1 span { color: #F37C04; }
        .login-header p { color: #64748B; font-size: 1.1rem; font-weight: 600; margin-top: -5px; letter-spacing: 1px; text-transform: uppercase; }
        
        /* Estilo Formulários */
        [data-testid="stForm"] { background: linear-gradient(165deg, #FFFFFF 0%, #F8FAFC 45%, #E2E8F0 100%) !important; border: 1px solid #CBD5E1 !important; border-top: 4px solid #F37C04 !important; border-radius: 14px !important; padding: 2.2rem 1.8rem !important; box-shadow: 0 12px 30px rgba(0, 0, 0, 0.08) !important; }
        [data-testid="stForm"] p, [data-testid="stForm"] label { color: #1E293B !important; font-weight: 700 !important; font-size: 14px !important; }
        [data-testid="stForm"] [data-baseweb="input"] { background-color: #FFFFFF !important; border: 1px solid #CBD5E1 !important; border-radius: 8px !important; box-shadow: inset 0 1px 2px rgba(0,0,0,0.03) !important; }
        [data-testid="stForm"] input { color: #0F172A !important; font-weight: 600 !important; font-size: 15px !important; background-color: #FFFFFF !important; }
        [data-testid="stForm"] input::placeholder { color: #94A3B8 !important; }
        [data-testid="stForm"] [data-baseweb="input"]:focus-within { border-color: #F37C04 !important; box-shadow: 0 0 0 3px rgba(243,124,4,0.25) !important; }
        [data-testid="stForm"] button[type="submit"] { background: linear-gradient(135deg, #012869 0%, #023a8c 100%) !important; color: #FFFFFF !important; border: 1px solid #012869 !important; border-radius: 8px !important; font-weight: 800 !important; letter-spacing: 1px !important; text-transform: uppercase !important; padding: 0.6rem !important; margin-top: 1rem !important; transition: all 0.3s ease !important; }
        [data-testid="stForm"] button[type="submit"]:hover { background: linear-gradient(135deg, #F37C04 0%, #ff8f1f 100%) !important; border-color: #F37C04 !important; transform: translateY(-2px); box-shadow: 0 8px 20px rgba(243,124,4,0.35) !important; }
        
        /* Tabela e Inputs Secundários */
        [data-testid="stMain"] div:not([data-testid="stForm"]) [data-baseweb="input"] { background-color: #FFFFFF !important; border: 1px solid #CBD5E1 !important; border-radius: 8px !important; }
        [data-testid="stMain"] div:not([data-testid="stForm"]) input { color: #0F172A !important; background-color: #FFFFFF !important; }
        [data-testid="stMain"] div:not([data-testid="stForm"]) [data-baseweb="input"]:focus-within { border-color: #012869 !important; box-shadow: 0 0 0 3px rgba(1,40,105,0.15) !important; }
        .tabela-info { background: #F8FAFC; border: 1px solid #E2E8F0; border-left: 4px solid #012869; padding: 1rem 1.2rem; border-radius: 8px; margin-bottom: 1.2rem; }
        
        /* Botão Secundário */
        button[kind="secondary"] {
            color: #64748B !important; font-weight: 600 !important; background: transparent !important;
            border: 1px solid #CBD5E1 !important; border-radius: 8px !important; padding: 0.5rem !important;
            transition: all 0.2s ease;
        }
        button[kind="secondary"]:hover { color: #F37C04 !important; border-color: #F37C04 !important; background: #FFF8F0 !important;}

        /* OCULTA TODOS OS BOTÕES DE NAVEGAÇÃO NA TELA DE LOGIN */
        section[data-testid="stSidebar"] [data-testid="stSidebarNav"] {
            display: none !important;
            visibility: hidden !important;
            height: 0 !important;
        }
        </style>
        """
        ).strip(),
        unsafe_allow_html=True,
    )


def render_sidebar_login() -> None:
    with st.sidebar:
        st.markdown(
            textwrap.dedent(
            """
            <div class="sidebar-login-brand">
                <div class="brand">⚡ Totale · Portal</div>
                <p class="title">Acesso do Técnico</p>
                <p class="sub">Faça login para ver sua produção e indicadores.</p>
            </div>
            """
        ).strip(),
            unsafe_allow_html=True,
        )
        st.divider()
        st.markdown("**Como entrar**")
        st.caption(
            "Use seu **User** (ex: DENIS.ADMIN) ou **Login RE** (ex: 7959) e a senha cadastrada."
        )
        st.divider()
        st.markdown(
            '<div class="sidebar-login-footer">POWERED BY <b>TOTALE</b></div>',
            unsafe_allow_html=True,
        )


def _normalizar_nome_busca(valor: object) -> str:
    texto = str(valor).strip().upper()
    if texto.lower() in {"", "nan", "none", "<na>"}:
        return ""
    texto = " ".join(texto.split())
    return "".join(
        char for char in unicodedata.normalize("NFKD", texto)
        if not unicodedata.combining(char)
    )


def _buscar_conta_por_nome(nome: str) -> list[dict[str, str]]:
    """Busca por nome completo, sem listar nem retornar senhas dos usuários."""
    db = get_db()
    usuarios = db.get_users_dataframe()
    if usuarios is None or usuarios.empty:
        return []

    coluna_nome = next(
        (col for col in usuarios.columns if _normalizar_nome_busca(col) in {"TECNICO", "NOME", "COLABORADOR"}),
        None,
    )
    if not coluna_nome:
        return []
    alvo = _normalizar_nome_busca(nome)
    nomes_normalizados = usuarios[coluna_nome].map(_normalizar_nome_busca)
    correspondencias = usuarios[nomes_normalizados.str.contains(alvo, regex=False, na=False)]
    if len(correspondencias) != 1:
        return []

    linha = correspondencias.iloc[0]
    conta = {}
    for campo in ("Login RE", "User"):
        conta[campo] = normalizar_identificador_usuario(linha.get(campo, ""))
    return [conta]


# ====================================================
# TELA 1: LOGIN
# ====================================================
def tela_login() -> None:
    _col_vazia_esq, col_form, _col_vazia_dir = st.columns(
        [1, 2.2, 1], gap="large"
    )

    with col_form:
        with st.form("login_form"):
            st.markdown(
                "<h3 style='color:#012869;margin-bottom:1.2rem;font-size:20px;font-weight:800;'>🔑 Acesso Restrito</h3>",
                unsafe_allow_html=True,
            )
            identifier = st.text_input(
                "User ou Login RE", placeholder="Ex: DENIS.ADMIN ou 7959"
            )
            password = st.text_input("Senha", type="password", placeholder="••••••••")
            submit = st.form_submit_button("AUTENTICAR", width="stretch")

            if submit:
                if not identifier or not password:
                    st.error("⚠️ Preencha todos os campos!")
                else:
                    with st.spinner("Autenticando..."):
                        success, message = auth.login(identifier, password)
                    if success:
                        if st.session_state.get("force_password_change", False):
                            st.rerun()
                        direcionar_pagina_inicial()
                    else:
                        st.error(f"❌ {message}")

        with st.expander("🔎 Não sabe seu User ou Login RE? Pesquise pelo nome"):
            st.caption("Digite seu nome ou parte dele (mínimo de 4 caracteres). Só exibimos o resultado quando há um único cadastro correspondente; senhas nunca são mostradas.")
            nome_busca = st.text_input("Nome completo", key="busca_nome_acesso")
            buscar = st.button("Buscar User e Login RE", key="buscar_identificadores_login")
            if buscar:
                tentativas = int(st.session_state.get("busca_nome_tentativas", 0))
                if tentativas >= 5:
                    st.warning("Limite de buscas atingido nesta sessão. Fale com seu supervisor.")
                elif len(_normalizar_nome_busca(nome_busca)) < 4:
                    st.warning("Informe o nome completo (mínimo de 4 caracteres).")
                else:
                    st.session_state["busca_nome_tentativas"] = tentativas + 1
                    try:
                        contas = _buscar_conta_por_nome(nome_busca)
                    except Exception:
                        contas = []
                    if len(contas) == 1 and (contas[0]["Login RE"] or contas[0]["User"]):
                        st.success("Cadastro encontrado. Use um destes identificadores para entrar:")
                        col_user, col_login_re = st.columns(2)
                        col_user.text_input(
                            "User", value=contas[0]["User"], disabled=True,
                            key=f"user_encontrado_{tentativas + 1}",
                        )
                        col_login_re.text_input(
                            "Login RE", value=contas[0]["Login RE"], disabled=True,
                            key=f"login_re_encontrado_{tentativas + 1}",
                        )
                    else:
                        st.info("Não foi possível localizar um cadastro único com esse nome. Confira a grafia ou fale com seu supervisor.")
        st.markdown("<br>", unsafe_allow_html=True)
        if st.button("Deseja alterar sua senha?", width="stretch"):
            st.session_state["auth_view"] = "trocar_senha"
            st.rerun()



# ====================================================
# TELA 2: TROCAR SENHA
# ====================================================
def tela_trocar_senha() -> None:
    _col_vazia_esq, col_form, _col_vazia_dir = st.columns(
        [1, 2.2, 1], gap="large"
    )

    with col_form:
        with st.form("reset_form"):
            st.markdown(
                "<h3 style='color:#012869;margin-bottom:0.5rem;font-size:20px;font-weight:800;'>🔄 Alterar Senha</h3>",
                unsafe_allow_html=True,
            )
            st.markdown(
                "<p style='color:#64748B;font-size:13px;margin-bottom:1.2rem;'>É necessário informar a senha atual para criar uma nova.</p>",
                unsafe_allow_html=True,
            )
            st.caption(
                "Se a conta ainda usar uma senha legada, a validação atual a migrará "
                "para Bcrypt antes de salvar a nova senha."
            )

            primeiro_acesso = bool(st.session_state.get("force_password_change", False))
            if primeiro_acesso:
                info_usuario = st.session_state.get("user_info", {}) or {}
                identifier = str(info_usuario.get("login_re") or info_usuario.get("user") or "")
                st.info("Primeiro acesso: altere a senha temporária para liberar o portal.")
                st.text_input("Conta autenticada", value=identifier, disabled=True)
            else:
                identifier = st.text_input(
                    "Seu User ou Login RE",
                    placeholder="Ex: DENIS.ADMIN ou 7959",
                )
            old_pass = st.text_input(
                "Senha Atual", type="password", placeholder="Digite sua senha atual"
            )
            new_pass = st.text_input(
                "Nova Senha", type="password", placeholder="Mínimo 6 caracteres"
            )
            confirm_pass = st.text_input(
                "Confirme a Nova Senha",
                type="password",
                placeholder="Repita a nova senha",
            )
            submit = st.form_submit_button(
                "SALVAR NOVA SENHA", width="stretch"
            )

            if submit:
                if not identifier or not old_pass or not new_pass or not confirm_pass:
                    st.error("⚠️ Preencha todos os campos!")
                elif new_pass != confirm_pass:
                    st.error("⚠️ As novas senhas não coincidem!")
                elif len(new_pass) < 6:
                    st.error("⚠️ A nova senha deve ter pelo menos 6 caracteres!")
                else:
                    with st.spinner("Validando dados..."):
                        is_valid_user, _auth_message = auth.validar_senha(
                            identifier, old_pass, migrar_legado=True
                        )

                    if not is_valid_user:
                        st.error("❌ A senha atual informada está incorreta.")
                    else:
                        success, message = auth.update_password(identifier, new_pass)

                        if success:
                            st.success(
                                "✅ Senha alterada com sucesso! Redirecionando..."
                            )
                            time.sleep(1.5)
                            auth.logout()
                            st.rerun()
                        else:
                            st.error(f"❌ Erro ao alterar senha: {message}")

        st.markdown(
            "<p style='text-align:center;font-size:12px;color:#94A3B8;margin-top:10px;'>Esqueceu sua senha? Solicite o reset ao seu supervisor.</p>",
            unsafe_allow_html=True,
        )
        if st.button("← Voltar para o Login", width="stretch"):
            auth.logout()
            st.rerun()



# ====================================================
# RENDERIZAÇÃO PRINCIPAL
# ====================================================
injetar_css_login()
render_sidebar_login()

st.markdown(
    textwrap.dedent(
            """
    <div class="login-header">
        <h1>⚡ TOTALE<span>.</span></h1>
        <p>Portal Operacional do Técnico</p>
    </div>
    """
        ).strip(),
    unsafe_allow_html=True,
)

if st.session_state["auth_view"] == "login":
    tela_login()
else:
    tela_trocar_senha()
