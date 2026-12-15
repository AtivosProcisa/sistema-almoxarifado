import streamlit as st
import pandas as pd
from datetime import datetime
import nuvem

calcular_dias_sem_mov = getattr(nuvem, 'calcular_dias_sem_mov', lambda x: "0")
exibir_marca_desenvolvedor = getattr(nuvem, 'exibir_marca_desenvolvedor', lambda: None)
is_cadastro_invalidado = getattr(nuvem, 'is_cadastro_invalidado', lambda r: False)

def _fmt_pct(valor):
    return f"{valor:.1f}%".replace(".", ",")

def _parse_int(val, default=1):
    try: return int(float(str(val).strip()))
    except Exception: return default

def classificar_situacao_eqp(row):
    st_up = str(row.get('status_sistema', '') or '').upper().strip()
    caut_up = str(row.get('cautela', '') or '').upper().strip()
    coord_up = str(row.get('coordenacao', '') or '').upper().strip()
    cd_up = str(row.get('condicoes_para_uso', '') or '').upper().strip()

    if any(k in st_up for k in ['MANUTEN', 'LAB', 'BAIXADO', 'ROUBADO', 'FURTADO', 'SEGREGADO', 'BLOQUEADO']) or 'LAB' in caut_up or 'LAB' in coord_up or any(k in cd_up for k in ['INSERV', 'REPROV', 'INAPTO']):
        return 'INDISPONIVEL'
    eh_almox = any(k in caut_up for k in ['ALMOX', 'ESTOQUE', 'CENTRAL', 'DEPOSITO', 'DEPÓSITO']) or caut_up in ['', 'NAN', 'NONE']
    if st_up in ['DISPONÍVEL', 'DISPONIVEL'] or (eh_almox and st_up in ['', 'NAN', 'NONE']):
        return 'DISPONIVEL'
    if st_up in ['EM USO', 'EM CAUTELA', 'EM TRÂNSITO', 'EM TRANSITO'] or (caut_up not in ['', 'NAN', 'NONE'] and not eh_almox):
        return 'EM_USO'
    return 'DISPONIVEL'

def extrair_local_laboratorio(row):
    caut = str(row.get('cautela', '') or '').strip()
    coord = str(row.get('coordenacao', '') or '').strip()
    st_s = str(row.get('status_sistema', '') or '').strip()
    texto = f"{caut} {coord} {st_s}".upper()
    if 'LAB' in texto or 'MANUTEN' in texto:
        if 'RJ' in texto or 'RIO' in texto: return 'LABORATÓRIO - RJ'
        if 'SP' in texto or 'SAO PAULO' in texto or 'SÃO PAULO' in texto: return 'LABORATÓRIO - SP'
        if 'LAB' in caut.upper(): return caut.upper()
        if 'LAB' in coord.upper(): return coord.upper()
        return 'LABORATÓRIO (LOCAL NÃO ESPECIFICADO)'
    return f"{st_s.upper() if st_s else 'INDISPONÍVEL'} ({caut or coord or 'Sem local'})"

