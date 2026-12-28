import streamlit as st
import pandas as pd
from datetime import datetime
import nuvem
import pdf_termo

supabase = nuvem.supabase
buscar_ativo = nuvem.buscar_ativo
registrar_log_auditoria = nuvem.registrar_log_auditoria
limpar_texto_matricula = nuvem.limpar_texto_matricula
exibir_marca_desenvolvedor = nuvem.exibir_marca_desenvolvedor
is_cadastro_invalidado = getattr(nuvem, 'is_cadastro_invalidado', lambda r: False)
obter_permissao = getattr(nuvem, 'obter_permissao', lambda acao: False)
normalizar_perfil = getattr(nuvem, 'normalizar_perfil', lambda p: p)
gerar_termo_pdf = pdf_termo.gerar_termo_pdf


def _filtrar_ativos_validos(df_ativos):
    if df_ativos is None or df_ativos.empty:
        return pd.DataFrame()
    return df_ativos[~df_ativos.apply(is_cadastro_invalidado, axis=1)].copy()


def localizar_colaborador(termo, df_empregados):
    if df_empregados is None or df_empregados.empty or not termo:
        return {}
    t_limpo = limpar_texto_matricula(termo)
    if not t_limpo:
        return {}
    s_mat = df_empregados['matricula'].fillna("").apply(limpar_texto_matricula)
    m1 = df_empregados[s_mat == t_limpo]
    if not m1.empty:
        return m1.iloc[0].fillna("").to_dict()
    t_sem_zero = t_limpo.lstrip("0")
    if t_sem_zero:
        m2 = df_empregados[s_mat.apply(lambda x: x.lstrip("0") == t_sem_zero)]
        if not m2.empty:
            return m2.iloc[0].fillna("").to_dict()
    if 'nome' in df_empregados.columns:
        m3 = df_empregados[df_empregados['nome'].fillna("").astype(str).str.upper().str.contains(t_limpo.upper(), regex=False, na=False)]
        if not m3.empty:
            return m3.iloc[0].fillna("").to_dict()
    return {}


def _resolver_dados_termo_colaborador(resp_raw, mat_raw, unid_raw, proj_raw, df_empregados):
    r_txt = str(resp_raw or "").strip()
    m_txt = limpar_texto_matricula(mat_raw)
    if r_txt.isdigit() and not m_txt:
        m_txt = r_txt
    emp = localizar_colaborador(m_txt or r_txt, df_empregados)
    nome_final = emp.get('nome', '').strip() or ("" if r_txt.isdigit() else r_txt) or r_txt
    mat_final = emp.get('matricula', '').strip() or m_txt
    cpf_final = emp.get('cpf', '').strip()
    rg_final = emp.get('rg', '').strip()
    unid_final = emp.get('unidade', '').strip() or str(unid_raw or "").strip()
    proj_final = emp.get('projeto', '').strip() or str(proj_raw or "").strip()
    return nome_final, mat_final, cpf_final, rg_final, proj_final, unid_final


def render_seletor_excel_equipamentos(df_fonte, chave_unica, multiplo=True, altura=230):
    state_sel = f"sel_excel_pats_{chave_unica}"
    if state_sel not in st.session_state:
        st.session_state[state_sel] = set()
    if df_fonte.empty:
        st.warning("Nenhum equipamento disponível na base para seleção.")
        return pd.DataFrame()

    c_f1, c_f2, c_f3, c_f4 = st.columns([1.5, 2.1, 0.9, 0.7])
    with c_f1:
        col_alvo = st.selectbox("Filtrar Coluna:", ["Patrimônio", "Número de Série", "Item / Código D365", "Equipamento / Marca / Modelo", "Endereçamento 01/02", "Cautela / Responsável", "Todos os Campos"], key=f"col_ex_eqp_{chave_unica}", label_visibility="collapsed")
    with c_f3:
        modo_exato = st.checkbox("🎯 Busca Exata", value=(col_alvo in ["Patrimônio", "Número de Série", "Item / Código D365"]), key=f"exato_eqp_{chave_unica}")
    with c_f2:
        termo_b = st.text_input("Digite para filtrar:", placeholder="🔍 Digite código(s) separados por vírgula ou descrição...", key=f"txt_ex_eqp_{chave_unica}", label_visibility="collapsed")
    with c_f4:
        if st.button(f"🧹 Limpar ({len(st.session_state[state_sel])})", key=f"clr_ex_eqp_{chave_unica}", use_container_width=True):
            st.session_state[state_sel] = set()
            st.rerun()

    df_view = df_fonte.copy()
    for c_g in ['patrimonio', 'item', 'equipamento', 'marca', 'modelo', 'numero_serie', 'status_sistema', 'cautela', 'enderecamento_01', 'enderecamento_02']:
        if c_g not in df_view.columns:
            df_view[c_g] = ""

    if termo_b.strip():
        termos_lista = [t.strip().upper() for t in termo_b.replace(";", ",").split(",") if t.strip()]
        mask_total = pd.Series(False, index=df_view.index)
        for t_item in termos_lista:
            if col_alvo == "Patrimônio":
                s_col = df_view['patrimonio'].fillna("").astype(str).str.strip().str.upper()
            elif col_alvo == "Número de Série":
                s_col = df_view['numero_serie'].fillna("").astype(str).str.strip().str.upper()
            elif col_alvo == "Item / Código D365":
                s_col = df_view['item'].fillna("").astype(str).str.strip().str.upper()
            elif col_alvo == "Equipamento / Marca / Modelo":
                s_col = (df_view['equipamento'].fillna("").astype(str) + " " + df_view['marca'].fillna("").astype(str) + " " + df_view['modelo'].fillna("").astype(str)).str.upper()
            elif col_alvo == "Endereçamento 01/02":
                s_col = (df_view['enderecamento_01'].fillna("").astype(str) + " " + df_view['enderecamento_02'].fillna("").astype(str)).str.upper()
            elif col_alvo == "Cautela / Responsável":
                s_col = df_view['cautela'].fillna("").astype(str).str.upper()
            else:
                s_col = (df_view['patrimonio'].fillna("").astype(str) + " " + df_view['numero_serie'].fillna("").astype(str) + " " + df_view['item'].fillna("").astype(str) + " " + df_view['equipamento'].fillna("").astype(str) + " " + df_view['marca'].fillna("").astype(str) + " " + df_view['modelo'].fillna("").astype(str) + " " + df_view['enderecamento_01'].fillna("").astype(str) + " " + df_view['cautela'].fillna("").astype(str)).str.upper()

            if modo_exato and col_alvo in ["Patrimônio", "Número de Série", "Item / Código D365"]:
                mask_total = mask_total | (s_col == t_item)
            elif modo_exato:
                mask_total = mask_total | s_col.str.split().apply(lambda palavras: t_item in palavras)
            else:
                mask_total = mask_total | s_col.str.contains(t_item, regex=False, na=False)

        mask_ja_marcados = df_view['patrimonio'].astype(str).isin(st.session_state[state_sel])
        df_view = df_view[mask_total | mask_ja_marcados].copy()

    df_grid = pd.DataFrame({
        'Selecionar': df_view['patrimonio'].astype(str).isin(st.session_state[state_sel]),
        'Patrimônio': df_view['patrimonio'].astype(str),
        'Item D365': df_view['item'].astype(str),
        'Equipamento': df_view['equipamento'].astype(str),
        'Marca / Modelo': (df_view['marca'].astype(str) + " " + df_view['modelo'].astype(str)).str.strip(),
        'Nº de Série': df_view['numero_serie'].astype(str),
        'Status': df_view['status_sistema'].astype(str),
        'Cautela / Local': df_view['cautela'].astype(str),
        'Endereço 01': df_view['enderecamento_01'].astype(str),
        'Endereço 02': df_view['enderecamento_02'].astype(str)
    }).sort_values(by=['Selecionar', 'Patrimônio'], ascending=[False, True]).reset_index(drop=True)

    cols_travadas = ['Patrimônio', 'Item D365', 'Equipamento', 'Marca / Modelo', 'Nº de Série', 'Status', 'Cautela / Local', 'Endereço 01', 'Endereço 02']
    editado = st.data_editor(
        df_grid, hide_index=True, use_container_width=True, height=altura, disabled=cols_travadas,
        column_config={'Selecionar': st.column_config.CheckboxColumn("☑️ Selecionar", default=False, width="small")},
        key=f"grid_ex_eqp_{chave_unica}"
    )

    pats_visiveis = set(df_grid['Patrimônio'].tolist())
    pats_marcados_agora = set(editado[editado['Selecionar'] == True]['Patrimônio'].tolist())

    if not multiplo and len(pats_marcados_agora) > 1:
        novos_clicados = list(pats_marcados_agora - st.session_state[state_sel])
        st.session_state[state_sel] = {novos_clicados[0] if novos_clicados else list(pats_marcados_agora)[0]}
        st.rerun()
    else:
        st.session_state[state_sel] = (st.session_state[state_sel] - pats_visiveis) | pats_marcados_agora

    df_sel_final = df_fonte[df_fonte['patrimonio'].astype(str).isin(st.session_state[state_sel])].copy()
    if not df_sel_final.empty:
        resumo_sel = ", ".join([f"Pat {r['patrimonio']} ({r.get('equipamento','')})" for _, r in df_sel_final.iterrows()])
        st.caption(f"✅ **{len(df_sel_final)} equipamento(s) marcado(s):** {resumo_sel}")
    return df_sel_final


