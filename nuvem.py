import math
import os
import re
import unicodedata
import json
from datetime import datetime
import pandas as pd
import streamlit as st

try:
    from supabase import create_client, Client
except ImportError:
    create_client = None

# ==========================================
# CONEXÃO COM O SUPABASE (COM DIAGNÓSTICO)
# ==========================================
def _conectar_supabase():
    if not create_client:
        st.error("❌ A biblioteca `supabase` não está instalada no ambiente (verifique o `requirements.txt`).")
        return None

    url, key = None, None
    chaves_encontradas = []

    try:
        chaves_encontradas = list(st.secrets.keys())
        for k_url in ("SUPABASE_URL", "supabase_url", "URL_SUPABASE", "URL", "url"):
            if k_url in st.secrets:
                url = st.secrets[k_url]
                break
        for k_key in ("SUPABASE_KEY", "supabase_key", "KEY_SUPABASE", "SUPABASE_ANON_KEY", "KEY", "key"):
            if k_key in st.secrets:
                key = st.secrets[k_key]
                break

        if not (url and key):
            for secao in ("supabase", "SUPABASE", "connections"):
                if secao in st.secrets:
                    bloco = st.secrets[secao]
                    if secao == "connections" and "supabase" in bloco:
                        bloco = bloco["supabase"]
                    url = url or bloco.get("url") or bloco.get("URL") or bloco.get("SUPABASE_URL") or bloco.get("supabase_url")
                    key = key or bloco.get("key") or bloco.get("KEY") or bloco.get("SUPABASE_KEY") or bloco.get("supabase_key") or bloco.get("anon_key")
    except Exception as e:
        st.error(f"❌ Erro ao ler `st.secrets`: {e}")

    url = url or os.environ.get("SUPABASE_URL")
    key = key or os.environ.get("SUPABASE_KEY")

    if not url or not key:
        st.error(f"❌ Credenciais não localizadas. Chaves encontradas em Secrets: `{chaves_encontradas}`")
        return None

    try:
        return create_client(str(url).strip(), str(key).strip())
    except Exception as e:
        st.error(f"❌ Erro ao conectar no Supabase: {e}")
        return None

supabase = _conectar_supabase()

# ==========================================
# CONSTANTES DE COLUNAS E LISTAS PADRÃO
# ==========================================
COLUNAS_ATIVOS = [
    'item', 'valor', 'equipamento', 'marca', 'modelo', 'numero_serie',
    'patrimonio', 'cautela', 'enderecamento_01', 'enderecamento_02',
    'projeto', 'coordenacao', 'nf_procisa', 'atualizado_em',
    'condicoes_para_uso', 'acessorios', 'status_sistema',
    'status_cadastro', 'motivo_invalidacao'
]

LISTA_STATUS_CADASTRO = [
    "Válido",
    "Pendente de Regularização",
    "Invalidado"
]

LISTA_MOTIVOS_INVALIDACAO = [
    "Duplicidade de cadastro",
    "Equipamento inexistente",
    "Erro de identificação",
    "Inclusão indevida",
    "Outros motivos"
]

COLUNAS_MOV = [
    'id_mov', 'data_hora', 'tipo_mov', 'patrimonio', 'origem', 'destino',
    'solicitante', 'matricula_solicitante', 'autorizador', 'status_mov',
    'nf_procisa', 'projeto', 'coordenacao', 'data_efetiva'
]

COLUNAS_TERMOS = [
    'id_termo', 'patrimonio', 'responsavel', 'matricula', 'unidade',
    'data_emissao', 'data_baixa', 'status_termo'
]

COLUNAS_DIVERG = [
    'id_divergencia', 'data_registro', 'patrimonio', 'tipo_divergencia',
    'status_resolucao', 'analista_responsavel', 'observacoes'
]

COLUNAS_EMPREGADOS = ['matricula', 'nome', 'cpf', 'rg', 'projeto', 'unidade']
COLUNAS_USUARIOS = ['usuario', 'senha', 'perfil', 'nome', 'permissoes']

