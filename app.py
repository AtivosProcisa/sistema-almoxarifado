import streamlit as st
import pandas as pd
from datetime import datetime
import importlib

st.set_page_config(
    page_title="Gestão de Ativos e Ferramental - PROCISA",
    layout="wide",
    initial_sidebar_state="auto"
)

import nuvem
import pdf_termo
import operacao
import gestor
import ferramental
import governanca_eqp
import dashboard_graficos

importlib.reload(nuvem)
importlib.reload(pdf_termo)
importlib.reload(operacao)
importlib.reload(gestor)
importlib.reload(ferramental)
importlib.reload(governanca_eqp)
importlib.reload(dashboard_graficos)

supabase = nuvem.supabase
carregar_dados = nuvem.carregar_dados
carregar_dados_ferramental = nuvem.carregar_dados_ferramental
registrar_log_auditoria = nuvem.registrar_log_auditoria
exibir_marca_desenvolvedor = nuvem.exibir_marca_desenvolvedor
normalizar_perfil = getattr(nuvem, 'normalizar_perfil', lambda p: p)
parse_permissoes_usuario = getattr(nuvem, 'parse_permissoes_usuario', lambda p, raw="": {})
obter_permissao = getattr(nuvem, 'obter_permissao', lambda acao: False)

# ==========================================
# DETECÇÃO AUTOMÁTICA DE SMARTPHONE + CSS
# ==========================================
def detectar_smartphone():
    try:
        ua = str(st.context.headers.get("User-Agent", "") or "").lower()
        termos_mobile = (
            "android", "iphone", "ipad", "ipod", "mobile",
            "windows phone", "opera mini", "iemobile", "blackberry"
        )
        return any(t in ua for t in termos_mobile)
    except Exception:
        return False

if 'modo_mobile' not in st.session_state:
    st.session_state.modo_mobile = detectar_smartphone()

is_mobile = bool(st.session_state.modo_mobile)

if is_mobile:
    st.markdown("""
    <style>
        div.block-container {
            padding-top: 1.2rem !important;
            padding-bottom: 1.5rem !important;
            padding-left: 0.75rem !important;
            padding-right: 0.75rem !important;
        }
        [data-testid="stSidebar"], [data-testid="collapsedControl"] {
            display: none !important;
        }
        .stButton > button {
            min-height: 44px !important;
            font-size: 0.92rem !important;
            border-radius: 10px !important;
        }
        h1 { font-size: 1.45rem !important; }
        h2 { font-size: 1.25rem !important; }
        h3 { font-size: 1.10rem !important; }
        .stTabs [data-baseweb="tab-list"] {
            overflow-x: auto !important;
            flex-wrap: nowrap !important;
            gap: 6px !important;
        }
        .stTabs [data-baseweb="tab"] {
            white-space: nowrap !important;
            padding: 8px 12px !important;
        }
        .mob-topbar {
            background: #f8fafc;
            border: 1px solid #e2e8f0;
            border-radius: 12px;
            padding: 10px 14px;
            margin-bottom: 10px;
        }
    </style>
    """, unsafe_allow_html=True)
else:
    st.markdown(
        "<style>div.block-container{padding-top: 2.8rem; padding-bottom: 1rem;}</style>",
        unsafe_allow_html=True
    )

if not supabase:
    st.warning("⚠️ Não foi possível estabelecer conexão com o banco de dados na nuvem.")
    st.stop()

df_ativos, df_mov, df_termos, df_diverg, df_usuarios, df_logs, df_empregados = carregar_dados()
df_fer, df_mov_fer, df_caut_fer, df_manut_fer, df_baixa_fer, df_conc_d365 = carregar_dados_ferramental()

fn_carregar_gov = getattr(nuvem, 'carregar_dados_governanca_eqp', None)
if fn_carregar_gov:
    df_roubo, df_sem_giro, df_descarte = fn_carregar_gov()
else:
    df_roubo, df_sem_giro, df_descarte = pd.DataFrame(), pd.DataFrame(), pd.DataFrame()

