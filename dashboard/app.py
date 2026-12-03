import os
import re
from io import StringIO
from urllib.parse import quote

import pandas as pd
import plotly.express as px
import plotly.graph_objects as go
import requests
import streamlit as st

OWNER = "LeandraCordeiro"
REPO = "Base-GeoGoi-s"
BRANCH = "main"
BASE = f"https://github.com/{OWNER}/{REPO}"
API = f"https://api.github.com/repos/{OWNER}/{REPO}"
FOLDERS = {
    "01_geologia": "Geologia", "02_geofisica": "Geofísica",
    "03_geoquimica": "Geoquímica", "04_recursos_minerais": "Recursos minerais",
    "05_processos_minerarios": "Processos minerários", "06_infraestrutura": "Infraestrutura",
    "07_metadados": "Metadados", "08_analises": "Análises",
    "09_produtos": "Produtos", "10_documentacao": "Documentação",
    "11_acervo_metago": "Acervo METAGO",
}
DOC_TYPES = {
    "TES": "Tese", "TESE": "Tese", "DIS": "Dissertação", "ART": "Artigo",
    "MAP": "Mapa", "LEV": "Levantamento", "REL": "Relatório",
    "DAT": "Dados", "ANA": "Análise", "VET": "Vetor",
    "RAS": "Raster", "MET": "Metadados", "SCR": "Script", "PRO": "Produto",
}

st.set_page_config(page_title="GeoGoiás | Inventário geocientífico", page_icon="🗺️", layout="wide")
st.title("GeoGoiás | Inteligência Geocientífica")
st.caption("Inventário dinâmico dos arquivos do repositório público · Fonte: GitHub · Sem dados ilustrativos")

@st.cache_data(ttl=900, show_spinner=False)
def load_tree():
    url = f"{API}/git/trees/{BRANCH}?recursive=1"
    r = requests.get(url, headers={"Accept": "application/vnd.github+json", "User-Agent": "GeoGoiasDashboard"}, timeout=25)
    r.raise_for_status()
    payload = r.json()
    if payload.get("truncated"):
        st.warning("A lista de arquivos retornada pelo GitHub foi truncada; indicadores podem estar incompletos.")
    return payload.get("tree", [])

@st.cache_data(ttl=900, show_spinner=False)
def load_catalog():
    raw_url = f"https://raw.githubusercontent.com/{OWNER}/{REPO}/{BRANCH}/07_metadados/catalogo_mestre.csv"
    try:
        response = requests.get(raw_url, timeout=20)
        if response.status_code == 404:
            return None
        response.raise_for_status()
        return pd.read_csv(StringIO(response.content.decode("utf-8-sig")), dtype=str).fillna("")
    except (requests.RequestException, ValueError, UnicodeDecodeError):
        return None

@st.cache_data(ttl=900, show_spinner=False)
def load_repo_csv(rel_path):
    raw_url = (
        f"https://raw.githubusercontent.com/"
        f"{OWNER}/{REPO}/{BRANCH}/{rel_path}"
    )

    try:
        response = requests.get(raw_url, timeout=20)

        if response.status_code == 404:
            return None

        response.raise_for_status()

        return pd.read_csv(
            StringIO(response.content.decode("utf-8-sig")),
            dtype=str
        ).fillna("")

    except Exception:
        return None

try:
    tree = load_tree()
except requests.RequestException as e:
    st.error("Não foi possível consultar o repositório pelo GitHub. Verifique a conexão e se o repositório está público.")
    st.caption(str(e))
    st.stop()

records = []
for item in tree:
    if item.get("type") != "blob":
        continue
    path = item.get("path", "")
    parts = path.split("/")
    directory = parts[0] if len(parts) > 1 else "raiz"
    filename = parts[-1]
    ext = filename.rsplit(".", 1)[-1].lower() if "." in filename else "sem extensão"
    stem = filename.rsplit(".", 1)[0]
    tokens = stem.split("_")
    kind = DOC_TYPES.get(tokens[1].upper(), "Não classificado") if len(tokens) >= 3 and tokens[0].upper() == "GO" else "Não classificado"
    year_match = re.search(r"(?:19|20)\d{2}", stem)
    year = int(year_match.group(0)) if year_match else None
    records.append({
        "caminho": path, "arquivo": filename, "diretorio": directory,
        "categoria": FOLDERS.get(directory, "Outros"), "tipo": kind,
        "extensao": ext, "ano": year,
        "tamanho_mb": round((item.get("size") or 0) / 1048576, 2),
        "url": f"{BASE}/blob/{BRANCH}/{quote(path, safe='/')}",
    })

df = pd.DataFrame(records)
if df.empty:
    st.info("Ainda não há arquivos para inventariar.")
    st.stop()

