"""Mapa das camadas vetoriais SGB na Base GeoGoiás: SHP, DBF em ZIP e SHP.XZ."""
from pathlib import Path
from io import BytesIO
from tempfile import TemporaryDirectory
import json
import lzma
import shutil
import zipfile
import requests

import folium
import geopandas as gpd
import streamlit as st
from streamlit_folium import st_folium

ROOT = Path(__file__).resolve().parent.parent
PASTAS = [
    ROOT / "01_geologia/mapas_sgb",
    ROOT / "02_geofisica/mapas",
    ROOT / "03_geoquimica/mapas",
    ROOT / "04_recursos_minerais/mapas",
    ROOT / "05_processos_minerarios/mapas",
]
LIMITE_FEICOES = 1200
CORES = ["#1D6A96", "#C47D38", "#399178"]


def listar_camadas():
    camadas = {}
    for pasta in PASTAS:
        if not pasta.exists():
            continue
        for shp in pasta.rglob("*.shp"):
            camadas[str(shp.relative_to(ROOT))] = shp
        # Camadas com a geometria .shp.xz somente no ZIP (ex.: litologia).
        for pacote in pasta.rglob("*.zip"):
            try:
                with zipfile.ZipFile(pacote) as z:
                    for item in z.namelist():
                        if item.lower().endswith(".shp.xz"):
                            stem = Path(item).name[:-7]
                            virtual = pacote.parent / (stem + ".shp")
                            camadas[str(virtual.relative_to(ROOT))] = virtual
            except (zipfile.BadZipFile, OSError):
                pass
    return dict(sorted(camadas.items()))


def preparar_shapefile(shp, destino):
    stem = shp.stem
    componentes = (".shp", ".shx", ".dbf", ".prj", ".cpg")
    for ext in componentes:
        origem = shp.with_suffix(ext)
        if origem.exists():
            shutil.copy2(origem, destino / origem.name)

    for pacote in sorted(shp.parent.glob("*.zip")):
        if all((destino / (stem + ext)).exists() for ext in (".shp", ".shx", ".dbf")):
            break
        with zipfile.ZipFile(pacote) as z:
            for item in z.infolist():
                nome = Path(item.filename).name
                if nome.lower() not in {stem.lower() + ext for ext in componentes + (".shp.xz",)}:
                    continue
                if item.file_size > 350 * 1024 * 1024:
                    raise ValueError("Arquivo compactado maior que o limite de segurança.")
                if nome.lower().endswith(".shp.xz"):
                    saida = destino / (stem + ".shp")
                    if not saida.exists():
                        with z.open(item) as origem, lzma.LZMAFile(origem) as xz, open(saida, "wb") as f:
                            shutil.copyfileobj(xz, f)
                elif not (destino / nome).exists():
                    with z.open(item) as origem, open(destino / nome, "wb") as f:
                        shutil.copyfileobj(origem, f)

    faltam = [e for e in (".shp", ".shx", ".dbf") if not (destino / (stem + e)).exists()]
    if faltam:
        raise FileNotFoundError("Componentes ausentes: " + ", ".join(faltam))
    return destino / (stem + ".shp")


@st.cache_data(ttl=3600, show_spinner=False, max_entries=6)
def carregar_camada(caminho):
    shp = ROOT / caminho
    with TemporaryDirectory() as pasta:
        arquivo = preparar_shapefile(shp, Path(pasta))
        gdf = gpd.read_file(arquivo, engine="pyogrio")
    if gdf.crs is None:
        raise ValueError("Sistema de referência não identificado; verifique o .prj.")
    gdf = gdf[gdf.geometry.notna() & ~gdf.geometry.is_empty].to_crs("EPSG:4326")
    total = len(gdf)
    # Envelope de consulta aproximado, NÃO é o limite cartográfico de Goiás.
    gdf = gdf.cx[-53.6:-45.3, -19.7:-12.1]
    no_envelope = len(gdf)
    gdf = gdf.head(LIMITE_FEICOES).copy()
    mask = gdf.geom_type.isin(["Polygon", "MultiPolygon", "LineString", "MultiLineString"])
    if mask.any():
        gdf.loc[mask, "geometry"] = gdf.loc[mask, "geometry"].simplify(
            0.005, preserve_topology=True
        )
    campos = [c for c in gdf.columns if c != "geometry"][:4]
    gdf = gdf[campos + ["geometry"]].copy()
    for coluna in campos:
        gdf[coluna] = gdf[coluna].astype(str).str.slice(0, 150)
    return json.loads(gdf.to_json()), campos, total, no_envelope, len(gdf)


