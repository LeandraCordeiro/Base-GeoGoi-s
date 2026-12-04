"""Mapa de menções em PDFs com a MESMA base dos gráficos de mineração e municípios.

A associação de um termo mineral ao município é a coocorrência no mesmo PDF,
não prova depósito, pesquisa no município nem proximidade geológica.
"""
import html
from urllib.parse import quote
import pandas as pd
import plotly.graph_objects as go
import requests
import streamlit as st
from io import StringIO

RAW = "https://raw.githubusercontent.com/LeandraCordeiro/Base-GeoGoi-s/main/"
GITHUB = "https://github.com/LeandraCordeiro/Base-GeoGoi-s/blob/main/"

@st.cache_data(ttl=900, show_spinner=False)
def coordenadas_cadastradas():
    partes = []
    for nome in ("07_metadados/areas_estudadas.csv",
                 "07_metadados/ocorrencias_minerais.csv"):
        try:
            r = requests.get(RAW + nome, timeout=20)
            r.raise_for_status()
            df = pd.read_csv(StringIO(r.content.decode("utf-8-sig")), dtype=str)
            for coluna in ("latitude", "longitude"):
                df[coluna] = pd.to_numeric(df[coluna], errors="coerce")
            df["chave"] = df["municipio"].astype(str).str.strip().str.casefold()
            df = df.dropna(subset=["latitude", "longitude"])
            df = df[df["latitude"].between(-20, -12) & df["longitude"].between(-54, -45)]
            partes.append(df[["chave", "latitude", "longitude"]])
        except (requests.RequestException, ValueError, KeyError, UnicodeDecodeError):
            continue
    if not partes:
        return pd.DataFrame(columns=["chave", "latitude", "longitude"])
    return pd.concat(partes, ignore_index=True).drop_duplicates("chave")

