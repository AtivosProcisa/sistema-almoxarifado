import base64
import streamlit as st
import pandas as pd
from datetime import datetime
import nuvem
import operacao
from pdf_termo import converter_df_excel_simples

supabase = nuvem.supabase
registrar_log_auditoria = nuvem.registrar_log_auditoria
exibir_marca_desenvolvedor = nuvem.exibir_marca_desenvolvedor
calcular_dias_sem_mov = getattr(nuvem, 'calcular_dias_sem_mov', lambda x: "0")
normalizar_perfil = getattr(nuvem, 'normalizar_perfil', lambda p: p)
is_cadastro_invalidado = getattr(nuvem, 'is_cadastro_invalidado', lambda r: False)

MOTIVOS_SEGREGACAO_DESCARTE = [
    "Avariado sem possibilidade de reparo", "Obsoleto", "Fim de vida útil",
    "Reparo economicamente inviável", "Incompatibilidade tecnológica",
    "Sucateado", "Dano físico irreversível", "Outro (exige justificativa)"
]
STATUS_FLUXO_DESCARTE_SUPERVISOR = [
    "Identificado para descarte", "Segregado", "Em avaliação", "Aguardando aprovação",
    "Aprovado para descarte", "Descartado", "Baixado",
    "Descarte reprovado -> Retornar para avaliação",
    "Reaproveitamento aprovado -> Retornar ao estoque/operação"
]
STATUS_FLUXO_DESCARTE_ARMAZENISTA = ["Identificado para descarte", "Segregado", "Em avaliação", "Aguardando aprovação"]
STATUS_ROUBO_FURTO_SUPERVISOR = ["Em análise", "B.O. realizado", "Baixa solicitada", "Baixado"]
STATUS_ROUBO_FURTO_ARMAZENISTA = ["Em análise", "B.O. realizado", "Baixa solicitada"]
STATUS_SEM_GIRO_SUPERVISOR = ["Sem giro", "Em análise", "Reaproveitar / Transferir", "Descartar", "Aprovado para descarte", "Baixado"]
STATUS_SEM_GIRO_ARMAZENISTA = ["Sem giro", "Em análise", "Reaproveitar / Transferir", "Descartar"]

def classificar_faixa_aging(dias):
    try: d = int(float(str(dias).strip()))
    except Exception: d = 0
    if d <= 90: return "🟢 0 a 90 dias (Giro Normal)"
    elif d <= 180: return "🟡 91 a 180 dias (Atenção)"
    elif d <= 365: return "🟠 181 a 365 dias (Baixo Giro)"
    return "🔴 > 365 dias (Candidato Obsolescência/Descarte)"

def _codificar_anexo_bo(arquivo_up):
    if arquivo_up is None: return ""
    conteudo = arquivo_up.getvalue()
    if len(conteudo) > 4 * 1024 * 1024:
        st.warning("⚠️ O arquivo excede 4 MB. Use um link externo (OneDrive).")
        return ""
    return f"B64|{str(arquivo_up.name).replace('|', '_')}|{arquivo_up.type or 'application/octet-stream'}|{base64.b64encode(conteudo).decode('utf-8')}"

def _resumir_anexo_tabela(val):
    txt = str(val or "").strip()
    if txt.startswith("B64|"):
        partes = txt.split("|", 3)
        if len(partes) >= 2: return f"📎 {partes[1]}"
    return txt

def _extrair_anexo_download(val):
    txt = str(val or "").strip()
    if txt.startswith("B64|"):
        partes = txt.split("|", 3)
        if len(partes) == 4:
            try: return partes[1], partes[2], base64.b64decode(partes[3])
            except Exception: return None, None, None
    return None, None, None

def _extrair_link_externo(val):
    txt = str(val or "").strip()
    if not txt or txt.startswith("B64|"): return None
    if txt.lower().startswith(("http://", "https://")): return txt
    if "." in txt and " " not in txt: return f"https://{txt}"
    return None

