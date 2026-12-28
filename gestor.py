import streamlit as st
import pandas as pd
import io
import json
from datetime import datetime
import nuvem
import operacao
from pdf_termo import converter_df_excel_simples, gerar_backup_completo_excel

supabase = nuvem.supabase
COLUNAS_ATIVOS = nuvem.COLUNAS_ATIVOS
COLUNAS_MOV = nuvem.COLUNAS_MOV
COLUNAS_TERMOS = nuvem.COLUNAS_TERMOS
COLUNAS_DIVERG = nuvem.COLUNAS_DIVERG
COLUNAS_EMPREGADOS = nuvem.COLUNAS_EMPREGADOS
LISTA_STATUS_CADASTRO = getattr(nuvem, 'LISTA_STATUS_CADASTRO', ["Válido", "Pendente de Regularização", "Invalidado"])
LISTA_MOTIVOS_INVALIDACAO = getattr(nuvem, 'LISTA_MOTIVOS_INVALIDACAO', [
    "Duplicidade de cadastro", "Equipamento inexistente", "Erro de identificação", "Inclusão indevida", "Outros motivos"
])
is_cadastro_invalidado = getattr(nuvem, 'is_cadastro_invalidado', lambda r: False)
normalizar_nome_coluna = nuvem.normalizar_nome_coluna
salvar_dados_massa = nuvem.salvar_dados_massa
registrar_log_auditoria = nuvem.registrar_log_auditoria
calcular_uso_supabase = nuvem.calcular_uso_supabase
exibir_marca_desenvolvedor = nuvem.exibir_marca_desenvolvedor
matricula_valida = nuvem.matricula_valida
limpar_texto_matricula = nuvem.limpar_texto_matricula
expurgar_linhas_nulas_nuvem = nuvem.expurgar_linhas_nulas_nuvem
carregar_preferencias_colunas = getattr(nuvem, 'carregar_preferencias_colunas', lambda: {})
salvar_preferencias_colunas = getattr(nuvem, 'salvar_preferencias_colunas', lambda *a, **kw: None)
calcular_dias_sem_mov = getattr(nuvem, 'calcular_dias_sem_mov', lambda x: "0")
normalizar_perfil = getattr(nuvem, 'normalizar_perfil', lambda p: p)
obter_permissao = getattr(nuvem, 'obter_permissao', lambda acao: True)
PERFIS_OFICIAIS = getattr(nuvem, 'PERFIS_OFICIAIS', ["Supervisor", "Armazenista", "Operação Procisa"])
CATALOGO_PERMISSOES = getattr(nuvem, 'CATALOGO_PERMISSOES', [])
PERMISSOES_PADRAO_PERFIL = getattr(nuvem, 'PERMISSOES_PADRAO_PERFIL', {})
parse_permissoes_usuario = getattr(nuvem, 'parse_permissoes_usuario', lambda p, raw="": {})


def inicializar_prefs_nuvem():
    if 'prefs_carregadas_nuvem' not in st.session_state:
        prefs = carregar_preferencias_colunas()
        st.session_state.saved_cols_inv = prefs.get('inv', list(COLUNAS_ATIVOS))
        st.session_state.saved_cols_mov = prefs.get('mov', list(COLUNAS_MOV))
        st.session_state.saved_cols_trm = prefs.get('trm', list(COLUNAS_TERMOS))
        if 'saved_cols_fer' not in st.session_state:
            st.session_state.saved_cols_fer = prefs.get('fer', [])
        st.session_state.prefs_carregadas_nuvem = True


def update_cols_inv():
    st.session_state.saved_cols_inv = st.session_state.ms_inv_key
    salvar_preferencias_colunas(st.session_state.saved_cols_inv, st.session_state.saved_cols_mov, st.session_state.saved_cols_trm, st.session_state.get('saved_cols_fer'))


def update_cols_mov():
    st.session_state.saved_cols_mov = st.session_state.ms_mov_key
    salvar_preferencias_colunas(st.session_state.saved_cols_inv, st.session_state.saved_cols_mov, st.session_state.saved_cols_trm, st.session_state.get('saved_cols_fer'))


def update_cols_trm():
    st.session_state.saved_cols_trm = st.session_state.ms_trm_key
    salvar_preferencias_colunas(st.session_state.saved_cols_inv, st.session_state.saved_cols_mov, st.session_state.saved_cols_trm, st.session_state.get('saved_cols_fer'))


def _validar_senha_usuario_logado(senha_informada):
    """Confirma a senha informada contra a tabela 'usuarios' para o usuário atualmente logado."""
    login_atual = str(st.session_state.get('usuario', '') or '').strip()
    if not login_atual or not str(senha_informada or '').strip():
        return False
    try:
        resp = supabase.table('usuarios').select('senha').eq('usuario', login_atual).execute()
        dados = resp.data or []
        if not dados:
            return False
        return str(dados[0].get('senha', '')).strip() == str(senha_informada).strip()
    except Exception:
        return False


def _inferir_status_sistema_upload(row):
    """Classifica automaticamente status_sistema quando vier vazio na planilha."""
    st_atual = limpar_texto_matricula(row.get('status_sistema', ''))
    if st_atual:
        return st_atual

    caut_up = limpar_texto_matricula(row.get('cautela', '')).upper()
    coord_up = limpar_texto_matricula(row.get('coordenacao', '')).upper()
    cd_up = limpar_texto_matricula(row.get('condicoes_para_uso', '')).upper()

    if 'LAB' in caut_up or 'LAB' in coord_up or 'MANUTEN' in caut_up or 'MANUTEN' in cd_up:
        return 'Em manutenção'
    if any(k in cd_up for k in ['INSERV', 'REPROV', 'INAPTO']):
        return 'Baixado'
    if not caut_up or any(k in caut_up for k in ['ALMOX', 'ESTOQUE', 'CENTRAL', 'DEPOSITO', 'DEPÓSITO']):
        return 'Disponível'
    return 'Em uso'


def _preparar_planilha_ativos_upload(df_raw, gerar_chave_sn=True, diferenciar_duplicados=True):
    """
    Trata a planilha de equipamentos antes do envio em massa:
    1. Preenche status_cadastro vazio com 'Válido'.
    2. Classifica status_sistema vazio pela coluna cautela/coordenação.
    3. Gera chave automática (SN-<serie>) para linhas sem patrimônio (opcional).
    4. Diferencia patrimônios duplicados com sufixo -2, -3... (opcional) para não perder itens.
    """
    df_up = df_raw.copy()
    df_up.columns = [normalizar_nome_coluna(c) for c in df_up.columns]

    for col_padrao in ['status_sistema', 'status_cadastro', 'motivo_invalidacao', 'enderecamento_01', 'enderecamento_02', 'numero_serie', 'cautela', 'coordenacao', 'condicoes_para_uso']:
        if col_padrao not in df_up.columns:
            df_up[col_padrao] = ''

    df_up['status_cadastro'] = df_up['status_cadastro'].apply(
        lambda v: limpar_texto_matricula(v) if limpar_texto_matricula(v) else 'Válido'
    )

    qtd_status_auto = int(df_up['status_sistema'].apply(lambda v: not bool(limpar_texto_matricula(v))).sum())
    df_up['status_sistema'] = df_up.apply(_inferir_status_sistema_upload, axis=1)

    df_up['patrimonio'] = df_up['patrimonio'].apply(limpar_texto_matricula)
    df_up['numero_serie'] = df_up['numero_serie'].apply(limpar_texto_matricula)

    qtd_sem_pat_gerados = 0
    if gerar_chave_sn:
        novos_pats = []
        for idx, row in df_up.iterrows():
            p = row['patrimonio']
            if not p:
                sn = row['numero_serie']
                if sn:
                    p = f"SN-{sn}"
                else:
                    p = f"SEM-PAT-{idx + 1:05d}"
                qtd_sem_pat_gerados += 1
            novos_pats.append(p)
        df_up['patrimonio'] = novos_pats
    else:
        df_up = df_up[df_up['patrimonio'] != ''].copy()

    qtd_dup_tratados = 0
    if diferenciar_duplicados:
        contagem = {}
        pats_unicos = []
        for p in df_up['patrimonio'].tolist():
            if p not in contagem:
                contagem[p] = 1
                pats_unicos.append(p)
            else:
                contagem[p] += 1
                novo_p = f"{p}-{contagem[p]}"
                while novo_p in contagem:
                    contagem[p] += 1
                    novo_p = f"{p}-{contagem[p]}"
                contagem[novo_p] = 1
                pats_unicos.append(novo_p)
                qtd_dup_tratados += 1
        df_up['patrimonio'] = pats_unicos
    else:
        antes_dup = len(df_up)
        df_up = df_up.drop_duplicates(subset=['patrimonio'], keep='last').copy()
        qtd_dup_tratados = antes_dup - len(df_up)

    stats = {
        'qtd_sem_pat_gerados': qtd_sem_pat_gerados,
        'qtd_dup_tratados': qtd_dup_tratados,
        'qtd_status_auto': qtd_status_auto
    }
    return df_up, stats


