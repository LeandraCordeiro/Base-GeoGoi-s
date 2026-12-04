"""Exportação cartográfica estática de polos, infraestrutura OSM e camadas SGB/P3M.

Renderiza as geometrias efetivamente consultadas; não é uma captura de tiles
OpenStreetMap nem representa localização exata de minas ou capacidade energética.
"""
from io import BytesIO
from math import cos, pi, radians, sin

import geopandas as gpd
import matplotlib
matplotlib.use("Agg")
import matplotlib.pyplot as plt
from matplotlib.lines import Line2D
from shapely.geometry import shape

CORES_OSM = {
    "Subestações": "#d97706",
    "Linhas de transmissão": "#f59e0b",
    "Ferrovias": "#475569",
    "Rodovias principais": "#2563eb",
}
CORES_SGB = ["#7c3aed", "#059669", "#ea580c", "#2563eb", "#be123c",
             "#0891b2", "#a16207", "#65a30d", "#9333ea", "#475569"]


def _classificar_osm(elemento):
    tags = elemento.get("tags", {})
    if tags.get("power") == "substation":
        return "Subestações"
    if tags.get("power") == "line":
        return "Linhas de transmissão"
    if tags.get("railway") == "rail":
        return "Ferrovias"
    if tags.get("highway") in ("primary", "trunk", "motorway"):
        return "Rodovias principais"
    return None


def _vertices(elemento):
    if elemento.get("geometry"):
        return [
            (p["lon"], p["lat"]) for p in elemento["geometry"]
            if "lon" in p and "lat" in p
        ]
    if "lon" in elemento and "lat" in elemento:
        return [(elemento["lon"], elemento["lat"])]
    return []


def _desenhar_geojson(ax, geojson, cor):
    feicoes = [
        f for f in geojson.get("features", [])
        if isinstance(f, dict) and f.get("geometry")
    ]
    if not feicoes:
        return 0
    gdf = gpd.GeoDataFrame.from_features(feicoes, crs="EPSG:4326")
    gdf = gdf[gdf.geometry.notna() & ~gdf.geometry.is_empty]
    if gdf.empty:
        return 0
    regioes = gdf[gdf.geom_type.isin(["Polygon", "MultiPolygon"])]
    caminhos = gdf[gdf.geom_type.isin(["LineString", "MultiLineString"])]
    pontos = gdf[gdf.geom_type.isin(["Point", "MultiPoint"])]
    if not regioes.empty:
        regioes.plot(ax=ax, color=cor, edgecolor=cor, alpha=0.18, linewidth=0.8)
    if not caminhos.empty:
        caminhos.plot(ax=ax, color=cor, alpha=0.88, linewidth=1.3)
    if not pontos.empty:
        pontos.plot(ax=ax, color=cor, markersize=20, alpha=0.9)
    return len(gdf)


def exportar_png_infraestrutura(
    municipio, lat, lon, substancias, raio_km,
    elementos_osm, categorias, camadas_sgb
):
    """Gera PNG com polos, infraestrutura realmente retornada e legenda."""
    fig, ax = plt.subplots(figsize=(13, 10), dpi=150)
    fig.patch.set_facecolor("white")
    ax.set_facecolor("#f8fafc")
    legenda = []
    vistos = set()

    # Somente feições retornadas pela API Overpass: sem inventar rede/traçados.
    for el in elementos_osm:
        categoria = _classificar_osm(el)
        if categoria not in categorias:
            continue
        coords = _vertices(el)
        if not coords:
            continue
        cor = CORES_OSM[categoria]
        if len(coords) == 1:
            ax.scatter(coords[0][0], coords[0][1], color=cor, s=17,
                       alpha=0.83, zorder=4)
        else:
            ax.plot([p[0] for p in coords], [p[1] for p in coords],
                    color=cor, linewidth=1.25, alpha=0.78, zorder=3)
        if categoria not in vistos:
            vistos.add(categoria)
            legenda.append(Line2D([0], [0], color=cor, lw=2,
                                  label=f"{categoria} · OSM"))

    for indice, (nome, titulo, geojson, limitado) in enumerate(camadas_sgb):
        cor = CORES_SGB[indice % len(CORES_SGB)]
        if _desenhar_geojson(ax, geojson, cor):
            legenda.append(Line2D([0], [0], color=cor, lw=2,
                                  label=f"SGB/P3M: {titulo[:50]}"))

    # O polo é um ponto de referência municipal, e não uma mina.
    ax.scatter(lon, lat, s=145, color="#dc2626", marker="*",
               edgecolors="white", linewidths=0.9, zorder=8)
    legenda.insert(0, Line2D([0], [0], marker="*", linestyle="",
                markerfacecolor="#dc2626", markeredgecolor="white",
                markersize=13, label=f"Polo municipal: {municipio}"))

    # Círculo e limites aproximados em graus para consulta local.
    delta_lat = raio_km / 111.2
    delta_lon = raio_km / (111.2 * max(cos(radians(lat)), 0.5))
    angulos = [2 * pi * i / 180 for i in range(181)]
    ax.plot(
        [lon + delta_lon * cos(a) for a in angulos],
        [lat + delta_lat * sin(a) for a in angulos],
        linestyle="--", color="#64748b", alpha=0.8, linewidth=1.25,
    )
    legenda.append(Line2D([0], [0], linestyle="--", color="#64748b",
                          label=f"Raio exploratório: {raio_km} km"))
    ax.set_xlim(lon - delta_lon * 1.18, lon + delta_lon * 1.18)
    ax.set_ylim(lat - delta_lat * 1.18, lat + delta_lat * 1.18)
    ax.set_aspect(1 / max(cos(radians(lat)), 0.5))
    ax.set_xlabel("Longitude (graus)")
    ax.set_ylabel("Latitude (graus)")
    ax.grid(True, alpha=0.3, linewidth=0.6)
    ax.set_title(
        "GeoGoiás — Polos minerais × infraestrutura energética e logística",
        fontsize=14, pad=16
    )
    ax.text(
        0.015, 0.98,
        f"{municipio} | Substâncias cadastradas: {substancias}",
        va="top", transform=ax.transAxes, fontsize=9,
        bbox=dict(facecolor="white", edgecolor="#e2e8f0", alpha=0.96),
    )
    ax.legend(handles=legenda, loc="lower left", fontsize=8,
              framealpha=0.95, ncol=1)
    fig.text(
        0.5, 0.025,
        "Fonte: GeoGoiás (polo preliminar), OSM/Overpass e SGB/P3M (camadas "
        "consultadas) | Sem fundo OSM | Traçados e cobertura podem ser parciais",
        ha="center", fontsize=8, color="#475569"
    )
    fig.subplots_adjust(left=0.09, right=0.97, top=0.90, bottom=0.11)
    buf = BytesIO()
    try:
        fig.savefig(buf, format="png", facecolor="white", dpi=150)
    finally:
        plt.close(fig)
    return buf.getvalue()