def _montar_df_pdf_equipamentos(df_ativos_selecionados, coord_padrao="", nf_padrao="", acessorios_manual=""):
    acess_man = str(acessorios_manual or "").strip()
    linhas_pdf = []
    for _, r in df_ativos_selecionados.iterrows():
        pat = str(r.get('patrimonio', '')).strip()
        cod_item = str(r.get('item', '')).strip()
        acess_cad = str(r.get('acessorios', '')).strip()
        acess_final = acess_man if acess_man else acess_cad
        linhas_pdf.append({
            'marca': str(r.get('marca', '')).strip(), 'modelo': str(r.get('modelo', '')).strip(),
            'numero_serie': str(r.get('numero_serie', '')).strip(), 'patrimonio': pat,
            'condicoes_para_uso': str(r.get('condicoes_para_uso', 'APTO')).strip() or "APTO",
            'acessorios': acess_final,
            'codigo_d365': cod_item if cod_item else pat,
            'descricao_d365': str(r.get('equipamento', '')).strip(),
            'coordenacao': str(r.get('coordenacao', coord_padrao)).strip() or coord_padrao,
            'nf_procisa': str(r.get('nf_procisa', nf_padrao)).strip() or nf_padrao
        })
    return pd.DataFrame(linhas_pdf)


# ==========================================
# MÓDULO: SOLICITAÇÃO DE MOVIMENTAÇÃO
# ==========================================
def render_modulo_solicitacao(df_ativos, df_empregados):
    st.markdown("<style>div.block-container{padding-top: 2.8rem; padding-bottom: 1rem;}</style>", unsafe_allow_html=True)
    st.subheader("📝 Solicitação de Movimentação de Equipamentos")

    opcoes_mov = [
        "MOV-01 | Almoxarifado -> Colaborador", "MOV-02 | Colaborador -> Almoxarifado",
        "MOV-03 | Unidade -> Unidade", "MOV-04.1 | Almoxarifado -> Laboratório RJ",
        "MOV-04.2 | Almoxarifado -> Laboratório SP", "MOV-05.1 | Laboratório RJ -> Almoxarifado",
        "MOV-05.2 | Laboratório SP -> Almoxarifado"
    ]
    c_top1, c_top2 = st.columns(2)
    with c_top1:
        tipo_mov = st.selectbox("1️⃣ Selecione o Tipo de Movimentação:", opcoes_mov)
        cod_tipo = tipo_mov.split(" | ")[0].strip()

    matricula_busca, unidade_escolhida, emp_dict = "", "", {}
    with c_top2:
        if cod_tipo == "MOV-01":
            matricula_busca = st.text_input("2️⃣ Digite a Matrícula (ou Nome) do Colaborador e pressione Enter:")
            if matricula_busca.strip():
                emp_dict = localizar_colaborador(matricula_busca, df_empregados)
                if emp_dict:
                    st.success(f"👤 **Responsável:** {emp_dict.get('nome', '')} | Mat: {emp_dict.get('matricula', '')} | Proj: {emp_dict.get('projeto', '')}")
                else:
                    st.warning("⚠️ Matrícula não localizada. Digite o nome do responsável abaixo.")
        elif cod_tipo == "MOV-03":
            unidades = []
            if not df_empregados.empty and 'unidade' in df_empregados.columns:
                unidades += df_empregados['unidade'].dropna().astype(str).tolist()
            if not df_ativos.empty and 'coordenacao' in df_ativos.columns:
                unidades += df_ativos['coordenacao'].dropna().astype(str).tolist()
            unidades_limpas = sorted({u.strip() for u in unidades if u.strip() and u.strip().lower() != 'none'})
            sel_unid = st.selectbox("2️⃣ Unidade / Coordenação de Destino:", ["Digitar Manualmente..."] + unidades_limpas)
            unidade_escolhida = st.text_input("Nome da Unidade de Destino:") if sel_unid == "Digitar Manualmente..." else sel_unid
        else:
            st.info(f"⚡ Destino configurado automaticamente para **{tipo_mov.split('->')[1].strip()}**.")

    st.markdown("###### 3️⃣ Busque e marque o(s) Equipamento(s) (Cadastros Invalidados, Segregados, Roubados e Baixados ficam bloqueados):")
    df_validos = _filtrar_ativos_validos(df_ativos)
    df_ativos_mov = df_validos[~df_validos['status_sistema'].astype(str).str.upper().str.strip().isin(['SEGREGADO PARA DESCARTE', 'ROUBADO/FURTADO', 'BAIXADO'])].copy() if not df_validos.empty else pd.DataFrame()
    df_sel_ativos = render_seletor_excel_equipamentos(df_ativos_mov, "solic_mov_eqp", multiplo=True, altura=230)

    if not df_sel_ativos.empty:
        primeiro_reg = df_sel_ativos.iloc[0].to_dict()
        origem_auto = str(primeiro_reg.get('cautela', '')) or "ALMOXARIFADO CENTRAL"
        if cod_tipo == "MOV-01":
            origem_auto, destino_auto = "ALMOXARIFADO CENTRAL", emp_dict.get('nome', '')
            projeto_auto = emp_dict.get('projeto', primeiro_reg.get('projeto', ''))
            coord_auto = emp_dict.get('unidade', primeiro_reg.get('coordenacao', ''))
            mat_auto = emp_dict.get('matricula', limpar_texto_matricula(matricula_busca))
        elif cod_tipo in ["MOV-02", "MOV-05.1", "MOV-05.2"]:
            if cod_tipo == "MOV-05.1": origem_auto = "LABORATÓRIO TÉCNICO - RJ"
            elif cod_tipo == "MOV-05.2": origem_auto = "LABORATÓRIO TÉCNICO - SP"
            destino_auto, projeto_auto, coord_auto, mat_auto = "ALMOXARIFADO CENTRAL", "ESTOQUE ALMOXARIFADO", "LOGÍSTICA / ALMOXARIFADO", ""
        elif cod_tipo == "MOV-04.1":
            destino_auto, projeto_auto, coord_auto, mat_auto = "LABORATÓRIO TÉCNICO - RJ", "MANUTENÇÃO / LAB RJ", "LABORATÓRIO RJ", ""
        elif cod_tipo == "MOV-04.2":
            destino_auto, projeto_auto, coord_auto, mat_auto = "LABORATÓRIO TÉCNICO - SP", "MANUTENÇÃO / LAB SP", "LABORATÓRIO SP", ""
        else:
            destino_auto, coord_auto, mat_auto = unidade_escolhida, unidade_escolhida, ""
            projeto_auto = primeiro_reg.get('projeto', '')

        sufixo_key = f"{cod_tipo}_{mat_auto}_{unidade_escolhida}"
        with st.form("form_solicitacao_multipla"):
            c1, c2, c3 = st.columns(3)
            with c1:
                st.text_input("Modalidade Selecionada", value=tipo_mov, disabled=True)
                origem = st.text_input("Origem Padrão", value=origem_auto, key=f"orig_{sufixo_key}")
            with c2:
                destino = st.text_input("Nome do Responsável / Destino *", value=destino_auto, key=f"dest_{sufixo_key}")
                projeto = st.text_input("Projeto (Destino)", value=projeto_auto, key=f"proj_{sufixo_key}")
            with c3:
                coordenacao = st.text_input("Coordenação / Área (Destino)", value=coord_auto, key=f"coord_{sufixo_key}")
                matricula_col = st.text_input("Matrícula do Colaborador", value=mat_auto, key=f"mat_{sufixo_key}")
            c4, c5 = st.columns(2)
            with c4: nf_edit = st.text_input("Nota Fiscal / NF Procisa (Opcional)", value=str(primeiro_reg.get('nf_procisa', '')))
            with c5: data_mov = st.date_input("Data da Movimentação (Efetiva)", datetime.today())

            if st.form_submit_button(f"🚀 Registrar Solicitação para {len(df_sel_ativos)} Equipamento(s)", type="primary"):
                mat_salvar = limpar_texto_matricula(matricula_col) or limpar_texto_matricula(matricula_busca)
                dest_salvar = destino.strip()
                if cod_tipo == "MOV-01" and (not dest_salvar or dest_salvar.isdigit()):
                    emp_tardio = localizar_colaborador(mat_salvar or dest_salvar, df_empregados)
                    if emp_tardio:
                        dest_salvar = emp_tardio.get('nome', dest_salvar)
                        mat_salvar = emp_tardio.get('matricula', mat_salvar)
                if dest_salvar:
                    stamp_lote = datetime.now().strftime('%Y%m%d-%H%M%S')
                    agora_str = datetime.now().strftime('%Y-%m-%d %H:%M:%S')
                    novas_movs = []
                    for idx_m, (_, row_at) in enumerate(df_sel_ativos.iterrows(), start=1):
                        novas_movs.append({
                            'id_mov': f"MOV-{stamp_lote}-{idx_m:02d}", 'data_hora': agora_str,
                            'tipo_mov': cod_tipo, 'patrimonio': str(row_at['patrimonio']).strip(),
                            'origem': origem.strip() if len(df_sel_ativos) == 1 else (str(row_at.get('cautela', '')).strip() or origem.strip()),
                            'destino': dest_salvar, 'solicitante': st.session_state.get('nome_real', dest_salvar),
                            'matricula_solicitante': mat_salvar, 'autorizador': 'Pendente',
                            'status_mov': 'Aguardando Aprovação', 'nf_procisa': nf_edit.strip(),
                            'projeto': projeto.strip(), 'coordenacao': coordenacao.strip(),
                            'data_efetiva': data_mov.strftime('%Y-%m-%d')
                        })
                    try:
                        supabase.table('movimentacoes').insert(novas_movs).execute()
                        st.session_state["sel_excel_pats_solic_mov_eqp"] = set()
                        st.cache_data.clear()
                        registrar_log_auditoria("SOLICITAÇÃO EM LOTE", f"{len(novas_movs)} ativos", f"Lote MOV-{stamp_lote} ({cod_tipo}) para {dest_salvar}.")
                        st.success(f"✅ {len(novas_movs)} equipamento(s) enviado(s) para a Central de Validações!")
                        st.rerun()
                    except Exception as e:
                        st.error(f"Erro ao salvar solicitação: {e}")
                else:
                    st.error("O campo 'Nome do Responsável / Destino' é obrigatório.")
    exibir_marca_desenvolvedor()


