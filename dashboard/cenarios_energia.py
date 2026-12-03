"""Cenários exploratórios: valores ilustrativos, não previsão oficial de Goiás."""
import re
from urllib.parse import quote
import requests
import fitz
import pandas as pd
import plotly.graph_objects as go
import streamlit as st

TERMOS = {
 "Demanda energética":[r"\bconsumo de energia\b",r"\bdemanda energ[eé]tica\b",r"\benergy demand\b"],
 "Oferta energética":[r"\boferta de energia\b",r"\bgera[cç][aã]o de energia\b",r"\benergy supply\b"],
 "Infraestrutura":[r"\bsubesta[cç][aã]o\b",r"\blinhas? de transmiss[aã]o\b",r"\bpower grid\b"],
 "Levantamentos":[r"\blevantamentos? aerogeof[ií]sicos?\b",r"\bgeophysical survey\b",r"\bcampanhas? de mapeamento\b"],
}

@st.cache_data(ttl=86400, show_spinner=False, max_entries=25)
def buscar_no_pdf(caminho, sha):
    url="https://raw.githubusercontent.com/LeandraCordeiro/Base-GeoGoi-s/main/"+quote(caminho,safe="/")
    r=requests.get(url,timeout=70); r.raise_for_status()
    if len(r.content)>25*1024*1024: raise ValueError("PDF acima de 25 MiB")
    evidencias=[]
    with fitz.open(stream=r.content,filetype="pdf") as pdf:
        for i in range(min(len(pdf),200)):
            texto=re.sub(r"\s+"," ",pdf[i].get_text("text"))
            for categoria,padroes in TERMOS.items():
                matches=[m for p in padroes for m in re.finditer(p,texto,re.I)]
                if matches:
                    m=min(matches,key=lambda x:x.start())
                    evidencias.append({"Arquivo":caminho,"Categoria":categoria,"Página PDF":i+1,
                                      "Trecho":texto[max(0,m.start()-110):m.end()+140],
                                      "Validação":"Menção; sem valor energético validado"})
    return evidencias