with st.sidebar:
    st.markdown("### Navegação")
    st.caption("Selecione uma seção para ir diretamente ao conteúdo.")
    menu_secoes = [
        ("Distribuição dos arquivos", "distribuicao-dos-arquivos"),
        ("Catálogo de arquivos", "catalogo-de-arquivos"),
        ("Catálogo geocientífico enriquecido", "catalogo-geocientifico-enriquecido"),
        ("Minerais e áreas estudadas", "minerais-e-areas-estudadas"),
        ("Métodos de mapeamento", "metodos-de-mapeamento-mencionados-nos-estudos"),
        ("Domínios geológicos", "dominios-geologicos-mencionados-nos-estudos"),
        ("Mapa interativo de Goiás", "mapa-interativo-de-goias"),
        ("Mapas geocientíficos SGB", "mapas-geocientificos-do-sgb-goias"),
        ("Polos minerais × infraestrutura", "polos-minerais-infraestrutura-energetica-e-logistica"),
        ("Cenários de oferta e demanda", "cenarios-de-oferta-e-demanda-energetica-para-novos-mapeamentos"),
    ]
    for titulo, ancora in menu_secoes:
        st.markdown(f"- [{titulo}](#{ancora})")
    st.divider()
    st.header("Filtros")
    categories = sorted(df["categoria"].unique().tolist())
    chosen_categories = st.multiselect("Área temática", categories, default=categories)
    extensions = sorted(df["extensao"].unique().tolist())
    chosen_extensions = st.multiselect("Formato", extensions, default=extensions)
    chosen_types = st.multiselect("Tipo de documento", sorted(df["tipo"].unique()), default=sorted(df["tipo"].unique()))
    search = st.text_input("Pesquisar arquivo ou caminho")
    st.link_button("Abrir repositório", BASE)
    st.caption("Atualização automática: cache de 15 minutos")

filtered = df[df["categoria"].isin(chosen_categories) & df["extensao"].isin(chosen_extensions) & df["tipo"].isin(chosen_types)].copy()
if search.strip():
    filtered = filtered[filtered["caminho"].str.contains(search.strip(), case=False, regex=False)]

k1, k2, k3, k4 = st.columns(4)
k1.metric("Arquivos catalogados", f"{len(filtered):,}".replace(",", "."))
k2.metric("Pastas temáticas com arquivos", int(filtered[filtered["diretorio"].isin(FOLDERS)]["diretorio"].nunique()))
k3.metric("Documentos PDF", int((filtered["extensao"] == "pdf").sum()))
k4.metric("Volume dos arquivos", f"{filtered['tamanho_mb'].sum():,.1f} MB".replace(",", "X").replace(".", ",").replace("X", "."))

st.subheader("Distribuição dos arquivos")
c1, c2 = st.columns(2)
with c1:
    counts = filtered.groupby("categoria", as_index=False).size().rename(columns={"size": "arquivos"}).sort_values("arquivos", ascending=True)
    if not counts.empty:
        st.plotly_chart(px.bar(counts, x="arquivos", y="categoria", orientation="h", title="Arquivos por área temática"), use_container_width=True)
with c2:
    count_types = filtered.groupby("tipo", as_index=False).size().rename(columns={"size": "arquivos"})
    if not count_types.empty:
        st.plotly_chart(px.pie(count_types, names="tipo", values="arquivos", hole=0.5, title="Tipos de documento"), use_container_width=True)

with st.expander("Distribuição temporal", expanded=True):
    yearly = filtered.dropna(subset=["ano"]).groupby("ano", as_index=False).size().rename(columns={"size": "arquivos"})
    if yearly.empty:
        st.info("Não foram encontrados anos nos nomes padronizados dos arquivos.")
    else:
        yearly["ano"] = yearly["ano"].astype(int).astype(str)
        st.plotly_chart(px.bar(yearly, x="ano", y="arquivos", title="Arquivos por ano identificado no nome"), use_container_width=True)
        st.caption("Ano extraído do nome do arquivo, não validado contra o conteúdo do documento.")

st.subheader("Catálogo de arquivos")
st.dataframe(filtered[["arquivo", "categoria", "tipo", "ano", "extensao", "tamanho_mb", "caminho", "url"]], hide_index=True, use_container_width=True,
             column_config={"url": st.column_config.LinkColumn("Abrir arquivo", display_text="Ver no GitHub")})
st.download_button("Baixar inventário filtrado (CSV)", filtered.to_csv(index=False).encode("utf-8-sig"), "inventario_geogoias.csv", "text/csv")

st.subheader("Catálogo geocientífico enriquecido")
catalog_principal = load_catalog()
catalog_locais = load_repo_csv("07_metadados/catalogo_extraido_pdfs_locais.csv")
fontes_catalogo = []
if catalog_principal is not None:
    catalog_principal.columns = catalog_principal.columns.str.strip()
    catalog_principal["origem_catalogo"] = "Catálogo mestre (GitHub)"
    fontes_catalogo.append(catalog_principal)
if catalog_locais is not None:
    catalog_locais.columns = catalog_locais.columns.str.strip()
    catalog_locais["origem_catalogo"] = "Folhas de rosto de PDFs anexados (não hospedados)"
    fontes_catalogo.append(catalog_locais)

