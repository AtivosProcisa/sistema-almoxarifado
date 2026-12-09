# ==========================================
# VISÃO GERAL EXECUTIVA DE EQUIPAMENTOS
# ==========================================
def render_dashboard_executivo_eqp_fallback(df_ativos, df_mov, df_termos, df_diverg):
    st.markdown("<style>div.block-container{padding-top: 2.8rem; padding-bottom: 1rem;}</style>", unsafe_allow_html=True)
    perfil_atual = normalizar_perfil(st.session_state.get('perfil', ''))
    st.subheader(f"📊 Dashboard — Visão Geral de Equipamentos ({perfil_atual})")

    if df_ativos.empty:
        st.info("Nenhum equipamento cadastrado na base.")
        exibir_marca_desenvolvedor()
        return

    df_v = df_ativos.copy()
    df_v['_situacao'] = df_v.apply(dashboard_graficos.classificar_situacao_eqp, axis=1)
    df_v['_local_lab'] = df_v.apply(dashboard_graficos.extrair_local_laboratorio, axis=1)

    total_eqp = len(df_v)
    df_disp = df_v[df_v['_situacao'] == 'DISPONIVEL']
    df_uso = df_v[df_v['_situacao'] == 'EM_USO']
    df_indisp = df_v[df_v['_situacao'] == 'INDISPONIVEL']

    qtd_disp = len(df_disp)
    qtd_uso = len(df_uso)
    qtd_indisp = len(df_indisp)

    k1, k2, k3, k4 = st.columns(4)
    k1.metric("📦 Total do Parque", total_eqp, f"{qtd_disp} disp. | {qtd_uso} campo")
    k2.metric("🟢 Disponíveis (Almox)", qtd_disp, f"{(qtd_disp/max(1,total_eqp))*100:.1f}%")
    k3.metric("🔵 Em Uso / Em Campo", qtd_uso, f"{(qtd_uso/max(1,total_eqp))*100:.1f}%")
    k4.metric("🔴 Indisponíveis (Lab/Outros)", qtd_indisp, f"{(qtd_indisp/max(1,total_eqp))*100:.1f}%")

    st.divider()
    c1, c2, c3 = st.columns(3)

    with c1:
        st.markdown("##### 🟢 Disponíveis no Almoxarifado")
        if not df_disp.empty:
            tb_disp = (
                df_disp.assign(
                    Equipamento=df_disp['equipamento'].replace('', 'NÃO ESPECIFICADO'),
                    Marca=df_disp['marca'].replace('', '-')
                )
                .groupby(['Equipamento', 'Marca'], as_index=False)
                .agg(Quantidade=('patrimonio', 'count'))
                .sort_values(by='Quantidade', ascending=False)
            )
            st.dataframe(tb_disp, use_container_width=True, hide_index=True, height=260)
        else:
            st.info("Sem itens disponíveis.")

    with c2:
        st.markdown("##### 🔵 Em Campo (Por Projeto)")
        if not df_uso.empty:
            tb_uso = (
                df_uso.assign(Projeto=df_uso['projeto'].replace('', 'NÃO INFORMADO'))
                .groupby(['Projeto'], as_index=False)
                .agg(Quantidade=('patrimonio', 'count'))
                .sort_values(by='Quantidade', ascending=False)
            )
            st.dataframe(tb_uso, use_container_width=True, hide_index=True, height=260)
        else:
            st.info("Sem itens em campo.")

    with c3:
        st.markdown("##### 🔴 Indisponíveis (Laboratórios)")
        if not df_indisp.empty:
            tb_lab = (
                df_indisp.groupby(['_local_lab'], as_index=False)
                .agg(Quantidade=('patrimonio', 'count'))
                .rename(columns={'_local_lab': 'Localidade / Situação'})
                .sort_values(by='Quantidade', ascending=False)
            )
            st.dataframe(tb_lab, use_container_width=True, hide_index=True, height=260)
        else:
            st.info("Sem itens em laboratório.")

    exibir_marca_desenvolvedor()