def _gerar_diff_auditoria(reg_antigo, novos_dados):
    mudancas = []
    for k, v_novo in novos_dados.items():
        v_ant, v_n = str(reg_antigo.get(k, '') or '').strip(), str(v_novo or '').strip()
        if v_ant != v_n:
            mudancas.append(f"{k}: '{_resumir_anexo_tabela(v_ant)}' -> '{_resumir_anexo_tabela(v_n)}'" if k == 'anexo_bo' else f"{k}: '{v_ant}' -> '{v_n}'")
    return mudancas

def render_modulo_governanca_eqp(df_ativos, df_roubo, df_sem_giro, df_descarte):
    perfil_atual = normalizar_perfil(st.session_state.get('perfil', ''))
    is_supervisor = (perfil_atual == "Supervisor")
    is_operacao = (perfil_atual == "Operação Procisa")

    st.markdown("<style>div.block-container{padding-top: 2.8rem; padding-bottom: 1rem;}</style>", unsafe_allow_html=True)

    # Filtra fora todos os cadastros invalidados
    df_ativos_val = df_ativos[~df_ativos.apply(is_cadastro_invalidado, axis=1)].copy() if (df_ativos is not None and not df_ativos.empty) else pd.DataFrame()

    if is_operacao:
        st.subheader("🚨 Comunicar Roubo / Furto (Operação Procisa)")
        aba_com, aba_minhas = st.tabs(["➕ Comunicar Ocorrência", "📋 Minhas Comunicações"])
        with aba_com:
            ativos_eleg = df_ativos_val[~df_ativos_val['status_sistema'].astype(str).str.upper().isin(['ROUBADO/FURTADO', 'BAIXADO'])].copy() if not df_ativos_val.empty else pd.DataFrame()
            df_sel_op = operacao.render_seletor_excel_equipamentos(ativos_eleg, "roubo_op_comunicar", multiplo=False, altura=180)
            if not df_sel_op.empty:
                r_op = df_sel_op.iloc[0].to_dict()
                pat_op = str(r_op['patrimonio']).strip()
                with st.form("form_comunicar_roubo_op"):
                    c1, c2 = st.columns(2)
                    with c1:
                        tipo_op = st.selectbox("Tipo *", ["Roubo", "Furto"])
                        dt_op = st.date_input("Data da Ocorrência *", datetime.today())
                        resp_op = st.text_input("Responsável *", value=st.session_state.get('nome_real', ''))
                    with c2:
                        num_bo_op = st.text_input("Nº do B.O. (opcional)")
                        link_bo_op = st.text_input("Link do B.O. no OneDrive (opcional)")
                        obs_op = st.text_area("Relato / Motivo Obrigatório *:")
                    if st.form_submit_button("🚨 Enviar Comunicação", type="primary"):
                        if not obs_op.strip():
                            st.error("⛔ O relato / motivo é obrigatório.")
                        else:
                            id_oc = f"RF-{datetime.now().strftime('%Y%m%d%H%M%S')}"
                            supabase.table('eqp_roubo_furto').insert({
                                'id_ocorrencia': id_oc, 'equipamento': str(r_op.get('equipamento', '')),
                                'fabricante_modelo': f"{r_op.get('marca', '')} {r_op.get('modelo', '')}".strip(),
                                'numero_serie': str(r_op.get('numero_serie', '')), 'patrimonio': pat_op,
                                'base_localizacao': str(r_op.get('coordenacao', '')), 'responsavel': resp_op.strip(),
                                'data_ocorrencia': dt_op.strftime('%Y-%m-%d'), 'tipo': tipo_op, 'num_bo': num_bo_op.strip(),
                                'data_bo': '', 'anexo_bo': link_bo_op.strip(), 'status': 'Em análise', 'data_baixa': '',
                                'observacao': f"[Comunicado por {st.session_state.get('nome_real', '')}] {obs_op.strip()}"
                            }).execute()
                            registrar_log_auditoria(f"COMUNICAÇÃO {tipo_op.upper()}", pat_op, f"ID {id_oc} | {obs_op.strip()}")
                            st.session_state["sel_excel_pats_roubo_op_comunicar"] = set()
                            st.cache_data.clear()
                            st.success(f"✅ Comunicação `{id_oc}` enviada!")
                            st.rerun()
        with aba_minhas:
            if not df_roubo.empty:
                nome_u = str(st.session_state.get('nome_real', '')).strip().upper()
                df_m = df_roubo[df_roubo['responsavel'].astype(str).str.upper().str.contains(nome_u, regex=False, na=False) | df_roubo['observacao'].astype(str).str.upper().str.contains(nome_u, regex=False, na=False)]
                st.dataframe(df_m[['id_ocorrencia', 'patrimonio', 'equipamento', 'data_ocorrencia', 'tipo', 'num_bo', 'status', 'observacao']], use_container_width=True, hide_index=True)
            else:
                st.info("Nenhuma comunicação registrada.")
        exibir_marca_desenvolvedor()
        return

    st.subheader(f"🚨 Governança de Ativos — Roubo/Furto, Sem Giro e Descarte ({perfil_atual})")
    aba_roubo, aba_aging, aba_descarte = st.tabs([
        f"🚨 Roubados / Furtados ({len(df_roubo)})",
        f"⏳ Sem Giro / Aging ({len(df_sem_giro)})",
        f"🗑️ Segregados para Descarte ({len(df_descarte)})"
    ])

    # ABA 1: ROUBO / FURTO
    with aba_roubo:
        sub_r1, sub_r2, sub_r3 = st.tabs(["📋 Histórico", "➕ Registrar", "✏️ Editar / Atualizar"])
        with sub_r1:
            if not df_roubo.empty:
                df_rv = df_roubo.copy()
                if 'anexo_bo' in df_rv.columns:
                    links_s = df_rv['anexo_bo'].apply(_extrair_link_externo)
                    df_rv['anexo_bo'] = df_rv['anexo_bo'].apply(lambda v: _resumir_anexo_tabela(v) if str(v or "").startswith("B64|") else "")
                    pos_bo = df_rv.columns.get_loc('num_bo') + 1 if 'num_bo' in df_rv.columns else 0
                    df_rv.insert(pos_bo, 'link_direto', links_s)
                st.dataframe(df_rv, use_container_width=True, hide_index=True, height=340, column_config={"link_direto": st.column_config.LinkColumn("Link B.O.", display_text="🔗 Abrir Link")})
                st.download_button("📥 Exportar (.xlsx)", data=converter_df_excel_simples(df_rv, "Roubo_Furto"), file_name=f"Equipamentos_Roubo_Furto_{datetime.now().strftime('%Y%m%d')}.xlsx")
            else:
                st.info("Nenhuma ocorrência registrada.")

        with sub_r2:
            ativos_eleg = df_ativos_val[~df_ativos_val['status_sistema'].astype(str).str.upper().isin(['ROUBADO/FURTADO', 'BAIXADO'])].copy() if not df_ativos_val.empty else pd.DataFrame()
            df_sel_r = operacao.render_seletor_excel_equipamentos(ativos_eleg, "roubo_eqp_sel", multiplo=False, altura=180)
            if not df_sel_r.empty:
                r_at = df_sel_r.iloc[0].to_dict()
                pat_r = str(r_at['patrimonio']).strip()
                with st.form("form_reg_roubo"):
                    c1, c2, c3 = st.columns(3)
                    with c1:
                        tipo_oc = st.selectbox("Tipo *", ["Roubo", "Furto"])
                        dt_oc = st.date_input("Data *", datetime.today())
                        resp_oc = st.text_input("Responsável *", value=str(r_at.get('cautela', '')))
                        base_oc = st.text_input("Base", value=str(r_at.get('coordenacao', '')))
                    with c2:
                        num_bo = st.text_input("Nº B.O.")
                        dt_bo = st.text_input("Data B.O.")
                        arq_bo = st.file_uploader("📎 Anexar B.O.", type=["pdf", "png", "jpg", "jpeg"], key="up_bo_novo")
                        link_bo = st.text_input("Ou Link OneDrive B.O.")
                    with c3:
                        st_oc = st.selectbox("Status *", STATUS_ROUBO_FURTO_SUPERVISOR if is_supervisor else STATUS_ROUBO_FURTO_ARMAZENISTA)
                        obs_oc = st.text_area("Relato / Motivo Obrigatório *:")
                    if st.form_submit_button("🚨 Registrar e Bloquear", type="primary"):
                        if not obs_oc.strip():
                            st.error("⛔ Relato / Motivo obrigatório.")
                        else:
                            id_oc = f"RF-{datetime.now().strftime('%Y%m%d%H%M%S')}"
                            supabase.table('eqp_roubo_furto').insert({
                                'id_ocorrencia': id_oc, 'equipamento': str(r_at.get('equipamento', '')),
                                'fabricante_modelo': f"{r_at.get('marca', '')} {r_at.get('modelo', '')}".strip(),
                                'numero_serie': str(r_at.get('numero_serie', '')), 'patrimonio': pat_r,
                                'base_localizacao': base_oc.strip(), 'responsavel': resp_oc.strip(),
                                'data_ocorrencia': dt_oc.strftime('%Y-%m-%d'), 'tipo': tipo_oc, 'num_bo': num_bo.strip(),
                                'data_bo': dt_bo.strip(), 'anexo_bo': _codificar_anexo_bo(arq_bo) if arq_bo else link_bo.strip(),
                                'status': st_oc, 'data_baixa': datetime.now().strftime('%Y-%m-%d') if (st_oc == "Baixado" and is_supervisor) else "",
                                'observacao': obs_oc.strip()
                            }).execute()
                            supabase.table('ativos_master').update({'status_sistema': "Baixado" if (st_oc == "Baixado" and is_supervisor) else "Roubado/Furtado", 'atualizado_em': datetime.now().strftime('%Y-%m-%d')}).eq('patrimonio', pat_r).execute()
                            registrar_log_auditoria(f"OCORRÊNCIA {tipo_oc.upper()}", pat_r, f"ID {id_oc} | {obs_oc.strip()}")
                            st.session_state["sel_excel_pats_roubo_eqp_sel"] = set()
                            st.cache_data.clear()
                            st.rerun()

        with sub_r3:
            if not df_roubo.empty:
                op_rf = df_roubo.apply(lambda r: f"{r['id_ocorrencia']} | Pat: {r['patrimonio']} | {r['equipamento']} ({r['status']})", axis=1).tolist()
                id_rf_ed = st.selectbox("Selecione a Ocorrência:", op_rf, key="sel_ed_rf").split(" | ")[0]
                reg_rf = df_roubo[df_roubo['id_ocorrencia'] == id_rf_ed].iloc[0].to_dict()
                op_st_ed = STATUS_ROUBO_FURTO_SUPERVISOR if is_supervisor else STATUS_ROUBO_FURTO_ARMAZENISTA
                st_at = str(reg_rf.get('status', 'Em análise'))
                if st_at not in op_st_ed: op_st_ed = op_st_ed + [st_at]
                with st.form(f"form_ed_roubo_{id_rf_ed}"):
                    e1, e2, e3 = st.columns(3)
                    with e1:
                        ed_bo = st.text_input("Nº B.O.", value=str(reg_rf.get('num_bo', '')))
                        ed_dt_bo = st.text_input("Data B.O.", value=str(reg_rf.get('data_bo', '')))
                    with e2:
                        ed_link = st.text_input("Link OneDrive B.O.", value="" if str(reg_rf.get('anexo_bo', '')).startswith("B64|") else str(reg_rf.get('anexo_bo', '')))
                        ed_st = st.selectbox("Status:", op_st_ed, index=op_st_ed.index(st_at))
                    with e3:
                        ed_obs = st.text_area("Observação:", value=str(reg_rf.get('observacao', '')))
                    if st.form_submit_button("💾 Salvar Edição", type="primary"):
                        if (not is_supervisor) and ed_st == "Baixado" and st_at != "Baixado":
                            st.error("⛔ Apenas o Supervisor pode concluir a baixa definitiva.")
                            st.stop()
                        novos_rf = {'num_bo': ed_bo.strip(), 'data_bo': ed_dt_bo.strip(), 'anexo_bo': ed_link.strip() or str(reg_rf.get('anexo_bo', '')), 'status': ed_st, 'data_baixa': datetime.now().strftime('%Y-%m-%d') if ed_st == "Baixado" else str(reg_rf.get('data_baixa', '')), 'observacao': ed_obs.strip()}
                        mud = _gerar_diff_auditoria(reg_rf, novos_rf)
                        if mud:
                            supabase.table('eqp_roubo_furto').update(novos_rf).eq('id_ocorrencia', id_rf_ed).execute()
                            supabase.table('ativos_master').update({'status_sistema': 'Baixado' if ed_st == "Baixado" else 'Roubado/Furtado'}).eq('patrimonio', reg_rf['patrimonio']).execute()
                            registrar_log_auditoria("EDIÇÃO ROUBO/FURTO", reg_rf['patrimonio'], f"ID {id_rf_ed} | " + " | ".join(mud))
                            st.cache_data.clear()
                            st.rerun()

    # ABA 2: SEM GIRO / AGING
    with aba_aging:
        sub_a1, sub_a2, sub_a3, sub_a4 = st.tabs(["📊 Radar Aging", "📋 Em Análise", "➕ Enviar p/ Análise", "✏️ Editar"])
        with sub_a1:
            if not df_ativos_val.empty:
                df_ag = df_ativos_val[~df_ativos_val['status_sistema'].astype(str).str.upper().isin(['BAIXADO', 'ROUBADO/FURTADO'])].copy()
                df_ag['Dias sem Giro'] = df_ag['atualizado_em'].apply(lambda d: int(calcular_dias_sem_mov(d)) if str(calcular_dias_sem_mov(d)).isdigit() else 0)
                df_ag['Faixa Aging'] = df_ag['Dias sem Giro'].apply(classificar_faixa_aging)
                cols_ag = ['Faixa Aging', 'Dias sem Giro', 'patrimonio', 'equipamento', 'marca', 'modelo', 'coordenacao', 'cautela', 'atualizado_em', 'status_sistema']
                st.dataframe(df_ag[[c for c in cols_ag if c in df_ag.columns]].sort_values(by='Dias sem Giro', ascending=False), use_container_width=True, hide_index=True, height=350)
        with sub_a2:
            if not df_sem_giro.empty:
                st.dataframe(df_sem_giro, use_container_width=True, hide_index=True, height=340)
        with sub_a3:
            ativos_sg = df_ativos_val[~df_ativos_val['status_sistema'].astype(str).str.upper().isin(['BAIXADO', 'ROUBADO/FURTADO'])].copy() if not df_ativos_val.empty else pd.DataFrame()
            df_sel_sg = operacao.render_seletor_excel_equipamentos(ativos_sg, "sem_giro_sel", multiplo=False, altura=180)
            if not df_sel_sg.empty:
                r_sg = df_sel_sg.iloc[0].to_dict()
                dias_c = calcular_dias_sem_mov(r_sg.get('atualizado_em', ''))
                with st.form("form_cad_sem_giro"):
                    mot_sg = st.text_input("Motivo *", value="Sem giro prolongado")
                    dest_sg = st.selectbox("Destinação:", ["Reutilização", "Transferência", "Manutenção", "Descarte"])
                    obs_sg = st.text_area("Observação:")
                    if st.form_submit_button("💾 Registrar Sem Giro", type="primary"):
                        id_sg = f"SG-{datetime.now().strftime('%Y%m%d%H%M%S')}"
                        supabase.table('eqp_sem_giro').insert({
                            'id_registro': id_sg, 'equipamento': str(r_sg.get('equipamento', '')),
                            'marca_modelo': f"{r_sg.get('marca', '')} {r_sg.get('modelo', '')}".strip(),
                            'numero_serie': str(r_sg.get('numero_serie', '')), 'patrimonio': str(r_sg.get('patrimonio', '')),
                            'base': str(r_sg.get('coordenacao', '')), 'data_ultima_mov': str(r_sg.get('atualizado_em', '')),
                            'dias_sem_giro': str(dias_c), 'faixa_aging': classificar_faixa_aging(dias_c),
                            'motivo_segregacao': mot_sg.strip(), 'condicao': 'Usado', 'destinacao_proposta': dest_sg,
                            'data_segregacao': datetime.now().strftime('%Y-%m-%d'), 'responsavel': st.session_state.get('nome_real', ''),
                            'aprovacao': 'Pendente', 'data_aprovacao': '', 'status': 'Em análise', 'data_baixa': '', 'observacao': obs_sg.strip()
                        }).execute()
                        st.session_state["sel_excel_pats_sem_giro_sel"] = set()
                        st.cache_data.clear()
                        st.rerun()
        with sub_a4:
            if not df_sem_giro.empty:
                op_sg = df_sem_giro.apply(lambda r: f"{r['id_registro']} | Pat: {r['patrimonio']} ({r['status']})", axis=1).tolist()
                id_sg_ed = st.selectbox("Selecione o Registro:", op_sg, key="sel_ed_sg").split(" | ")[0]
                reg_sg = df_sem_giro[df_sem_giro['id_registro'] == id_sg_ed].iloc[0].to_dict()
                op_st_sg = STATUS_SEM_GIRO_SUPERVISOR if is_supervisor else STATUS_SEM_GIRO_ARMAZENISTA
                st_at = str(reg_sg.get('status', 'Em análise'))
                if st_at not in op_st_sg: op_st_sg = op_st_sg + [st_at]
                with st.form(f"form_ed_sg_{id_sg_ed}"):
                    ed_st = st.selectbox("Status:", op_st_sg, index=op_st_sg.index(st_at))
                    ed_obs = st.text_area("Observação:", value=str(reg_sg.get('observacao', '')))
                    if st.form_submit_button("💾 Salvar", type="primary"):
                        supabase.table('eqp_sem_giro').update({'status': ed_st, 'observacao': ed_obs.strip()}).eq('id_registro', id_sg_ed).execute()
                        st.cache_data.clear()
                        st.rerun()

    # ABA 3: DESCARTE
    with aba_descarte:
        sub_d1, sub_d2, sub_d3 = st.tabs(["📋 Base Descarte", "➕ Segregar", "✏️ Editar / Avançar"])
        with sub_d1:
            if not df_descarte.empty:
                df_dv = df_descarte.copy()
                if 'evidencia' in df_dv.columns: df_dv['evidencia'] = df_dv['evidencia'].apply(lambda v: _extrair_link_externo(v) or v)
                if 'comprovante' in df_dv.columns: df_dv['comprovante'] = df_dv['comprovante'].apply(lambda v: _extrair_link_externo(v) or v)
                st.dataframe(df_dv, use_container_width=True, hide_index=True, height=380, column_config={"evidencia": st.column_config.LinkColumn("Evidência", display_text="🔗 Abrir"), "comprovante": st.column_config.LinkColumn("Comprovante", display_text="🔗 Abrir")})
        with sub_d2:
            ativos_desc = df_ativos_val[~df_ativos_val['status_sistema'].astype(str).str.upper().isin(['SEGREGADO PARA DESCARTE', 'BAIXADO', 'ROUBADO/FURTADO'])].copy() if not df_ativos_val.empty else pd.DataFrame()
            df_sel_d = operacao.render_seletor_excel_equipamentos(ativos_desc, "descarte_eqp_sel", multiplo=False, altura=180)
            if not df_sel_d.empty:
                r_d = df_sel_d.iloc[0].to_dict()
                pat_d = str(r_d['patrimonio']).strip()
                with st.form("form_seg_desc"):
                    mot_d = st.selectbox("Motivo *", MOTIVOS_SEGREGACAO_DESCARTE)
                    evid_d = st.text_input("Evidência (Link OneDrive) *")
                    obs_d = st.text_area("Observações:")
                    if st.form_submit_button("🔒 Segregar Equipamento", type="primary"):
                        id_desc = f"DSC-{datetime.now().strftime('%Y%m%d%H%M%S')}"
                        hoje_s = datetime.now().strftime('%Y-%m-%d')
                        supabase.table('eqp_descarte').insert({
                            'id_registro': id_desc, 'data_segregacao': hoje_s, 'base': str(r_d.get('coordenacao', '')),
                            'localizacao_fisica': 'ÁREA DE SEGREGADOS / DESCARTE', 'tipo_equipamento': str(r_d.get('equipamento', '')),
                            'marca': str(r_d.get('marca', '')), 'modelo': str(r_d.get('modelo', '')),
                            'numero_serie': str(r_d.get('numero_serie', '')), 'patrimonio': pat_d,
                            'estado_conservacao': 'Inservível', 'motivo_segregacao': mot_d, 'destinacao_proposta': 'Descarte',
                            'data_avaliacao': hoje_s, 'responsavel_avaliacao': st.session_state.get('nome_real', ''),
                            'evidencia': evid_d.strip(), 'aprovacao_descarte': 'Pendente', 'aprovador': '', 'data_aprovacao': '',
                            'status': 'Segregado', 'data_descarte': '', 'comprovante': '', 'data_baixa': '', 'observacoes': obs_d.strip()
                        }).execute()
                        supabase.table('ativos_master').update({'status_sistema': 'Segregado para Descarte', 'cautela': 'ÁREA DE SEGREGADOS / DESCARTE', 'atualizado_em': hoje_s}).eq('patrimonio', pat_d).execute()
                        st.session_state["sel_excel_pats_descarte_eqp_sel"] = set()
                        st.cache_data.clear()
                        st.rerun()
        with sub_d3:
            if not df_descarte.empty:
                op_ds = df_descarte.apply(lambda r: f"{r['id_registro']} | Pat: {r['patrimonio']} ({r['status']})", axis=1).tolist()
                id_ds_ed = st.selectbox("Selecione o Processo:", op_ds, key="sel_ed_ds").split(" | ")[0]
                reg_ds = df_descarte[df_descarte['id_registro'] == id_ds_ed].iloc[0].to_dict()
                op_fl = STATUS_FLUXO_DESCARTE_SUPERVISOR if is_supervisor else STATUS_FLUXO_DESCARTE_ARMAZENISTA
                st_at = str(reg_ds.get('status', 'Segregado'))
                if st_at not in op_fl: op_fl = op_fl + [st_at]
                with st.form(f"form_ed_ds_{id_ds_ed}"):
                    novo_st = st.selectbox("Status:", op_fl, index=op_fl.index(st_at))
                    nova_ap = st.selectbox("Aprovação (Supervisor):", ["Pendente", "Aprovado", "Reprovado"], disabled=not is_supervisor)
                    evid_ed = st.text_input("Evidência (Link OneDrive):", value=str(reg_ds.get('evidencia', '')))
                    obs_ed = st.text_area("Observações:", value=str(reg_ds.get('observacoes', '')))
                    if st.form_submit_button("💾 Salvar", type="primary"):
                        if (not is_supervisor) and novo_st in ["Aprovado para descarte", "Descartado", "Baixado"]:
                            st.error("⛔ Apenas o Supervisor pode aprovar/baixar descarte.")
                            st.stop()
                        hoje_s = datetime.now().strftime('%Y-%m-%d')
                        supabase.table('eqp_descarte').update({'status': novo_st, 'aprovacao_descarte': nova_ap if is_supervisor else reg_ds.get('aprovacao_descarte', 'Pendente'), 'evidencia': evid_ed.strip(), 'observacoes': obs_ed.strip()}).eq('id_registro', id_ds_ed).execute()
                        if is_supervisor and novo_st == "Baixado":
                            supabase.table('ativos_master').update({'status_sistema': 'Baixado', 'atualizado_em': hoje_s}).eq('patrimonio', reg_ds['patrimonio']).execute()
                        st.cache_data.clear()
                        st.rerun()
    exibir_marca_desenvolvedor()