if not fontes_catalogo:
    st.warning("Nenhum catálogo disponível em 07_metadados.")
    catalog = None
else:
    catalog_completo = pd.concat(fontes_catalogo, ignore_index=True).fillna("")
    catalog_completo = catalog_completo.drop_duplicates(subset=["caminho"], keep="first")
    n_duplicados = int(catalog_completo["status_validacao"].str.contains("Duplicado", case=False, na=False).sum())
    c_a, c_b, c_c = st.columns(3)
    c_a.metric("Registros catalogados", len(catalog_completo))
    c_b.metric("Metadados de folhas de rosto", len(catalog_locais) if catalog_locais is not None else 0)
    c_c.metric("Duplicatas sinalizadas", n_duplicados)
    st.caption(
        "Os dados extraídos dos PDFs anexados à conversa foram conferidos nas folhas "
        "de rosto. Esses arquivos ainda NÃO constam do repositório remoto; por isso "
        "não foram gerados links fictícios. Títulos, autores, instituições e "
        "orientadores têm proveniência documental; demais campos não confirmados "
        "permanecem vazios. Menções em textos não equivalem a recursos minerais."
    )
    st.dataframe(
        catalog_completo, hide_index=True, use_container_width=True,
        column_config={"url_arquivo": st.column_config.LinkColumn("Documento no GitHub")}
    )
    st.download_button(
        "Baixar catálogo enriquecido consolidado (CSV)",
        catalog_completo.to_csv(index=False).encode("utf-8-sig"),
        "geogoias_catalogo_enriquecido_consolidado.csv", "text/csv",
        key="baixar_catalogo_consolidado",
    )
    # Leitura sob demanda dos PDFs publicados: candidatos não validados.
    try:
        from extracao_catalogo import mostrar_preextracao_catalogo
        mostrar_preextracao_catalogo(tree)
    except Exception as erro_catalogo:
        st.warning("Não foi possível abrir a extração de metadados dos PDFs.")
        st.caption(str(erro_catalogo))

    # Excluir arquivos duplicados das contagens por substância e município.
    catalog = catalog_completo[
        ~catalog_completo["status_validacao"].str.contains("Duplicado", case=False, na=False)
    ].copy()

    st.subheader("Minerais e áreas estudadas")
    st.caption("Os gráficos usam apenas campos preenchidos no catálogo. Menções extraídas automaticamente devem ser validadas antes de inclusão.")

    def contagem_multivalor(coluna):
        if coluna not in catalog.columns:
            return pd.DataFrame(columns=["item", "documentos"])
        series = catalog[coluna].fillna("").astype(str).str.split(";").explode().str.strip()
        series = series[series.ne("") & ~series.str.lower().isin(["não informado", "nao informado", "pendente", "nd"])]
        if series.empty:
            return pd.DataFrame(columns=["item", "documentos"])
        return series.value_counts().rename_axis("item").reset_index(name="documentos")

    col1, col2 = st.columns(2)
    with col1:
        minerais = contagem_multivalor("substancia")
        if minerais.empty:
            st.info("Sem minerais identificados no catálogo: preencha a coluna `substancia` após consultar os PDFs.")
        else:
            st.plotly_chart(px.bar(minerais, x="item", y="documentos", title="Documentos por mineral", labels={"item":"Mineral"}), use_container_width=True)
    with col2:
        areas = contagem_multivalor("municipio")
        if areas.empty:
            st.info("Sem áreas estudadas no catálogo: preencha a coluna `municipio` após consultar os PDFs.")
        else:
            st.plotly_chart(px.bar(areas, x="item", y="documentos", title="Documentos por município", labels={"item":"Município"}), use_container_width=True)

    if {"latitude", "longitude"}.issubset(catalog.columns):
        locations = catalog.copy()
        locations["latitude"] = pd.to_numeric(locations["latitude"], errors="coerce")
        locations["longitude"] = pd.to_numeric(locations["longitude"], errors="coerce")
        locations = locations.dropna(subset=["latitude", "longitude"])
        locations = locations[locations["latitude"].between(-90, 90) & locations["longitude"].between(-180, 180)]
        if not locations.empty:
            st.subheader("Localizações documentadas")
            st.map(locations.rename(columns={"latitude": "lat", "longitude": "lon"})[["lat", "lon"]])
            st.caption("Somente coordenadas presentes no catálogo; não foram estimadas localizações.")


# ===============================================================
# Extração automática: menções verificáveis nos documentos PDF
# ===============================================================
import fitz  # PyMuPDF