# ==========================================
# MÓDULO: CENTRAL DE VALIDAÇÕES (APROVAÇÃO EM 2 ETAPAS + BLOQUEIO DE BAIXA)
# ==========================================
def render_modulo_validacoes(df_ativos, df_mov, df_termos, df_empregados):
    st.markdown("<style>div.block-container{padding-top: 2.8rem; padding-bottom: 1rem;}</style>", unsafe_allow_html=True)
    st.subheader("✅ Central de Validações e Aprovações (Fluxo em 2 Etapas)")

    pode_aprovar = obter_permissao("aprovar_solicitacao")
    pode_executar = obter_permissao("executar_mov")
    pode_baixar = obter_permissao("aprovar_descarte_baixa")
    perfil_atual = normalizar_perfil(st.session_state.get('perfil', ''))
    usuario_nome_logado = str(st.session_state.get('nome_real', '') or '').strip().upper()

    if st.session_state.get('msg_sucesso'):
        st.success(st.session_state.msg_sucesso)
        if st.button("✖️ Fechar Aviso"):
            st.session_state.msg_sucesso = None
            st.rerun()
        st.divider()

    def _extrair_chave_lote(row):
        partes = str(row.get('id_mov', '')).split('-')
        pref = f"{partes[0]}-{partes[1]}-{partes[2]}" if len(partes) >= 3 else str(row.get('id_mov', ''))
        return f"{pref} | {row.get('tipo_mov')} -> {row.get('destino')} (Mat: {row.get('matricula_solicitante')})"

    movs_aguardando_aprov = (
        df_mov[df_mov['status_mov'].isin(['Aguardando Aprovação', 'Aguardando Conferência'])].copy()
        if not df_mov.empty else pd.DataFrame()
    )
    movs_aprovadas = (
        df_mov[df_mov['status_mov'] == 'Aprovado pelo Supervisor'].copy()
        if not df_mov.empty else pd.DataFrame()
    )

    aba_aprov, aba_exec = st.tabs([
        f"1️⃣ Aprovação da Supervisão ({len(movs_aguardando_aprov)})",
        f"2️⃣ Execução Física / Almoxarifado ({len(movs_aprovadas)})"
    ])

    # --- ETAPA 1: APROVAÇÃO DA SUPERVISÃO ---
    with aba_aprov:
        if movs_aguardando_aprov.empty:
            st.success("🎉 Nenhuma solicitação aguardando aprovação da Supervisão.")
        else:
            st.dataframe(
                movs_aguardando_aprov[['id_mov', 'data_hora', 'tipo_mov', 'patrimonio', 'origem', 'destino', 'solicitante', 'status_mov']],
                use_container_width=True, hide_index=True
            )

            if not pode_aprovar:
                st.info("🔒 **Aguardando aprovação do Supervisor.** Seu perfil não possui permissão para aprovar movimentações antes da Supervisão.")
            else:
                movs_aguardando_aprov['chave_lote'] = movs_aguardando_aprov.apply(_extrair_chave_lote, axis=1)
                modo_ap = st.radio("Modo de Aprovação:", ["📦 Aprovar Lote Completo", "🔍 Aprovar Item Individual"], horizontal=True, key="modo_ap_et1")
                if modo_ap.startswith("📦"):
                    lote_ap = st.selectbox("Selecione o Lote para Aprovar:", movs_aguardando_aprov['chave_lote'].unique().tolist(), key="sel_lote_ap")
                    df_ap_sel = movs_aguardando_aprov[movs_aguardando_aprov['chave_lote'] == lote_ap].copy()
                else:
                    id_ap = st.selectbox("Selecione o ID da Movimentação:", movs_aguardando_aprov['id_mov'].tolist(), key="sel_id_ap")
                    df_ap_sel = movs_aguardando_aprov[movs_aguardando_aprov['id_mov'] == id_ap].copy()

                if not df_ap_sel.empty:
                    solicitante_lote = str(df_ap_sel.iloc[0].get('solicitante', '') or '').strip().upper()
                    eh_propria = (solicitante_lote == usuario_nome_logado) and (perfil_atual != "Supervisor")

                    c_ap1, c_ap2 = st.columns(2)
                    with c_ap1:
                        if eh_propria:
                            st.warning("⛔ Regra de Governança: Você não pode aprovar a própria movimentação.")
                        elif st.button(f"✅ Aprovar e Liberar para Almoxarifado ({len(df_ap_sel)} item/itens)", type="primary", use_container_width=True):
                            for id_m_ok in df_ap_sel['id_mov'].tolist():
                                supabase.table('movimentacoes').update({
                                    'status_mov': 'Aprovado pelo Supervisor',
                                    'autorizador': st.session_state.nome_real
                                }).eq('id_mov', str(id_m_ok).strip()).execute()
                            registrar_log_auditoria(
                                "APROVAÇÃO MOVIMENTAÇÃO",
                                f"{len(df_ap_sel)} itens",
                                f"Aprovado por {st.session_state.nome_real} e liberado para execução física."
                            )
                            st.session_state.msg_sucesso = f"✅ {len(df_ap_sel)} item(ns) aprovado(s) e liberado(s) para a Etapa 2 (Execução Física)!"
                            st.cache_data.clear()
                            st.rerun()
                    with c_ap2:
                        if st.button(f"🗑️ Reprovar / Cancelar ({len(df_ap_sel)} item/itens)", use_container_width=True):
                            for id_m_del in df_ap_sel['id_mov'].tolist():
                                supabase.table('movimentacoes').delete().eq('id_mov', str(id_m_del).strip()).execute()
                            registrar_log_auditoria("REPROVAÇÃO MOV.", f"{len(df_ap_sel)} itens", f"Solicitação cancelada por {st.session_state.nome_real}.")
                            st.cache_data.clear()
                            st.rerun()

    # --- ETAPA 2: EXECUÇÃO FÍSICA / ALMOXARIFADO ---
    with aba_exec:
        if movs_aprovadas.empty:
            st.info("Nenhuma movimentação aprovada aguardando execução física no momento.")
        else:
            st.dataframe(
                movs_aprovadas[['id_mov', 'data_hora', 'tipo_mov', 'patrimonio', 'origem', 'destino', 'solicitante', 'autorizador']],
                use_container_width=True, hide_index=True
            )

            if not pode_executar:
                st.warning("🔒 Seu usuário não possui permissão para executar movimentações físicas.")
            else:
                movs_aprovadas['chave_lote'] = movs_aprovadas.apply(_extrair_chave_lote, axis=1)
                modo_val = st.radio("Modo de Execução:", ["📦 Executar Lote Completo", "🔍 Executar Item Individual"], horizontal=True, key="modo_ex_et2")
                if modo_val.startswith("📦"):
                    lote_escolhido = st.selectbox("Selecione o Lote Aprovado:", movs_aprovadas['chave_lote'].unique().tolist(), key="sel_lote_ex")
                    df_lote_atual = movs_aprovadas[movs_aprovadas['chave_lote'] == lote_escolhido].copy()
                else:
                    id_ind = st.selectbox("Selecione o ID da Movimentação:", movs_aprovadas['id_mov'].tolist(), key="sel_id_ex")
                    df_lote_atual = movs_aprovadas[movs_aprovadas['id_mov'] == id_ind].copy()

                if not df_lote_atual.empty:
                    mov_ref = df_lote_atual.iloc[0].to_dict()
                    tipo_m = str(mov_ref.get('tipo_mov', ''))
                    nome_res, mat_res, _, _, _, _ = _resolver_dados_termo_colaborador(
                        mov_ref.get('destino', ''), mov_ref.get('matricula_solicitante', ''),
                        mov_ref.get('coordenacao', ''), mov_ref.get('projeto', ''), df_empregados
                    )
                    cautela_sugerida = nome_res if tipo_m.startswith("MOV-01") else str(mov_ref.get('destino', ''))
                    opcoes_st = ["Disponível", "Em uso", "Em manutenção", "Em trânsito", "Baixado"] if pode_baixar else ["Disponível", "Em uso", "Em manutenção", "Em trânsito"]
                    idx_sug = 0 if (tipo_m.startswith("MOV-02") or tipo_m.startswith("MOV-05") or 'ALMOX' in str(mov_ref.get('destino', '')).upper()) else (2 if (tipo_m.startswith("MOV-04") or 'LAB' in str(mov_ref.get('destino', '')).upper()) else 1)

                    with st.form("form_validacao_lote"):
                        colA, colB = st.columns(2)
                        with colA: novo_status = st.selectbox("Novo Status no Sistema:", opcoes_st, index=idx_sug)
                        with colB: nova_cautela = st.text_input("Atualizar Cautela (Responsável / Destino)", value=cautela_sugerida)
                        d365_ok = st.checkbox("Status e Localização conferem no sistema central?")
                        eponto_ok = st.checkbox("Movimentação validada no e-Ponto?")
                        fisico_ok = st.checkbox("Estado físico, Série e Acessórios conferem?")
                        gerar_termo_mov = st.radio("📄 Gerar Termo de Responsabilidade (Enviar para Fila de Impressão)?", ["Sim", "Não"], horizontal=True, index=0) if tipo_m.startswith("MOV-01") else "Não"

                        if st.form_submit_button(f"✅ Concluir Execução Física ({len(df_lote_atual)} item/itens)", type="primary"):
                            if d365_ok and eponto_ok and fisico_ok:
                                stamp_trm = datetime.now().strftime('%Y%m%d%H%M%S')
                                termos_inserir = []
                                for idx_v, (_, m_row) in enumerate(df_lote_atual.iterrows(), start=1):
                                    pat_i = str(m_row['patrimonio']).strip()
                                    nome_emp_v, mat_emp_v, _, _, proj_emp_v, unid_emp_v = _resolver_dados_termo_colaborador(
                                        nova_cautela.strip(), m_row.get('matricula_solicitante', ''),
                                        m_row.get('coordenacao', ''), m_row.get('projeto', ''), df_empregados
                                    )
                                    supabase.table('ativos_master').update({
                                        'status_sistema': novo_status,
                                        'cautela': nome_emp_v if tipo_m.startswith("MOV-01") else nova_cautela.strip(),
                                        'projeto': proj_emp_v, 'coordenacao': unid_emp_v,
                                        'nf_procisa': str(m_row.get('nf_procisa', '')).strip(),
                                        'atualizado_em': str(m_row.get('data_efetiva', datetime.now().strftime('%Y-%m-%d'))).strip()
                                    }).eq('patrimonio', pat_i).execute()
                                    supabase.table('movimentacoes').update({
                                        'status_mov': 'Concluído',
                                        'destino': nome_emp_v if tipo_m.startswith("MOV-01") else nova_cautela.strip(),
                                        'matricula_solicitante': mat_emp_v
                                    }).eq('id_mov', str(m_row['id_mov']).strip()).execute()
                                    if tipo_m.startswith("MOV-01") and gerar_termo_mov == "Sim":
                                        termos_inserir.append({
                                            'id_termo': f"TRM-{stamp_trm}-{idx_v:02d}", 'patrimonio': pat_i,
                                            'responsavel': nome_emp_v, 'matricula': mat_emp_v, 'unidade': unid_emp_v,
                                            'data_emissao': datetime.now().strftime('%Y-%m-%d'), 'data_baixa': '', 'status_termo': 'Pendente Impressão'
                                        })
                                    elif tipo_m.startswith("MOV-02") and not df_termos.empty:
                                        for _, t_row in df_termos[(df_termos['patrimonio'].astype(str) == pat_i) & (df_termos['status_termo'].isin(['Ativo', 'Pendente Impressão']))].iterrows():
                                            supabase.table('termos').update({'data_baixa': datetime.now().strftime('%Y-%m-%d'), 'status_termo': 'Encerrado'}).eq('id_termo', t_row['id_termo']).execute()
                                if termos_inserir:
                                    supabase.table('termos').insert(termos_inserir).execute()
                                    st.session_state.msg_sucesso = f"✅ {len(termos_inserir)} equipamento(s) concluído(s)! Termo enviado para a Fila de Impressão."
                                else:
                                    st.session_state.msg_sucesso = f"✅ {len(df_lote_atual)} equipamento(s) concluído(s) com sucesso!"
                                registrar_log_auditoria("EXECUÇÃO MOVIMENTAÇÃO", f"{len(df_lote_atual)} itens", f"Executado por {st.session_state.nome_real} | Cautela: {nova_cautela.strip()} | Termo: {gerar_termo_mov}")
                                st.cache_data.clear()
                                st.rerun()
                            else:
                                st.error("Complete as 3 caixas de verificação antes de concluir.")

    st.divider()
    with st.expander("🛠️ Movimentação Avulsa (Excepcional — Somente Cadastros Válidos)"):
        df_av_sel = render_seletor_excel_equipamentos(_filtrar_ativos_validos(df_ativos), "avulso_val_eqp", multiplo=True, altura=190)
        if not df_av_sel.empty:
            reg_av0 = df_av_sel.iloc[0].to_dict()
            op_st_av = ["Disponível", "Em uso", "Em manutenção", "Em trânsito", "Baixado"] if pode_baixar else ["Disponível", "Em uso", "Em manutenção", "Em trânsito"]
            with st.form("form_avulso"):
                cA, cB, cC = st.columns(3)
                with cA: status_av = st.selectbox("Status", op_st_av)
                with cB: cautela_av = st.text_input("Nova Cautela", value=reg_av0.get('cautela', ''))
                with cC: end1_av = st.text_input("Endereçamento 01", value=reg_av0.get('enderecamento_01', ''))
                if st.form_submit_button(f"✅ Atualizar {len(df_av_sel)} Equipamento(s)"):
                    for _, r_av in df_av_sel.iterrows():
                        supabase.table('ativos_master').update({
                            'status_sistema': status_av, 'cautela': cautela_av.strip(),
                            'enderecamento_01': end1_av.strip().upper(), 'atualizado_em': datetime.now().strftime('%Y-%m-%d')
                        }).eq('patrimonio', str(r_av['patrimonio']).strip()).execute()
                    st.session_state["sel_excel_pats_avulso_val_eqp"] = set()
                    st.cache_data.clear()
                    registrar_log_auditoria("MOVIMENTAÇÃO AVULSA", f"{len(df_av_sel)} itens", f"{status_av} / {cautela_av}")
                    st.rerun()
    exibir_marca_desenvolvedor()


