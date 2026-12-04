"""Mapa exploratório: polos minerais do catálogo GeoGoiás e infraestrutura OSM.
Não representa localização exata das minas, disponibilidade de energia,
capacidade de rede, acesso ferroviário operacional ou viabilidade logística.
"""
from io import StringIO
from math import asin, cos, radians, sin, sqrt

import folium
import pandas as pd
import requests
import streamlit as st
from streamlit_folium import st_folium
from p3m_camadas import seletor_p3m, adicionar_p3m
from exportar_infraestrutura import exportar_png_infraestrutura

CATALOGO = (
    "https://raw.githubusercontent.com/LeandraCordeiro/"
    "Base-GeoGoi-s/main/07_metadados/ocorrencias_minerais.csv"
)
OVERPASS = "https://overpass-api.de/api/interpreter"
CATEGORIAS = {
    "Subestações": {"power": "substation"},
    "Linhas de transmissão": {"power": "line"},
    "Ferrovias": {"railway": "rail"},
    "Rodovias principais": {"highway": "primary|trunk|motorway"},
}
CORES = {
    "Subestações": "#d97706",
    "Linhas de transmissão": "#f59e0b",
    "Ferrovias": "#475569",
    "Rodovias principais": "#2563eb",
}


@st.cache_data(ttl=3600, show_spinner=False)
def carregar_polos():
    r = requests.get(CATALOGO, timeout=18)
    r.raise_for_status()
    df = pd.read_csv(StringIO(r.content.decode("utf-8-sig"))).fillna("")
    for col in ("latitude", "longitude"):
        df[col] = pd.to_numeric(df[col], errors="coerce")
    df = df.dropna(subset=["latitude", "longitude"])
    return df[df["latitude"].between(-19.8, -12.0)
              & df["longitude"].between(-53.8, -45.0)].copy()


@st.cache_data(ttl=86400, show_spinner=False, max_entries=40)
def consultar_infraestrutura(lat, lon, raio_km, categorias):
    """Consulta pontual, com cache, limitando volume da API comunitária."""
    raio = int(raio_km * 1000)
    pedacos = []
    for categoria in categorias:
        for chave, valor in CATEGORIAS[categoria].items():
            expressao = f'["{chave}"~"^{valor}$"]'
            tipos = "node,way" if categoria == "Subestações" else "way"
            for tipo in tipos.split(","):
                pedacos.append(
                    f'{tipo}{expressao}(around:{raio},{lat:.5f},{lon:.5f});'
                )
    if not pedacos:
        return [], False
    # out geom com limite protege a instância pública; não é inventário exaustivo.
    query = "[out:json][timeout:35];(" + "".join(pedacos) + ");out geom 350;"
    resposta = requests.post(
        OVERPASS, data={"data": query}, timeout=48,
        headers={"User-Agent": "GeoGoias-inventario/1.0 (pesquisa geocientifica)"},
    )
    resposta.raise_for_status()
    dados = resposta.json()
    if "elements" not in dados:
        raise ValueError("A resposta do OpenStreetMap não contém elementos.")
    elementos = dados["elements"]
    return elementos, len(elementos) >= 350


def distancia_km(a, b, c, d):
    """Distância aproximada em linha reta entre coordenadas."""
    lat1, lat2 = radians(a), radians(c)
    delta_lat = lat2 - lat1
    delta_lon = radians(d - b)
    h = sin(delta_lat / 2) ** 2 + cos(lat1) * cos(lat2) * sin(delta_lon / 2) ** 2
    return 6371 * 2 * asin(min(1, sqrt(h)))


def pontos_elemento(el):
    if "geometry" in el:
        return [
            (p["lat"], p["lon"]) for p in el["geometry"]
            if "lat" in p and "lon" in p
        ]
    if "lat" in el and "lon" in el:
        return [(el["lat"], el["lon"])]
    return []


def classificar(el):
    t = el.get("tags", {})
    if t.get("power") == "substation":
        return "Subestações"
    if t.get("power") == "line":
        return "Linhas de transmissão"
    if t.get("railway") == "rail":
        return "Ferrovias"
    if t.get("highway") in ("primary", "trunk", "motorway"):
        return "Rodovias principais"
    return None