# Vocabulários iniciais editáveis. Novos termos podem ser incluídos.
MINERAIS = {
    "Nióbio": [r"\bnióbio\b", r"\bniobio\b"],
    "Fosfato": [r"\bfosfat(?:o|os|ada|adas|ado|ados)\b", r"\bapatita\b"],
    "Terras raras": [r"\bterras? raras?\b", r"\belementos? de terras? raras?\b", r"\bETR\b", r"\bREE\b"],
    "Níquel": [r"\bníquel\b", r"\bniquel\b"],
    "Ouro": [r"\bouros?\b", r"\baurífer[oa]s?\b", r"\baurifer[oa]s?\b"],
    "Vermiculita": [r"\bvermiculitas?\b"],
    "Cobre": [r"\bcobres?\b", r"\bcuprífer[oa]s?\b"],
    "Cobalto": [r"\bcobaltos?\b"],
    "Estanho": [r"\bestanhos?\b"],
    "Lítio": [r"\blítio\b", r"\blitio\b"],
    "Grafita": [r"\bgrafitas?\b", r"\bgrafites?\b"],
}
MUNICIPIOS = {
    "Mara Rosa": [r"\bmara rosa\b"],
    "Crixás": [r"\bcrixás\b", r"\bcrixas\b"],
    "Catalão": [r"\bcatalão\b", r"\bcatalao\b"],
    "Ouvidor": [r"\bouvidor\b"],
    "Niquelândia": [r"\bniquelândia\b", r"\bniquelandia\b"],
    "Barro Alto": [r"\bbarro alto\b"],
    "Minaçu": [r"\bminaçu\b", r"\bminacu\b"],
    "Pilar de Goiás": [r"\bpilar de goiás\b", r"\bpilar de goias\b"],
    "Alto Horizonte": [r"\balto horizonte\b"],
    "Alto Paraíso de Goiás": [r"\balto paraíso de goiás\b", r"\balto paraiso de goias\b"],
    "Formosa": [r"\bformosa\b"],
    "Goiânia": [r"\bgoiânia\b", r"\bgoiania\b"],
    "Orizona": [r"\borizona\b"],
    "Nova Crixás": [r"\bnova crixás\b", r"\bnova crixas\b"],
    "Faina": [r"\bfaina\b"],
    "Guarinos": [r"\bguarinos\b"],
    "Bom Jardim de Goiás": [r"\bbom jardim de goiás\b", r"\bbom jardim de goias\b"],
}
UNIDADES = {
    "Faixa Brasília": [r"\bfaixa brasília\b", r"\bfaixa brasilia\b"],
    "Arco Magmático de Goiás": [r"\barco magmático de goiás\b", r"\barco magmatico de goias\b"],
    "Maciço de Goiás": [r"\bmaciço de goiás\b", r"\bmacico de goias\b"],
    "Complexo de Niquelândia": [r"\bcomplexo de niquelândia\b", r"\bcomplexo de niquelandia\b"],
    "Complexo de Barro Alto": [r"\bcomplexo de barro alto\b"],
    "Bacia do Paraná": [r"\bbacia do paraná\b", r"\bbacia do parana\b"],
}

# Nomes geotectônicos/regionais buscados nos documentos.
# A lista é um VOCABULÁRIO DE BUSCA, não uma lista de domínios comprovadamente
# estudados: a confirmação depende da leitura do contexto e da área-objeto.
DOMINIOS_GEOLOGICOS = {
    "Faixa Brasília": [r"\bfaixa brasília\b", r"\bfaixa brasilia\b", r"\bbrasília fold belt\b", r"\bbrasilia fold belt\b"],
    "Arco Magmático de Goiás": [r"\barco magmático de goiás\b", r"\barco magmatico de goias\b", r"\bgoiás magmatic arc\b", r"\bgoias magmatic arc\b"],
    "Maciço de Goiás": [r"\bmaciço de goiás\b", r"\bmacico de goias\b", r"\bgoiás massif\b", r"\bgoias massif\b"],
    "Cráton São Francisco": [r"\bcráton (?:do |de )?são francisco\b", r"\bcraton (?:do |de )?sao francisco\b", r"\bsão francisco craton\b", r"\bsao francisco craton\b"],
    "Bacia do Paraná": [r"\bbacia do paraná\b", r"\bbacia do parana\b", r"\bparaná basin\b", r"\bparana basin\b"],
    "Bacia do Parnaíba": [r"\bbacia do parnaíba\b", r"\bbacia do parnaiba\b", r"\bparnaíba basin\b", r"\bparnaiba basin\b"],
    "Bacia Sanfranciscana": [r"\bbacia sanfranciscana\b", r"\bsanfranciscana basin\b"],
    "Arco Magmático de Arenópolis": [r"\barco magmático de arenópolis\b", r"\barco magmatico de arenopolis\b", r"\barenópolis magmatic arc\b", r"\barenopolis magmatic arc\b"],
    "Arco Magmático de Mara Rosa": [r"\barco magmático de mara rosa\b", r"\barco magmatico de mara rosa\b", r"\bmara rosa magmatic arc\b"],
    "Complexo de Niquelândia": [r"\bcomplexo de niquelândia\b", r"\bcomplexo de niquelandia\b", r"\bniquelândia complex\b", r"\bniquelandia complex\b"],
    "Complexo de Barro Alto": [r"\bcomplexo de barro alto\b", r"\bbarro alto complex\b"],
    "Complexo de Cana Brava": [r"\bcomplexo de cana brava\b", r"\bcana brava complex\b"],
}

