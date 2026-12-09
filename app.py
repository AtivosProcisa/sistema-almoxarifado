import streamlit as st
import pandas as pd
from datetime import datetime
import importlib

st.set_page_config(page_title="Gestão de Ativos e Ferramental - PROCISA", layout="wide")
st.markdown("<style>div.block-container{padding-top: 2.8rem; padding-bottom: 1rem;}</style>", unsafe_allow_html=True)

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
        perfil_bruto = str(match.iloc[0]['perfil']).strip()
        if perfil_bruto.lower() == "bloqueado":
            st.error("⛔ Seu acesso está bloqueado. Contate o Supervisor do Almoxarifado.")
            return
        perfil_norm = normalizar_perfil(perfil_bruto)
        st.session_state.logged_in = True
        st.session_state.usuario = match.iloc[0]['usuario']
        st.session_state.nome_real = match.iloc[0]['nome']
        st.session_state.perfil = perfil_norm
        registrar_log_auditoria("LOGIN", u_clean, f"Acesso realizado com perfil '{perfil_norm}'.")
        st.rerun()
    else:
        st.error("Usuário ou senha incorretos!")

def fazer_logout():
    registrar_log_auditoria("LOGOUT", st.session_state.usuario, "Usuário encerrou a sessão.")
    st.session_state.logged_in = False
    st.session_state.usuario = None
    st.session_state.perfil = None
    st.session_state.nome_real = None
    st.session_state.modulo_ativo = None
    st.session_state.pdf_termo_pronto = None
    st.session_state.msg_sucesso = None
    st.rerun()

if not st.session_state.logged_in:
    st.markdown("<h1 style='text-align: center;'>🔐 Acesso Restrito</h1>", unsafe_allow_html=True)
    st.markdown("<p style='text-align: center;'>Sistema Integrado de Ativos e Ferramental (PROCISA)</p>", unsafe_allow_html=True)
    col1, col2, col3 = st.columns([1, 1, 1])
    with col2:
        with st.form("form_login"):
            usuario_input = st.text_input("Usuário / Matrícula")
            senha_input = st.text_input("Senha", type="password")
            if st.form_submit_button("Entrar no Sistema", use_container_width=True):
                fazer_login(usuario_input, senha_input)
        exibir_marca_desenvolvedor()
    st.stop()

perfil_user = normalizar_perfil(st.session_state.perfil)
st.session_state.perfil = perfil_user

badge_perfil = {
    "Supervisor": "👑 Nível 1 | Supervisor (Admin)",
    "Armazenista": "📦 Nível 2 | Armazenista (Operacional)",
    "Operação Procisa": "👷 Nível 3 | Operação Procisa (Solicitante)"
}.get(perfil_user, perfil_user)

st.sidebar.title(f"Olá, {st.session_state.nome_real}")
st.sidebar.caption(badge_perfil)

col_sb1, col_sb2 = st.sidebar.columns(2)
with col_sb1:
    if st.button("🔄 Atualizar", use_container_width=True):
        st.cache_data.clear()
        st.rerun()
with col_sb2:
    st.button("🚪 Sair", on_click=fazer_logout, use_container_width=True)

st.sidebar.markdown("---")
segmento = st.sidebar.radio(
    "Ambiente Operacional:",
    ["📦 Equipamentos & Ativos", "🛠️ Ferramental Usado / Reutilizável"],
    key="segmento_ativo"
)
st.sidebar.markdown("---")

opcoes_menu = []
if segmento.startswith("📦"):
    st.sidebar.subheader("Módulos: Equipamentos")
    if perfil_user == "Supervisor":
        opcoes_menu = [
            "📈 Dashboard Gráficos",
            "📋 Painel (Controle de Equipamentos)",
            "📝 Solicitação de Movimentação",
            "✅ Central de Validações / Aprovações",
            "📄 Gestão de Termos e Divergências",
            "🔬 Diagnóstico (Laboratório)",
            "📷 Modo Operador (QR Code / Endereço)",
            "🚨 Roubo, Sem Giro e Descarte",
            "👥 Gestão de Usuários (Admin)",
            "🛡️ Auditoria Geral (Total)"
        ]
    elif perfil_user == "Armazenista":
        opcoes_menu = [
            "📈 Dashboard Gráficos",
            "📋 Painel (Controle de Equipamentos)",
            "📝 Solicitação de Movimentação",
            "✅ Central de Validações (Execução)",
            "📄 Gestão de Termos e Divergências",
            "🔬 Diagnóstico (Laboratório)",
            "📷 Modo Operador (QR Code / Endereço)",
            "🚨 Roubo, Sem Giro e Descarte",
            "🛡️ Auditoria (Consulta)"
        ]
    else:  # Operação Procisa
        opcoes_menu = [
            "📈 Dashboard Gráficos",
            "📋 Painel (Consulta de Equipamentos)",
            "📝 Solicitar Movimentação",
            "🚨 Comunicar Roubo / Furto",
            "🛡️ Minhas Movimentações"
        ]
else:
    st.sidebar.subheader("Módulos: Ferramental Usado")
    if perfil_user == "Supervisor":
        opcoes_menu = [
            "📈 Dashboard Gráficos",
            "📋 Painel (Controle Operacional)",
            "📷 Modo Operador (QR Code / Endereço)",
            "🔍 Inspeção, Triagem e Movimentação",
            "👷 Controle de Cautela (Entrega/Devolução)",
            "🔧 Manutenção, Obsolescência e Baixa",
            "⚖️ Divergência D365 x Saldo Operacional",
            "👥 Gestão de Usuários (Admin)",
            "🛡️ Auditoria Geral (Total)"
        ]
    elif perfil_user == "Armazenista":
        opcoes_menu = [
            "📈 Dashboard Gráficos",
            "📋 Painel (Controle Operacional)",
            "📷 Modo Operador (QR Code / Endereço)",
            "🔍 Inspeção, Triagem e Movimentação",
            "👷 Controle de Cautela (Entrega/Devolução)",
            "🔧 Manutenção e Segregação",
            "⚖️ Divergência D365 x Saldo Operacional",
            "🛡️ Auditoria (Consulta)"
        ]
    else:  # Operação Procisa
        opcoes_menu = [
            "📈 Dashboard Gráficos",
            "📋 Painel (Consulta Ferramental)",
            "🛡️ Minhas Movimentações"
        ]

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

selecao = st.session_state.modulo_ativo

if selecao:
    # Módulos compartilhados entre os dois ambientes
    if selecao.startswith("👥"):
        gestor.render_modulo_usuarios(df_usuarios)
    elif selecao.startswith("🛡️"):
        dfs_todos = [df_ativos, df_mov, df_termos, df_diverg, df_logs, df_usuarios, df_empregados]
        gestor.render_modulo_auditoria(*dfs_todos)
    elif segmento.startswith("📦"):
        # Ambiente: Equipamentos & Ativos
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
        # Ambiente: Ferramental Usado / Reutilizável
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