@st.cache_data(ttl=86400, show_spinner=False)
def carregar_limite_goias():
    """Malha da UF Goiás (código IBGE 52) na API oficial do IBGE."""
    url = "https://servicodados.ibge.gov.br/api/v3/malhas/estados/52"
    resposta = requests.get(
        url,
        params={"formato": "application/vnd.geo+json", "qualidade": "minima"},
        headers={"Accept": "application/vnd.geo+json", "User-Agent": "GeoGoiasDashboard/1.0"},
        timeout=20,
    )
    resposta.raise_for_status()
    dados = resposta.json()
    if dados.get("type") not in (
        "FeatureCollection", "Feature", "Polygon", "MultiPolygon", "GeometryCollection"
    ):
        raise ValueError("A resposta do IBGE não contém uma geometria GeoJSON válida.")
    return dados


NOMES_CAMADAS = {
    "afloramentos_sig": "Afloramentos SIG",
    "folhas_1_100000": "Folhas Geológicas 1:100.000",
    "geocronologia": "Geocronologia",
    "litologia_sig": "Litologia SIG",
    "petrografia_sig": "Petrografia SIG",
    "levantamento_aerogeofisico_1000": "Levantamento Aerogeofísico 1000",
    "levantamento_aerogeofisico_2000": "Levantamento Aerogeofísico 2000",
    "levantamento_aerogeofisico_3000": "Levantamento Aerogeofísico 3000",
    "levantamento_aerogeofisico_4000": "Levantamento Aerogeofísico 4000",
    "geoquimica_sig4000": "Geoquímica SIG4000",
    "distritos_auriferos": "Distritos Auríferos",
    "ocorrencias_minerais": "Ocorrências Minerais",
    "potencial_mineral_sig": "Potencial Mineral SIG",
    "recursos_minerais_pdac_2024": "Recursos Minerais PDAC - 2024",
    "recursos_minerais_sig_litio": "Recursos Minerais SIG Lítio",
    "recursos_minerais_sig_uranio": "Recursos Minerais SIG Urânio",
    "recursos_minerais_sig": "Recursos Minerais SIG",
    "empreendimento_mineiro_sig": "Empreendimento Mineiro SIG",
}


def nome_camada(caminho):
    """Exibe nome curto no seletor sem perder o caminho real usado na leitura."""
    pasta = Path(caminho).parent.name
    return NOMES_CAMADAS.get(pasta, pasta.replace("_", " ").title())