# Padrões identificam MENÇÕES nos PDFs, sem inferir uso metodológico.
# Evitar siglas curtas isoladas (p.ex. GPR ou EM), que geram falsos positivos.
METODOS_MAPEAMENTO = {
    "Gravimetria": [r"\bgravimetria\b", r"\bgravimétric[oa]s?\b", r"\bgravimetric[oa]s?\b", r"\bgravity survey\b", r"\bgravity anomalies\b"],
    "Magnetometria": [r"\bmagnetometria\b", r"\bmagnetométric[oa]s?\b", r"\bmagnetometric\b", r"\baeromagnetometria\b", r"\baeromagnétic[oa]s?\b", r"\baeromagnetic\b"],
    "Gamaespectrometria": [r"\bgama[\s-]?espectrometria\b", r"\bgama[\s-]?espectrométric[oa]s?\b", r"\bgamma[\s-]?ray spectrometr(?:y|ic)\b", r"\bradiometria\b", r"\baerogamaespectrometria\b"],
    "Sísmica": [r"\bsísmica de reflexão\b", r"\bsísmica de refração\b", r"\bseismic reflection\b", r"\bseismic refraction\b", r"\blevantamento sísmico\b", r"\bseismic survey\b"],
    "Eletrorresistividade": [r"\beletrorresistividade\b", r"\beletrorresistivimetria\b", r"\belectrical resistivity\b", r"\btomografia elétrica\b", r"\belectrical resistivity tomography\b"],
    "Eletromagnetometria": [r"\beletromagnetometria\b", r"\beletromagnétic[oa]s?\b", r"\belectromagnetic survey\b", r"\btime[\s-]domain electromagnetic\b", r"\bmagnetotelúric[oa]s?\b", r"\bmagnetotelluric\b"],
    "GPR (georradar)": [r"\bgeorradar\b", r"\bground[\s-]penetrating radar\b", r"\bradar de penetração no solo\b"],
    "Sensoriamento remoto": [r"\bsensoriamento remoto\b", r"\bremote sensing\b", r"\bimagens? de satélite\b", r"\bsatellite imagery\b", r"\bimageamento hiperespectral\b"],
    "Fotogrametria": [r"\bfotogrametria\b", r"\bphotogrammetry\b", r"\baerofotogrametria\b"],
    "Cartografia geológica": [r"\bmapeamento geológico\b", r"\bcartografia geológica\b", r"\bgeological mapping\b", r"\blevantamento geológico\b"],
    "Geoquímica": [r"\bprospecção geoquímica\b", r"\bmapeamento geoquímico\b", r"\blevantamento geoquímico\b", r"\bgeochemical survey\b", r"\bgeoquímica de solos\b", r"\bgeoquímica de sedimentos\b"],
    "Sondagem / perfuração": [r"\bsondagem(?:s)? rotativa(?:s)?\b", r"\bsondagem(?:s)? diamantada(?:s)?\b", r"\bdiamond drilling\b", r"\bdrill(?:ing)? core\b"],
    "Geocronologia": [r"\bgeocronologia\b", r"\bgeochronology\b", r"\bdatação u[\s-]?pb\b", r"\bu[\s-]?pb dating\b", r"\bar[\s-]?ar dating\b"],
}

@st.cache_data(ttl=86400, show_spinner=False)
def extrair_pdf(caminho, sha, limite_paginas=500):
    """Retorna menções textuais. SHA invalida cache quando PDF muda no GitHub."""
    url = f"https://raw.githubusercontent.com/{OWNER}/{REPO}/{BRANCH}/{quote(caminho, safe='/')}"
    resp = requests.get(url, timeout=90, headers={"User-Agent": "GeoGoiasDashboard"})
    resp.raise_for_status()
    if len(resp.content) > 25 * 1024 * 1024:
        raise ValueError("PDF acima do limite de 25 MB desta versão")
    rows = []
    with fitz.open(stream=resp.content, filetype="pdf") as documento:
        total = len(documento)
        paginas_texto = 0
        for ipagina in range(min(total, limite_paginas)):
            texto = re.sub(r"\s+", " ", documento[ipagina].get_text("text")).strip()
            if not texto:
                continue
            paginas_texto += 1
            for classe, vocabulario in [("Mineral", MINERAIS), ("Município (menção)", MUNICIPIOS), ("Unidade geológica", UNIDADES), ("Domínio geológico (menção)", DOMINIOS_GEOLOGICOS), ("Método de mapeamento (menção)", METODOS_MAPEAMENTO)]:
                for termo, padroes in vocabulario.items():
                    ocorrencias = []
                    for padrao in padroes:
                        ocorrencias.extend(re.finditer(padrao, texto, flags=re.IGNORECASE))
                    ocorrencias = sorted(ocorrencias, key=lambda m: m.start())
                    if ocorrencias:
                        m = ocorrencias[0]
                        trecho = texto[max(0,m.start()-100):min(len(texto),m.end()+130)].strip()
                        rows.append({"caminho": caminho, "classe": classe, "termo": termo,
                                     "pagina_pdf": ipagina + 1, "mencoes_pagina": len(ocorrencias),
                                     "trecho": trecho, "status": "Menção automática — validar"})
    return rows, paginas_texto, total