COLUNAS_FERRAMENTAS = [
    'id_controle', 'codigo_d365', 'descricao_d365', 'descricao_ferramenta',
    'categoria', 'marca', 'modelo', 'numero_serie', 'patrimonio',
    'quantidade', 'unidade', 'condicao_fisica', 'status_operacional',
    'localizacao', 'enderecamento_01', 'enderecamento_02',
    'responsavel_atual', 'matricula', 'projeto', 'coordenacao',
    'data_entrada', 'data_entrega', 'data_devolucao', 'ultima_movimentacao',
    'dias_sem_movimentacao', 'data_ultima_inspecao', 'proxima_inspecao',
    'valor_referencia', 'custo_acumulado_manutencao', 'quantidade_manutencoes',
    'motivo_segregacao', 'destinacao_final', 'documento_referencia', 'observacoes'
]

COLUNAS_MOV_FER = [
    'id_movimento', 'data', 'id_fer', 'codigo_d365', 'tipo_movimento',
    'localizacao_origem', 'localizacao_destino', 'responsavel_origem',
    'responsavel_destino', 'projeto', 'quantidade', 'documento',
    'usuario_registro', 'observacao'
]

COLUNAS_CAUT_FER = [
    'id_cautela', 'id_fer', 'codigo_d365', 'colaborador', 'matricula',
    'projeto', 'coordenacao', 'data_entrega', 'condicao_entrega',
    'data_prevista_devolucao', 'data_efetiva_devolucao', 'condicao_devolucao',
    'status', 'observacao'
]

COLUNAS_MANUT_FER = [
    'id_manut', 'id_fer', 'data_envio', 'defeito_informado',
    'fornecedor_oficina', 'numero_os', 'valor_manutencao', 'data_retorno',
    'resultado', 'condicao_apos_manutencao', 'liberado_utilizacao', 'observacoes'
]

COLUNAS_BAIXA_FER = [
    'id_baixa', 'id_fer', 'data_baixa', 'motivo', 'responsavel',
    'documento', 'destinacao_final', 'observacoes'
]

COLUNAS_CONC_D365 = [
    'codigo_d365', 'descricao_d365', 'saldo_d365', 'saldo_operacional_usados',
    'diferenca', 'situacao', 'atualizado_em'
]

COLUNAS_ROUBO_FURTO = [
    'id_ocorrencia', 'equipamento', 'fabricante_modelo', 'numero_serie', 'patrimonio',
    'base_localizacao', 'responsavel', 'data_ocorrencia', 'tipo', 'num_bo',
    'data_bo', 'anexo_bo', 'status', 'data_baixa', 'observacao'
]

COLUNAS_SEM_GIRO = [
    'id_registro', 'equipamento', 'marca_modelo', 'numero_serie', 'patrimonio',
    'base', 'data_ultima_mov', 'dias_sem_giro', 'faixa_aging', 'motivo_segregacao',
    'condicao', 'destinacao_proposta', 'data_segregacao', 'responsavel',
    'aprovacao', 'data_aprovacao', 'status', 'data_baixa', 'observacao'
]

COLUNAS_DESCARTE_EQP = [
    'id_registro', 'data_segregacao', 'base', 'localizacao_fisica', 'tipo_equipamento',
    'marca', 'modelo', 'numero_serie', 'patrimonio', 'estado_conservacao',
    'motivo_segregacao', 'destinacao_proposta', 'data_avaliacao', 'responsavel_avaliacao',
    'evidencia', 'aprovacao_descarte', 'aprovador', 'data_aprovacao', 'status',
    'data_descarte', 'comprovante', 'data_baixa', 'observacoes'
]

LISTA_CONDICAO_FISICA = [
    "NOVO", "USADO - BOM", "USADO - REGULAR", "EM INSPEÇÃO",
    "EM MANUTENÇÃO", "COM DEFEITO", "SEGREGADO", "OBSOLETO", "DESCARTE"
]

LISTA_STATUS_OPERACIONAL = [
    "DISPONÍVEL", "EM CAUTELA", "EM INSPEÇÃO", "EM MANUTENÇÃO",
    "BLOQUEADO", "AGUARDANDO DECISÃO", "AGUARDANDO DESCARTE", "TRANSFERIDO", "BAIXADO"
]

LISTA_LOCALIZACOES_FER = [
    "USADO-DISP", "USADO-INSPECAO", "USADO-MANUT", "USADO-DEFEITO",
    "USADO-SEGREGADO", "USADO-OBSOLETO", "USADO-DESCARTE", "CAMPO / COLABORADOR", "BAIXADO / DESCARTADO"
]

LISTA_TIPOS_MOV_FER = [
    "ENTRADA", "DEVOLUÇÃO", "ENTREGA", "CAUTELA", "TRANSFERÊNCIA",
    "ENVIO PARA MANUTENÇÃO", "RETORNO DE MANUTENÇÃO", "LIBERAÇÃO",
    "SEGREGAÇÃO", "BAIXA", "DESCARTE"
]