def exportar_mapa_png(camadas_selecionadas, limite_geojson=None):
    """Renderiza imagem estática das feições atualmente exibidas, sem tiles OSM.

    Esta imagem é uma visualização cartográfica do conjunto de geometrias carregado,
    e não uma captura fiel do mapa interativo ou mapa oficial de litologia.
    """
    import matplotlib
    matplotlib.use("Agg")
    import matplotlib.pyplot as plt
    from matplotlib.lines import Line2D
    from shapely.geometry import shape

    fig, ax = plt.subplots(figsize=(13, 10), dpi=160)
    fig.patch.set_facecolor("white")
    ax.set_facecolor("#f8fafc")
    elementos_legenda = []

    if limite_geojson:
        try:
            if limite_geojson.get("type") == "FeatureCollection":
                fronteira = gpd.GeoDataFrame.from_features(
                    limite_geojson["features"], crs="EPSG:4326"
                )
            elif limite_geojson.get("type") == "Feature":
                fronteira = gpd.GeoDataFrame(
                    geometry=[shape(limite_geojson["geometry"])], crs="EPSG:4326"
                )
            else:
                fronteira = gpd.GeoDataFrame(
                    geometry=[shape(limite_geojson)], crs="EPSG:4326"
                )
            if not fronteira.empty:
                fronteira.boundary.plot(ax=ax, color="#B31E35", linewidth=1.5)
                elementos_legenda.append(
                    Line2D([0], [0], color="#B31E35", lw=2,
                           label="Limite estadual — IBGE")
                )
        except (ValueError, KeyError, TypeError):
            pass

    for nome, dados, cor in camadas_selecionadas:
        if not dados.get("features"):
            continue
        gdf = gpd.GeoDataFrame.from_features(
            dados["features"], crs="EPSG:4326"
        )
        if gdf.empty:
            continue
        gdf = gdf[gdf.geometry.notna() & ~gdf.geometry.is_empty]
        if gdf.empty:
            continue
        polygonos = gdf[gdf.geom_type.isin(["Polygon", "MultiPolygon"])]
        linhas = gdf[gdf.geom_type.isin(["LineString", "MultiLineString"])]
        pontos = gdf[gdf.geom_type.isin(["Point", "MultiPoint"])]
        if not polygonos.empty:
            polygonos.plot(ax=ax, facecolor=cor, edgecolor=cor,
                           alpha=0.27, linewidth=0.7)
        if not linhas.empty:
            linhas.plot(ax=ax, color=cor, linewidth=1.1, alpha=0.82)
        if not pontos.empty:
            pontos.plot(ax=ax, color=cor, markersize=9, alpha=0.85)
        elementos_legenda.append(
            Line2D([0], [0], marker="o", linestyle="",
                   markerfacecolor=cor, markeredgecolor=cor, markersize=8,
                   label=nome)
        )

    ax.set_xlim(-53.6, -45.3)
    ax.set_ylim(-19.7, -12.1)
    ax.set_aspect(1 / 0.965)  # aproximação visual em coordenadas geográficas
    ax.set_xlabel("Longitude (graus)")
    ax.set_ylabel("Latitude (graus)")
    ax.grid(True, color="#d5dce3", linewidth=0.5, alpha=0.65)
    ax.set_title("GeoGoiás — Camadas geocientíficas SGB", fontsize=16, pad=15)
    if elementos_legenda:
        ax.legend(handles=elementos_legenda, loc="lower left",
                  fontsize=9, framealpha=0.95)
    fig.text(
        0.5, 0.02,
        "SGB/CPRM e IBGE | Visualização estática sem base OSM | "
        "Até 1.200 feições por camada | Simbologia ilustrativa",
        ha="center", fontsize=8, color="#475569"
    )
    fig.subplots_adjust(bottom=0.10, top=0.91, left=0.09, right=0.96)
    arquivo = BytesIO()
    try:
        fig.savefig(arquivo, format="png", dpi=160,
                    facecolor="white", metadata={"Software": "GeoGoias"})
    finally:
        plt.close(fig)
    return arquivo.getvalue()