st.subheader("Extração automática de conteúdo dos PDFs")
st.caption("Busca textual automática em PDFs do GitHub, com páginas e trechos de evidência. Menções não são comprovação de depósito, nem necessariamente área-objeto do estudo.")
colauto, colmax = st.columns([2,1])
with colauto:
    auto_extracao = st.toggle("Analisar PDFs automaticamente", value=True, help="Na primeira execução o aplicativo precisa baixar e ler os PDFs. Resultados de arquivos inalterados são mantidos em cache por 24 horas.")
with colmax:
    limite_pdfs = st.number_input("Máximo de PDFs por execução", min_value=1, max_value=100, value=15, step=1)

arquivos_pdf = [e for e in tree if e.get("type") == "blob" and e.get("path", "").lower().endswith(".pdf") and (e.get("size") or 0) <= 25 * 1024 * 1024]
arquivos_pdf = sorted(arquivos_pdf, key=lambda e: e["path"])
if auto_extracao:
    alvos = arquivos_pdf[:int(limite_pdfs)]
    candidatas, falhas, sem_texto = [], [], []
    barra = st.progress(0, text="Analisando PDFs do repositório...")
    for n, e in enumerate(alvos, start=1):
        try:
            rows, paginas_com_texto, total_paginas = extrair_pdf(e["path"], e.get("sha", ""))
            candidatas.extend(rows)
            if paginas_com_texto == 0:
                sem_texto.append(e["path"])
        except Exception as exc:
            falhas.append((e["path"], str(exc)[:150]))
        barra.progress(n / max(1,len(alvos)), text=f"PDFs analisados: {n}/{len(alvos)}")
    barra.empty()
    st.metric("PDFs analisados automaticamente", len(alvos) - len(falhas))
    if len(arquivos_pdf) > len(alvos):
        st.info(f"Foram analisados os primeiros {len(alvos)} de {len(arquivos_pdf)} PDFs. Aumente o limite para cobrir mais arquivos.")
    if sem_texto:
        st.warning(f"{len(sem_texto)} PDFs não apresentaram texto extraível. Podem exigir OCR; não foram inferidos resultados.")
    if falhas:
        st.warning(f"{len(falhas)} PDFs não puderam ser analisados.")
        with st.expander("Ver arquivos com erro"):
            st.dataframe(pd.DataFrame(falhas, columns=["Arquivo", "Motivo"]), hide_index=True)
    if candidatas:
        df_candidatos = pd.DataFrame(candidatas)
        st.success(f"{len(df_candidatos)} combinações de termo e página encontradas, pendentes de validação.")
        c_m, c_a = st.columns(2)
        with c_m:
            dm = df_candidatos[df_candidatos["classe"] == "Mineral"].drop_duplicates(["caminho", "termo"])
            if not dm.empty:
                cont = dm.groupby("termo").size().reset_index(name="documentos_com_mencao")
                st.plotly_chart(px.bar(cont, x="termo", y="documentos_com_mencao", title="Minerais mencionados nos PDFs (não validados)"), use_container_width=True)
        with c_a:
            da = df_candidatos[df_candidatos["classe"] == "Município (menção)"].drop_duplicates(["caminho", "termo"])
            if not da.empty:
                cont = da.groupby("termo").size().reset_index(name="documentos_com_mencao")
                st.plotly_chart(px.bar(cont, x="termo", y="documentos_com_mencao", title="Municípios mencionados nos PDFs (não validados)"), use_container_width=True)
        st.divider()
        st.subheader("Métodos de mapeamento mencionados nos estudos")
        st.caption(
            "Busca textual de métodos geofísicos, geológicos, geoquímicos e de "
            "sensoriamento remoto. Uma menção não prova aplicação do método no "
            "estudo: pode ocorrer em revisão bibliográfica, legendas ou referências. "
            "Confira página e trecho antes de classificar como método utilizado."
        )
        metodos = df_candidatos[df_candidatos["classe"] == "Método de mapeamento (menção)"].copy()
        if metodos.empty:
            st.info("Nenhuma menção dos métodos cadastrados foi encontrada nos PDFs analisados.")
        else:
            documentos_metodos = metodos.drop_duplicates(["caminho", "termo"])
            contagem_metodos = (
                documentos_metodos.groupby("termo", as_index=False)
                .agg(documentos_com_mencao=("caminho", "nunique"))
                .sort_values("documentos_com_mencao", ascending=False)
            )
            cm1, cm2 = st.columns(2)
            cm1.metric("Métodos mencionados", documentos_metodos["termo"].nunique())
            cm2.metric("Estudos com menções", documentos_metodos["caminho"].nunique())
            st.plotly_chart(
                px.bar(
                    contagem_metodos, x="termo", y="documentos_com_mencao",
                    title="Documentos que mencionam cada método",
                    labels={"termo": "Método", "documentos_com_mencao": "Documentos"},
                ), use_container_width=True
            )
            filtro_metodos = st.multiselect(
                "Filtrar métodos de mapeamento",
                sorted(metodos["termo"].unique()),
                default=sorted(metodos["termo"].unique()),
                key="metodos_sgb_filtro"
            )
            vis_metodos = metodos[metodos["termo"].isin(filtro_metodos)]
            st.dataframe(
                vis_metodos[["termo", "caminho", "pagina_pdf", "mencoes_pagina", "trecho", "status"]],
                hide_index=True, use_container_width=True
            )
            st.download_button(
                "Baixar métodos identificados e evidências (CSV)",
                data=vis_metodos.to_csv(index=False).encode("utf-8-sig"),
                file_name="geogoias_metodos_mapeamento_mencoes.csv",
                mime="text/csv",
                key="download_metodos_sgb"
            )
            st.caption(
                "As páginas são páginas físicas do PDF. O relatório é atualizado "
                "a partir dos arquivos analisados e não modifica automaticamente "
                "o catálogo-mestre do GitHub."
            )
        st.divider()
        st.subheader("Domínios geológicos mencionados nos estudos")
        st.caption(
            "Identificação automática de nomes de domínios, faixas, arcos, "
            "bacias e complexos geológicos nos PDFs. Resultados representam "
            "menções textuais, NÃO confirmação de que o domínio foi objeto "
            "de estudo nem sua delimitação espacial. Verifique o contexto."
        )
        dominios = df_candidatos[
            df_candidatos["classe"] == "Domínio geológico (menção)"
        ].copy()
        if dominios.empty:
            st.info(
                "Nenhum domínio do vocabulário inicial foi mencionado nos PDFs "
                "analisados. Amplie o vocabulário ou o conjunto de documentos."
            )
        else:
            d_distintos = dominios.drop_duplicates(["caminho", "termo"])
            ranking_dominios = (
                d_distintos.groupby("termo", as_index=False)
                .agg(documentos_com_mencao=("caminho", "nunique"))
                .sort_values("documentos_com_mencao", ascending=False)
            )
            d1, d2 = st.columns(2)
            d1.metric("Domínios mencionados", d_distintos["termo"].nunique())
            d2.metric("Documentos com menções", d_distintos["caminho"].nunique())
            st.plotly_chart(
                px.bar(
                    ranking_dominios,
                    x="termo", y="documentos_com_mencao",
                    title="Domínios geológicos mencionados por documento",
                    labels={
                        "termo": "Domínio / unidade regional",
                        "documentos_com_mencao": "Documentos com menção"
                    },
                ),
                use_container_width=True,
            )
            dominio_selecionado = st.multiselect(
                "Filtrar domínios geológicos",
                sorted(dominios["termo"].unique()),
                default=sorted(dominios["termo"].unique()),
                key="geogoias_filtro_dominios"
            )
            evidencias_dominios = dominios[
                dominios["termo"].isin(dominio_selecionado)
            ]
            st.dataframe(
                evidencias_dominios[
                    ["termo", "caminho", "pagina_pdf",
                     "mencoes_pagina", "trecho", "status"]
                ],
                hide_index=True,
                use_container_width=True,
            )
            st.download_button(
                "Baixar domínios e evidências (CSV)",
                evidencias_dominios.to_csv(index=False).encode("utf-8-sig"),
                file_name="geogoias_dominios_geologicos_mencoes.csv",
                mime="text/csv",
                key="download_dominios_geologicos",
            )
            st.caption(
                "Página física do PDF; contagens podem incluir cópias de um "
                "mesmo estudo armazenadas em caminhos diferentes. Classificação "
                "de domínio estudado depende de validação documental."
            )
        filtro_classe = st.multiselect("Filtrar evidências", sorted(df_candidatos["classe"].unique()), default=sorted(df_candidatos["classe"].unique()))
        st.dataframe(df_candidatos[df_candidatos["classe"].isin(filtro_classe)], hide_index=True, use_container_width=True)
        st.download_button("Baixar candidatos e evidências (CSV)", data=df_candidatos.to_csv(index=False).encode("utf-8-sig"), file_name="candidatos_geogoias.csv", mime="text/csv")
        st.caption("A coluna pagina_pdf é a página física do arquivo PDF; pode diferir da numeração impressa. O aplicativo não altera automaticamente o catalogo_mestre.csv no GitHub.")
    else:
        st.info("Nenhuma menção reconhecida. Verifique se os documentos contêm texto selecionável ou amplie os vocabulários de busca.")