# ==========================================
# CONTROLE DE SESSÃO E LOGIN
# ==========================================
if 'logged_in' not in st.session_state:
    st.session_state.logged_in = False
    st.session_state.usuario = None
    st.session_state.perfil = None
    st.session_state.nome_real = None
    st.session_state.permissoes_user = None
    st.session_state.segmento_ativo = "📦 Equipamentos & Ativos"
    st.session_state.modulo_ativo = None
    st.session_state.pdf_termo_pronto = None
    st.session_state.msg_sucesso = None

def fazer_login(usuario, senha):
    if df_usuarios.empty:
        st.error("Tabela de usuários vazia ou sem conexão com o banco.")
        return
    u_clean = str(usuario).strip()
    s_clean = str(senha).strip()
    match = df_usuarios[(df_usuarios['usuario'] == u_clean) & (df_usuarios['senha'] == s_clean)]
    if not match.empty:
        row_u = match.iloc[0]
        perfil_bruto = str(row_u['perfil']).strip()
        if perfil_bruto.lower() == "bloqueado":
            st.error("⛔ Seu acesso está bloqueado. Contate o Supervisor do Almoxarifado.")
            return
        perfil_norm = normalizar_perfil(perfil_bruto)
        st.session_state.logged_in = True
        st.session_state.usuario = row_u['usuario']
        st.session_state.nome_real = row_u['nome']
        st.session_state.perfil = perfil_norm
        st.session_state.permissoes_user = parse_permissoes_usuario(perfil_norm, row_u.get('permissoes', ''))
        modo_txt = "Smartphone" if st.session_state.modo_mobile else "Desktop"
        registrar_log_auditoria("LOGIN", u_clean, f"Acesso realizado ({modo_txt}) com perfil '{perfil_norm}'.")
        st.rerun()
    else:
        st.error("Usuário ou senha incorretos!")

def fazer_logout():
    registrar_log_auditoria("LOGOUT", st.session_state.usuario, "Usuário encerrou a sessão.")
    st.session_state.logged_in = False
    st.session_state.usuario = None
    st.session_state.perfil = None
    st.session_state.nome_real = None
    st.session_state.permissoes_user = None
    st.session_state.modulo_ativo = None
    st.session_state.pdf_termo_pronto = None
    st.session_state.msg_sucesso = None
    st.rerun()

# Tela de Login
if not st.session_state.logged_in:
    st.markdown("<h1 style='text-align: center;'>🔐 Acesso Restrito</h1>", unsafe_allow_html=True)
    st.markdown("<p style='text-align: center;'>Sistema Integrado de Ativos e Ferramental (PROCISA)</p>", unsafe_allow_html=True)
    if is_mobile:
        with st.form("form_login"):
            usuario_input = st.text_input("Usuário / Matrícula")
            senha_input = st.text_input("Senha", type="password")
            if st.form_submit_button("Entrar no Sistema", type="primary", use_container_width=True):
                fazer_login(usuario_input, senha_input)
        exibir_marca_desenvolvedor()
    else:
        col1, col2, col3 = st.columns([1, 1, 1])
        with col2:
            with st.form("form_login"):
                usuario_input = st.text_input("Usuário / Matrícula")
                senha_input = st.text_input("Senha", type="password")
                if st.form_submit_button("Entrar no Sistema", type="primary", use_container_width=True):
                    fazer_login(usuario_input, senha_input)
            exibir_marca_desenvolvedor()
    st.stop()

# Recarrega permissões da sessão se necessário
perfil_user = normalizar_perfil(st.session_state.perfil)
st.session_state.perfil = perfil_user
if not isinstance(st.session_state.get('permissoes_user'), dict):
    u_row = df_usuarios[df_usuarios['usuario'] == st.session_state.usuario] if not df_usuarios.empty else pd.DataFrame()
    raw_p = u_row.iloc[0].get('permissoes', '') if not u_row.empty else ''
    st.session_state.permissoes_user = parse_permissoes_usuario(perfil_user, raw_p)

badge_perfil = {
    "Supervisor": "👑 Nível 1 | Supervisor (Admin)",
    "Armazenista": "📦 Nível 2 | Armazenista (Operacional)",
    "Operação Procisa": "👷 Nível 3 | Operação Procisa (Solicitante)"
}.get(perfil_user, perfil_user)