# ==========================================
# UTILITÁRIOS DE TEXTO, MATRÍCULA, VALIDAÇÃO E DATAS
# ==========================================
def is_cadastro_invalidado(row):
    """Retorna True se o registro estiver marcado como CADASTRO INVALIDADO ou status_cadastro = Invalidado."""
    st_sis = str(row.get('status_sistema', '') or '').strip().upper()
    st_cad = str(row.get('status_cadastro', '') or '').strip().upper()
    return st_sis in {'CADASTRO INVALIDADO', 'INATIVADO'} or st_cad == 'INVALIDADO'

def normalizar_nome_coluna(col):
    txt = str(col or "").strip().lower()
    txt = unicodedata.normalize('NFKD', txt).encode('ASCII', 'ignore').decode('ASCII')
    txt = re.sub(r'[^a-z0-9]+', '_', txt).strip('_')
    return txt

def limpar_texto_matricula(val):
    if val is None or pd.isna(val):
        return ""
    txt = str(val).strip()
    if txt.lower() in {'none', 'nan', 'null', 'nat'}:
        return ""
    if txt.endswith(".0"):
        txt = txt[:-2]
    return txt.strip()

def matricula_valida(val):
    return len(limpar_texto_matricula(val)) > 0

def calcular_dias_sem_mov(data_str):
    txt = str(data_str or "").strip()
    if not txt or txt.lower() in {'none', 'nan', 'null', 'nat'}:
        return "0"
    formatos = ("%Y-%m-%d", "%d/%m/%Y", "%Y-%m-%d %H:%M:%S", "%d/%m/%Y %H:%M:%S")
    for fmt in formatos:
        try:
            dt = datetime.strptime(txt[:len(fmt) + 2].strip(), fmt)
            return str(max(0, (datetime.now() - dt).days))
        except Exception:
            continue
    return "0"

def exibir_marca_desenvolvedor():
    st.markdown(
        "<div style='text-align: right; color: #94a3b8; font-size: 0.72rem; margin-top: 18px;'>"
        "Desenvolvido por <strong>Marcos Paulo Da Veiga Carvalho</strong>"
        "</div>",
        unsafe_allow_html=True
    )

# ==========================================
# LEITURA PAGINADA E ENVIO EM LOTES (100 REGISTROS POR LOTE)
# ==========================================
def _ler_tabela_segura(nome_tabela, colunas_esperadas):
    if not supabase:
        return pd.DataFrame(columns=colunas_esperadas)
    try:
        todos_dados = []
        tamanho_pagina = 1000
        inicio = 0
        while True:
            resp = supabase.table(nome_tabela).select("*").range(inicio, inicio + tamanho_pagina - 1).execute()
            lote = resp.data or []
            todos_dados.extend(lote)
            if len(lote) < tamanho_pagina:
                break
            inicio += tamanho_pagina

        if not todos_dados:
            return pd.DataFrame(columns=colunas_esperadas)

        df = pd.DataFrame(todos_dados)
        for col in colunas_esperadas:
            if col not in df.columns:
                df[col] = "Válido" if col == "status_cadastro" else ""
        return df.fillna("")
    except Exception:
        return pd.DataFrame(columns=colunas_esperadas)