else:
    st.info("Ative a extração para analisar os documentos. O inventário e o catálogo continuam disponíveis acima.")




# ==========================================
# MAPA INTERATIVO GEOGOIAS
# ==========================================

st.subheader("Mapa interativo de Goiás")

areas_df = load_repo_csv(
    "07_metadados/areas_estudadas.csv"
)

ocorr_df = load_repo_csv(
    "07_metadados/ocorrencias_minerais.csv"
)

if areas_df is None and ocorr_df is None:
    st.info(
        "Adicione os arquivos areas_estudadas.csv e "
        "ocorrencias_minerais.csv na pasta 07_metadados."
    )

else:
    fig_mapa = go.Figure()

    if areas_df is not None and not areas_df.empty:
        areas_df["latitude"] = pd.to_numeric(
            areas_df["latitude"], errors="coerce"
        )
        areas_df["longitude"] = pd.to_numeric(
            areas_df["longitude"], errors="coerce"
        )
        areas_df["n_estudos"] = pd.to_numeric(
            areas_df["n_estudos"], errors="coerce"
        )

        areas_validas = areas_df.dropna(
            subset=["latitude", "longitude", "n_estudos"]
        )

        if not areas_validas.empty:
            fig_mapa.add_trace(
                    go.Scattermap(
                    lat=areas_validas["latitude"],
                    lon=areas_validas["longitude"],
                    mode="markers",
                    name="Áreas estudadas",
                    marker=dict(
                        size=areas_validas["n_estudos"].clip(
                            lower=1, upper=20
                        ) * 2 + 8,
                        color="#176A9D",
                        opacity=0.75,
                    ),
                    text=areas_validas["municipio"],
                    customdata=areas_validas[["n_estudos"]].values,
                    hovertemplate=(
                        "<b>%{text}</b><br>"
                        "Estudos cadastrados: %{customdata[0]}"
                        "<extra></extra>"
                    ),
                )
            )

    if ocorr_df is not None and not ocorr_df.empty:
        ocorr_df["latitude"] = pd.to_numeric(
            ocorr_df["latitude"], errors="coerce"
        )
        ocorr_df["longitude"] = pd.to_numeric(
            ocorr_df["longitude"], errors="coerce"
        )

        ocorr_validas = ocorr_df.dropna(
            subset=["latitude", "longitude"]
        )

        for mineral in ocorr_validas["substancia"].unique():
            if not str(mineral).strip():
                continue

            dados = ocorr_validas[
                ocorr_validas["substancia"] == mineral
            ]

            fig_mapa.add_trace(
                go.Scattermap(
                    lat=dados["latitude"],
                    lon=dados["longitude"],
                    mode="markers",
                    name=str(mineral),
                    marker=dict(size=11, opacity=0.85),
                    text=dados["municipio"],
                    hovertemplate=(
                        "<b>%{text}</b><br>"
                        f"Mineral: {mineral}<extra></extra>"
                    ),
                )
            )

    fig_mapa.update_layout(
    map=dict(
        style="open-street-map",
        center=dict(lat=-15.8, lon=-49.3),
        zoom=5.5,
        ),
        height=600,
        margin=dict(l=0, r=0, t=10, b=0),
        legend=dict(orientation="h"),
    )

    if fig_mapa.data:
        st.plotly_chart(
            fig_mapa,
            use_container_width=True
        )
    else:
        st.warning(
            "Os arquivos foram encontrados, mas ainda não "
            "contêm registros geográficos suficientes."
        )

    st.caption(
        "Pontos exibidos conforme coordenadas cadastradas. "
        "Coordenadas municipais aproximadas não representam "
        "a localização exata de depósitos minerais."
    )