def mostrar_mapa_geologico():
    st.subheader("Mapas geocientíficos do SGB — Goiás")
    camadas = listar_camadas()
    if not camadas:
        st.warning("Nenhum SHP encontrado nas pastas de mapas da Base GeoGoiás.")
        return
    predefinido = []  # carregar somente após seleção do usuário
    selecao = st.multiselect(
        "Selecione até três camadas do SGB",
        list(camadas),
        default=predefinido,
        max_selections=3,
        format_func=nome_camada,
        key="camadas_sgb",
    )
    if not selecao:
        st.info("Exibindo o limite estadual. Selecione uma camada do SGB para sobrepor dados.")

    # OpenStreetMap substitui o CARTO Positron, que passou a exigir chave API.
    mapa = folium.Map(
        location=[-15.8, -49.3], zoom_start=6,
        tiles="OpenStreetMap", control_scale=True
    )
    limite = None
    try:
        limite = carregar_limite_goias()
        contorno = folium.GeoJson(
            limite,
            name="Limite estadual de Goiás — IBGE",
            style_function=lambda feature: {
                "color": "#B31E35", "weight": 3,
                "fillColor": "#F4C95D", "fillOpacity": 0.025,
                "dashArray": "7,4",
            },
            tooltip="Goiás — limite estadual (IBGE)",
        )
        contorno.add_to(mapa)
        mapa.fit_bounds(contorno.get_bounds(), padding=(14, 14))
    except Exception as erro_limite:
        st.warning(
            "O limite de Goiás não pôde ser consultado na API do IBGE "
            f"nesta execução: {erro_limite}"
        )
    resumo = []
    camadas_para_png = []
    for i, caminho in enumerate(selecao):
        try:
            with st.spinner("Carregando " + Path(caminho).stem + "..."):
                dados, campos, total, envelope, exibidos = carregar_camada(caminho)
            if not dados["features"]:
                st.warning("Sem feições na área de consulta: " + caminho)
                continue
            cor = CORES[i % len(CORES)]
            parametros = {
                "name": Path(caminho).stem,
                "style_function": lambda f, c=cor: {
                    "color": c, "weight": 1.1, "fillColor": c,
                    "fillOpacity": 0.3, "radius": 4
                },
                "marker": folium.CircleMarker(
                    radius=3, color=cor, fill=True, fill_opacity=0.65
                ),
            }
            if campos:
                parametros["tooltip"] = folium.GeoJsonTooltip(
                    fields=campos, aliases=campos, sticky=False
                )
            folium.GeoJson(dados, **parametros).add_to(mapa)
            camadas_para_png.append((nome_camada(caminho), dados, cor))
            resumo.append({
                "camada": caminho, "total no arquivo": total,
                "no envelope": envelope, "exibidas": exibidos
            })
        except Exception as erro:
            st.error(f"Erro ao carregar {caminho}: {erro}")

    folium.LayerControl(collapsed=False).add_to(mapa)
    st_folium(
        mapa, height=620, width=None,
        returned_objects=[], key="mapa_sgb_geogoias"
    )
    col_html, col_png = st.columns(2)
    with col_html:
        st.download_button(
            label="Baixar mapa interativo (HTML)",
            data=mapa.get_root().render().encode("utf-8"),
            file_name="mapa_geocientifico_sgb_goias.html",
            mime="text/html",
            key="download_mapa_sgb_html",
            use_container_width=True,
        )

    # Só renderiza a imagem quando solicitado. Evita recalcular mapas
    # complexos a cada interação do usuário com o Streamlit.
    chave_png = tuple((nome, len(dados.get("features", [])))
                      for nome, dados, cor in camadas_para_png)
    with col_png:
        if st.button("Preparar imagem PNG", key="preparar_png_sgb",
                     use_container_width=True):
            try:
                with st.spinner("Preparando imagem com as camadas selecionadas..."):
                    png_bytes = exportar_mapa_png(camadas_para_png, limite)
                st.session_state["sgb_png_exportado"] = (chave_png, png_bytes)
            except ModuleNotFoundError as exc:
                st.session_state.pop("sgb_png_exportado", None)
                st.error(
                    f"Biblioteca ausente no servidor: {exc.name}. "
                    "Reinicie o aplicativo no Streamlit Community Cloud para "
                    "instalar as dependências de dashboard/requirements.txt."
                )
            except Exception as exc:
                st.session_state.pop("sgb_png_exportado", None)
                st.error(f"Não foi possível gerar a imagem PNG: {exc}")
        resultado_png = st.session_state.get("sgb_png_exportado")
        if resultado_png and resultado_png[0] == chave_png:
            st.download_button(
                label="Baixar imagem do mapa (PNG)",
                data=resultado_png[1],
                file_name="mapa_geocientifico_sgb_goias.png",
                mime="image/png",
                key="download_png_sgb",
                use_container_width=True,
            )
    st.caption(
        "O PNG é uma representação estática das camadas SGB selecionadas e do "
        "limite do IBGE, sem o fundo OpenStreetMap. A imagem preserva as cores "
        "ilustrativas e o recorte aproximado exibido no dashboard."
    )
    if resumo:
        st.dataframe(resumo, hide_index=True, use_container_width=True)
    else:
        st.info("Nenhuma feição do SGB foi exibida; confira os arquivos e os avisos acima.")
    st.caption(
        "Limite estadual: IBGE (malhas geográficas, UF 52). "
        "Camadas temáticas: SGB/CPRM armazenadas na Base GeoGoiás. "
        "Máximo de 1.200 feições exibidas por camada; filtro geográfico "
        "aproximado por envelope, sem recorte exato ao polígono estadual. "
        "Cores ilustrativas, não simbologia geológica oficial."
    )