def mostrar_mapa_mencoes(evidencias, total_analisados=None):
    st.subheader("Distribuição espacial das menções nos PDFs")
    st.caption(
        "Esta camada usa exatamente as evidências da extração automática que "
        "alimentam os gráficos 'Minerais mencionados' e 'Municípios mencionados'. "
        "Cada PDF é contado uma única vez por termo. O mapa exibe somente municípios "
        "que têm coordenadas de referência cadastradas — os demais são listados abaixo."
    )
    if evidencias is None or evidencias.empty:
        st.info("Ative 'Analisar PDFs automaticamente' acima para preencher a camada "
                "de menções. O mapa documental permanece disponível independentemente.")
        return
    necessarias = {"classe", "termo", "caminho", "pagina_pdf", "trecho"}
    if not necessarias.issubset(evidencias.columns):
        st.warning("As evidências não possuem os campos necessários para a associação.")
        return
    mun = evidencias[evidencias["classe"] == "Município (menção)"].copy()
    minr = evidencias[evidencias["classe"] == "Mineral"].copy()
    mun_docs = mun.drop_duplicates(subset=["caminho", "termo"])
    min_docs = minr.drop_duplicates(subset=["caminho", "termo"])
    if mun_docs.empty:
        st.info("Nenhum município foi reconhecido nos PDFs deste lote.")
        return
    minerais = sorted(min_docs["termo"].dropna().unique().tolist())
    a, b = st.columns([2, 1])
    mineral_filtro = a.selectbox(
        "Associar menções de município a um mineral (no mesmo PDF)",
        ["Todos — distribuição municipal"] + minerais,
        key="mapa_mencao_mineral",
    )
    tamanhos = b.checkbox("Dimensionar pontos pelo número de PDFs", value=True,
                           key="mapa_mencao_tamanho")
    if mineral_filtro != "Todos — distribuição municipal":
        arquivos = set(min_docs[min_docs["termo"] == mineral_filtro]["caminho"])
        mun_docs = mun_docs[mun_docs["caminho"].isin(arquivos)].copy()
        mun = mun[mun["caminho"].isin(arquivos)].copy()
    contagens = (mun_docs.groupby("termo", as_index=False)["caminho"].nunique()
                 .rename(columns={"termo": "municipio", "caminho": "documentos"}))
    if contagens.empty:
        st.info("Nenhum documento do lote menciona simultaneamente o mineral "
                "e um município do vocabulário cadastrado.")
        return
    coords = coordenadas_cadastradas()
    contagens["chave"] = contagens["municipio"].astype(str).str.strip().str.casefold()
    mapa = contagens.merge(coords, on="chave", how="left")
    pontos = mapa.dropna(subset=["latitude", "longitude"])
    faltantes = mapa[mapa["latitude"].isna()].copy()

    k1, k2, k3 = st.columns(3)
    k1.metric("Municípios mencionados", int(len(contagens)))
    k2.metric("Com coordenada cadastrada", int(len(pontos)))
    k3.metric("Sem ponto no mapa", int(len(faltantes)))
    if total_analisados is not None:
        st.caption(f"Contagens relativas ao lote de {total_analisados} PDFs "
                   "analisados nesta execução, não ao acervo inteiro.")

    fig = go.Figure()
    if not pontos.empty:
        fig.add_trace(go.Scattermap(
            lat=pontos["latitude"],
            lon=pontos["longitude"], mode="markers",
            marker=dict(
                size=(pontos["documentos"].clip(lower=1).pow(0.5) * 1.05 + 5).clip(upper=17)
                     if tamanhos else 9,
                color=pontos["documentos"], colorscale="YlOrRd",
                showscale=True, colorbar=dict(title="PDFs"),
                opacity=0.72,
            ),
            text=[html.escape(str(n)) for n in pontos["municipio"]],
            customdata=pontos[["documentos"]].to_numpy(),
            hovertemplate=("<b>%{text}</b><br>PDFs que mencionam: "
                           "%{customdata[0]}<br>Referência municipal, não depósito"
                           "<extra></extra>"),
            name="Menções documentais",
        ))
    fig.update_layout(
        map=dict(style="open-street-map",
                 center=dict(lat=-15.8, lon=-49.3), zoom=5.5),
        height=550, margin=dict(l=0, r=0, t=8, b=0),
    )
    st.plotly_chart(fig, use_container_width=True, key="mapa_mencoes_pdf")
    if not faltantes.empty:
        st.warning(
            f"{len(faltantes)} municípios mencionados não possuem coordenadas "
            "nas tabelas atuais. Esses resultados continuam na tabela de contagens; "
            "não foram localizados artificialmente."
        )

    resumo = mapa[["municipio", "documentos"]].sort_values(
        "documentos", ascending=False
    ).rename(columns={"municipio": "Município mencionado",
                      "documentos": "PDFs com menção"})
    resumo["Possui ponto no mapa"] = mapa.set_index("municipio").loc[
        resumo["Município mencionado"], "latitude"].notna().to_numpy()
    st.dataframe(resumo, hide_index=True, use_container_width=True)

    st.subheader("Documentos e páginas de evidência")
    # A página mostrada é uma amostra documentada: primeiro registro encontrado
    # para cada arquivo e município na extração atual.
    tabela = (mun.sort_values(["termo", "caminho", "pagina_pdf"])
              .drop_duplicates(["termo", "caminho"]))
    tabela = tabela.copy()
    tabela["PDF (página)"] = tabela.apply(
        lambda row: GITHUB + quote(row["caminho"], safe="/")
        + "#page=" + str(int(row["pagina_pdf"])), axis=1
    )
    tabela = tabela.rename(columns={"termo": "Município", "caminho": "Arquivo",
                                    "pagina_pdf": "Página PDF",
                                    "trecho": "Trecho de evidência"})
    st.dataframe(
        tabela[["Município", "Arquivo", "Página PDF",
                "Trecho de evidência", "PDF (página)"]],
        hide_index=True, use_container_width=True,
        column_config={"PDF (página)": st.column_config.LinkColumn("Abrir fonte")},
    )
    st.download_button(
        "Baixar evidências geográficas do lote (CSV)",
        tabela.to_csv(index=False).encode("utf-8-sig"),
        "geogoias_mencoes_municipios_pdfs.csv", "text/csv",
        key="baixar_mencoes_mapa",
    )
    st.caption(
        "Se um PDF mencionar tanto um mineral quanto um município, isso indica "
        "somente coocorrência textual no documento, possivelmente em capítulos "
        "distintos ou em referências. Não constitui prova de mineralização local. "
        "Os totais podem contar cópias de um mesmo estudo em caminhos diferentes."
    )