def mostrar_cenarios_energia(arvore):
    st.header("Cenários de oferta e demanda energética para novos mapeamentos")
    st.warning("SIMULAÇÃO HIPOTÉTICA: os documentos catalogados não contêm séries validadas "
               "de oferta e demanda de energia nem consumo energético por campanha. "
               "Não interpretar valores iniciais como dados reais de Goiás.")
    with st.expander("Premissas e parâmetros editáveis",expanded=True):
        a,b,c=st.columns(3)
        inicio=int(a.number_input("Ano-base",2020,2050,2026,1))
        duracao=int(b.slider("Horizonte (anos)",1,20,10))
        campanhas=float(c.number_input("Campanhas no ano-base",0.0,10000.0,10.0,1.0))
        a,b,c=st.columns(3)
        oferta0=float(a.number_input("Oferta disponível (MWh/ano)",0.0,value=1000.0,step=100.0))
        demanda0=float(b.number_input("Demanda pré-existente (MWh/ano)",0.0,value=800.0,step=100.0))
        energia=float(c.number_input("Energia por campanha (MWh)",0.0,value=5.0,step=1.0))
        st.caption("Valores pré-preenchidos são EXEMPLOS, não estimativas obtidas dos documentos. "
                   "Use dados anuais e unidades compatíveis para obter uma simulação calibrada.")
        padroes={"Pessimista":(0.,4.,6.),"Base":(2.,2.,3.),"Otimista":(5.,1.,2.)}
        taxas={}
        for nome,(fo,fd,fc) in padroes.items():
            with st.expander("Taxas anuais: "+nome):
                a,b,c=st.columns(3)
                taxas[nome]=(
                    a.number_input("Oferta (%/ano)",-30.,50.,fo,.5,key="o"+nome),
                    b.number_input("Demanda (%/ano)",-30.,50.,fd,.5,key="d"+nome),
                    c.number_input("Campanhas (%/ano)",-30.,50.,fc,.5,key="c"+nome),
                )
    registros=[]
    for nome,(to,td,tc) in taxas.items():
        for t in range(duracao+1):
            oferta=oferta0*(1+to/100)**t
            demanda=demanda0*(1+td/100)**t
            ncamp=campanhas*(1+tc/100)**t
            adicional=ncamp*energia
            registros.append({"Cenário":nome,"Ano":inicio+t,"Oferta (MWh/ano)":oferta,
              "Demanda anterior (MWh/ano)":demanda,"Campanhas previstas/ano":ncamp,
              "Energia adicional (MWh/ano)":adicional,"Demanda total (MWh/ano)":demanda+adicional,
              "Saldo (MWh/ano)":oferta-demanda-adicional})
    df=pd.DataFrame(registros)
    grafico=go.Figure()
    estilos={"Pessimista":"dot","Base":"solid","Otimista":"dash"}
    for nome in taxas:
        x=df[df["Cenário"]==nome]
        for coluna,curva in [("Oferta (MWh/ano)","Oferta"),("Demanda total (MWh/ano)","Demanda")]:
            grafico.add_trace(go.Scatter(x=x["Ano"],y=x[coluna],mode="lines",
                line=dict(dash=estilos[nome]),name=f"{curva} — {nome}"))
    grafico.update_layout(height=480,xaxis_title="Ano",yaxis_title="MWh/ano",
                          title="Cenários exploratórios: oferta × demanda",hovermode="x unified")
    st.plotly_chart(grafico,use_container_width=True)
    st.subheader("Resultado do último ano")
    st.dataframe(df[df["Ano"]==inicio+duracao],hide_index=True,use_container_width=True)
    st.download_button("Baixar cenários (CSV)",df.to_csv(index=False).encode("utf-8-sig"),
                       "geogoias_cenarios_energia.csv","text/csv")
    st.caption("Modelo: Oferta(t)=Oferta inicial×(1+taxa oferta)^t; "
               "Demanda total(t)=Demanda inicial×(1+taxa demanda)^t + "
               "Campanhas iniciais×(1+taxa campanhas)^t×MWh/campanha. "
               "Campanhas fracionárias representam valores esperados, não programação executiva.")
    st.subheader("Evidências de energia e levantamentos nos PDFs")
    st.caption("Pesquisa opcional por palavras-chave. Uma menção não confirma valores de "
               "geração, consumo, ou viabilidade energética de um mapeamento.")
    arquivos=sorted([x for x in arvore if x.get("type")=="blob" and
             x.get("path","").startswith("01_geologia/teses/") and
             x.get("path","").endswith(".pdf") and (x.get("size") or 0)<=25*1024*1024],
             key=lambda x:x["path"])
    st.caption(f"{len(arquivos)} teses elegíveis, evitando cópias adicionais na raiz do repositório.")
    quantidade=int(st.number_input("PDFs para buscar",1,max(1,len(arquivos)),min(8,max(1,len(arquivos))),1,key="pdfenergia"))
    if st.button("Buscar trechos nos PDFs",key="buscarenergia"):
        resultados,erros=[],[]
        with st.spinner("Lendo os PDFs selecionados..."):
            for x in arquivos[:quantidade]:
                try: resultados+=buscar_no_pdf(x["path"],x.get("sha",""))
                except Exception as e: erros.append({"Arquivo":x["path"],"Erro":str(e)})
        st.session_state["energia_evidencias"]=resultados
        st.session_state["energia_erros"]=erros
    if "energia_evidencias" in st.session_state:
        dados=st.session_state["energia_evidencias"]
        if dados:
            evidencia=pd.DataFrame(dados)
            st.dataframe(evidencia,hide_index=True,use_container_width=True)
            st.download_button("Baixar evidências (CSV)",evidencia.to_csv(index=False).encode("utf-8-sig"),
                               "geogoias_evidencias_energia.csv","text/csv")
        else: st.info("Nenhuma menção identificada nos documentos analisados.")
        erros=st.session_state.get("energia_erros",[])
        if erros:
            st.warning(f"{len(erros)} PDFs não puderam ser processados.")
            with st.expander("Detalhes dos erros"): st.dataframe(erros)
    st.info("Para uma previsão energética quantitativa de Goiás, inclua documentos ou séries "
            "verificadas de oferta, demanda e consumo energético das campanhas, indicando fonte e ano.")