# ==========================================
# MÓDULO: GESTÃO DE TERMOS E DIVERGÊNCIAS (COM CAMPO MANUAL DE ACESSÓRIOS)
# ==========================================
def render_modulo_termos_divergencias(df_ativos, df_termos, df_diverg, df_empregados):
    st.markdown("<style>div.block-container{padding-top: 2.8rem; padding-bottom: 1rem;}</style>", unsafe_allow_html=True)
    st.subheader("📄 Gestão de Termos (PDF Multi-Equipamentos) e Divergências")

    if st.session_state.get('pdf_termo_pronto'):
        st.success(st.session_state.pdf_termo_pronto.get('msg', "✅ Termo gerado!"))
        st.download_button("📥 Baixar Termo PDF (PROCISA FR-RH-P-026)", data=st.session_state.pdf_termo_pronto['bytes'], file_name=st.session_state.pdf_termo_pronto['nome_arquivo'], mime='application/pdf', type="primary")
        if st.button("✖️ Fechar Aviso"):
            st.session_state.pdf_termo_pronto = None
            st.rerun()
        st.divider()

    aba_fila, aba_reimp, aba_avulso, aba_diverg = st.tabs([
        "🖨️ Fila de Impressão", "🔄 Reimpressão 2ª Via", "➕ Emitir Termo / Baixar", "🚨 Divergências"
    ])

    with aba_fila:
        termos_pendentes = df_termos[df_termos['status_termo'] == 'Pendente Impressão'].copy() if not df_termos.empty else pd.DataFrame()
        if not termos_pendentes.empty:
            termos_pendentes['grupo_imp'] = termos_pendentes.apply(lambda r: f"{'-'.join(str(r.get('id_termo','')).split('-')[:2])} | {r.get('responsavel','')} (Mat: {r.get('matricula','')})", axis=1)
            st.dataframe(termos_pendentes[['id_termo', 'patrimonio', 'responsavel', 'matricula', 'unidade', 'data_emissao']], use_container_width=True, hide_index=True)
            grupo_sel = st.selectbox("Selecione o Lote da Fila:", termos_pendentes['grupo_imp'].unique().tolist())

            df_sub = termos_pendentes[termos_pendentes['grupo_imp'] == grupo_sel]
            pats_fila = df_sub['patrimonio'].astype(str).tolist()
            ativos_match_prev = df_ativos[df_ativos['patrimonio'].astype(str).isin(pats_fila)]
            acess_sug_fila = " | ".join(sorted({str(v).strip() for v in ativos_match_prev['acessorios'].tolist() if str(v).strip()})) if (not ativos_match_prev.empty and 'acessorios' in ativos_match_prev.columns) else ""

            acessorios_manual_fila = st.text_area(
                "🎒 Acessórios / Itens Inclusos no Termo (Manual — opcional):",
                value=acess_sug_fila,
                placeholder="Ex: Maleta rígida, carregador bivolt, 2 baterias, cabo de energia, pontas de prova...",
                key=f"acess_fila_{grupo_sel}"
            )
            salvar_acess_fila = st.checkbox("Salvar estes acessórios também no cadastro do(s) equipamento(s)", value=False, key=f"chk_acess_fila_{grupo_sel}")

            if st.button("🖨️ Gerar PDF Único e Ativar", type="primary"):
                t_info = df_sub.iloc[0]
                if not ativos_match_prev.empty:
                    resp_nome, mat_ok, resp_cpf, resp_rg, resp_proj, resp_unid = _resolver_dados_termo_colaborador(
                        t_info.get('responsavel', ''), t_info.get('matricula', ''), t_info.get('unidade', ''), ativos_match_prev.iloc[0].get('projeto', ''), df_empregados
                    )
                    if salvar_acess_fila and acessorios_manual_fila.strip():
                        for p_ac in pats_fila:
                            supabase.table('ativos_master').update({'acessorios': acessorios_manual_fila.strip()}).eq('patrimonio', p_ac).execute()

                    caminho_pdf = gerar_termo_pdf(
                        pats_fila[0], resp_nome, mat_ok, resp_cpf, resp_rg, resp_proj, resp_unid,
                        _montar_df_pdf_equipamentos(ativos_match_prev, resp_unid, str(t_info['id_termo']), acessorios_manual=acessorios_manual_fila)
                    )
                    with open(caminho_pdf, "rb") as f: PDFbyte = f.read()
                    for id_t_up in df_sub['id_termo'].tolist():
                        supabase.table('termos').update({'status_termo': 'Ativo', 'responsavel': resp_nome, 'matricula': mat_ok, 'unidade': resp_unid}).eq('id_termo', id_t_up).execute()
                    st.cache_data.clear()
                    registrar_log_auditoria("IMPRESSÃO TERMO FILA", f"{len(pats_fila)} ativos", f"Termo impresso para {resp_nome}. Acessórios: {acessorios_manual_fila.strip() or 'Padrão cadastro'}")
                    st.session_state.pdf_termo_pronto = {'bytes': PDFbyte, 'nome_arquivo': f"Termo_PROCISA_{resp_nome.replace(' ', '_')}.pdf", 'msg': f"✅ Termo gerado para **{resp_nome}**!"}
                    st.rerun()
        else:
            st.success("🎉 Nenhum termo pendente na fila.")

    with aba_reimp:
        if not df_termos.empty:
            df_t_reimp = df_termos.copy()
            df_t_reimp['grupo_reimp'] = df_t_reimp.apply(lambda r: f"{'-'.join(str(r.get('id_termo','')).split('-')[:2])} | {r.get('responsavel','')} | {r.get('data_emissao','')} [{r.get('status_termo','')}]", axis=1)
            sel_2via = st.selectbox("Selecione o Termo para 2ª Via:", list(reversed(df_t_reimp['grupo_reimp'].unique().tolist())))
            df_itens_2via = df_t_reimp[df_t_reimp['grupo_reimp'] == sel_2via]
            st.dataframe(df_itens_2via[['id_termo', 'patrimonio', 'responsavel', 'matricula', 'unidade', 'data_emissao', 'status_termo']], use_container_width=True, hide_index=True)

            pats_2 = df_itens_2via['patrimonio'].astype(str).tolist()
            ativos_match_2 = df_ativos[df_ativos['patrimonio'].astype(str).isin(pats_2)]
            acess_sug_2 = " | ".join(sorted({str(v).strip() for v in ativos_match_2['acessorios'].tolist() if str(v).strip()})) if (not ativos_match_2.empty and 'acessorios' in ativos_match_2.columns) else ""

            acessorios_manual_2via = st.text_area(
                "🎒 Acessórios / Itens Inclusos na 2ª Via (Manual — opcional):",
                value=acess_sug_2,
                placeholder="Informe ou edite os acessórios que devem constar na 2ª via do termo...",
                key=f"acess_2via_{sel_2via}"
            )

            if st.button("🖨️ Baixar 2ª Via em PDF", type="primary"):
                t_info = df_itens_2via.iloc[0]
                if not ativos_match_2.empty:
                    resp_nome, mat_ok, resp_cpf, resp_rg, resp_proj, resp_unid = _resolver_dados_termo_colaborador(
                        t_info.get('responsavel', ''), t_info.get('matricula', ''), t_info.get('unidade', ''), ativos_match_2.iloc[0].get('projeto', ''), df_empregados
                    )
                    caminho_pdf = gerar_termo_pdf(
                        pats_2[0], resp_nome, mat_ok, resp_cpf, resp_rg, resp_proj, resp_unid,
                        _montar_df_pdf_equipamentos(ativos_match_2, resp_unid, str(t_info['id_termo']), acessorios_manual=acessorios_manual_2via)
                    )
                    with open(caminho_pdf, "rb") as f: PDFbyte = f.read()
                    st.session_state.pdf_termo_pronto = {'bytes': PDFbyte, 'nome_arquivo': f"2Via_Termo_{resp_nome.replace(' ', '_')}.pdf", 'msg': f"✅ 2ª Via gerada para **{resp_nome}**!"}
                    st.rerun()
        else:
            st.info("Nenhum termo registado.")

    with aba_avulso:
        acao_trm = st.radio("Operação:", ["📤 Emitir Novo Termo Excepcional", "📥 Encerrar / Baixar Termo Ativo"], horizontal=True)
        if acao_trm.startswith("📤"):
            ativos_info_t = render_seletor_excel_equipamentos(_filtrar_ativos_validos(df_ativos), "termo_avulso_eqp", multiplo=True, altura=200)
            matricula_busca = st.text_input("2️⃣ Matrícula (ou Nome) do Colaborador:")
            emp_dict = localizar_colaborador(matricula_busca, df_empregados)
            suf_trm = emp_dict.get('matricula', limpar_texto_matricula(matricula_busca))
            acess_sug_av = " | ".join(sorted({str(v).strip() for v in ativos_info_t['acessorios'].tolist() if str(v).strip()})) if (not ativos_info_t.empty and 'acessorios' in ativos_info_t.columns) else ""

            with st.form("form_termo_avulso_multi"):
                colA, colB = st.columns(2)
                with colA:
                    responsavel_termo = st.text_input("Nome do Responsável *", value=emp_dict.get('nome', ''), key=f"trm_nom_{suf_trm}")
                    cpf_termo = st.text_input("CPF", value=emp_dict.get('cpf', ''), key=f"trm_cpf_{suf_trm}")
                    rg_termo = st.text_input("RG", value=emp_dict.get('rg', ''), key=f"trm_rg_{suf_trm}")
                with colB:
                    matricula_termo = st.text_input("Matrícula *", value=suf_trm, key=f"trm_mat_{suf_trm}")
                    unidade_termo = st.text_input("Unidade / Área", value=emp_dict.get('unidade', ''), key=f"trm_uni_{suf_trm}")
                    projeto_termo = st.text_input("Projeto", value=emp_dict.get('projeto', ''), key=f"trm_prj_{suf_trm}")

                acessorios_termo_av = st.text_area(
                    "🎒 Acessórios / Itens Inclusos no Termo (Manual — opcional):",
                    value=acess_sug_av,
                    placeholder="Ex: Maleta, carregador, 2 baterias, cabo de alimentação, pontas de prova..."
                )
                salvar_acess_av = st.checkbox("Salvar estes acessórios também no cadastro do(s) equipamento(s)", value=False)
                gerar_pdf_av = st.radio("📄 Gerar arquivo PDF do Termo agora?", ["Sim", "Não"], horizontal=True, index=0)
                submit_termo = st.form_submit_button("💾 Confirmar Registro / Termo", type="primary")

            if submit_termo and not ativos_info_t.empty:
                resp_nome, mat_salvar, cpf_f, rg_f, proj_f, unid_f = _resolver_dados_termo_colaborador(responsavel_termo, matricula_termo or matricula_busca, unidade_termo, projeto_termo, df_empregados)
                if resp_nome:
                    pats_t = ativos_info_t['patrimonio'].astype(str).tolist()
                    stamp_av = datetime.now().strftime('%Y%m%d%H%M%S')
                    if salvar_acess_av and acessorios_termo_av.strip():
                        for p_ac in pats_t:
                            supabase.table('ativos_master').update({'acessorios': acessorios_termo_av.strip()}).eq('patrimonio', p_ac).execute()

                    supabase.table('termos').insert([{
                        'id_termo': f"TRM-{stamp_av}-{i:02d}", 'patrimonio': p, 'responsavel': resp_nome,
                        'matricula': mat_salvar, 'unidade': unid_f, 'data_emissao': datetime.now().strftime('%Y-%m-%d'),
                        'data_baixa': '', 'status_termo': 'Ativo'
                    } for i, p in enumerate(pats_t, start=1)]).execute()
                    if gerar_pdf_av == "Sim":
                        caminho_pdf = gerar_termo_pdf(
                            pats_t[0], resp_nome, mat_salvar, cpf_termo.strip() or cpf_f, rg_termo.strip() or rg_f, proj_f, unid_f,
                            _montar_df_pdf_equipamentos(ativos_info_t, unid_f, f"TRM-{stamp_av}", acessorios_manual=acessorios_termo_av)
                        )
                        with open(caminho_pdf, "rb") as f: PDFbyte = f.read()
                        st.session_state.pdf_termo_pronto = {'bytes': PDFbyte, 'nome_arquivo': f"Termo_PROCISA_{resp_nome.replace(' ', '_')}.pdf", 'msg': f"✅ Termo emitido para **{resp_nome}**!"}
                    st.session_state["sel_excel_pats_termo_avulso_eqp"] = set()
                    st.cache_data.clear()
                    registrar_log_auditoria("EMISSÃO DE TERMO (AVULSO)", f"{len(pats_t)} ativos", f"Resp: {resp_nome} | PDF: {gerar_pdf_av} | Acessórios: {acessorios_termo_av.strip() or 'Padrão'}")
                    st.rerun()
        else:
            df_bx_sel = render_seletor_excel_equipamentos(_filtrar_ativos_validos(df_ativos), "baixa_trm_eqp", multiplo=True, altura=190)
            if not df_bx_sel.empty and st.button(f"📥 Baixar Termo(s) Ativo(s) ({len(df_bx_sel)})", type="primary"):
                pats_bx = df_bx_sel['patrimonio'].astype(str).tolist()
                termos_at = df_termos[(df_termos['patrimonio'].astype(str).isin(pats_bx)) & (df_termos['status_termo'].isin(['Ativo', 'Pendente Impressão']))] if not df_termos.empty else pd.DataFrame()
                for _, t_r in termos_at.iterrows():
                    supabase.table('termos').update({'data_baixa': datetime.now().strftime('%Y-%m-%d'), 'status_termo': 'Encerrado'}).eq('id_termo', t_r['id_termo']).execute()
                st.session_state["sel_excel_pats_baixa_trm_eqp"] = set()
                st.cache_data.clear()
                st.rerun()

    with aba_diverg:
        pendentes = df_diverg[df_diverg['status_resolucao'] != 'Resolvido'] if not df_diverg.empty else pd.DataFrame()
        c1, c2 = st.columns(2)
        with c1:
            pat_div = st.text_input("Patrimônio com Divergência:")
            obs_ab = st.text_input("Descrição do Problema:")
            if st.button("🚨 Abrir Alerta"):
                if pat_div.strip():
                    supabase.table('divergencias').insert({
                        'id_divergencia': f"DIV-{datetime.now().strftime('%Y%m%d%H%M%S')}",
                        'data_registro': datetime.now().strftime('%Y-%m-%d %H:%M:%S'),
                        'patrimonio': pat_div.strip(), 'tipo_divergencia': 'Inconsistência Relatada pelo Almoxarifado',
                        'status_resolucao': 'Pendente', 'analista_responsavel': st.session_state.nome_real,
                        'observacoes': obs_ab.strip() or 'Ativo segregado manualmente.'
                    }).execute()
                    st.cache_data.clear()
                    st.rerun()
        with c2:
            if not pendentes.empty:
                st.dataframe(pendentes[['id_divergencia', 'patrimonio', 'observacoes']], use_container_width=True, hide_index=True)
                id_sel = st.selectbox("Selecione a Divergência:", pendentes['id_divergencia'].tolist())
                obs_r = st.text_area("Ação Tomada:")
                if st.button("Aplicar Resolução", type="primary") and obs_r.strip():
                    supabase.table('divergencias').update({'status_resolucao': 'Resolvido', 'observacoes': obs_r.strip(), 'analista_responsavel': st.session_state.nome_real}).eq('id_divergencia', id_sel).execute()
                    st.cache_data.clear()
                    st.rerun()
            else:
                st.success("Nenhuma divergência pendente!")
    exibir_marca_desenvolvedor()