def salvar_dados_massa(nome_tabela, df_novo, colunas_tabela, tamanho_lote=100):
    if not supabase:
        st.error("Sem conexão com o Supabase.")
        return False
    try:
        df_envio = df_novo.copy()
        df_envio = df_envio.loc[:, ~df_envio.columns.duplicated()]

        for col in colunas_tabela:
            if col not in df_envio.columns:
                df_envio[col] = "Válido" if col == "status_cadastro" else ""

        df_envio = df_envio[colunas_tabela].copy()

        def _limpar_valor_json(v):
            if v is None:
                return ""
            if isinstance(v, float) and (math.isnan(v) or math.isinf(v)):
                return ""
            if pd.isna(v):
                return ""
            txt = str(v).strip()
            if txt.lower() in {"nan", "none", "null", "nat", "inf", "-inf"}:
                return ""
            return txt

        for col in colunas_tabela:
            df_envio[col] = df_envio[col].map(_limpar_valor_json)

        chave_pk = None
        for cand in ('patrimonio', 'matricula', 'id_controle', 'codigo_d365'):
            if cand in df_envio.columns:
                chave_pk = cand
                break

        if chave_pk:
            df_envio = df_envio[df_envio[chave_pk] != ""]
            df_envio = df_envio.drop_duplicates(subset=[chave_pk], keep='last')

        registros = df_envio.to_dict(orient="records")
        total = len(registros)
        if total == 0:
            return True

        barra = st.progress(0, text=f"Enviando 0 de {total} registros...")
        for i in range(0, total, tamanho_lote):
            lote = registros[i : i + tamanho_lote]
            try:
                if chave_pk:
                    supabase.table(nome_tabela).upsert(lote, on_conflict=chave_pk).execute()
                else:
                    supabase.table(nome_tabela).upsert(lote).execute()
            except Exception as err_lote:
                barra.empty()
                st.error(f"Erro no lote {i+1} a {min(i+tamanho_lote, total)} ({nome_tabela}): {err_lote}")
                return False

            enviados = min(i + tamanho_lote, total)
            barra.progress(enviados / max(1, total), text=f"Enviando {enviados} de {total} registros...")

        barra.empty()
        st.cache_data.clear()
        return True
    except Exception as e:
        st.error(f"Erro ao salvar dados em massa ({nome_tabela}): {e}")
        return False

def expurgar_linhas_nulas_nuvem():
    if not supabase:
        return
    try:
        for val_inv in ["", "nan", "None", "null"]:
            supabase.table('ativos_master').delete().eq('patrimonio', val_inv).execute()
            supabase.table('empregados').delete().eq('matricula', val_inv).execute()
    except Exception:
        pass

# ==========================================
# CARREGAMENTO DE DADOS (COM CACHE)
# ==========================================
@st.cache_data(ttl=5)
def carregar_dados():
    df_ativos = _ler_tabela_segura('ativos_master', COLUNAS_ATIVOS)
    df_mov = _ler_tabela_segura('movimentacoes', COLUNAS_MOV)
    df_termos = _ler_tabela_segura('termos', COLUNAS_TERMOS)
    df_diverg_all = _ler_tabela_segura('divergencias', COLUNAS_DIVERG)
    df_usuarios = _ler_tabela_segura('usuarios', COLUNAS_USUARIOS)
    df_empregados = _ler_tabela_segura('empregados', COLUNAS_EMPREGADOS)

    if not df_diverg_all.empty and 'tipo_divergencia' in df_diverg_all.columns:
        mask_log = df_diverg_all['tipo_divergencia'].astype(str).str.startswith('[LOG-SISTEMA]')
        df_logs = df_diverg_all[mask_log].copy()
        df_diverg = df_diverg_all[~mask_log].copy()
    else:
        df_logs = pd.DataFrame(columns=COLUNAS_DIVERG)
        df_diverg = pd.DataFrame(columns=COLUNAS_DIVERG)

    return df_ativos, df_mov, df_termos, df_diverg, df_usuarios, df_logs, df_empregados

@st.cache_data(ttl=5)
def carregar_dados_ferramental():
    df_fer = _ler_tabela_segura('ferramentas_usadas', COLUNAS_FERRAMENTAS)
    df_mov_fer = _ler_tabela_segura('mov_ferramentas', COLUNAS_MOV_FER)
    df_caut_fer = _ler_tabela_segura('cautelas_ferramentas', COLUNAS_CAUT_FER)
    df_manut_fer = _ler_tabela_segura('manutencao_ferramentas', COLUNAS_MANUT_FER)
    df_baixa_fer = _ler_tabela_segura('baixas_ferramentas', COLUNAS_BAIXA_FER)
    df_conc_d365 = _ler_tabela_segura('conciliacao_d365_fer', COLUNAS_CONC_D365)
    return df_fer, df_mov_fer, df_caut_fer, df_manut_fer, df_baixa_fer, df_conc_d365

@st.cache_data(ttl=5)
def carregar_dados_governanca_eqp():
    df_roubo = _ler_tabela_segura('eqp_roubo_furto', COLUNAS_ROUBO_FURTO)
    df_sem_giro = _ler_tabela_segura('eqp_sem_giro', COLUNAS_SEM_GIRO)
    df_descarte = _ler_tabela_segura('eqp_descarte', COLUNAS_DESCARTE_EQP)
    return df_roubo, df_sem_giro, df_descarte