def _injetar_css_dashboard():
    st.markdown("""
    <style>
    .dg-card { background:#ffffff; border:1px solid #e6ebf2; border-radius:14px; padding:18px 20px; box-shadow:0 2px 8px rgba(15,23,42,0.04); margin-bottom:14px; }
    .dg-header-card { background:#ffffff; border:1px solid #e6ebf2; border-top:4px solid #10b981; border-radius:14px; padding:18px 22px; box-shadow:0 2px 8px rgba(15,23,42,0.04); margin-bottom:14px; }
    .dg-eyebrow { font-size:0.72rem; font-weight:700; letter-spacing:0.08em; color:#2563eb; text-transform:uppercase; margin-bottom:4px; }
    .dg-title { font-size:1.65rem; font-weight:800; color:#0f172a; margin:0 0 4px 0; line-height:1.2; }
    .dg-subtitle { font-size:0.88rem; color:#64748b; margin:0 0 12px 0; }
    .dg-badges { display:flex; flex-wrap:wrap; gap:8px; align-items:center; }
    .dg-badge-ok { background:#ecfdf5; color:#059669; border:1px solid #a7f3d0; font-size:0.72rem; font-weight:700; padding:4px 10px; border-radius:999px; }
    .dg-badge-warn { background:#fffbeb; color:#d97706; border:1px solid #fde68a; font-size:0.72rem; font-weight:700; padding:4px 10px; border-radius:999px; }
    .dg-badge-crit { background:#fef2f2; color:#dc2626; border:1px solid #fecaca; font-size:0.72rem; font-weight:700; padding:4px 10px; border-radius:999px; }
    .dg-badge-neutral { background:#f1f5f9; color:#475569; border:1px solid #e2e8f0; font-size:0.72rem; font-weight:600; padding:4px 10px; border-radius:999px; }
    .dg-kpi-label { font-size:0.72rem; font-weight:700; letter-spacing:0.04em; text-transform:uppercase; margin-bottom:6px; }
    .dg-kpi-val { font-size:1.95rem; font-weight:800; color:#0f172a; line-height:1.1; margin-bottom:4px; }
    .dg-kpi-sub { font-size:0.78rem; font-weight:600; }
    .dg-sec-title { font-size:1.02rem; font-weight:700; color:#0f172a; margin:0; }
    .dg-sec-sub { font-size:0.78rem; color:#64748b; margin:2px 0 12px 0; }
    .dg-pill-row { display:flex; justify-content:space-between; align-items:center; padding:10px 14px; border-radius:10px; margin-bottom:8px; font-size:0.85rem; font-weight:700; }
    .dg-prog-wrap { margin-bottom:14px; }
    .dg-prog-head { display:flex; justify-content:space-between; font-size:0.84rem; font-weight:700; color:#1e293b; margin-bottom:5px; }
    .dg-prog-track { width:100%; height:9px; background:#e2e8f0; border-radius:999px; overflow:hidden; }
    .dg-prog-fill { height:100%; border-radius:999px; }
    .dg-alert-row { display:flex; justify-content:space-between; align-items:center; padding:11px 14px; border-radius:10px; margin-bottom:9px; font-size:0.86rem; font-weight:700; }
    .dg-mini-eyebrow { font-size:0.68rem; font-weight:800; letter-spacing:0.06em; text-transform:uppercase; margin-bottom:4px; }
    .dg-mini-title { font-size:0.96rem; font-weight:700; color:#0f172a; margin-bottom:4px; }
    .dg-mini-desc { font-size:0.78rem; color:#64748b; margin-bottom:10px; min-height:32px; }
    .dg-mini-tag { display:inline-block; font-size:0.74rem; font-weight:700; padding:4px 10px; border-radius:8px; }
    .dg-exec-box { display:flex; justify-content:space-between; align-items:center; gap:16px; flex-wrap:wrap; }
    .dg-footer { display:flex; justify-content:space-between; font-size:0.74rem; color:#64748b; padding:6px 4px 0 4px; border-top:1px solid #e2e8f0; margin-top:6px; }
    </style>
    """, unsafe_allow_html=True)

def _svg_donut(pct_disp, pct_uso, pct_indisp):
    r, c = 52, 2 * 3.14159265 * 52
    len_disp, len_uso, len_ind = (pct_disp / 100.0) * c, (pct_uso / 100.0) * c, (pct_indisp / 100.0) * c
    return f"""
    <svg width="146" height="146" viewBox="0 0 140 140" style="display:block; margin: 0 auto;">
        <circle cx="70" cy="70" r="{r}" fill="none" stroke="#e2e8f0" stroke-width="18"></circle>
        <g transform="rotate(-90 70 70)">
            <circle cx="70" cy="70" r="{r}" fill="none" stroke="#10b981" stroke-width="18" stroke-dasharray="{len_disp:.2f} {c:.2f}" stroke-dashoffset="0"></circle>
            <circle cx="70" cy="70" r="{r}" fill="none" stroke="#3b82f6" stroke-width="18" stroke-dasharray="{len_uso:.2f} {c:.2f}" stroke-dashoffset="{-len_disp:.2f}"></circle>
            <circle cx="70" cy="70" r="{r}" fill="none" stroke="#ef4444" stroke-width="18" stroke-dasharray="{len_ind:.2f} {c:.2f}" stroke-dashoffset="{-(len_disp+len_uso):.2f}"></circle>
        </g>
        <text x="70" y="68" text-anchor="middle" font-size="18" font-weight="800" fill="#0f172a">{_fmt_pct(pct_disp)}</text>
        <text x="70" y="84" text-anchor="middle" font-size="9" font-weight="700" fill="#64748b">DISPONÍVEL</text>
    </svg>
    """