def mostrar_mapa_infraestrutura():
    st.header("Polos minerais × infraestrutura energética e logística")
    st.caption(
        "Polos representados pelas coordenadas municipais PRELIMINARES do catálogo "
        "GeoGoiás (não são coordenadas de minas). Infraestrutura consultada sob demanda "
        "no OpenStreetMap: presença cartográfica não comprova operação ou capacidade."
    )
    try:
        df = carregar_polos()
    except (requests.RequestException, ValueError) as e:
        st.warning(f"Catálogo de polos indisponível: {e}")
        return
    if df.empty:
        st.info("O catálogo de ocorrências ainda não possui coordenadas utilizáveis.")
        return

    polos = df.groupby("municipio", sort=True)
    municipios = list(polos.groups)
    a, b, c = st.columns([2, 1, 2])
    municipio = a.selectbox("Polo municipal de referência", municipios, key="infra_polo")
    raio = b.slider("Raio de consulta (km)", 10, 50, 25, 5, key="infra_raio")
    categorias = c.multiselect(
        "Infraestrutura a visualizar", list(CATEGORIAS),
        default=["Subestações", "Linhas de transmissão", "Ferrovias", "Rodovias principais"],
        key="infra_categorias",
    )
    df_local = polos.get_group(municipio)
    lat = float(df_local.iloc[0]["latitude"])
    lon = float(df_local.iloc[0]["longitude"])
    substancias = ", ".join(sorted(set(df_local["substancia"].astype(str))))
    st.write(f"**{municipio}** — substâncias cadastradas: {substancias}. "
             "Status das ocorrências: preliminar; fontes ainda a validar.")

    # Consulta deliberada: sem requisições externas a cada mudança de interface.
    chave = (municipio, raio, tuple(sorted(categorias)))
    if st.button("Consultar infraestrutura mapeada", key="infra_consultar"):
        with st.spinner("Consultando dados do OpenStreetMap..."):
            try:
                elementos, limitado = consultar_infraestrutura(
                    round(lat, 5), round(lon, 5), raio, tuple(sorted(categorias))
                )
                st.session_state["infra_resultado"] = (chave, elementos, limitado)
                st.session_state.pop("infra_erro", None)
            except (requests.RequestException, ValueError) as exc:
                st.session_state["infra_erro"] = str(exc)
                st.session_state.pop("infra_resultado", None)

    ultimo = st.session_state.get("infra_resultado")
    atual = bool(ultimo and ultimo[0] == chave)
    elementos, limitado = (ultimo[1], ultimo[2]) if atual else ([], False)
    if st.session_state.get("infra_erro"):
        st.warning("Não foi possível consultar a infraestrutura nesta tentativa: "
                   + st.session_state["infra_erro"])
    if not atual:
        st.info("Clique em 'Consultar infraestrutura mapeada' para sobrepor "
                "os dados de energia e logística na região escolhida.")

    camadas_sgb = seletor_p3m(lat, lon, raio)
    m = folium.Map(location=[lat, lon], zoom_start=9, tiles="OpenStreetMap")
    folium.Circle(
        [lat, lon], radius=raio * 1000, color="#64748b",
        dash_array="5,7", weight=1.2, fill=False,
        tooltip=f"Raio exploratório de {raio} km",
    ).add_to(m)
    folium.Marker(
        [lat, lon],
        popup=f"Polo municipal: {municipio}<br>Substâncias: {substancias}<br>"
              "Referência municipal preliminar — não é coordenada de jazida.",
        tooltip=f"{municipio} · polo municipal (referência)",
        icon=folium.Icon(color="red", icon="info-sign"),
    ).add_to(m)

    grupos = {k: folium.FeatureGroup(name=k, show=True) for k in categorias}
    linhas = []
    contagem = {k: 0 for k in categorias}
    min_dist = {k: None for k in categorias}
    for el in elementos:
        cat = classificar(el)
        if cat not in grupos:
            continue
        pontos = pontos_elemento(el)
        if not pontos:
            continue
        tags = el.get("tags", {})
        nome = str(tags.get("name") or tags.get("ref") or "Sem identificação")
        identificador = f"OSM {el.get('type', '')}/{el.get('id', '')}"
        descricao = f"{cat}: {nome} ({identificador})"
        cor = CORES[cat]
        if len(pontos) == 1:
            folium.CircleMarker(
                pontos[0], radius=5, color=cor, fill=True, fill_opacity=0.85,
                tooltip=descricao,
            ).add_to(grupos[cat])
        else:
            folium.PolyLine(
                pontos, color=cor, weight=2.5 if cat != "Linhas de transmissão" else 2,
                opacity=0.78, tooltip=descricao,
            ).add_to(grupos[cat])
        contagem[cat] += 1
        # Distância ao vértice OSM mais próximo (não é distância de acesso).
        menor = min(distancia_km(lat, lon, p[0], p[1]) for p in pontos)
        if min_dist[cat] is None or menor < min_dist[cat]:
            min_dist[cat] = menor

    for grupo in grupos.values():
        grupo.add_to(m)
    adicionar_p3m(m, camadas_sgb)
    folium.LayerControl(collapsed=False).add_to(m)
    st_folium(m, height=570, returned_objects=[], key="infra_mapa")
    col_html, col_png = st.columns(2)
    with col_html:
        st.download_button(
            "Baixar mapa interativo (HTML)",
            data=m.get_root().render().encode("utf-8"),
            file_name="geogoias_polos_infraestrutura.html",
            mime="text/html",
            key="infra_download_html",
            use_container_width=True,
        )

    # A chave relaciona o PNG ao conjunto atual de consultas; se mudar
    # polo, raio ou camadas, o download antigo não ficará disponível.
    chave_exportacao = (
        chave, atual, len(elementos),
        tuple((nome, len(geojson.get("features", [])))
              for nome, titulo, geojson, limitado_sgb in camadas_sgb),
    )
    with col_png:
        if st.button("Preparar imagem PNG", key="infra_preparar_png",
                     use_container_width=True):
            try:
                with st.spinner("Gerando mapa estático das feições consultadas..."):
                    png = exportar_png_infraestrutura(
                        municipio, lat, lon, substancias, raio,
                        elementos, categorias, camadas_sgb,
                    )
                st.session_state["infra_png_exportado"] = (chave_exportacao, png)
            except ModuleNotFoundError as exc:
                st.session_state.pop("infra_png_exportado", None)
                st.error(
                    f"Biblioteca ausente no servidor: {exc.name}. "
                    "Verifique as dependências do dashboard e reinicie o "
                    "aplicativo no Streamlit Community Cloud."
                )
            except Exception as exc:
                st.session_state.pop("infra_png_exportado", None)
                st.error(f"Não foi possível gerar a imagem PNG: {exc}")
        resultado_png = st.session_state.get("infra_png_exportado")
        if resultado_png and resultado_png[0] == chave_exportacao:
            st.download_button(
                "Baixar imagem do mapa (PNG)",
                data=resultado_png[1],
                file_name="geogoias_polos_infraestrutura.png",
                mime="image/png",
                key="infra_download_png",
                use_container_width=True,
            )
    st.caption(
        "A versão PNG representa o polo municipal e apenas as geometrias "
        "OSM e SGB/P3M efetivamente consultadas, sem o fundo OpenStreetMap. "
        "Não representa disponibilidade de conexão, capacidade elétrica ou "
        "distâncias reais de transporte."
    )
    if atual:
        for cat in categorias:
            linhas.append({
                "Categoria": cat,
                "Elementos OSM retornados": contagem[cat],
                "Menor distância linear a vértice (km)": (
                    round(min_dist[cat], 1) if min_dist[cat] is not None else None
                ),
            })
        st.dataframe(pd.DataFrame(linhas), hide_index=True, use_container_width=True)
        if limitado:
            st.warning("A consulta atingiu o limite de 350 elementos; o mapa e as "
                       "distâncias são parciais. Reduza o raio ou selecione menos categorias.")
        st.caption("Distância em linha reta até um vértice cartográfico, não distância "
                   "por estrada, ferroviária ou por conexão elétrica. Ausência no OSM "
                   "não significa ausência de infraestrutura real.")
        st.download_button(
            "Exportar resumo da consulta (CSV)",
            pd.DataFrame(linhas).to_csv(index=False).encode("utf-8-sig"),
            f"geogoias_infra_{municipio.lower().replace(' ', '_')}.csv",
            "text/csv",
        )
    st.caption(
        "Fontes: GeoSGB/P3M (camadas oficiais consultadas sob demanda), "
        "ocorrencias_minerais.csv — Base GeoGoiás (provisório, sem "
        "proveniência validada); © OpenStreetMap contributors / Overpass API. "
        "Uso exploratório; antes de decisões de investimento validar com ANEEL, "
        "ONS, ANTT, DNIT e órgãos estaduais competentes."
    )
