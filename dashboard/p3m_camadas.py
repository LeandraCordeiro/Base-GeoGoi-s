"""Descoberta dinâmica de camadas WFS oficiais do GeoSGB, base geográfica do P3M.
Não presume disponibilidade de uma camada específica, nem interpreta mapas como
evidência de operação ou capacidade de infraestrutura.
"""
import re
import unicodedata
import xml.etree.ElementTree as ET
from math import cos, radians
import folium
import requests
import streamlit as st

WFS = "https://opendata.sgb.gov.br/geoserver/ows"
PALAVRAS = {
    "Energia": ["energia", "eletric", "transmiss", "subesta", "hidreletr", "termel", "power", "usina", "solar", "eolica"],
    "Logística": ["ferrov", "rodov", "transport", "logist", "aeroport", "aerodrom", "terminal", "portuar", "estrada", "rail", "highway", "dutov", "gasodut"],
    "Recursos minerais e geociências": ["minera", "miner", "geolog", "litolog", "geoquim", "geofis", "ocorr", "jazida", "deposit", "potencial", "recurso", "aflor", "tecton", "hidrogeolog"]
}
def normalizar(s):
    return "".join(c for c in unicodedata.normalize("NFKD", s.casefold()) if not unicodedata.combining(c))

def nome_exibicao(titulo, nome_tecnico=""):
    """Nome legível para seleção e legendas; identificador WFS fica interno."""
    valor = str(titulo or "").strip()
    # Oculta endereços e nomes técnicos entre colchetes; conserva título do SGB.
    valor = re.sub(r"https?://\\S+|www\\.\\S+", "", valor, flags=re.I)
    valor = re.sub(r"\\s*\\[[^\\]]*(?:https?://|www\\.|[a-z0-9_]+:)[^\\]]*\\]", "", valor, flags=re.I)
    valor = re.sub(r"\\s*[—–-]\\s*$", "", valor).strip(" -—–[]()")
    if not valor:
        valor = str(nome_tecnico).rsplit(":", 1)[-1].replace("_", " ").strip().title()
    return " ".join(valor.split())



@st.cache_data(ttl=86400, show_spinner=False)
def descobrir():
    r = requests.get(WFS, params={"service":"WFS","version":"1.0.0","request":"GetCapabilities"},
                     timeout=35, headers={"User-Agent":"GeoGoias-SGB/1.0"})
    r.raise_for_status()
    raiz = ET.fromstring(r.content)
    resultado = []
    for elemento in raiz.iter():
        if elemento.tag.split("}")[-1].lower() != "featuretype":
            continue
        campos = {filho.tag.split("}")[-1].lower(): (filho.text or "").strip()
                  for filho in elemento
                  if filho.tag.split("}")[-1].lower() in ("name","title","abstract")}
        nome = campos.get("name", "")
        titulo = campos.get("title", "") or nome
        busca = normalizar(nome + " " + titulo + " " + campos.get("abstract", "")[:240])
        temas = [tema for tema, palavras in PALAVRAS.items()
                 if any(p in busca for p in palavras)]
        if nome and temas:
            resultado.append((nome, titulo, " / ".join(temas)))
    return sorted(set(resultado), key=lambda x: x[1])

@st.cache_data(ttl=3600, max_entries=30, show_spinner=False)
def buscar_geojson(nome, lat, lon, raio):
    if not re.fullmatch(r"[A-Za-z0-9_.:-]+", nome):
        raise ValueError("Nome de camada inválido.")
    dlat = raio / 111
    dlon = raio / max(35, 111 * cos(radians(lat)))
    bbox = f"{lon-dlon:.6f},{lat-dlat:.6f},{lon+dlon:.6f},{lat+dlat:.6f},EPSG:4326"
    r = requests.get(WFS, params={"service":"WFS","version":"1.0.0",
                     "request":"GetFeature","typeName":nome,"outputFormat":"application/json",
                     "srsName":"EPSG:4326","bbox":bbox,"maxFeatures":"250"},
                     timeout=45, headers={"User-Agent":"GeoGoias-SGB/1.0"})
    r.raise_for_status()
    if len(r.content) > 6000000:
        raise ValueError("Resposta excede limite de visualização.")
    try:
        js = r.json()
    except ValueError:
        raise ValueError("A camada não retornou GeoJSON.")
    if js.get("type") != "FeatureCollection" or not isinstance(js.get("features"), list):
        raise ValueError("Resposta não contém uma coleção GeoJSON.")
    feats = [f for f in js["features"] if isinstance(f,dict) and f.get("geometry")]
    return {"type":"FeatureCollection","features":feats}, len(js["features"]) >= 250