# ==========================================
# MÓDULO: DIAGNÓSTICO (LABORATÓRIO)
# ==========================================
def render_modulo_laboratorio(df_ativos):
    st.markdown("<style>div.block-container{padding-top: 2.8rem; padding-bottom: 1rem;}</style>", unsafe_allow_html=True)
    st.subheader("🔬 Laboratório Técnico")
    df_lab_sel = render_seletor_excel_equipamentos(_filtrar_ativos_validos(df_ativos), "lab_eqp_sel", multiplo=True, altura=210)
    resultado = st.radio("2️⃣ Parecer Técnico:", ["APTO", "APTO COM RESSALVA", "REPARADO", "CALIBRADO", "REPROVADO", "INSERVÍVEL"], horizontal=True)
    acessorios_lab = st.text_input("Atualizar Observação / Acessórios (Opcional):")
    if st.button("💾 Atualizar Base com Parecer Técnico", type="primary") and not df_lab_sel.empty:
        novo_status = 'Baixado' if ("INSERVÍVEL" in resultado or "REPROVADO" in resultado) else 'Disponível'
        for _, r_l in df_lab_sel.iterrows():
            pat_real = str(r_l['patrimonio']).strip()
            upd = {'condicoes_para_uso': resultado, 'status_sistema': novo_status, 'atualizado_em': datetime.now().strftime('%Y-%m-%d')}
            if acessorios_lab.strip():
                upd['acessorios'] = acessorios_lab.strip()
            supabase.table('ativos_master').update(upd).eq('patrimonio', pat_real).execute()
            registrar_log_auditoria("LAUDO LABORATÓRIO", pat_real, f"Parecer: '{resultado}' -> Status: '{novo_status}'.")
        st.session_state["sel_excel_pats_lab_eqp_sel"] = set()
        st.cache_data.clear()
        st.rerun()
    exibir_marca_desenvolvedor()


