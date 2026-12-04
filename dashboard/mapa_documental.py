"""Mapa documental GeoGoiás: municípios de referência e fontes bibliográficas.

Pontos municipais são aproximações herdadas do cadastro, não a geometria da
jazida nem coordenadas extraídas dos PDFs. Estudos sem município ou coordenadas
permanecem na tabela, sem ponto inventado.
"""
from urllib.parse import quote
from io import StringIO
import html
import re

import pandas as pd
import plotly.graph_objects as go
import requests
import streamlit as st

OWNER = "LeandraCordeiro"
REPO = "Base-GeoGoi-s"
ROOT = f"https://raw.githubusercontent.com/{OWNER}/{REPO}/main/"
GITHUB = f"https://github.com/{OWNER}/{REPO}/blob/main/"

@st.cache_data(ttl=900, show_spinner=False)
def ler_csv_mapa(caminho):
    r = requests.get(ROOT + quote(caminho, safe="/"), timeout=22)
    r.raise_for_status()
    return pd.read_csv(StringIO(r.content.decode("utf-8-sig")), dtype=str).fillna("")

def limpar_valor(valor):
    return str(valor).strip() if pd.notna(valor) else ""

def preparar_mapa_documental(arvore):
    """Relaciona somente arquivos presentes no GitHub a registros documentais."""
    arquivos = {x["path"] for x in arvore if x.get("type") == "blob"}
    catalogos = []
    for origem, caminho in [
        ("Catálogo mestre", "07_metadados/catalogo_mestre.csv"),
        ("Folha de rosto (revisão)", "07_metadados/catalogo_extraido_pdfs_locais.csv"),
    ]:
        try:
            d = ler_csv_mapa(caminho)
            d["origem_metadados"] = origem
            catalogos.append(d)
        except (requests.RequestException, ValueError, UnicodeDecodeError):
            continue
    if not catalogos:
        return pd.DataFrame(), pd.DataFrame(), pd.DataFrame()
    estudos = pd.concat(catalogos, ignore_index=True).fillna("")
    estudos.columns = estudos.columns.str.strip()
    estudos = estudos[estudos["caminho"].isin(arquivos)].copy()
    estudos = estudos.drop_duplicates(subset=["caminho"], keep="first")
    estudos = estudos[~estudos["status_validacao"].str.contains("duplicado", case=False, na=False)].copy()
    estudos["arquivo"] = estudos["caminho"].str.rsplit("/", n=1).str[-1]
    estudos["link"] = estudos["caminho"].map(lambda x: GITHUB + quote(x, safe="/"))
    estudos["municipio"] = estudos["municipio"].astype(str).str.strip()
    estudos["municipio_chave"] = estudos["municipio"].str.casefold()
    locais = []
    for path in ("07_metadados/areas_estudadas.csv",
                 "07_metadados/ocorrencias_minerais.csv"):
        try:
            d = ler_csv_mapa(path)
            d["municipio"] = d["municipio"].astype(str).str.strip()
            d["municipio_chave"] = d["municipio"].str.casefold()
            d["latitude"] = pd.to_numeric(d["latitude"], errors="coerce")
            d["longitude"] = pd.to_numeric(d["longitude"], errors="coerce")
            d = d.dropna(subset=["latitude", "longitude"])
            d = d[d["latitude"].between(-19.9, -12.0) & d["longitude"].between(-54, -45)]
            locais.append(d[["municipio_chave", "latitude", "longitude"]])
        except (requests.RequestException, ValueError, UnicodeDecodeError, KeyError):
            pass
    posicoes = (pd.concat(locais, ignore_index=True).drop_duplicates("municipio_chave")
                if locais else pd.DataFrame(columns=["municipio_chave", "latitude", "longitude"]))
    # As coordenadas vazias do catálogo não devem ocultar as coordenadas
    # municipais das tabelas de referência no merge.
    para_mapa = estudos[estudos["municipio"].ne("")].drop(
        columns=["latitude", "longitude"], errors="ignore"
    )
    mapeados = para_mapa.merge(
        posicoes, how="left", on="municipio_chave"
    )
    nao_mapeados = estudos[estudos["municipio"].eq("")].copy()
    sem_coord = mapeados[mapeados["latitude"].isna()].copy()
    com_coord = mapeados.dropna(subset=["latitude", "longitude"]).copy()
    pendentes = pd.concat([nao_mapeados, sem_coord], ignore_index=True)
    return com_coord, pendentes, estudos