def formatar_badge_alerta_ativo(status_sis, cond_uso, dias_ociosos=0, status_cad="Válido"):
    st_up = str(status_sis).strip().upper()
    cd_up = str(cond_uso).strip().upper()
    sc_up = str(status_cad).strip().upper()
    try:
        d_oc = int(float(str(dias_ociosos).strip()))
    except Exception:
        d_oc = 0

    if st_up in ["CADASTRO INVALIDADO", "INATIVADO"] or sc_up == "INVALIDADO":
        return "🚫 CADASTRO INVALIDADO"
    if sc_up == "PENDENTE DE REGULARIZAÇÃO":
        return "⚠️ PEND. REGULARIZAÇÃO"
    if st_up == "ROUBADO/FURTADO":
        return "🚨 ROUBADO / FURTADO"
    if st_up == "SEGREGADO PARA DESCARTE":
        return "🗑️ SEGREGADO DESCARTE"
    if d_oc > 90 and st_up not in ["BAIXADO"]:
        return "⏳ PARADO > 90 DIAS"
    if "INAPTO" in cd_up or "REPROVADO" in cd_up or "INSERV" in cd_up:
        return "🔴 DEFEITO / BLOQUEADO"
    if st_up in ["DISPONÍVEL", "DISPONIVEL", ""]:
        return "🟢 DISPONÍVEL"
    elif st_up == "EM USO":
        return "🔵 EM USO / CAUTELA"
    elif "MANUTEN" in st_up:
        return "🟠 EM MANUTENÇÃO"
    elif "TRÂNSITO" in st_up or "TRANSITO" in st_up:
        return "🟡 EM TRÂNSITO"
    elif st_up == "BAIXADO":
        return "⚪ BAIXADO / DESCARTE"
    return f"⚪ {st_up}"