# Seções de mapas e cenários — posicionadas após a análise geocientífica.
st.divider()
# Mapa vetorial SGB: exibido antes das análises pesadas de PDFs.
st.divider()
try:
    from mapa_geologico import mostrar_mapa_geologico
    mostrar_mapa_geologico()
except Exception as erro_mapa_sgb:
    st.error("A seção de mapas SGB não pôde ser carregada.")
    st.exception(erro_mapa_sgb)

# Mapa integrado dos polos minerais e da infraestrutura energética/logística.
st.divider()
try:
    from mapa_infraestrutura import mostrar_mapa_infraestrutura
    mostrar_mapa_infraestrutura()
except Exception as erro_infra:
    st.warning("O mapa de infraestrutura não pôde ser carregado nesta execução.")
    st.caption(str(erro_infra))

# Simulador energético: parâmetros transparentes, sem tratar menções como valores observados.
st.divider()
try:
    from cenarios_energia import mostrar_cenarios_energia
    mostrar_cenarios_energia(tree)
except Exception as erro_cenarios:
    st.error("Não foi possível carregar os cenários de energia.")
    st.exception(erro_cenarios)

st.divider()
st.caption("GeoGoiás · Registros de documentos não equivalem a depósitos, reservas, cobertura territorial ou produção mineral.")