# ==========================================
# MÓDULO: MODO OPERADOR QR CODE
# ==========================================
def render_operador_qrcode_eqp(df_ativos, df_empregados):
    st.markdown("<style>div.block-container{padding-top: 2.8rem; padding-bottom: 1rem;}</style>", unsafe_allow_html=True)
    gerar_etiquetas_qrcode_pdf = getattr(pdf_termo, 'gerar_etiquetas_qrcode_pdf', None)
    render_leitor_fn = getattr(nuvem, 'render_leitor_qrcode_mobile', None)
    st.subheader("📷 Modo Operador — QR Code (Equipamentos)")

    if st.session_state.get('pdf_etiquetas_eqp_pronto'):
        st.success(st.session_state.pdf_etiquetas_eqp_pronto['msg'])
        st.download_button("📥 Baixar Folha de Etiquetas PDF", data=st.session_state.pdf_etiquetas_eqp_pronto['bytes'], file_name=st.session_state.pdf_etiquetas_eqp_pronto['nome'], mime="application/pdf", type="primary")
        if st.button("✖️ Fechar Folha de Etiquetas"):
            st.session_state.pdf_etiquetas_eqp_pronto = None
            st.rerun()

    df_ativos_val = _filtrar_ativos_validos(df_ativos)
    aba_sc, aba_etq = st.tabs(["📡 Coletor / Scanner", "🏷️ Gerador de Etiquetas (A4)"])
    with aba_sc:
        cod_bruto = render_leitor_fn("eqp_qr", "Ex: US-AC1N1P9 ou Patrimônio...") if render_leitor_fn else st.text_input("🔫 Bipe ou Digite o Código:").strip().upper()
        if cod_bruto and not df_ativos_val.empty:
            cod_qr = cod_bruto
            if "|" in cod_bruto and "FER:" in cod_bruto:
                for p in cod_bruto.split("|"):
                    if p.startswith("FER:"): cod_qr = p.replace("FER:", "").strip()
            resultados = buscar_ativo(cod_qr, df_ativos_val)
            if not resultados.empty:
                df_qr_sel = render_seletor_excel_equipamentos(resultados, "qr_sc_eqp_sel", multiplo=False, altura=180)
                if not df_qr_sel.empty:
                    reg_eq = df_qr_sel.iloc[0].to_dict()
                    pat_sel = str(reg_eq['patrimonio']).strip()
                    with st.form("form_qr_eqp_mov"):
                        ce1, ce2, ce3 = st.columns(3)
                        with ce1:
                            n_end1 = st.text_input("Endereçamento 01:", value=reg_eq.get('enderecamento_01', ''))
                            n_end2 = st.text_input("Endereçamento 02:", value=reg_eq.get('enderecamento_02', ''))
                        with ce2: n_caut = st.text_input("Cautela / Localização:", value=reg_eq.get('cautela', 'ALMOXARIFADO CENTRAL'))
                        with ce3:
                            op_qr_st = ["Disponível", "Em uso", "Em manutenção", "Em trânsito", "Baixado"] if obter_permissao("aprovar_descarte_baixa") else ["Disponível", "Em uso", "Em manutenção", "Em trânsito"]
                            n_st = st.selectbox("Status:", op_qr_st)
                        if st.form_submit_button("🚀 Atualizar Localização", type="primary"):
                            supabase.table('ativos_master').update({
                                'enderecamento_01': n_end1.strip().upper(), 'enderecamento_02': n_end2.strip().upper(),
                                'cautela': n_caut.strip(), 'status_sistema': n_st, 'atualizado_em': datetime.now().strftime('%Y-%m-%d')
                            }).eq('patrimonio', pat_sel).execute()
                            registrar_log_auditoria("QR CODE EQUIPAMENTO", pat_sel, f"Endereçado para {n_end1} / {n_end2} ({n_caut})")
                            st.cache_data.clear()
                            st.rerun()
            else:
                st.warning(f"⚠️ Nenhum equipamento válido localizado para `{cod_bruto}`.")

    with aba_etq:
        if not df_ativos_val.empty and gerar_etiquetas_qrcode_pdf:
            df_sel_etq = render_seletor_excel_equipamentos(df_ativos_val, "etq_lote_eqp_excel", multiplo=True, altura=220)
            etq_list = [{
                'codigo_qr': f"D365:{str(r.get('item','')).strip()}|FER:{str(r['patrimonio']).strip()}|LOC:{str(r.get('enderecamento_01','')).strip()}/{str(r.get('enderecamento_02','')).strip()}",
                'item_d365': str(r.get('item', '')).strip(), 'ref_interna': str(r['patrimonio']).strip(),
                'descricao': f"{r.get('equipamento', '')} {r.get('marca', '')} {r.get('modelo', '')}".strip(),
                'placa_licenca': '', 'local': str(r.get('enderecamento_01', '')).strip(),
                'descri_local': str(r.get('enderecamento_02', '')).strip(), 'quantidade': '1',
                'data_criacao': r.get('atualizado_em', datetime.now().strftime('%Y-%m-%d')),
                'obs': '0', 'lote': str(r.get('numero_serie', '')).strip()
            } for _, r in df_sel_etq.iterrows()]
            if etq_list and st.button(f"🖨️ Gerar PDF com {len(etq_list)} Etiqueta(s)", type="primary"):
                cam_eq = gerar_etiquetas_qrcode_pdf(etq_list)
                with open(cam_eq, "rb") as f_e:
                    st.session_state.pdf_etiquetas_eqp_pronto = {'bytes': f_e.read(), 'nome': f"Etiquetas_PROCISA_{datetime.now().strftime('%Y%m%d_%H%M')}.pdf", 'msg': f"✅ {len(etq_list)} etiqueta(s) gerada(s)!"}
                st.rerun()
    exibir_marca_desenvolvedor()