# ==========================================
# MÓDULO: PAINEL OPERACIONAL DE EQUIPAMENTOS
# ==========================================
def render_modulo_dashboard(df_ativos, df_mov, df_termos, df_diverg, df_empregados):
    inicializar_prefs_nuvem()
    perfil_atual = normalizar_perfil(st.session_state.get('perfil', ''))
    perm_incluir = obter_permissao("incluir_item")
    perm_editar = obter_permissao("editar_mestre")
    perm_inativar = obter_permissao("inativar_registro")
    perm_exportar = obter_permissao("exportar")

    st.markdown("<style>div.block-container{padding-top: 2.8rem; padding-bottom: 1rem;}</style>", unsafe_allow_html=True)
    st.subheader(f"📦 Painel Operacional — Equipamentos e Ativos ({perfil_atual})")

    if st.session_state.get('resumo_ultima_operacao'):
        info_op = st.session_state.resumo_ultima_operacao
        st.success(f"✅ **{info_op['titulo']}** | Atualizado às {info_op['hora']} (Antes: {info_op['qtd_antes']} | Novos: +{info_op['novos']} | Atualizados: {info_op['atualizados']} | Total: {info_op['qtd_depois']})")
        if st.button("✖️ Fechar Resumo"):
            st.session_state.resumo_ultima_operacao = None
            st.rerun()

    abas_nomes = ["📋 Estoque Segmentado por Status"]
    if perm_editar in ["total", "limitado"]:
        abas_nomes.append("✏️ Editar Equipamento Carregado")
    if perm_incluir:
        abas_nomes.append("➕ Cadastrar Novo Equipamento")
    if perfil_atual != "Operação Procisa":
        abas_nomes.append("📜 Histórico de Movimentações")
        abas_nomes.append("📄 Termos Emitidos")
    if perm_exportar == "total":
        abas_nomes.append("📥 Importar / Exportar & Backup")
    if perm_inativar:
        abas_nomes.append("🚫 Invalidar Cadastro (Supervisor)")
    if perfil_atual != "Operação Procisa":
        abas_nomes.append("📜 HISTÓRICO DE CADASTROS INVALIDADOS")

    abas = st.tabs(abas_nomes)
    mapa_abas = {nome: aba for nome, aba in zip(abas_nomes, abas)}

    # --- ABA: ESTOQUE SEGMENTADO POR STATUS (EXCLUI CADASTROS INVALIDADOS) ---
    with mapa_abas["📋 Estoque Segmentado por Status"]:
        cf0, cf1, cf_ex, cf2, cf3, cf4 = st.columns([1.2, 1.8, 0.7, 1.0, 1.0, 0.6])
        with cf0:
            col_f_eq = st.selectbox("Campo:", ["Todos os Campos", "Patrimônio", "Número de Série", "Item D365", "Equipamento / Marca"], label_visibility="collapsed", key="fp_col_eqp")
        with cf1:
            f_busca = st.text_input("🔍 Buscar:", label_visibility="collapsed", placeholder="🔍 Digite Patrimônio, Série, Item ou Nome...")
        with cf_ex:
            f_exato = st.checkbox("🎯 Exato", value=(col_f_eq in ["Patrimônio", "Número de Série", "Item D365"]), key="fp_ex_eqp")
        with cf2:
            ends_01 = sorted([e for e in df_ativos['enderecamento_01'].unique().tolist() if str(e).strip()]) if (not df_ativos.empty and 'enderecamento_01' in df_ativos.columns) else []
            f_end1 = st.selectbox("Endereçamento 01:", ["Todos End. 01"] + ends_01, label_visibility="collapsed")
        with cf3:
            coords = sorted([c for c in df_ativos['coordenacao'].unique().tolist() if str(c).strip()]) if not df_ativos.empty else []
            f_coord = st.selectbox("Coordenação:", ["Todas Coord."] + coords, label_visibility="collapsed")
        with cf4:
            with st.popover("👁️ Colunas", use_container_width=True):
                st.caption("Selecione as colunas visíveis:")
                if st.button("🔄 Mostrar Todas", key="btn_reset_inv", use_container_width=True):
                    st.session_state.saved_cols_inv = list(COLUNAS_ATIVOS)
                    salvar_preferencias_colunas(st.session_state.saved_cols_inv, st.session_state.saved_cols_mov, st.session_state.saved_cols_trm, st.session_state.get('saved_cols_fer'))
                    st.rerun()
                st.multiselect("Colunas:", options=COLUNAS_ATIVOS, default=[c for c in st.session_state.saved_cols_inv if c in COLUNAS_ATIVOS], key="ms_inv_key", on_change=update_cols_inv, label_visibility="collapsed")

        cols_para_exibir = [c for c in st.session_state.saved_cols_inv if c in COLUNAS_ATIVOS] or list(COLUNAS_ATIVOS)

        if not df_ativos.empty:
            df_base = df_ativos.copy()
            for c_at in COLUNAS_ATIVOS:
                if c_at not in df_base.columns:
                    df_base[c_at] = "Válido" if c_at == "status_cadastro" else ""

            df_base = df_base[~df_base.apply(is_cadastro_invalidado, axis=1)].copy()

            if f_coord != "Todas Coord.":
                df_base = df_base[df_base['coordenacao'] == f_coord]
            if f_end1 != "Todos End. 01":
                df_base = df_base[df_base['enderecamento_01'] == f_end1]
            if f_busca.strip():
                t_up = f_busca.strip().upper()
                if col_f_eq == "Patrimônio":
                    s_al = df_base['patrimonio'].astype(str).str.strip().str.upper()
                elif col_f_eq == "Número de Série":
                    s_al = df_base['numero_serie'].astype(str).str.strip().str.upper()
                elif col_f_eq == "Item D365":
                    s_al = df_base['item'].astype(str).str.strip().str.upper()
                elif col_f_eq == "Equipamento / Marca":
                    s_al = (df_base['equipamento'].astype(str) + " " + df_base['marca'].astype(str) + " " + df_base['modelo'].astype(str)).str.upper()
                else:
                    s_al = df_base.astype(str).apply(lambda x: " ".join(x), axis=1).str.upper()

                if f_exato and col_f_eq in ["Patrimônio", "Número de Série", "Item D365"]:
                    df_base = df_base[s_al == t_up]
                elif f_exato:
                    df_base = df_base[s_al.str.split().apply(lambda w: t_up in w)]
                else:
                    df_base = df_base[s_al.str.contains(t_up, regex=False, na=False)]

            st_eff = df_base.apply(_inferir_status_sistema_upload, axis=1).astype(str).str.upper().str.strip()
            cd_s = df_base['condicoes_para_uso'].astype(str).str.upper().str.strip()
            dias_oc = df_base['atualizado_em'].apply(lambda d: int(calcular_dias_sem_mov(d)) if str(calcular_dias_sem_mov(d)).isdigit() else 0)

            df_g_disp = df_base[st_eff.isin(['DISPONÍVEL', 'DISPONIVEL'])]
            df_g_uso = df_base[st_eff == 'EM USO']
            df_g_manut = df_base[st_eff.str.contains('MANUTEN|LAB', na=False) | cd_s.str.contains('REPROV|INAPTO', na=False)]
            df_g_trans = df_base[st_eff.str.contains('TRÂNSITO|TRANSITO', na=False)]
            df_g_baix = df_base[(st_eff.isin(['BAIXADO', 'ROUBADO/FURTADO', 'SEGREGADO PARA DESCARTE'])) | cd_s.str.contains('INSERV', na=False)]
            df_g_parado = df_base[(dias_oc > 90) & (~st_eff.isin(['BAIXADO']))]

            sub_abas_eqp = st.tabs([
                f"🟢 Disponível ({len(df_g_disp)})",
                f"🔵 Em Uso / Campo ({len(df_g_uso)})",
                f"🟠 Em Manutenção / Lab ({len(df_g_manut)})",
                f"🟡 Em Trânsito ({len(df_g_trans)})",
                f"⚪ Baixado / Segregado ({len(df_g_baix)})",
                f"⏳ Parado > 90 Dias ({len(df_g_parado)})"
            ])

            grupos_eqp = [df_g_disp, df_g_uso, df_g_manut, df_g_trans, df_g_baix, df_g_parado]
            for idx_e, s_tab in enumerate(sub_abas_eqp):
                with s_tab:
                    df_item_e = grupos_eqp[idx_e]
                    if not df_item_e.empty:
                        df_show_e = df_item_e[cols_para_exibir].copy()
                        df_show_e.insert(
                            0, "Alerta",
                            df_item_e.apply(
                                lambda r: formatar_badge_alerta_ativo(
                                    _inferir_status_sistema_upload(r),
                                    r.get('condicoes_para_uso', ''),
                                    calcular_dias_sem_mov(r.get('atualizado_em', '')),
                                    r.get('status_cadastro', 'Válido')
                                ), axis=1
                            )
                        )
                        st.dataframe(df_show_e, use_container_width=True, hide_index=True, height=420)
                    else:
                        st.info("Nenhum equipamento enquadrado nesta categoria no momento.")

            if perm_exportar == "limitado":
                st.download_button(
                    "📥 Exportar Consulta Atual (.xlsx)",
                    data=converter_df_excel_simples(df_base[cols_para_exibir], "Consulta_Equipamentos"),
                    file_name=f"Consulta_Equipamentos_{datetime.now().strftime('%Y%m%d_%H%M')}.xlsx"
                )
        else:
            st.info("Nenhum ativo registado na base no momento.")

    # --- ABA: EDITAR EQUIPAMENTO CARREGADO ---
    if "✏️ Editar Equipamento Carregado" in mapa_abas:
        with mapa_abas["✏️ Editar Equipamento Carregado"]:
            is_supervisor = (perm_editar == "total")
            st.subheader("✏️ Editar Informações de Equipamento Carregado")
            seletor_fn = getattr(operacao, 'render_seletor_excel_equipamentos', None)
            df_ativos_edit = df_ativos.copy() if is_supervisor else df_ativos[~df_ativos.apply(is_cadastro_invalidado, axis=1)].copy()
            df_edit_sel = seletor_fn(df_ativos_edit, "edit_manual_eqp", multiplo=False, altura=190) if (seletor_fn and not df_ativos_edit.empty) else pd.DataFrame()

            if not df_edit_sel.empty:
                reg_antigo = df_edit_sel.iloc[0].to_dict()
                pat_alvo = str(reg_antigo['patrimonio']).strip()
                st.info(f"🔧 **Editando Patrimônio:** `{pat_alvo}` — {reg_antigo.get('equipamento', '')} {reg_antigo.get('marca', '')} {reg_antigo.get('modelo', '')}")

                with st.form(f"form_editar_ativo_{pat_alvo}"):
                    e1, e2, e3, e4 = st.columns(4)
                    with e1:
                        st.text_input("Patrimônio (Chave Fixa)", value=pat_alvo, disabled=True)
                        ed_eqp = st.text_input("Equipamento", value=str(reg_antigo.get('equipamento', '')), disabled=not is_supervisor)
                        ed_marca = st.text_input("Marca", value=str(reg_antigo.get('marca', '')), disabled=not is_supervisor)
                        ed_modelo = st.text_input("Modelo", value=str(reg_antigo.get('modelo', '')), disabled=not is_supervisor)
                    with e2:
                        ed_serie = st.text_input("Número de Série", value=str(reg_antigo.get('numero_serie', '')), disabled=not is_supervisor)
                        ed_item = st.text_input("Item / Código D365", value=str(reg_antigo.get('item', '')), disabled=not is_supervisor)
                        ed_valor = st.text_input("Valor (R$)", value=str(reg_antigo.get('valor', '')), disabled=not is_supervisor)
                        ed_nf = st.text_input("NF Procisa", value=str(reg_antigo.get('nf_procisa', '')), disabled=not is_supervisor)
                    with e3:
                        ed_cautela = st.text_input("Cautela (Local/Responsável)", value=str(reg_antigo.get('cautela', '')))
                        ed_end1 = st.text_input("Endereçamento 01 (LOCAL)", value=str(reg_antigo.get('enderecamento_01', '')))
                        ed_end2 = st.text_input("Endereçamento 02 (Descri. Local)", value=str(reg_antigo.get('enderecamento_02', '')))
                        op_st = ["Disponível", "Em uso", "Em manutenção", "Em trânsito", "Baixado", "CADASTRO INVALIDADO"] if is_supervisor else ["Disponível", "Em uso", "Em manutenção", "Em trânsito"]
                        st_at = str(reg_antigo.get('status_sistema', 'Disponível') or 'Disponível')
                        if st_at not in op_st:
                            op_st.append(st_at)
                        ed_status = st.selectbox("Status no Sistema", op_st, index=op_st.index(st_at))
                    with e4:
                        ed_proj = st.text_input("Projeto", value=str(reg_antigo.get('projeto', '')))
                        ed_coord = st.text_input("Coordenação", value=str(reg_antigo.get('coordenacao', '')))
                        op_cd = ["APTO", "APTO COM RESSALVA", "EM MANUTENÇÃO", "REPROVADO", "INSERVÍVEL"]
                        cd_at = str(reg_antigo.get('condicoes_para_uso', 'APTO')).upper()
                        ed_cond = st.selectbox("Condições para Uso", op_cd, index=op_cd.index(cd_at) if cd_at in op_cd else 0)
                        ed_acess = st.text_input("Acessórios / Observações", value=str(reg_antigo.get('acessorios', '')))

                    c_sc1, c_sc2 = st.columns(2)
                    with c_sc1:
                        sc_at = str(reg_antigo.get('status_cadastro', 'Válido') or 'Válido')
                        if sc_at not in LISTA_STATUS_CADASTRO:
                            sc_at = "Válido"
                        ed_status_cad = st.selectbox("Status do Cadastro (Supervisor):", LISTA_STATUS_CADASTRO, index=LISTA_STATUS_CADASTRO.index(sc_at), disabled=not is_supervisor)
                    with c_sc2:
                        ed_motivo_inv = st.text_input("Motivo da Invalidação (se Invalidado):", value=str(reg_antigo.get('motivo_invalidacao', '')), disabled=not is_supervisor)

                    motivo_ed = st.text_input("Motivo da Edição Manual * (Obrigatório para alterações críticas e auditoria):")

                    if st.form_submit_button("💾 Salvar Alterações e Auditar", type="primary"):
                        status_sis_final = "CADASTRO INVALIDADO" if ed_status_cad == "Invalidado" else ed_status
                        status_cad_final = "Invalidado" if status_sis_final == "CADASTRO INVALIDADO" else ed_status_cad

                        if (not is_supervisor) and status_sis_final in ["Baixado", "CADASTRO INVALIDADO"] and st_at not in ["Baixado", "CADASTRO INVALIDADO"]:
                            st.error("⛔ Apenas o Supervisor pode efetuar baixa definitiva ou invalidar cadastro.")
                            st.stop()
                        if status_cad_final == "Invalidado" and not ed_motivo_inv.strip():
                            st.error("⛔ Informe o Motivo da Invalidação para marcar o cadastro como Invalidado.")
                            st.stop()

                        novos_dados = {
                            'item': ed_item.strip(), 'valor': ed_valor.strip(),
                            'equipamento': ed_eqp.strip(), 'marca': ed_marca.strip(),
                            'modelo': ed_modelo.strip(), 'numero_serie': ed_serie.strip(),
                            'cautela': ed_cautela.strip(),
                            'enderecamento_01': ed_end1.strip().upper(),
                            'enderecamento_02': ed_end2.strip().upper(),
                            'projeto': ed_proj.strip(), 'coordenacao': ed_coord.strip(),
                            'nf_procisa': ed_nf.strip(), 'condicoes_para_uso': ed_cond,
                            'acessorios': ed_acess.strip(),
                            'status_sistema': status_sis_final,
                            'status_cadastro': status_cad_final,
                            'motivo_invalidacao': ed_motivo_inv.strip() if status_cad_final == "Invalidado" else "",
                            'atualizado_em': datetime.now().strftime('%Y-%m-%d')
                        }

                        mudancas = []
                        alteracao_critica = False
                        campos_criticos = {'numero_serie', 'enderecamento_01', 'enderecamento_02', 'cautela', 'status_sistema', 'status_cadastro'}
                        for k_campo, v_novo in novos_dados.items():
                            if k_campo == 'atualizado_em':
                                continue
                            v_ant = str(reg_antigo.get(k_campo, '')).strip()
                            if v_ant != str(v_novo).strip():
                                mudancas.append(f"{k_campo}: '{v_ant}' -> '{v_novo}'")
                                if k_campo in campos_criticos:
                                    alteracao_critica = True

                        if not mudancas:
                            st.warning("Nenhuma alteração foi detectada nos campos.")
                        elif alteracao_critica and not motivo_ed.strip():
                            st.error("⛔ Controle Especial: É obrigatório informar o **Motivo da Edição Manual** ao alterar Série, Localização, Cautela ou Status.")
                        else:
                            try:
                                supabase.table('ativos_master').update(novos_dados).eq('patrimonio', pat_alvo).execute()
                                resumo_mudancas = f"[Motivo: {motivo_ed.strip()}] " + " | ".join(mudancas) if motivo_ed.strip() else " | ".join(mudancas)
                                registrar_log_auditoria("EDIÇÃO MANUAL (EQUIPAMENTO)", pat_alvo, resumo_mudancas)
                                st.cache_data.clear()
                                st.success(f"✅ Equipamento `{pat_alvo}` atualizado e auditado!")
                                st.rerun()
                            except Exception as e:
                                st.error(f"Erro ao atualizar equipamento: {e}")

    # --- ABA: CADASTRAR NOVO EQUIPAMENTO ---
    if "➕ Cadastrar Novo Equipamento" in mapa_abas:
        with mapa_abas["➕ Cadastrar Novo Equipamento"]:
            st.subheader("➕ Cadastrar Novo Equipamento")
            with st.form("form_novo_ativo"):
                colA, colB, colC, colD = st.columns(4)
                with colA:
                    cad_patrimonio = st.text_input("Patrimônio / Placa *")
                    cad_equipamento = st.text_input("Equipamento *")
                    cad_marca = st.text_input("Marca")
                    cad_modelo = st.text_input("Modelo")
                with colB:
                    cad_serie = st.text_input("Número de Série")
                    cad_item = st.text_input("Item / Código D365")
                    cad_valor = st.text_input("Valor (R$)")
                    cad_nf = st.text_input("NF Procisa")
                with colC:
                    cad_cautela = st.text_input("Cautela (Local/Responsável)", value="ALMOXARIFADO CENTRAL")
                    cad_end1 = st.text_input("Endereçamento 01 (Prateleira)")
                    cad_end2 = st.text_input("Endereçamento 02 (Caixa/Gaveta)")
                    cad_status = st.selectbox("Status no Sistema", ["Disponível", "Em uso", "Em manutenção", "Em trânsito"])
                with colD:
                    cad_projeto = st.text_input("Projeto", value="ESTOQUE ALMOXARIFADO")
                    cad_coord = st.text_input("Coordenação", value="LOGÍSTICA / ALMOXARIFADO")
                    cad_condicao = st.selectbox("Condições para Uso", ["APTO", "APTO COM RESSALVA", "EM MANUTENÇÃO", "REPROVADO"])
                    cad_acessorios = st.text_input("Acessórios / Observações")

                if st.form_submit_button("💾 Salvar Equipamento na Nuvem", type="primary"):
                    if cad_patrimonio.strip():
                        pat_limpo = cad_patrimonio.strip()
                        qtd_antes = len(df_ativos)
                        ja_existia = (not df_ativos.empty) and (pat_limpo in df_ativos['patrimonio'].astype(str).values)

                        if ja_existia and perfil_atual != "Supervisor":
                            st.error("⛔ Este patrimônio já existe. Use a aba 'Editar Equipamento Carregado' ou solicite ao Supervisor.")
                        else:
                            dados_novo = {
                                'item': cad_item.strip(), 'valor': cad_valor.strip(),
                                'equipamento': cad_equipamento.strip(), 'marca': cad_marca.strip(),
                                'modelo': cad_modelo.strip(), 'numero_serie': cad_serie.strip(),
                                'patrimonio': pat_limpo, 'cautela': cad_cautela.strip(),
                                'enderecamento_01': cad_end1.strip().upper(),
                                'enderecamento_02': cad_end2.strip().upper(),
                                'projeto': cad_projeto.strip(), 'coordenacao': cad_coord.strip(),
                                'nf_procisa': cad_nf.strip(),
                                'atualizado_em': datetime.now().strftime('%Y-%m-%d'),
                                'condicoes_para_uso': cad_condicao, 'acessorios': cad_acessorios.strip(),
                                'status_sistema': cad_status,
                                'status_cadastro': 'Válido',
                                'motivo_invalidacao': ''
                            }
                            try:
                                if ja_existia:
                                    supabase.table('ativos_master').update(dados_novo).eq('patrimonio', pat_limpo).execute()
                                    tipo_op, qtd_depois = "ATUALIZAÇÃO MANUAL", qtd_antes
                                else:
                                    supabase.table('ativos_master').insert(dados_novo).execute()
                                    tipo_op, qtd_depois = "CADASTRO MANUAL", qtd_antes + 1

                                st.cache_data.clear()
                                registrar_log_auditoria(tipo_op, pat_limpo, f"Ativo {pat_limpo} ({cad_marca} {cad_modelo}) salvo via formulário.")
                                st.session_state.resumo_ultima_operacao = {
                                    'titulo': f"Cadastro/Atualização Concluída ({pat_limpo})",
                                    'hora': datetime.now().strftime('%d/%m/%Y %H:%M:%S'),
                                    'qtd_antes': qtd_antes, 'novos': 0 if ja_existia else 1,
                                    'atualizados': 1 if ja_existia else 0, 'qtd_depois': qtd_depois
                                }
                                st.rerun()
                            except Exception as err:
                                st.error(f"Erro ao salvar: {err}")
                    else:
                        st.error("O campo 'Patrimônio' é obrigatório.")

    # --- ABA: HISTÓRICO DE MOVIMENTAÇÕES ---
    if "📜 Histórico de Movimentações" in mapa_abas:
        with mapa_abas["📜 Histórico de Movimentações"]:
            c_hm1, c_hm2 = st.columns([4.3, 0.7])
            with c_hm1:
                busca_hm = st.text_input("🔍 Filtrar Movimentações:", label_visibility="collapsed", placeholder="🔍 Buscar por ID Mov, Patrimônio, Origem, Destino ou Solicitante...")
            with c_hm2:
                with st.popover("👁️ Colunas", use_container_width=True):
                    st.multiselect("Colunas (Movimentações):", options=COLUNAS_MOV, default=[c for c in st.session_state.saved_cols_mov if c in COLUNAS_MOV], key="ms_mov_key", on_change=update_cols_mov, label_visibility="collapsed")
            cols_m_exibir = [c for c in (st.session_state.saved_cols_mov or COLUNAS_MOV) if c in df_mov.columns] if not df_mov.empty else COLUNAS_MOV
            df_m_show = df_mov.copy()
            if not df_m_show.empty and busca_hm.strip():
                tm = busca_hm.strip().lower()
                df_m_show = df_m_show[df_m_show.astype(str).apply(lambda x: x.str.lower().str.contains(tm, na=False)).any(axis=1)]
            st.dataframe(df_m_show[cols_m_exibir] if not df_m_show.empty else pd.DataFrame(columns=cols_m_exibir), use_container_width=True, hide_index=True, height=440)

    # --- ABA: TERMOS EMITIDOS ---
    if "📄 Termos Emitidos" in mapa_abas:
        with mapa_abas["📄 Termos Emitidos"]:
            c_ht1, c_ht2 = st.columns([4.3, 0.7])
            with c_ht1:
                busca_ht = st.text_input("🔍 Filtrar Termos:", label_visibility="collapsed", placeholder="🔍 Buscar por ID Termo, Patrimônio, Responsável ou Matrícula...")
            with c_ht2:
                with st.popover("👁️ Colunas", use_container_width=True):
                    st.multiselect("Colunas (Termos):", options=COLUNAS_TERMOS, default=[c for c in st.session_state.saved_cols_trm if c in COLUNAS_TERMOS], key="ms_trm_key", on_change=update_cols_trm, label_visibility="collapsed")
            cols_t_exibir = [c for c in (st.session_state.saved_cols_trm or COLUNAS_TERMOS) if c in df_termos.columns] if not df_termos.empty else COLUNAS_TERMOS
            df_t_show = df_termos.copy()
            if not df_t_show.empty and busca_ht.strip():
                tt = busca_ht.strip().lower()
                df_t_show = df_t_show[df_t_show.astype(str).apply(lambda x: x.str.lower().str.contains(tt, na=False)).any(axis=1)]
            st.dataframe(df_t_show[cols_t_exibir] if not df_t_show.empty else pd.DataFrame(columns=cols_t_exibir), use_container_width=True, hide_index=True, height=440)

    # --- ABA: IMPORTAR / EXPORTAR & BACKUP ---
    if "📥 Importar / Exportar & Backup" in mapa_abas:
        with mapa_abas["📥 Importar / Exportar & Backup"]:
            st.subheader("📤 Exportar Relatórios do Sistema (.xlsx)")
            stamp = datetime.now().strftime('%Y%m%d_%H%M')
            c_exp1, c_exp2, c_exp3 = st.columns(3)

            with c_exp1:
                df_a_exp = df_ativos[[c for c in COLUNAS_ATIVOS if c in df_ativos.columns]] if not df_ativos.empty else pd.DataFrame(columns=COLUNAS_ATIVOS)
                if st.download_button("📥 Baixar Relatório de Ativos (.xlsx)", data=converter_df_excel_simples(df_a_exp, "Ativos"), file_name=f"Ativos_Procisa_{stamp}.xlsx", use_container_width=True):
                    registrar_log_auditoria("EXPORTAÇÃO EXCEL", "Ativos", f"Download de {len(df_a_exp)} ativos.")
                df_e_exp = df_empregados[COLUNAS_EMPREGADOS] if not df_empregados.empty else pd.DataFrame(columns=COLUNAS_EMPREGADOS)
                if st.download_button("📥 Baixar Base de Colaboradores (.xlsx)", data=converter_df_excel_simples(df_e_exp, "Colaboradores"), file_name=f"Colaboradores_Procisa_{stamp}.xlsx", use_container_width=True):
                    registrar_log_auditoria("EXPORTAÇÃO EXCEL", "Colaboradores", f"Download de {len(df_e_exp)} colaboradores.")

            with c_exp2:
                df_m_exp = df_mov[COLUNAS_MOV] if not df_mov.empty else pd.DataFrame(columns=COLUNAS_MOV)
                if st.download_button("📥 Baixar Histórico Movimentações (.xlsx)", data=converter_df_excel_simples(df_m_exp, "Movimentacoes"), file_name=f"Movimentacoes_Procisa_{stamp}.xlsx", use_container_width=True):
                    registrar_log_auditoria("EXPORTAÇÃO EXCEL", "Movimentações", f"Download de {len(df_m_exp)} movimentações.")
                df_t_exp = df_termos[COLUNAS_TERMOS] if not df_termos.empty else pd.DataFrame(columns=COLUNAS_TERMOS)
                if st.download_button("📥 Baixar Relatório de Termos (.xlsx)", data=converter_df_excel_simples(df_t_exp, "Termos"), file_name=f"Termos_Procisa_{stamp}.xlsx", use_container_width=True):
                    registrar_log_auditoria("EXPORTAÇÃO EXCEL", "Termos", f"Download de {len(df_t_exp)} termos.")

            with c_exp3:
                df_d_exp = df_diverg[COLUNAS_DIVERG] if not df_diverg.empty else pd.DataFrame(columns=COLUNAS_DIVERG)
                if st.download_button("📥 Baixar Relatório Divergências (.xlsx)", data=converter_df_excel_simples(df_d_exp, "Divergencias"), file_name=f"Divergencias_Procisa_{stamp}.xlsx", use_container_width=True):
                    registrar_log_auditoria("EXPORTAÇÃO EXCEL", "Divergências", f"Download de {len(df_d_exp)} divergências.")
                backup_bytes = gerar_backup_completo_excel({
                    "Ativos_Master": df_a_exp, "Colaboradores": df_e_exp,
                    "Movimentacoes": df_m_exp, "Termos": df_t_exp, "Divergencias": df_d_exp
                })
                if st.download_button("📦 Baixar Backup Completo (Multi-Abas)", data=backup_bytes, file_name=f"Backup_Geral_Procisa_{stamp}.xlsx", type="primary", use_container_width=True):
                    registrar_log_auditoria("BACKUP COMPLETO", "Sistema", "Exportação de todas as tabelas em arquivo multi-abas.")

            st.divider()
            st.subheader("📥 Carga Inicial / Atualização em Massa (Upload)")
            col_up1, col_up2 = st.columns(2)
            with col_up1:
                st.markdown("##### 📦 Planilha de Equipamentos")
                gerar_sn_opt = st.checkbox("Gerar chave automática (`SN-<série>`) para linhas sem patrimônio", value=True, key="opt_up_sn")
                dif_dup_opt = st.checkbox("Preservar patrimônios duplicados (diferenciar com `-2`, `-3`...)", value=True, key="opt_up_dup")
                arquivo_up = st.file_uploader("Arraste o arquivo Excel de EQUIPAMENTOS (.xlsx)", type=["xlsx"])
                if arquivo_up:
                    try:
                        df_raw_up = pd.read_excel(arquivo_up)
                        cols_norm = [normalizar_nome_coluna(c) for c in df_raw_up.columns]
                        if 'patrimonio' not in cols_norm:
                            st.error(f"A coluna 'patrimonio' não foi encontrada. Colunas lidas: {cols_norm}")
                        else:
                            df_up, stats_up = _preparar_planilha_ativos_upload(
                                df_raw_up,
                                gerar_chave_sn=gerar_sn_opt,
                                diferenciar_duplicados=dif_dup_opt
                            )

                            atuais_set = set(df_ativos['patrimonio'].astype(str).str.strip()) if not df_ativos.empty else set()
                            novos_set = set(df_up['patrimonio'])
                            qtd_antes, qtd_novos = len(atuais_set), len(novos_set - atuais_set)
                            qtd_atualizados, qtd_depois = len(novos_set.intersection(atuais_set)), len(atuais_set.union(novos_set))

                            st.caption(
                                f"Linhas na planilha: **{len(df_raw_up)}** | Prontas para subir: **{len(df_up)}** | "
                                f"Antes: **{qtd_antes}** | Novos: **+{qtd_novos}** | Atualizados: **{qtd_atualizados}** | Projeção: **{qtd_depois}**"
                            )
                            detalhes_auto = []
                            if stats_up['qtd_sem_pat_gerados'] > 0:
                                detalhes_auto.append(f"🔑 {stats_up['qtd_sem_pat_gerados']} chaves geradas por Nº de Série")
                            if stats_up['qtd_dup_tratados'] > 0:
                                acao_dup = "diferenciados" if dif_dup_opt else "unificados"
                                detalhes_auto.append(f"♻️ {stats_up['qtd_dup_tratados']} patrimônios duplicados {acao_dup}")
                            if stats_up['qtd_status_auto'] > 0:
                                detalhes_auto.append(f"⚙️ {stats_up['qtd_status_auto']} status classificados automaticamente pela cautela")
                            if detalhes_auto:
                                st.info(" | ".join(detalhes_auto))

                            st.dataframe(df_up[['patrimonio', 'equipamento', 'numero_serie', 'cautela', 'status_sistema', 'status_cadastro']].head(5), use_container_width=True, hide_index=True)

                            if st.button("🚀 Confirmar e Subir Equipamentos", type="primary"):
                                with st.spinner("Enviando equipamentos para o Supabase em lotes de 100..."):
                                    expurgar_linhas_nulas_nuvem()
                                    if salvar_dados_massa('ativos_master', df_up, COLUNAS_ATIVOS, tamanho_lote=100):
                                        registrar_log_auditoria(
                                            "UPLOAD PLANILHA",
                                            arquivo_up.name,
                                            f"Arquivo '{arquivo_up.name}' enviado ({len(df_up)} registros). Novos: +{qtd_novos} | Atualizados: {qtd_atualizados}."
                                        )
                                        st.session_state.resumo_ultima_operacao = {
                                            'titulo': f"Envio da planilha '{arquivo_up.name}' concluído!",
                                            'hora': datetime.now().strftime('%d/%m/%Y %H:%M:%S'),
                                            'qtd_antes': qtd_antes, 'novos': qtd_novos,
                                            'atualizados': qtd_atualizados, 'qtd_depois': qtd_depois
                                        }
                                        st.rerun()
                    except Exception as e:
                        st.error(f"Erro ao ler o arquivo Excel: {e}")

            with col_up2:
                st.markdown("##### 👥 Planilha de Colaboradores")
                arquivo_emp = st.file_uploader("Arraste a planilha de COLABORADORES (.xlsx)", type=["xlsx"], key="up_emp")
                if arquivo_emp:
                    try:
                        df_emp_up = pd.read_excel(arquivo_emp)
                        df_emp_up.columns = [normalizar_nome_coluna(c) for c in df_emp_up.columns]
                        if 'matricula' not in df_emp_up.columns:
                            st.error("A coluna obrigatória 'matricula' não foi encontrada.")
                        else:
                            total_lido = len(df_emp_up)
                            df_emp_up = df_emp_up[df_emp_up['matricula'].apply(matricula_valida)].copy()
                            df_emp_up['matricula'] = df_emp_up['matricula'].apply(limpar_texto_matricula)
                            df_emp_up = df_emp_up.drop_duplicates(subset=['matricula'], keep='last')
                            st.caption(f"**{len(df_emp_up)}** colaboradores válidos prontos ({total_lido - len(df_emp_up)} linhas sem matrícula ignoradas).")
                            st.dataframe(df_emp_up.head(3), use_container_width=True)

                            if st.button("🚀 Subir Base de Colaboradores", type="primary"):
                                with st.spinner("Atualizando colaboradores no Supabase..."):
                                    expurgar_linhas_nulas_nuvem()
                                    if salvar_dados_massa('empregados', df_emp_up, COLUNAS_EMPREGADOS, tamanho_lote=500):
                                        registrar_log_auditoria("UPLOAD COLABORADORES", arquivo_emp.name, f"Base de {len(df_emp_up)} colaboradores atualizada.")
                                        st.success("✅ Base de colaboradores salva com sucesso na nuvem!")
                                        st.rerun()
                    except Exception as e:
                        st.error(f"Erro ao ler arquivo: {e}")

    # --- ABA: INVALIDAR CADASTRO (EXCLUSIVO SUPERVISOR) ---
    if "🚫 Invalidar Cadastro (Supervisor)" in mapa_abas:
        with mapa_abas["🚫 Invalidar Cadastro (Supervisor)"]:
            st.subheader("🚫 Invalidar Cadastro (Registro Incorreto / Sem Validade Operacional)")
            st.info("Registros invalidados recebem o status **`CADASTRO INVALIDADO`**, são removidos dos indicadores operacionais e das filas de movimentação, e ficam preservados no **HISTÓRICO DE CADASTROS INVALIDADOS** para auditoria.")

            if not df_ativos.empty:
                df_validos_inv = df_ativos[~df_ativos.apply(is_cadastro_invalidado, axis=1)].copy()
                busca_inv = st.text_input("🔍 Filtrar ativos antes de marcar (Patrimônio, Série, Equipamento ou Cautela):")
                cols_inv = [c for c in ['patrimonio', 'equipamento', 'marca', 'modelo', 'numero_serie', 'status_sistema', 'status_cadastro', 'cautela'] if c in df_validos_inv.columns]
                df_inv_view = df_validos_inv[cols_inv].copy()
                if busca_inv.strip():
                    t_i = busca_inv.strip().lower()
                    df_inv_view = df_inv_view[df_inv_view.astype(str).apply(lambda x: x.str.lower().str.contains(t_i, na=False)).any(axis=1)]

                df_inv_view.insert(0, "Invalidar", False)
                df_edit_inv = st.data_editor(
                    df_inv_view, hide_index=True, use_container_width=True, height=320,
                    disabled=[c for c in df_inv_view.columns if c != "Invalidar"],
                    column_config={"Invalidar": st.column_config.CheckboxColumn("🚫 Invalidar?", default=False)},
                    key="editor_inv_ativos"
                )

                sel_inv = df_edit_inv[df_edit_inv["Invalidar"] == True]
                if not sel_inv.empty:
                    pats_inv = sel_inv['patrimonio'].astype(str).tolist()
                    st.warning(f"⚠️ **{len(pats_inv)} cadastro(s)** selecionado(s) para invalidação: `{', '.join(pats_inv)}`")
                    c_m1, c_m2 = st.columns(2)
                    with c_m1:
                        motivo_inv_sel = st.selectbox("Motivo da Invalidação *:", LISTA_MOTIVOS_INVALIDACAO)
                    with c_m2:
                        obs_inv = st.text_input("Observação / Detalhamento (Obrigatório se 'Outros motivos'):")

                    if st.button(f"🚫 Confirmar CADASTRO INVALIDADO ({len(pats_inv)} item/itens)", type="primary"):
                        if motivo_inv_sel == "Outros motivos" and not obs_inv.strip():
                            st.error("⛔ Para 'Outros motivos', é obrigatório preencher a Observação / Detalhamento.")
                        else:
                            try:
                                hoje_s = datetime.now().strftime('%Y-%m-%d')
                                motivo_final = f"{motivo_inv_sel} — {obs_inv.strip()}" if obs_inv.strip() else motivo_inv_sel
                                for p_in in pats_inv:
                                    supabase.table('ativos_master').update({
                                        'status_sistema': 'CADASTRO INVALIDADO',
                                        'status_cadastro': 'Invalidado',
                                        'motivo_invalidacao': motivo_final,
                                        'atualizado_em': hoje_s,
                                        'acessorios': f"[CADASTRO INVALIDADO em {hoje_s}: {motivo_final}]"
                                    }).eq('patrimonio', p_in).execute()
                                registrar_log_auditoria("CADASTRO INVALIDADO", f"{len(pats_inv)} itens", f"Motivo: {motivo_final} | Patrimônios: {', '.join(pats_inv)}")
                                st.cache_data.clear()
                                st.success(f"✅ {len(pats_inv)} registro(s) marcado(s) como `CADASTRO INVALIDADO` com trilha de auditoria!")
                                st.rerun()
                            except Exception as e:
                                st.error(f"Erro ao invalidar cadastro: {e}")

                # --- ZONA DE PERIGO: EXCLUSÃO DEFINITIVA EM MASSA COM CONFIRMAÇÃO E SENHA ---
                st.divider()
                df_invs_existentes = df_ativos[df_ativos.apply(is_cadastro_invalidado, axis=1)]
                qtd_invs_tot = len(df_invs_existentes)
                qtd_base_tot = len(df_ativos)

                with st.expander("💣 Zona de Perigo — Exclusão Definitiva em Massa (Requer Confirmação e Senha)", expanded=False):
                    st.error("⚠️ **Atenção:** Esta ação exclui permanentemente os registros selecionados do banco de dados (Supabase) e **não pode ser desfeita**.")

                    escopo_exc = st.radio(
                        "Escolha o que deseja excluir definitivamente:",
                        [
                            f"🗑️ Excluir TODOS os Cadastros Invalidados ({qtd_invs_tot} registro(s))",
                            f"🔥 Excluir TUDO da Base de Equipamentos ({qtd_base_tot} registro(s) — Zerar base)"
                        ],
                        key="radio_escopo_exc_tudo"
                    )

                    with st.form("form_exclusao_total_ativos"):
                        motivo_exc_tudo = st.text_input("Motivo da Exclusão Definitiva (Obrigatório para Auditoria) *:")
                        senha_exc_tudo = st.text_input(
                            f"🔐 Digite sua senha de acesso ({st.session_state.get('usuario', '')}) para autorizar *:",
                            type="password"
                        )
                        conf_exc_tudo = st.checkbox(
                            "⚠️ Confirmo que desejo excluir definitivamente os registros selecionados e estou ciente de que esta ação é irreversível."
                        )

                        if st.form_submit_button("💣 Confirmar Exclusão Definitiva", type="primary"):
                            if not conf_exc_tudo:
                                st.error("⛔ Marque a caixa de confirmação para prosseguir.")
                            elif not motivo_exc_tudo.strip():
                                st.error("⛔ Informe o motivo da exclusão para registro na auditoria.")
                            elif not _validar_senha_usuario_logado(senha_exc_tudo):
                                st.error("⛔ Senha incorreta! A exclusão foi bloqueada.")
                            else:
                                eh_tudo = escopo_exc.startswith("🔥")
                                pats_alvo_del = (
                                    df_ativos['patrimonio'].astype(str).tolist()
                                    if eh_tudo
                                    else df_invs_existentes['patrimonio'].astype(str).tolist()
                                )
                                if not pats_alvo_del:
                                    st.warning("Não há registros correspondentes para excluir.")
                                else:
                                    try:
                                        total_del = len(pats_alvo_del)
                                        barra_del = st.progress(0, text=f"Excluindo 0 de {total_del} registros...")
                                        for i in range(0, total_del, 100):
                                            lote_del = pats_alvo_del[i : i + 100]
                                            supabase.table('ativos_master').delete().in_('patrimonio', lote_del).execute()
                                            feitos = min(i + 100, total_del)
                                            barra_del.progress(feitos / max(1, total_del), text=f"Excluindo {feitos} de {total_del} registros...")

                                        if eh_tudo:
                                            # Limpeza residual de eventuais linhas com patrimônio nulo/vazio
                                            expurgar_linhas_nulas_nuvem()

                                        barra_del.empty()
                                        tipo_log_del = "EXCLUSÃO TOTAL BASE EQUIPAMENTOS" if eh_tudo else "EXCLUSÃO TOTAL CADASTROS INVALIDADOS"
                                        registrar_log_auditoria(
                                            tipo_log_del,
                                            f"{total_del} registros",
                                            f"Exclusão definitiva autorizada com senha por {st.session_state.get('nome_real', '')}. Motivo: {motivo_exc_tudo.strip()}"
                                        )
                                        st.cache_data.clear()
                                        st.success(f"✅ {total_del} registro(s) excluído(s) definitivamente com sucesso!")
                                        st.rerun()
                                    except Exception as e:
                                        st.error(f"Erro ao executar exclusão em massa: {e}")
            else:
                st.info("Base de ativos vazia.")

    # --- ABA: HISTÓRICO DE CADASTROS INVALIDADOS ---
    if "📜 HISTÓRICO DE CADASTROS INVALIDADOS" in mapa_abas:
        with mapa_abas["📜 HISTÓRICO DE CADASTROS INVALIDADOS"]:
            st.subheader("📜 HISTÓRICO DE CADASTROS INVALIDADOS")
            st.caption("Registros criados incorretamente e bloqueados para operação. Preservados exclusivamente para rastreabilidade e auditoria.")
            if not df_ativos.empty:
                df_hist_inv = df_ativos[df_ativos.apply(is_cadastro_invalidado, axis=1)].copy()
                if not df_hist_inv.empty:
                    cols_hi = [c for c in ['patrimonio', 'equipamento', 'marca', 'modelo', 'numero_serie', 'status_sistema', 'status_cadastro', 'motivo_invalidacao', 'atualizado_em', 'acessorios'] if c in df_hist_inv.columns]
                    st.dataframe(df_hist_inv[cols_hi], use_container_width=True, hide_index=True, height=380)
                    st.download_button(
                        "📥 Exportar Histórico de Cadastros Invalidados (.xlsx)",
                        data=converter_df_excel_simples(df_hist_inv[cols_hi], "Cadastros_Invalidados"),
                        file_name=f"Historico_Cadastros_Invalidados_{datetime.now().strftime('%Y%m%d')}.xlsx"
                    )
                else:
                    st.success("Nenhum cadastro invalidado registrado até o momento.")
            else:
                st.info("Base de ativos vazia.")

    exibir_marca_desenvolvedor()