def render_dashboard_graficos(df_base_in, df_mov=None, df_termos=None, df_diverg=None, df_roubo=None, df_descarte=None, modo="equipamentos"):
    _injetar_css_dashboard()
    st.markdown("<style>div.block-container{padding-top: 2.6rem; padding-bottom: 1rem;}</style>", unsafe_allow_html=True)

    is_fer = (modo == "ferramental")
    prefix = "dg_fer_" if is_fer else "dg_eqp_"
    eyebrow = "PLATAFORMA DE CONTROLE DE FERRAMENTAL" if is_fer else "PLATAFORMA DE CONTROLE DE EQUIPAMENTOS"
    unidade_lbl = "peças" if is_fer else "equipamentos"

    if df_base_in is None or df_base_in.empty:
        st.info("Base vazia. Cadastre ou importe itens para visualizar o Dashboard Gráficos.")
        exibir_marca_desenvolvedor()
        return

    df = df_base_in.copy()
    qtd_invalidados = 0
    if not is_fer:
        mask_inv = df.apply(is_cadastro_invalidado, axis=1)
        qtd_invalidados = int(mask_inv.sum())
        df = df[~mask_inv].copy()
        if df.empty:
            st.info(f"Não há equipamentos válidos na base ({qtd_invalidados} cadastro(s) invalidado(s) excluído(s) dos indicadores).")
            exibir_marca_desenvolvedor()
            return

    if is_fer:
        df['_status'] = df['status_operacional'].fillna('').astype(str).str.strip()
        df['_base'] = df['coordenacao'].fillna('').astype(str).str.strip()
        df['_tipo'] = df['descricao_d365'].fillna('').astype(str).str.strip()
        df.loc[df['_tipo'] == '', '_tipo'] = df['descricao_ferramenta'].fillna('').astype(str).str.strip()
        df['_marca'] = df['marca'].fillna('').astype(str).str.strip()
        df['_modelo'] = df['modelo'].fillna('').astype(str).str.strip()
        df['_local'] = df['localizacao'].fillna('').astype(str).str.strip()
        df['_projeto'] = df['projeto'].fillna('').astype(str).str.strip()
        df['_data_ref'] = df['ultima_movimentacao'].fillna('').astype(str).str.strip()
        df['_qtd'] = df['quantidade'].apply(lambda x: _parse_int(x, 1))
        df['_cond'] = df['condicao_fisica'].fillna('').astype(str).str.upper().str.strip()
        df['_resp'] = df['responsavel_atual'].fillna('').astype(str).str.strip()
        df['_id_ref'] = df['codigo_d365'].fillna('').astype(str).str.strip()
        df['_situacao'] = df.apply(lambda r: 'DISPONIVEL' if (str(r['_status']).upper() in ['DISPONÍVEL', 'DISPONIVEL', ''] and str(r['_cond']).upper() in ['NOVO', 'USADO - BOM', 'USADO - REGULAR', '']) else ('EM_USO' if str(r['_status']).upper() == 'EM CAUTELA' else 'INDISPONIVEL'), axis=1)
        df['_local_lab'] = df['_local'].replace('', 'SEM LOCALIZAÇÃO')
    else:
        df['_status'] = df['status_sistema'].fillna('').astype(str).str.strip()
        df['_base'] = df['coordenacao'].fillna('').astype(str).str.strip()
        df['_tipo'] = df['equipamento'].fillna('').astype(str).str.strip()
        df['_marca'] = df['marca'].fillna('').astype(str).str.strip()
        df['_modelo'] = df['modelo'].fillna('').astype(str).str.strip()
        df['_local'] = df['cautela'].fillna('').astype(str).str.strip()
        df['_projeto'] = df['projeto'].fillna('').astype(str).str.strip()
        df['_data_ref'] = df['atualizado_em'].fillna('').astype(str).str.strip()
        df['_qtd'] = 1
        df['_cond'] = df['condicoes_para_uso'].fillna('').astype(str).str.upper().str.strip()
        df['_resp'] = df['cautela'].fillna('').astype(str).str.strip()
        df['_id_ref'] = df['numero_serie'].fillna('').astype(str).str.strip()
        df['_situacao'] = df.apply(classificar_situacao_eqp, axis=1)
        df['_local_lab'] = df.apply(extrair_local_laboratorio, axis=1)

    df['_dias'] = df['_data_ref'].apply(lambda d: int(calcular_dias_sem_mov(d)) if str(calcular_dias_sem_mov(d)).isdigit() else 0)

    k_st, k_bs, k_tp, k_lc, k_pr = f"{prefix}f_status", f"{prefix}f_base", f"{prefix}f_tipo", f"{prefix}f_local", f"{prefix}f_periodo"
    def _limpar_filtros():
        st.session_state[k_st] = "Todas as situações"
        st.session_state[k_bs] = "Todas as bases"
        st.session_state[k_tp] = "Todos os tipos"
        st.session_state[k_lc] = "Todas as localizações"
        st.session_state[k_pr] = "Todos os períodos"

    op_status = ["Todas as situações", "Disponível (Almoxarifado)", "Em uso / Campo", "Indisponível (Laboratório / Outros)"]
    op_bases = ["Todas as bases"] + sorted([x for x in df['_base'].unique().tolist() if x])
    op_tipos = ["Todos os tipos"] + sorted([x for x in df['_tipo'].unique().tolist() if x])
    op_locais = ["Todas as localizações"] + sorted([x for x in df['_local'].unique().tolist() if x])
    op_periodos = ["Todos os períodos", "Últimos 30 dias", "Últimos 90 dias", "Sem movimento > 90 dias"]
    for k, dv in [(k_st, "Todas as situações"), (k_bs, "Todas as bases"), (k_tp, "Todos os tipos"), (k_lc, "Todas as localizações"), (k_pr, "Todos os períodos")]:
        if k not in st.session_state: st.session_state[k] = dv

    df_f = df.copy()
    if st.session_state[k_st] == "Disponível (Almoxarifado)": df_f = df_f[df_f['_situacao'] == 'DISPONIVEL']
    elif st.session_state[k_st] == "Em uso / Campo": df_f = df_f[df_f['_situacao'] == 'EM_USO']
    elif st.session_state[k_st] == "Indisponível (Laboratório / Outros)": df_f = df_f[df_f['_situacao'] == 'INDISPONIVEL']
    if st.session_state[k_bs] != "Todas as bases": df_f = df_f[df_f['_base'] == st.session_state[k_bs]]
    if st.session_state[k_tp] != "Todos os tipos": df_f = df_f[df_f['_tipo'] == st.session_state[k_tp]]
    if st.session_state[k_lc] != "Todas as localizações": df_f = df_f[df_f['_local'] == st.session_state[k_lc]]
    if st.session_state[k_pr] == "Últimos 30 dias": df_f = df_f[df_f['_dias'] <= 30]
    elif st.session_state[k_pr] == "Últimos 90 dias": df_f = df_f[df_f['_dias'] <= 90]
    elif st.session_state[k_pr] == "Sem movimento > 90 dias": df_f = df_f[df_f['_dias'] > 90]

    qtd_s = df_f['_qtd']
    total_sel = int(qtd_s.sum())
    df_disp = df_f[df_f['_situacao'] == 'DISPONIVEL'].copy()
    df_uso = df_f[df_f['_situacao'] == 'EM_USO'].copy()
    df_indisp = df_f[df_f['_situacao'] == 'INDISPONIVEL'].copy()
    qtd_disp, qtd_uso, qtd_indisp = int(df_disp['_qtd'].sum()), int(df_uso['_qtd'].sum()), int(df_indisp['_qtd'].sum())
    denom = max(1, total_sel)
    pct_disp, pct_uso, pct_indisp = (qtd_disp / denom) * 100.0, (qtd_uso / denom) * 100.0, (qtd_indisp / denom) * 100.0

    st_up, cd_up, caut_up = df_f['_status'].str.upper(), df_f['_cond'].str.upper(), df_f['_local'].str.upper()
    qtd_manut = int(qtd_s[st_up.str.contains('MANUTEN|INSPE|LAB', na=False) | caut_up.str.contains('LAB', na=False)].sum())
    qtd_inop = int(qtd_s[st_up.isin(['BAIXADO', 'ROUBADO/FURTADO', 'SEGREGADO PARA DESCARTE', 'BLOQUEADO', 'AGUARDANDO DESCARTE']) | cd_up.str.contains('INSERV|REPROV|INAPTO|DEFEITO|OBSOLETO|DESCARTE', na=False)].sum())
    qtd_sem_mov = int(qtd_s[(df_f['_dias'] > 90) & (~st_up.isin(['BAIXADO', 'ROUBADO/FURTADO']))].sum())

    if pct_indisp >= 20 or qtd_inop > 10:
        badge_cls, badge_txt, exec_bg, exec_fg, exec_lbl = "dg-badge-crit", "• AÇÃO IMEDIATA", "#fef2f2", "#dc2626", "ATENÇÃO CRÍTICA"
    elif pct_indisp >= 5 or qtd_manut > 0 or qtd_sem_mov > 0:
        badge_cls, badge_txt, exec_bg, exec_fg, exec_lbl = "dg-badge-warn", "• OPERAÇÃO EM ATENÇÃO", "#fffbeb", "#d97706", "ACOMPANHAMENTO"
    else:
        badge_cls, badge_txt, exec_bg, exec_fg, exec_lbl = "dg-badge-ok", "• OPERAÇÃO ESTÁVEL", "#dcfce7", "#059669", "SITUAÇÃO CONTROLADA"

    st.markdown(f"""
    <div class="dg-header-card">
        <div class="dg-eyebrow">{eyebrow}</div>
        <div class="dg-title">Dashboard Executivo</div>
        <div class="dg-subtitle">Visão consolidada do parque: Disponíveis (Almoxarifado), Em Campo (Projetos) e Indisponíveis (Laboratórios)</div>
        <div class="dg-badges">
            <span class="{badge_cls}">{badge_txt}</span>
            <span class="dg-badge-neutral">Atualização: {datetime.now().strftime("%d/%m/%Y %H:%M")}</span>
        </div>
    </div>
    """, unsafe_allow_html=True)

    with st.container(border=True):
        f1, f2 = st.columns(2)
        with f1:
            st.selectbox("Situação", op_status, key=k_st, label_visibility="collapsed")
            st.selectbox("Tipo", op_tipos, key=k_tp, label_visibility="collapsed")
            st.selectbox("Período", op_periodos, key=k_pr, label_visibility="collapsed")
        with f2:
            st.selectbox("Base", op_bases, key=k_bs, label_visibility="collapsed")
            st.selectbox("Localização", op_locais, key=k_lc, label_visibility="collapsed")
            st.button("Limpar filtros", on_click=_limpar_filtros, type="primary", use_container_width=True)
        nota_inv = f" | 🚫 {qtd_invalidados} cadastro(s) invalidado(s) excluído(s) dos indicadores." if qtd_invalidados > 0 else ""
        st.caption(f"Exibindo **{total_sel}** {unidade_lbl} válidos de **{int(df['_qtd'].sum())}** na base.{nota_inv}")

    k1, k2, k3, k4, k5 = st.columns(5)
    k1.markdown(f"<div class='dg-card'><div class='dg-kpi-label' style='color:#475569;'>TOTAL DO PARQUE</div><div class='dg-kpi-val'>{total_sel}</div><div class='dg-kpi-sub' style='color:#64748b;'>{qtd_disp} disp. • {qtd_uso} campo</div></div>", unsafe_allow_html=True)
    k2.markdown(f"<div class='dg-card'><div class='dg-kpi-label' style='color:#059669;'>DISPONÍVEIS (ALMOX)</div><div class='dg-kpi-val'>{qtd_disp}</div><div class='dg-kpi-sub' style='color:#059669;'>{_fmt_pct(pct_disp)} do selecionado</div></div>", unsafe_allow_html=True)
    k3.markdown(f"<div class='dg-card'><div class='dg-kpi-label' style='color:#2563eb;'>EM USO / CAMPO</div><div class='dg-kpi-val'>{qtd_uso}</div><div class='dg-kpi-sub' style='color:#2563eb;'>{_fmt_pct(pct_uso)} do selecionado</div></div>", unsafe_allow_html=True)
    k4.markdown(f"<div class='dg-card'><div class='dg-kpi-label' style='color:#dc2626;'>INDISPONÍVEIS (LAB)</div><div class='dg-kpi-val'>{qtd_indisp}</div><div class='dg-kpi-sub' style='color:#dc2626;'>{_fmt_pct(pct_indisp)} do selecionado</div></div>", unsafe_allow_html=True)
    k5.markdown(f"<div class='dg-card'><div class='dg-kpi-label' style='color:#0d9488;'>DISPONIBILIDADE</div><div class='dg-kpi-val' style='color:#0f766e;'>{_fmt_pct(pct_disp)}</div><div class='dg-kpi-sub' style='color:#64748b;'>Disponíveis ÷ total</div></div>", unsafe_allow_html=True)

    col_g1, col_g2 = st.columns([1.15, 1])
    with col_g1:
        st.markdown(f"""
        <div class="dg-card">
            <div class="dg-sec-title">Composição do Parque</div>
            <div class="dg-sec-sub">Participação por situação atual ({total_sel} selecionados)</div>
            <div style="display:flex;align-items:center;gap:18px;flex-wrap:wrap;">
                <div style="flex:0 0 150px;">{_svg_donut(pct_disp, pct_uso, pct_indisp)}</div>
                <div style="flex:1;min-width:190px;">
                    <div class="dg-pill-row" style="background:#ecfdf5;color:#059669;"><span>• Disponíveis (Almox)</span><span>{qtd_disp}</span></div>
                    <div class="dg-pill-row" style="background:#eff6ff;color:#2563eb;"><span>• Em uso / Campo</span><span>{qtd_uso}</span></div>
                    <div class="dg-pill-row" style="background:#fef2f2;color:#dc2626;margin-bottom:0;"><span>• Indisponíveis (Lab)</span><span>{qtd_indisp}</span></div>
                </div>
            </div>
        </div>
        """, unsafe_allow_html=True)
    with col_g2:
        st.markdown(f"""
        <div class="dg-card">
            <div class="dg-sec-title">Distribuição por Status</div>
            <div class="dg-sec-sub">Comparação sobre o total selecionado</div>
            <div class="dg-prog-wrap"><div class="dg-prog-head"><span>Disponíveis</span><span>{qtd_disp} • {_fmt_pct(pct_disp)}</span></div><div class="dg-prog-track"><div class="dg-prog-fill" style="width:{min(100.0, pct_disp):.1f}%;background:#10b981;"></div></div></div>
            <div class="dg-prog-wrap"><div class="dg-prog-head"><span>Em uso / Campo</span><span>{qtd_uso} • {_fmt_pct(pct_uso)}</span></div><div class="dg-prog-track"><div class="dg-prog-fill" style="width:{min(100.0, pct_uso):.1f}%;background:#3b82f6;"></div></div></div>
            <div class="dg-prog-wrap" style="margin-bottom:4px;"><div class="dg-prog-head"><span>Indisponíveis</span><span>{qtd_indisp} • {_fmt_pct(pct_indisp)}</span></div><div class="dg-prog-track"><div class="dg-prog-fill" style="width:{min(100.0, pct_indisp):.1f}%;background:#ef4444;"></div></div></div>
        </div>
        """, unsafe_allow_html=True)

    st.markdown("##### 🔎 Detalhamento Analítico do Parque")
    tab_disp, tab_campo, tab_lab = st.tabs([
        f"🟢 Disponíveis no Almoxarifado ({qtd_disp})",
        f"🔵 Em Campo por Projeto ({qtd_uso})",
        f"🔴 Indisponíveis / Laboratórios ({qtd_indisp})"
    ])
    with tab_disp:
        if not df_disp.empty:
            tb_d = df_disp.assign(Equipamento=df_disp['_tipo'].replace('', 'N/E'), Marca=df_disp['_marca'].replace('', '-'), Modelo=df_disp['_modelo'].replace('', '-')).groupby(['Equipamento', 'Marca', 'Modelo'], as_index=False).agg(Quantidade=('_qtd', 'sum')).sort_values(by='Quantidade', ascending=False)
            st.dataframe(tb_d, use_container_width=True, hide_index=True, height=260)
        else:
            st.info("Nenhum item disponível no filtro atual.")
    with tab_campo:
        if not df_uso.empty:
            tb_u = df_uso.assign(Projeto=df_uso['_projeto'].replace('', 'NÃO INFORMADO'), Equipamento=df_uso['_tipo'].replace('', 'N/E')).groupby(['Projeto', 'Equipamento'], as_index=False).agg(Quantidade=('_qtd', 'sum')).sort_values(by=['Projeto', 'Quantidade'], ascending=[True, False])
            st.dataframe(tb_u, use_container_width=True, hide_index=True, height=260)
        else:
            st.info("Nenhum item em campo no filtro atual.")
    with tab_lab:
        if not df_indisp.empty:
            tb_l = df_indisp.assign(Localidade=df_indisp['_local_lab'], Equipamento=df_indisp['_tipo'].replace('', 'N/E')).groupby(['Localidade', 'Equipamento'], as_index=False).agg(Quantidade=('_qtd', 'sum')).sort_values(by='Quantidade', ascending=False)
            st.dataframe(tb_l, use_container_width=True, hide_index=True, height=260)
        else:
            st.info("Nenhum item indisponível no filtro atual.")

    st.markdown(f"""
    <div class="dg-card" style="margin-top:12px;">
        <div class="dg-exec-box">
            <div style="flex:1;min-width:260px;">
                <div class="dg-sec-title" style="margin-bottom:4px;">Leitura Executiva</div>
                <div style="font-size:0.86rem;color:#475569;line-height:1.45;">
                    O parque válido possui <b>{total_sel} {unidade_lbl}</b>: <b>{qtd_disp}</b> disponíveis ({_fmt_pct(pct_disp)}),
                    <b>{qtd_uso}</b> em campo ({_fmt_pct(pct_uso)}) e <b>{qtd_indisp}</b> indisponíveis/laboratório ({_fmt_pct(pct_indisp)}).
                </div>
            </div>
            <div style="background:{exec_bg};color:{exec_fg};padding:10px 18px;border-radius:10px;font-weight:800;font-size:0.82rem;text-align:center;min-width:150px;">{exec_lbl}</div>
        </div>
    </div>
    <div class="dg-footer">
        <span>Dashboard Executivo • Controle de {'Ferramental' if is_fer else 'Equipamentos'}</span>
        <span>Perfis: Supervisor • Armazenista • Operação Procisa</span>
    </div>
    """, unsafe_allow_html=True)
    exibir_marca_desenvolvedor()
