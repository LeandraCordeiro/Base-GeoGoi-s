"""Pré-extração conservadora de metadados da capa dos PDFs do repositório."""
from io import BytesIO
from urllib.parse import quote
import re

import fitz
import pandas as pd
import requests
import streamlit as st

MAX_BYTES = 25 * 1024 * 1024
BASE_RAW = "https://raw.githubusercontent.com/LeandraCordeiro/Base-GeoGoi-s/main/"

@st.cache_data(ttl=86400, max_entries=150, show_spinner=False)
def ler_folha_rosto(caminho, sha):
    resposta = requests.get(BASE_RAW + quote(caminho, safe="/"), timeout=75)
    resposta.raise_for_status()
    if len(resposta.content) > MAX_BYTES:
        raise ValueError("Arquivo acima de 25 MiB: leitura automática não realizada")
    with fitz.open(stream=resposta.content, filetype="pdf") as pdf:
        primeiras = [pdf[i].get_text("text") for i in range(min(3, len(pdf)))]
        metadados = dict(pdf.metadata or {})
        paginas = len(pdf)
    texto = "\n".join(primeiras)
    linhas = [re.sub(r"\\s+", " ", l).strip() for l in texto.splitlines()]
    linhas = [l for l in linhas if l]
    instituição = ""
    padroes_inst = [
        (r"universidade de bras[ií]lia", "Universidade de Brasília"),
        (r"universidade federal de goi[aá]s", "Universidade Federal de Goiás"),
        (r"universidade federal de s[aã]o carlos", "Universidade Federal de São Carlos"),
        (r"universidade federal do rio grande do norte", "Universidade Federal do Rio Grande do Norte"),
        (r"universidade estadual de goi[aá]s", "Universidade Estadual de Goiás"),
        (r"universidade federal de uberl[aâ]ndia", "Universidade Federal de Uberlândia"),
    ]
    for padrao, nome in padroes_inst:
        if re.search(padrao, texto, re.I):
            instituição = nome
            break
    titulo_pdf = str(metadados.get("title") or "").strip()
    # Título interno do PDF é apenas um candidato: pode ser nome de scanner/editor.
    if not 12 <= len(titulo_pdf) <= 240 or re.search(
        r"^(microsoft|adobe|untitled|documento|scanner|scan|word|pdf)", titulo_pdf, re.I
    ):
        titulo_pdf = ""
    tipo = "Dissertação" if re.search(r"disserta[cç][aã]o de mestrado|disserta[cç][aã]o apresentada", texto, re.I) else (
        "Tese" if re.search(r"tese de doutorado|tese apresentada", texto, re.I) else "")
    orientadores = re.findall(
        r"(?:orientador(?:a)?|orienta[cç][aã]o)\\s*:\\s*([^\\n]{5,100})",
        texto, flags=re.I,
    )
    orientador = re.sub(r"^(?:prof(?:a)?\\.?|dr(?:a)?\\.?)\\s*", "", orientadores[0], flags=re.I).strip() if orientadores else ""
    return {
        "caminho": caminho, "titulo_pdf_metadados_candidato": titulo_pdf,
        "instituicao_detectada": instituição, "tipo_detectado": tipo,
        "orientador_candidato": orientador, "paginas": paginas,
        "texto_inicial_para_conferencia": " | ".join(linhas[:30])[:1900],
        "status": "Pré-extração automática: conferir folha de rosto",
        "url_arquivo": "https://github.com/LeandraCordeiro/Base-GeoGoi-s/blob/main/" + quote(caminho, safe="/"),
    }

def mostrar_preextracao_catalogo(arvore):
    with st.expander("Extrair metadados dos PDFs existentes no GitHub", expanded=False):
        st.caption(
            "Lê até três páginas iniciais de PDFs selecionados. Resultados são candidatos "
            "para conferência, não substituem registros verificados. Não publica "
            "alterações no catálogo mestre."
        )
        pdfs = sorted(
            (e for e in arvore if e.get("type") == "blob"
             and e.get("path", "").lower().endswith(".pdf")
             and (e.get("size") or 0) <= MAX_BYTES),
            key=lambda e: e["path"]
        )
        if not pdfs:
            st.info("Nenhum PDF elegível encontrado no repositório.")
            return
        n = st.slider("Número de PDFs para analisar por lote", 1, min(30, len(pdfs)),
                      min(10, len(pdfs)), key="catalogo_preextracao_n")
        inicio = st.number_input("Começar no documento (ordem alfabética)", min_value=1,
                         max_value=max(1, len(pdfs)), value=1, step=1,
                         key="catalogo_preextracao_inicio")
        lote = pdfs[int(inicio)-1:int(inicio)-1+n]
        st.caption(f"Total de PDFs elegíveis: {len(pdfs)}. Lote: {len(lote)}.")
        if st.button("Ler capas e gerar metadados candidatos", key="catalogo_preextracao_botao"):
            resultados, erros = [], []
            progresso = st.progress(0)
            for i, e in enumerate(lote):
                try:
                    resultados.append(ler_folha_rosto(e["path"], e.get("sha", "")))
                except (requests.RequestException, ValueError, RuntimeError) as exc:
                    erros.append({"caminho": e["path"], "erro": str(exc)[:200]})
                progresso.progress((i + 1) / len(lote))
            progresso.empty()
            st.session_state["catalogo_preextracao_resultado"] = resultados
            st.session_state["catalogo_preextracao_erros"] = erros
        resultados = st.session_state.get("catalogo_preextracao_resultado")
        if resultados is not None:
            if resultados:
                dados = pd.DataFrame(resultados)
                st.dataframe(dados, hide_index=True, use_container_width=True)
                st.download_button("Baixar metadados candidatos (CSV)",
                    dados.to_csv(index=False).encode("utf-8-sig"),
                    "geogoias_metadados_candidatos.csv", "text/csv",
                    key="catalogo_preextracao_csv")
            else:
                st.info("O lote não produziu candidatos.")
            erros = st.session_state.get("catalogo_preextracao_erros", [])
            if erros:
                st.warning(f"{len(erros)} arquivo(s) não puderam ser analisados.")
                st.dataframe(erros, hide_index=True)