# ==========================================
# BUSCA DE ATIVOS, AUDITORIA E USO DO BANCO
# ==========================================
def buscar_ativo(termo, df_ativos):
    if df_ativos is None or df_ativos.empty or not termo:
        return pd.DataFrame()
    t = str(termo).strip().upper()
    pat = df_ativos['patrimonio'].fillna("").astype(str).str.strip().str.upper()
    ser = df_ativos['numero_serie'].fillna("").astype(str).str.strip().str.upper()
    itm = df_ativos['item'].fillna("").astype(str).str.strip().str.upper()
    e1 = df_ativos['enderecamento_01'].fillna("").astype(str).str.strip().str.upper() if 'enderecamento_01' in df_ativos.columns else pd.Series("", index=df_ativos.index)
    e2 = df_ativos['enderecamento_02'].fillna("").astype(str).str.strip().str.upper() if 'enderecamento_02' in df_ativos.columns else pd.Series("", index=df_ativos.index)
    return df_ativos[(pat == t) | (ser == t) | (itm == t) | (e1 == t) | (e2 == t)]

def registrar_log_auditoria(tipo_evento, alvo, detalhes):
    if not supabase:
        return
    try:
        agora = datetime.now()
        id_log = f"LOG-{agora.strftime('%Y%m%d%H%M%S%f')[:18]}"
        usuario_log = st.session_state.get('nome_real') or st.session_state.get('usuario') or 'Sistema'
        supabase.table('divergencias').insert({
            'id_divergencia': id_log,
            'data_registro': agora.strftime('%Y-%m-%d %H:%M:%S'),
            'patrimonio': str(alvo),
            'tipo_divergencia': f"[LOG-SISTEMA] {tipo_evento}",
            'status_resolucao': 'Resolvido',
            'analista_responsavel': str(usuario_log),
            'observacoes': str(detalhes)
        }).execute()
    except Exception:
        pass

def calcular_uso_supabase(lista_dfs, limite_mb=500.0):
    total_bytes = 0
    total_linhas = 0
    for df in lista_dfs:
        if df is not None and not df.empty:
            total_linhas += len(df)
            total_bytes += int(df.memory_usage(deep=True).sum())
    dados_kb = total_bytes / 1024.0
    usado_mb = (dados_kb / 1024.0) * 1.35
    livre_mb = max(0.0, limite_mb - usado_mb)
    pct_usado = min(100.0, (usado_mb / limite_mb) * 100.0)
    pct_livre = max(0.0, 100.0 - pct_usado)
    return {
        'dados_puros_kb': dados_kb,
        'usado_mb': usado_mb,
        'livre_mb': livre_mb,
        'pct_usado': pct_usado,
        'pct_livre': pct_livre,
        'total_linhas': total_linhas
    }

def carregar_preferencias_colunas():
    return {
        'inv': st.session_state.get('saved_cols_inv', list(COLUNAS_ATIVOS)),
        'mov': st.session_state.get('saved_cols_mov', list(COLUNAS_MOV)),
        'trm': st.session_state.get('saved_cols_trm', list(COLUNAS_TERMOS)),
        'fer': st.session_state.get('saved_cols_fer', list(COLUNAS_FERRAMENTAS))
    }

def salvar_preferencias_colunas(cols_inv=None, cols_mov=None, cols_trm=None, cols_fer=None):
    if cols_inv is not None:
        st.session_state.saved_cols_inv = cols_inv
    if cols_mov is not None:
        st.session_state.saved_cols_mov = cols_mov
    if cols_trm is not None:
        st.session_state.saved_cols_trm = cols_trm
    if cols_fer is not None:
        st.session_state.saved_cols_fer = cols_fer

# ==========================================
# MATRIZ DE HIERARQUIA E PERMISSÕES GRANULARES (RBAC)
# ==========================================
PERFIS_OFICIAIS = ["Supervisor", "Armazenista", "Operação Procisa"]