def obter_opcoes_menu(segmento_atual):
    pode_solicitar = obter_permissao("criar_solicitacao")
    pode_aprovar = obter_permissao("aprovar_solicitacao")
    pode_executar = obter_permissao("executar_mov")
    pode_loc = obter_permissao("alterar_localizacao")
    pode_usuarios = obter_permissao("gestao_usuarios")
    nivel_aud = obter_permissao("auditoria")

    menu = ["📈 Dashboard Gráficos"]
    if segmento_atual.startswith("📦"):
        menu.append("📋 Painel (Controle de Equipamentos)")
        if pode_solicitar:
            menu.append("📝 Solicitação de Movimentação")
        if pode_aprovar or pode_executar:
            lbl_val = "✅ Central de Validações / Aprovações" if pode_aprovar else "✅ Central de Validações (Execução)"
            menu.append(lbl_val)
        if pode_executar or pode_aprovar:
            menu.append("📄 Gestão de Termos e Divergências")
            menu.append("🔬 Diagnóstico (Laboratório)")
        if pode_loc:
            menu.append("📷 Modo Operador (QR Code / Endereço)")
        menu.append("🚨 Roubo, Sem Giro e Descarte" if (pode_executar or pode_aprovar) else "🚨 Comunicar Roubo / Furto")
    else:
        menu.append("📋 Painel (Controle Operacional)" if (pode_executar or pode_aprovar) else "📋 Painel (Consulta Ferramental)")
        if pode_loc:
            menu.append("📷 Modo Operador (QR Code / Endereço)")
        if pode_executar or pode_aprovar:
            menu.append("🔍 Inspeção, Triagem e Movimentação")
            menu.append("👷 Controle de Cautela (Entrega/Devolução)")
            menu.append("🔧 Manutenção, Obsolescência e Baixa" if obter_permissao("aprovar_descarte_baixa") else "🔧 Manutenção e Segregação")
            menu.append("⚖️ Divergência D365 x Saldo Operacional")

    if pode_usuarios:
        menu.append("👥 Gestão de Usuários (Admin)")
    if nivel_aud == "total":
        menu.append("🛡️ Auditoria Geral (Total)")
    elif nivel_aud == "consulta":
        menu.append("🛡️ Auditoria (Consulta)")
    else:
        menu.append("🛡️ Minhas Movimentações")
    return menu

# ==========================================
# NAVEGAÇÃO: MODO SMARTPHONE SIMPLIFICADO VS MODO DESKTOP
# ==========================================
if is_mobile:
    st.markdown(
        f"<div class='mob-topbar'>"
        f"<div style='font-weight:800;font-size:0.95rem;color:#0f172a;'>📱 {st.session_state.nome_real}</div>"
        f"<div style='font-size:0.76rem;color:#475569;'>{badge_perfil}</div>"
        f"</div>",
        unsafe_allow_html=True
    )

    mb1, mb2, mb3 = st.columns(3)
    with mb1:
        if st.button("🔄 Atualizar", use_container_width=True):
            st.cache_data.clear()
            st.rerun()
    with mb2:
        if st.button("💻 Desktop", use_container_width=True):
            st.session_state.modo_mobile = False
            st.rerun()
    with mb3:
        st.button("🚪 Sair", on_click=fazer_logout, use_container_width=True)

    segmento = st.radio(
        "Ambiente:",
        ["📦 Equipamentos & Ativos", "🛠️ Ferramental Usado / Reutilizável"],
        horizontal=True,
        key="segmento_ativo",
        label_visibility="collapsed"
    )

    opcoes_menu = obter_opcoes_menu(segmento)
    if 'modulo_ativo' not in st.session_state or st.session_state.modulo_ativo not in opcoes_menu:
        st.session_state.modulo_ativo = opcoes_menu[0]

    idx_mod = opcoes_menu.index(st.session_state.modulo_ativo)
    modulo_escolhido = st.selectbox("Módulo:", opcoes_menu, index=idx_mod, label_visibility="collapsed")
    if modulo_escolhido != st.session_state.modulo_ativo:
        st.session_state.modulo_ativo = modulo_escolhido
        st.rerun()

    st.markdown("---")