# ==========================================
# MÓDULO: GESTÃO DE USUÁRIOS (EXCLUSIVO SUPERVISOR — COM CHECKBOXES INDIVIDUAIS)
# ==========================================
def render_modulo_usuarios(df_usuarios):
    if not obter_permissao("gestao_usuarios"):
        st.error("⛔ Acesso negado. A Gestão de Usuários e Permissões é exclusiva do Supervisor.")
        st.stop()

    st.markdown("<style>div.block-container{padding-top: 2.8rem; padding-bottom: 1rem;}</style>", unsafe_allow_html=True)
    st.subheader("👥 Painel Admin — Gestão de Usuários e Permissões Individuais")

    aba_listar, aba_novo, aba_editar = st.tabs(["Visão Geral", "➕ Novo Usuário (Com Permissões)", "✏️ Editar Permissões / Bloquear"])

    with aba_listar:
        if not df_usuarios.empty:
            df_u_show = df_usuarios.copy()
            if 'permissoes' in df_u_show.columns:
                df_u_show['permissoes_resumo'] = df_u_show.apply(
                    lambda r: f"{sum(1 for v in parse_permissoes_usuario(r.get('perfil',''), r.get('permissoes','')).values() if v)}/{len(CATALOGO_PERMISSOES)} ações ativas",
                    axis=1
                )
            cols_u = [c for c in ['usuario', 'nome', 'perfil', 'permissoes_resumo'] if c in df_u_show.columns]
            st.dataframe(df_u_show[cols_u], use_container_width=True, hide_index=True)
        else:
            st.info("Nenhum usuário cadastrado.")

    with aba_novo:
        st.caption("Escolha o Perfil Base para pré-marcar as permissões padrão e, antes de concluir, marque ou desmarque cada ação individualmente.")
        novo_perfil = st.selectbox("1️⃣ Nível de Acesso (Perfil Base) *:", PERFIS_OFICIAIS, key="novo_user_perfil_base")
        padrao_p = PERMISSOES_PADRAO_PERFIL.get(novo_perfil, {})

        with st.form(f"form_novo_user_{novo_perfil}"):
            col1, col2 = st.columns(2)
            with col1:
                novo_login = st.text_input("Matrícula / Login de Acesso *")
                novo_nome = st.text_input("Nome Completo *")
            with col2:
                nova_senha = st.text_input("Senha Inicial *", type="password")
                st.text_input("Perfil Selecionado", value=novo_perfil, disabled=True)

            st.markdown("###### 2️⃣ Permissões Individuais (Clique para habilitar ou desabilitar cada ação):")
            cp1, cp2 = st.columns(2)
            perms_novas = {}
            for idx_p, (chave_p, rotulo_p) in enumerate(CATALOGO_PERMISSOES):
                alvo_col = cp1 if idx_p % 2 == 0 else cp2
                with alvo_col:
                    perms_novas[chave_p] = st.checkbox(
                        rotulo_p,
                        value=bool(padrao_p.get(chave_p, False)),
                        key=f"chk_novo_{novo_perfil}_{chave_p}"
                    )

            if st.form_submit_button("💾 Cadastrar Usuário com Permissões", type="primary"):
                if novo_login.strip() and nova_senha.strip() and novo_nome.strip():
                    login_limpo = novo_login.strip()
                    if not df_usuarios.empty and login_limpo in df_usuarios['usuario'].values:
                        st.error("Este login já existe! Escolha outro.")
                    else:
                        try:
                            perms_json = json.dumps(perms_novas, ensure_ascii=False)
                            supabase.table('usuarios').insert({
                                'usuario': login_limpo,
                                'senha': str(nova_senha).strip(),
                                'perfil': novo_perfil,
                                'nome': novo_nome.strip(),
                                'permissoes': perms_json
                            }).execute()
                            st.cache_data.clear()
                            qtd_ativas = sum(1 for v in perms_novas.values() if v)
                            registrar_log_auditoria(
                                "CRIAÇÃO USUÁRIO",
                                login_limpo,
                                f"Usuário '{novo_nome.strip()}' criado com perfil '{novo_perfil}' ({qtd_ativas}/{len(CATALOGO_PERMISSOES)} permissões ativas)."
                            )
                            st.success(f"✅ Usuário {novo_nome} cadastrado com sucesso!")
                            st.rerun()
                        except Exception as e:
                            st.error(f"Erro ao criar usuário (verifique se a coluna 'permissoes' foi criada no Supabase): {e}")
                else:
                    st.error("Preencha todos os campos obrigatórios.")

    with aba_editar:
        if not df_usuarios.empty:
            usuario_editar = st.selectbox("Selecione o Usuário para alterar:", df_usuarios['usuario'].tolist(), key="sel_user_editar")
            if usuario_editar:
                user_match = df_usuarios[df_usuarios['usuario'] == usuario_editar].iloc[0].to_dict()
                opcoes_p_ed = PERFIS_OFICIAIS + ["Bloqueado"]
                perfil_atual = normalizar_perfil(user_match.get('perfil', 'Operação Procisa')) if str(user_match.get('perfil', '')) != "Bloqueado" else "Bloqueado"
                idx_p = opcoes_p_ed.index(perfil_atual) if perfil_atual in opcoes_p_ed else 0

                col_a, col_b = st.columns(2)
                with col_a:
                    senha_reset = st.text_input("Nova Senha", value=str(user_match.get('senha', '')), key=f"ed_sen_{usuario_editar}")
                with col_b:
                    perfil_edit = st.selectbox("Mudar Perfil / Status", opcoes_p_ed, index=idx_p, key=f"ed_perf_{usuario_editar}")

                perms_atuais = parse_permissoes_usuario(perfil_edit if perfil_edit != "Bloqueado" else perfil_atual, user_match.get('permissoes', ''))
                if perfil_edit != perfil_atual and perfil_edit in PERMISSOES_PADRAO_PERFIL:
                    perms_atuais = dict(PERMISSOES_PADRAO_PERFIL[perfil_edit])

                st.markdown("###### Permissões Individuais deste Usuário:")
                ep1, ep2 = st.columns(2)
                perms_editadas = {}
                for idx_e, (chave_e, rotulo_e) in enumerate(CATALOGO_PERMISSOES):
                    alvo_col_e = ep1 if idx_e % 2 == 0 else ep2
                    with alvo_col_e:
                        perms_editadas[chave_e] = st.checkbox(
                            rotulo_e,
                            value=bool(perms_atuais.get(chave_e, False)),
                            key=f"chk_ed_{usuario_editar}_{perfil_edit}_{chave_e}"
                        )

                motivo_u = st.text_input("Motivo da Alteração / Bloqueio (Para Auditoria):", key=f"mot_u_{usuario_editar}")
                col_bt1, col_bt2 = st.columns(2)
                with col_bt1:
                    if st.button("💾 Salvar Alterações e Permissões", use_container_width=True, type="primary"):
                        try:
                            perms_json_ed = json.dumps(perms_editadas, ensure_ascii=False)
                            supabase.table('usuarios').update({
                                'senha': str(senha_reset).strip(),
                                'perfil': perfil_edit,
                                'permissoes': perms_json_ed
                            }).eq('usuario', usuario_editar).execute()
                            st.cache_data.clear()
                            qtd_at_ed = sum(1 for v in perms_editadas.values() if v)
                            registrar_log_auditoria(
                                "EDIÇÃO USUÁRIO",
                                usuario_editar,
                                f"Perfil: '{perfil_edit}' ({qtd_at_ed}/{len(CATALOGO_PERMISSOES)} permissões ativas). Motivo: {motivo_u.strip()}"
                            )
                            st.success(f"✅ Dados e permissões de {usuario_editar} atualizados!")
                            st.rerun()
                        except Exception as e:
                            st.error(f"Erro ao atualizar usuário: {e}")
                with col_bt2:
                    if st.button("🔒 Bloquear Acesso do Usuário", use_container_width=True):
                        if usuario_editar in [st.session_state.get('usuario'), 'master', '150071']:
                            st.warning("Não é possível bloquear o usuário Supervisor principal ou o próprio acesso ativo.")
                        elif not motivo_u.strip():
                            st.error("⛔ Informe o motivo do bloqueio para auditoria.")
                        else:
                            try:
                                supabase.table('usuarios').update({
                                    'perfil': 'Bloqueado',
                                    'senha': f"BLOQ-{datetime.now().strftime('%Y%m%d%H%M%S')}"
                                }).eq('usuario', usuario_editar).execute()
                                st.cache_data.clear()
                                registrar_log_auditoria("BLOQUEIO USUÁRIO", usuario_editar, f"Acesso bloqueado. Motivo: {motivo_u.strip()}")
                                st.success(f"✅ Acesso de {usuario_editar} bloqueado com histórico preservado!")
                                st.rerun()
                            except Exception as e:
                                st.error(f"Erro ao bloquear usuário: {e}")

    exibir_marca_desenvolvedor()