CATALOGO_PERMISSOES = [
    ("incluir_item", "Cadastrar / registrar recebimento de equipamentos"),
    ("editar_operacional", "Editar dados operacionais (localização, cautela, condição física, observações)"),
    ("editar_mestre_critico", "Editar dados mestres críticos (patrimônio, série, valor, NF)"),
    ("criar_solicitacao", "Preparar / solicitar movimentações para aprovação"),
    ("aprovar_solicitacao", "Aprovar movimentações (Etapa 1 — Supervisão)"),
    ("executar_mov", "Executar entrega, devolução e movimentação física (Etapa 2)"),
    ("alterar_localizacao", "Atualizar localização / Modo Operador QR Code"),
    ("roubo_furto_preencher", "Anexar foto/evidência e registrar ocorrências (Roubo/Furto)"),
    ("segregar_descarte", "Segregar equipamentos para descarte"),
    ("aprovar_descarte_baixa", "Efetuar baixa definitiva / aprovar descarte"),
    ("inativar_registro", "Invalidar cadastro / exclusão em massa"),
    ("exportar_total", "Exportar relatórios completos (.xlsx) e backup"),
    ("gestao_usuarios", "Gerir usuários e permissões (Admin)"),
    ("auditoria_total", "Visualizar auditoria completa (somente consulta, sem alterar/excluir)")
]

def normalizar_perfil(perfil_bruto):
    p = str(perfil_bruto or "").strip().lower()
    if p in {"supervisor", "master", "admin", "administrador", "sup. almox"}:
        return "Supervisor"
    if p in {"armazenista", "almoxarifado", "almox"}:
        return "Armazenista"
    return "Operação Procisa"

PERMISSOES_PADRAO_PERFIL = {
    "Supervisor": {
        "incluir_item": True, "editar_operacional": True, "editar_mestre_critico": True,
        "criar_solicitacao": True, "aprovar_solicitacao": True, "executar_mov": True,
        "alterar_localizacao": True, "roubo_furto_preencher": True, "segregar_descarte": True,
        "aprovar_descarte_baixa": True, "inativar_registro": True, "exportar_total": True,
        "gestao_usuarios": True, "auditoria_total": True
    },
    "Armazenista": {
        "incluir_item": True, "editar_operacional": True, "editar_mestre_critico": False,
        "criar_solicitacao": True, "aprovar_solicitacao": False, "executar_mov": True,
        "alterar_localizacao": True, "roubo_furto_preencher": True, "segregar_descarte": True,
        "aprovar_descarte_baixa": False, "inativar_registro": False, "exportar_total": True,
        "gestao_usuarios": False, "auditoria_total": True
    },
    "Operação Procisa": {
        "incluir_item": False, "editar_operacional": False, "editar_mestre_critico": False,
        "criar_solicitacao": True, "aprovar_solicitacao": False, "executar_mov": False,
        "alterar_localizacao": False, "roubo_furto_preencher": False, "segregar_descarte": False,
        "aprovar_descarte_baixa": False, "inativar_registro": False, "exportar_total": False,
        "gestao_usuarios": False, "auditoria_total": False
    }
}

def parse_permissoes_usuario(perfil_bruto, permissoes_raw=""):
    perfil_norm = normalizar_perfil(perfil_bruto)
    base = dict(PERMISSOES_PADRAO_PERFIL.get(perfil_norm, PERMISSOES_PADRAO_PERFIL["Operação Procisa"]))
    txt = str(permissoes_raw or "").strip()
    if txt:
        try:
            custom = json.loads(txt)
            if isinstance(custom, dict):
                for k, v in custom.items():
                    if k in base:
                        base[k] = bool(v)
        except Exception:
            pass
    return base

def obter_permissao(acao):
    perfil_norm = normalizar_perfil(st.session_state.get('perfil', ''))
    perms = st.session_state.get('permissoes_user')
    if not isinstance(perms, dict):
        perms = PERMISSOES_PADRAO_PERFIL.get(perfil_norm, PERMISSOES_PADRAO_PERFIL["Operação Procisa"])

    # Compatibilidade com chaves compostas usadas nos módulos
    if acao == "editar_mestre":
        if perms.get("editar_mestre_critico", False):
            return "total"
        if perms.get("editar_operacional", False):
            return "limitado"
        return False
    if acao == "exportar":
        return "total" if perms.get("exportar_total", False) else "limitado"
    if acao == "auditoria":
        if perfil_norm == "Supervisor" and perms.get("auditoria_total", False):
            return "total"
        if perms.get("auditoria_total", False):
            return "consulta"
        return "proprias"
    if acao == "roubo_furto":
        if perms.get("aprovar_descarte_baixa", False):
            return "total"
        if perms.get("roubo_furto_preencher", False):
            return "preencher"
        return "comunicar"
    if acao == "dashboard":
        if perfil_norm == "Supervisor":
            return "total"
        if perms.get("executar_mov", False):
            return "operacional"
        return "consulta"

    return bool(perms.get(acao, False))