else:
    st.sidebar.title(f"Olá, {st.session_state.nome_real}")
    st.sidebar.caption(badge_perfil)

    col_sb1, col_sb2 = st.sidebar.columns(2)
    with col_sb1:
        if st.button("🔄 Atualizar", use_container_width=True):
            st.cache_data.clear()
            st.rerun()
    with col_sb2:
        st.button("🚪 Sair", on_click=fazer_logout, use_container_width=True)

    if st.sidebar.button("📱 Modo Smartphone", use_container_width=True):
        st.session_state.modo_mobile = True
        st.rerun()

    st.sidebar.markdown("---")
    segmento = st.sidebar.radio(
        "Ambiente Operacional:",
        ["📦 Equipamentos & Ativos", "🛠️ Ferramental Usado / Reutilizável"],
        key="segmento_ativo"
    )
    st.sidebar.markdown("---")

    st.sidebar.subheader("Módulos: Equipamentos" if segmento.startswith("📦") else "Módulos: Ferramental Usado")
    opcoes_menu = obter_opcoes_menu(segmento)

    if 'modulo_ativo' not in st.session_state or st.session_state.modulo_ativo not in opcoes_menu:
        if opcoes_menu:
            st.session_state.modulo_ativo = opcoes_menu[0]

    for opcao in opcoes_menu:
        tipo_botao = "primary" if st.session_state.modulo_ativo == opcao else "secondary"
        if st.sidebar.button(opcao, type=tipo_botao, use_container_width=True):
            st.session_state.modulo_ativo = opcao
            st.rerun()

    st.sidebar.markdown("---")
    st.sidebar.markdown(
        "<div style='text-align: center; color: #888888; font-size: 0.72rem;'>"
        "Desenvolvido por<br><strong>Marcos Paulo Da Veiga Carvalho</strong>"
        "</div>",
        unsafe_allow_html=True
    )

# ==========================================
# ROTEAMENTO DOS MÓDULOS
# ==========================================
selecao = st.session_state.modulo_ativo

if selecao:
    if selecao.startswith("👥"):
        gestor.render_modulo_usuarios(df_usuarios)
    elif selecao.startswith("🛡️"):
        dfs_todos = [df_ativos, df_mov, df_termos, df_diverg, df_logs, df_usuarios, df_empregados]
        gestor.render_modulo_auditoria(*dfs_todos)
    elif segmento.startswith("📦"):
        if selecao.startswith("📈"):
            dashboard_graficos.render_dashboard_graficos(df_ativos, df_mov, df_termos, df_diverg, df_roubo, df_descarte, modo="equipamentos")
        elif selecao.startswith("📋"):
            gestor.render_modulo_dashboard(df_ativos, df_mov, df_termos, df_diverg, df_empregados)
        elif selecao.startswith("📝"):
            operacao.render_modulo_solicitacao(df_ativos, df_empregados)
        elif selecao.startswith("✅"):
            operacao.render_modulo_validacoes(df_ativos, df_mov, df_termos, df_empregados)
        elif selecao.startswith("📄"):
            operacao.render_modulo_termos_divergencias(df_ativos, df_termos, df_diverg, df_empregados)
        elif selecao.startswith("🔬"):
            operacao.render_modulo_laboratorio(df_ativos)
        elif selecao.startswith("📷"):
            operacao.render_operador_qrcode_eqp(df_ativos, df_empregados)
        elif selecao.startswith("🚨"):
            governanca_eqp.render_modulo_governanca_eqp(df_ativos, df_roubo, df_sem_giro, df_descarte)
    else:
        if selecao.startswith("📈"):
            dashboard_graficos.render_dashboard_graficos(df_fer, df_mov_fer, df_caut_fer, None, None, None, modo="ferramental")
        elif selecao.startswith("📋"):
            ferramental.render_painel_ferramental(df_fer, df_mov_fer, df_caut_fer, df_manut_fer, df_baixa_fer, df_conc_d365)
        elif selecao.startswith("📷"):
            ferramental.render_operador_qrcode_fer(df_fer, df_empregados)
        elif selecao.startswith("🔍"):
            ferramental.render_inspecao_movimentacao_fer(df_fer)
        elif selecao.startswith("👷"):
            ferramental.render_cautela_ferramentas(df_fer, df_caut_fer, df_empregados)
        elif selecao.startswith("🔧"):
            ferramental.render_manutencao_baixa_fer(df_fer, df_manut_fer, df_baixa_fer)
        elif selecao.startswith("⚖️"):
            ferramental.render_conciliacao_d365_fer(df_fer, df_conc_d365)