def seletor_p3m(lat, lon, raio):
    with st.expander("Infraestrutura oficial SGB / P3M (WFS)", expanded=False):
        st.caption("Consulta ao serviço geográfico do SGB, utilizado pelo P3M. "
                   "Títulos identificados por palavras-chave: seleção e validação necessárias. "
                   "Os dados não são copiados para o repositório.")
        st.markdown("[Mapa P3M](https://p3mgeo.sgb.gov.br/#/map) · "
                    "[GeoSGB](https://opendata.sgb.gov.br/)")
        try:
            candidatas = descobrir()
        except (requests.RequestException, ET.ParseError, ValueError) as exc:
            st.warning(f"Catálogo WFS indisponível: {exc}")
            return []
        if not candidatas:
            st.info("O serviço não retornou camadas candidatas de energia/logística. "
                    "Nenhuma camada oficial foi carregada.")
            return []
        por_nome = {n:(t,c) for n,t,c in candidatas}
        st.caption(f"{len(candidatas)} camadas candidatas identificadas no catálogo WFS. "
                   "A existência no serviço não comprova cobertura em Goiás.")
        temas = st.multiselect(
            "Temas do catálogo SGB/P3M",
            list(PALAVRAS),
            default=list(PALAVRAS),
            key="p3m_temas",
        )
        opcoes = [
            nome for nome, titulo, cat in candidatas
            if any(tema in cat.split(" / ") for tema in temas)
        ]
        # Evita deixar seleção inválida quando um tema é desativado.
        escolhidas_anteriores = st.session_state.get("p3m_wfs_camadas", [])
        st.session_state["p3m_wfs_camadas"] = [
            nome for nome in escolhidas_anteriores if nome in opcoes
        ][:10]
        escolhidas = st.multiselect(
            "Selecione até dez camadas oficiais",
            opcoes,
            max_selections=10,
            format_func=lambda n: nome_exibicao(por_nome[n][0], n),
            key="p3m_wfs_camadas",
        )
        st.caption(
            f"{len(escolhidas)}/10 camadas selecionadas. Cada camada retorna até "
            "250 feições nesta consulta; resultados extensos podem ser parciais."
        )
        chave = (round(lat,5), round(lon,5), raio, tuple(escolhidas))
        if st.button("Buscar feições no SGB", disabled=not escolhidas, key="p3m_wfs_busca"):
            retorno, erros = [], []
            progresso = st.progress(0, text="Consultando camadas do SGB...")
            for i, n in enumerate(escolhidas, start=1):
                try:
                    gj, limitado = buscar_geojson(n, round(lat,5), round(lon,5), raio)
                    retorno.append((n, nome_exibicao(por_nome[n][0], n), gj, limitado))
                except (requests.RequestException, ValueError) as exc:
                    erros.append(f"{n}: {exc}")
                progresso.progress(i / len(escolhidas),
                                  text=f"Camadas consultadas: {i}/{len(escolhidas)}")
            progresso.empty()
            st.session_state["p3m_wfs_resultado"] = (chave, retorno, erros)
        salvo = st.session_state.get("p3m_wfs_resultado")
        if salvo and salvo[0] == chave:
            for msg in salvo[2]:
                st.warning(msg)
            for n,t,gj,limite in salvo[1]:
                st.caption(f"{t}: {len(gj['features'])} feições com geometria. "
                           + ("Limite de 250 atingido: parcial." if limite else ""))
            return salvo[1]
        st.info("Selecione uma camada e clique em 'Buscar feições no SGB'.")
        return []

def adicionar_p3m(mapa, camadas):
    cores = ["#7c3aed", "#059669", "#ea580c", "#2563eb", "#be123c",
             "#0891b2", "#a16207", "#65a30d", "#9333ea", "#475569"]
    for i,(nome,titulo,gj,limitado) in enumerate(camadas):
        if not gj["features"]:
            continue
        cor = cores[i%len(cores)]
        folium.GeoJson(
            gj, name=nome_exibicao(titulo, nome),
            style_function=lambda feature,c=cor: {
                "color":c,"weight":2,"opacity":0.85,"fillColor":c,"fillOpacity":0.15},
            marker=folium.CircleMarker(radius=4, color=cor, fill=True),
            tooltip=folium.Tooltip(nome_exibicao(titulo, nome)),
        ).add_to(mapa)