# ==========================================
# MÓDULO: AUDITORIA GERAL
# ==========================================
def render_modulo_auditoria(df_ativos, df_mov, df_termos, df_diverg, df_logs, df_usuarios, df_empregados):
    nivel_aud = obter_permissao("auditoria")
    st.markdown("<style>div.block-container{padding-top: 2.8rem; padding-bottom: 1rem;}</style>", unsafe_allow_html=True)

    if nivel_aud == "total":
        st.subheader("🛡️ Central de Auditoria e Rastreabilidade (Supervisor — Acesso Total)")
        info_cap = calcular_uso_supabase([df_ativos, df_mov, df_termos, df_diverg, df_logs, df_usuarios, df_empregados], limite_mb=500.0)
        st.markdown(
            f"<div style='background-color: #f8f9fa; border: 1px solid #e9ecef; border-radius: 6px; padding: 6px 14px; font-size: 0.80rem; color: #555; display: flex; justify-content: space-between; align-items: center; margin-bottom: 15px;'>"
            f"<span>☁️ <b>Armazenamento Supabase (500 MB):</b> Utilizado: <b>{info_cap['usado_mb']:.2f} MB ({info_cap['pct_usado']:.1f}%)</b> &nbsp;|&nbsp; Livre: <b>{info_cap['livre_mb']:.2f} MB ({info_cap['pct_livre']:.1f}%)</b> &nbsp;|&nbsp; Tabelas: {info_cap['dados_puros_kb']:.1f} KB ({info_cap['total_linhas']} reg.)</span>"
            f"<span style='color: #888; font-size: 0.74rem;'>Desenvolvido por Marcos Paulo Da Veiga Carvalho</span>"
            f"</div>",
            unsafe_allow_html=True
        )
    elif nivel_aud == "consulta":
        st.subheader("🛡️ Histórico e Auditoria (Armazenista — Somente Consulta)")
    else:
        st.subheader("📋 Minhas Movimentações e Solicitações (Operação Procisa)")

    lista_eventos = []
    if nivel_aud in ["total", "consulta"] and not df_logs.empty:
        for _, r in df_logs.iterrows():
            lista_eventos.append({
                'Data / Hora': str(r.get('data_registro', '')),
                'Tipo de Evento': str(r.get('tipo_divergencia', '')).replace('[LOG-SISTEMA] ', ''),
                'Alvo / Patrimônio': str(r.get('patrimonio', '')),
                'Usuário / Responsável': str(r.get('analista_responsavel', '')),
                'Detalhes da Operação': str(r.get('observacoes', ''))
            })
    if not df_mov.empty:
        for _, r in df_mov.iterrows():
            lista_eventos.append({
                'Data / Hora': str(r.get('data_hora', '')),
                'Tipo de Evento': f"MOVIMENTAÇÃO ({r.get('tipo_mov', '')})",
                'Alvo / Patrimônio': str(r.get('patrimonio', '')),
                'Usuário / Responsável': str(r.get('solicitante', '')),
                'Detalhes da Operação': f"Origem: {r.get('origem', '')} -> Destino: {r.get('destino', '')} | Status: {r.get('status_mov', '')}"
            })
    if nivel_aud in ["total", "consulta"] and not df_termos.empty:
        for _, r in df_termos.iterrows():
            lista_eventos.append({
                'Data / Hora': str(r.get('data_emissao', '')),
                'Tipo de Evento': "TERMO DE RESPONSABILIDADE",
                'Alvo / Patrimônio': str(r.get('patrimonio', '')),
                'Usuário / Responsável': str(r.get('responsavel', '')),
                'Detalhes da Operação': f"Termo {r.get('id_termo', '')} | Unidade: {r.get('unidade', '')} | Status: {r.get('status_termo', '')} | Baixa: {r.get('data_baixa', '-')}"
            })

    df_auditoria = pd.DataFrame(lista_eventos)
    if not df_auditoria.empty:
        if nivel_aud == "proprias":
            nome_u = str(st.session_state.get('nome_real', '')).strip().upper()
            login_u = str(st.session_state.get('usuario', '')).strip().upper()
            mask_proprio = (
                df_auditoria['Usuário / Responsável'].str.upper().str.contains(nome_u, regex=False, na=False) |
                df_auditoria['Usuário / Responsável'].str.upper().str.contains(login_u, regex=False, na=False) |
                df_auditoria['Detalhes da Operação'].str.upper().str.contains(nome_u, regex=False, na=False)
            )
            df_auditoria = df_auditoria[mask_proprio].copy()
        df_auditoria = df_auditoria.sort_values(by='Data / Hora', ascending=False).reset_index(drop=True)

    if not df_auditoria.empty:
        col_f1, col_f2 = st.columns(2)
        with col_f1:
            filtro_tipo = st.selectbox("Filtrar por Tipo de Ação:", ["Todos"] + sorted(df_auditoria['Tipo de Evento'].unique().tolist()))
        with col_f2:
            busca_texto = st.text_input("Buscar por Patrimônio, ID FER, Usuário ou Palavra-chave:")

        df_filtrado = df_auditoria.copy()
        if filtro_tipo != "Todos":
            df_filtrado = df_filtrado[df_filtrado['Tipo de Evento'] == filtro_tipo]
        if busca_texto.strip():
            termo = busca_texto.strip().lower()
            mask = (
                df_filtrado['Alvo / Patrimônio'].str.lower().str.contains(termo, na=False) |
                df_filtrado['Usuário / Responsável'].str.lower().str.contains(termo, na=False) |
                df_filtrado['Detalhes da Operação'].str.lower().str.contains(termo, na=False)
            )
            df_filtrado = df_filtrado[mask]

        st.dataframe(df_filtrado, use_container_width=True, hide_index=True, height=440)
        if nivel_aud in ["total", "consulta"]:
            out_aud = io.BytesIO()
            with pd.ExcelWriter(out_aud, engine='openpyxl') as writer:
                df_filtrado.to_excel(writer, index=False, sheet_name='Auditoria_Sistema')
            st.download_button(
                label="📥 Exportar Relatório de Auditoria (.xlsx)",
                data=out_aud.getvalue(),
                file_name=f"Relatorio_Auditoria_Procisa_{datetime.now().strftime('%Y%m%d_%H%M')}.xlsx",
                mime="application/vnd.openxmlformats-officedocument.spreadsheetml.sheet"
            )
    else:
        st.info("Nenhum evento encontrado para o seu nível de acesso.")

    exibir_marca_desenvolvedor()