def mostrar_mapa_documental(arvore):
    st.subheader("Mapa interativo de Goiás")
    st.caption(
        "Mapa documental: relaciona referências municipais do cadastro GeoGoiás "
        "a estudos existentes no GitHub. A posição do marcador é uma referência "
        "municipal aproximada e NÃO a localização exata de depósito, mina, área "
        "de pesquisa ou ponto amostral."
    )
    try:
        com_coord, pendentes, estudos = preparar_mapa_documental(arvore)
    except (KeyError, ValueError) as exc:
        st.warning(f"Metadados insuficientes para montar o mapa documental: {exc}")
        return

    try:
        ocorr = ler_csv_mapa("07_metadados/ocorrencias_minerais.csv")
    except (requests.RequestException, ValueError, UnicodeDecodeError):
        ocorr = pd.DataFrame()

    municipios = sorted(com_coord["municipio"].unique()) if not com_coord.empty else []
    cols = st.columns([2, 2, 1])
    filtro = cols[0].multiselect("Municípios com estudos georreferenciáveis",
                                 municipios, default=municipios,
                                 key="mapa_doc_municipios")
    mostrar_ocorr = cols[1].checkbox("Exibir ocorrências minerais preliminares",
                                    value=True, key="mapa_doc_ocorrencias")
    cols[2].metric("Estudos no catálogo", len(estudos))

    # Uma linha por município: reúne substâncias mencionadas no cadastro
    # preliminar, sem multiplicar os pontos quando há várias substâncias.
    minerais_municipais = pd.DataFrame(
        columns=["municipio", "latitude", "longitude", "minerais"]
    )
    if not ocorr.empty:
        ocorr["latitude"] = pd.to_numeric(ocorr["latitude"], errors="coerce")
        ocorr["longitude"] = pd.to_numeric(ocorr["longitude"], errors="coerce")
        ocorr = ocorr.dropna(subset=["latitude", "longitude", "municipio"])
        ocorr = ocorr[ocorr["latitude"].between(-20, -12)
                      & ocorr["longitude"].between(-54, -45)].copy()
        ocorr["municipio"] = ocorr["municipio"].astype(str).str.strip()
        ocorr["substancia"] = ocorr["substancia"].astype(str).str.strip()
        ocorr = ocorr[ocorr["municipio"].ne("") & ocorr["substancia"].ne("")]
        if not ocorr.empty:
            minerais_municipais = (
                ocorr.groupby("municipio", as_index=False)
                .agg(latitude=("latitude", "first"),
                     longitude=("longitude", "first"),
                     minerais=("substancia",
                              lambda v: ", ".join(sorted(set(v)))))
            )

    fig = go.Figure()
    if mostrar_ocorr and not minerais_municipais.empty:
        fig.add_trace(go.Scattermap(
            lat=minerais_municipais["latitude"],
            lon=minerais_municipais["longitude"],
            mode="markers", name="Minerais associados (cadastro preliminar)",
            marker=dict(size=11, color="#df8e39", opacity=0.80),
            text=[
                f"<b>{html.escape(str(m))}</b><br>"
                f"Minerais: {html.escape(str(minerais))}"
                for m, minerais in zip(minerais_municipais["municipio"],
                                       minerais_municipais["minerais"])
            ],
            hovertemplate="%{text}<br>Cadastro preliminar, não validado"
                          "<extra></extra>",
        ))

    selecionados = com_coord[com_coord["municipio"].isin(filtro)].copy()
    if not selecionados.empty:
        agrupado = selecionados.groupby("municipio", sort=True)
        referencias = agrupado.agg(
            latitude=("latitude", "first"), longitude=("longitude", "first"),
            estudos=("caminho", "nunique")).reset_index()
        # Minerais textualmente associados ao estudo são separados do
        # cadastro de ocorrências, que possui validação pendente.
        def minerais_em_estudos(municipio):
            termos = set()
            for entrada in selecionados.loc[
                selecionados["municipio"] == municipio, "substancia"
            ].fillna(""):
                termos.update(v.strip() for v in str(entrada).split(";") if v.strip())
            return ", ".join(sorted(termos)) or "Não informado no catálogo"

        referencias["texto"] = referencias.apply(
            lambda x: f"{html.escape(x['municipio'])}<br>"
                      f"{int(x['estudos'])} documento(s) com município cadastrado<br>"
                      f"Substâncias informadas nos estudos: "
                      f"{html.escape(minerais_em_estudos(x['municipio']))}",
            axis=1
        )
        fig.add_trace(go.Scattermap(
            lat=referencias["latitude"], lon=referencias["longitude"],
            mode="markers", name="Municípios vinculados a estudos",
            marker=dict(size=17, color="#155b8c", opacity=0.9),
            text=referencias["texto"],
            hovertemplate="<b>%{text}</b><br>Referência municipal aproximada<extra></extra>",
        ))
    fig.update_layout(
        map=dict(style="open-street-map",
                 center=dict(lat=-15.8, lon=-49.3), zoom=5.7),
        height=580, margin=dict(l=0, r=0, t=5, b=0),
        legend=dict(orientation="h", y=-0.08),
    )
    st.plotly_chart(fig, use_container_width=True, key="mapa_documental_goias")

    # Legenda localizada ABAIXO do mapa, com correspondência explícita
    # entre símbolos, categorias de evidência e minerais por município.
    st.markdown("**Legenda do mapa**")
    st.markdown(
        "🟠 **Minerais associados ao município:** registros de "
        "`ocorrencias_minerais.csv`, ainda preliminares.  "
        "🔵 **Municípios com estudos:** documentos vinculados pelo catálogo "
        "geocientífico, não necessariamente depósitos minerais."
    )
    if not minerais_municipais.empty:
        st.markdown("**Minerais associados aos municípios (cadastro preliminar)**")
        st.dataframe(
            minerais_municipais[["municipio", "minerais"]].rename(
                columns={"municipio": "Município", "minerais": "Minerais associados"}
            ).sort_values("Município"),
            hide_index=True, use_container_width=True,
        )
    else:
        st.caption("Nenhuma associação município–mineral disponível no cadastro.")
    st.caption(
        "Os marcadores representam coordenadas municipais de referência, "
        "não as posições exatas de minas ou jazidas. Os minerais foram "
        "extraídos do cadastro preliminar e não constituem comprovação de "
        "recursos ou reservas."
    )

    st.subheader("Documentos vinculados ao mapa")
    if selecionados.empty:
        st.info("Nenhum estudo do catálogo com município e coordenada de referência selecionados.")
    else:
        colunas = ["municipio", "titulo", "autor", "ano", "instituicao",
                   "substancia", "metodologia", "link", "status_validacao"]
        st.dataframe(selecionados[colunas].rename(columns={
            "municipio": "Município", "titulo": "Título", "autor": "Autor",
            "ano": "Ano", "instituicao": "Instituição", "substancia": "Substância",
            "metodologia": "Metodologia", "link": "Documento",
            "status_validacao": "Situação dos metadados",
        }), hide_index=True, use_container_width=True,
        column_config={"Documento": st.column_config.LinkColumn("Abrir PDF no GitHub")})
    if not pendentes.empty:
        with st.expander(f"Documentos ainda sem ponto cartográfico ({len(pendentes)})"):
            st.info(
                "Os estudos abaixo existem no GitHub, mas não têm município "
                "confirmado ou coordenada municipal registrada nas bases atuais. "
                "Não foram posicionados artificialmente."
            )
            st.dataframe(pendentes[["municipio", "titulo", "autor", "ano", "link"]]
                         .rename(columns={"municipio": "Município", "titulo": "Título",
                                          "autor": "Autor", "ano": "Ano",
                                          "link": "Documento"}),
                         hide_index=True, use_container_width=True,
                         column_config={"Documento": st.column_config.LinkColumn("Abrir PDF")})
    st.caption(
        "Fonte documental: 07_metadados/catalogo_mestre.csv e "
        "07_metadados/catalogo_extraido_pdfs_locais.csv; somente caminhos "
        "presentes na branch main são exibidos. Coordenadas de referência: "
        "07_metadados/areas_estudadas.csv e ocorrencias_minerais.csv. "
        "Títulos e autores das folhas de rosto foram conferidos anteriormente; "
        "associação municipal e qualidade da georreferência dependem de validação."
    )
