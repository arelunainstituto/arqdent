"""
dwg_parser.py — Leitura robusta de DWG/DXF para o agente ArqDent
Estratégia em camadas:
  1. Tentar ezdxf (funciona bem com DXF e alguns DWG modernos)
  2. Extrair imagens PNG/BMP embutidas no binário DWG (previews Autodesk)
  3. Extrair metadados e texto legível do cabeçalho DWG
"""

import io
import re
import tempfile
import os
import struct
import zlib
from pathlib import Path
from typing import Optional, List

import ezdxf
import ezdxf.recover

import matplotlib
matplotlib.use("Agg")
import matplotlib.pyplot as plt


# ──────────────────────────────────────────────────────────────────────────────
# Extração de imagens embutidas no DWG binário
# ──────────────────────────────────────────────────────────────────────────────

PNG_MAGIC = b"\x89PNG\r\n\x1a\n"
BMP_MAGIC = b"BM"


def extract_embedded_images(data: bytes) -> List[bytes]:
    """
    Extrai imagens PNG (e BMP convertido para PNG) embutidas no binário DWG.
    DWG/DXF da Autodesk embute thumbnails de pré-visualização.
    Retorna lista de bytes PNG, ordenada pelo tamanho (maior primeiro).
    """
    images = []

    # ── PNG embutido ──────────────────────────────────
    pos = 0
    while True:
        idx = data.find(PNG_MAGIC, pos)
        if idx == -1:
            break
        # Tentar ler até ao fim do PNG (marcador IEND)
        iend = data.find(b"IEND\xaeB`\x82", idx)
        if iend != -1:
            png_bytes = data[idx: iend + 12]
            if len(png_bytes) > 1000:  # ignorar PNGs muito pequenos (ícones)
                images.append(png_bytes)
        pos = idx + 8

    # ── BMP embutido → converter para PNG ────────────
    pos = 0
    while True:
        idx = data.find(BMP_MAGIC, pos)
        if idx == -1:
            break
        try:
            # BMP tem o tamanho do ficheiro nos bytes 2-6
            bmp_size = struct.unpack_from("<I", data, idx + 2)[0]
            if 10000 < bmp_size < 5_000_000:  # tamanho razoável
                bmp_bytes = data[idx: idx + bmp_size]
                if len(bmp_bytes) == bmp_size:
                    # Converter BMP → PNG via PIL/Pillow se disponível
                    try:
                        from PIL import Image
                        img = Image.open(io.BytesIO(bmp_bytes))
                        buf = io.BytesIO()
                        img.save(buf, format="PNG")
                        images.append(buf.getvalue())
                    except ImportError:
                        pass
        except Exception:
            pass
        pos = idx + 2

    # Ordenar pelo tamanho (maior = mais detalhe)
    images.sort(key=len, reverse=True)
    return images


# ──────────────────────────────────────────────────────────────────────────────
# Leitura de metadados do cabeçalho DWG
# ──────────────────────────────────────────────────────────────────────────────

DWG_VERSIONS = {
    b"AC1015": "AutoCAD 2000",
    b"AC1018": "AutoCAD 2004",
    b"AC1021": "AutoCAD 2007",
    b"AC1024": "AutoCAD 2010",
    b"AC1027": "AutoCAD 2013",
    b"AC1032": "AutoCAD 2018",
    b"AC1035": "AutoCAD 2023",
}


def read_dwg_metadata(data: bytes, filename: str) -> str:
    """Extrai metadados básicos do cabeçalho DWG."""
    lines = [f"## Ficheiro AutoCAD DWG: {Path(filename).name}"]

    version_code = data[:6]
    version_name = DWG_VERSIONS.get(version_code, f"Desconhecida ({version_code.decode('ascii', errors='replace')})")
    lines.append(f"**Versão**: {version_name}")
    lines.append(f"**Tamanho**: {len(data) / 1024:.0f} KB")

    # Extrair strings ASCII legíveis relevantes (nomes de camadas, textos curtos)
    readable = re.findall(rb"[A-Za-z0-9_\- ./\\:]{4,60}", data)
    clean = []
    seen = set()
    ignore = {b"ACAD", b"AutoCAD", b"AUGI", b"Autodesk", b"ACIS", b"Section"}
    for s in readable:
        if s in ignore or s in seen:
            continue
        decoded = s.decode("ascii", errors="replace").strip()
        if decoded and any(c.isalpha() for c in decoded):
            clean.append(decoded)
            seen.add(s)

    if clean:
        lines += ["", f"### Strings identificadas ({len(clean[:50])})"]
        lines.extend(f"  • {s}" for s in clean[:50])

    return "\n".join(lines)


# ──────────────────────────────────────────────────────────────────────────────
# Renderização ezdxf
# ──────────────────────────────────────────────────────────────────────────────

def render_dxf_to_image(doc) -> Optional[bytes]:
    """Renderiza um documento ezdxf para PNG."""
    try:
        from ezdxf.addons.drawing import RenderContext, Frontend
        from ezdxf.addons.drawing.matplotlib import MatplotlibBackend

        msp = doc.modelspace()
        fig = plt.figure(figsize=(16, 12), facecolor="white")
        ax = fig.add_axes([0, 0, 1, 1])
        ax.set_facecolor("white")

        ctx = RenderContext(doc)
        out = MatplotlibBackend(ax)
        Frontend(ctx, out).draw_layout(msp, finalize=True)

        buf = io.BytesIO()
        fig.savefig(buf, format="png", dpi=150, bbox_inches="tight",
                    facecolor="white", edgecolor="none")
        plt.close(fig)
        buf.seek(0)
        return buf.getvalue()
    except Exception:
        return None


def extract_ezdxf_entities(doc) -> dict:
    """Extrai textos, dimensões e camadas de um doc ezdxf."""
    msp = doc.modelspace()
    texts, dimensions, layers = [], [], []

    for layer in doc.layers:
        if not layer.dxf.name.startswith("*"):
            layers.append(layer.dxf.name)

    for entity in msp:
        etype = entity.dxftype()
        try:
            if etype == "TEXT":
                t = entity.dxf.text.strip()
                if t and len(t) >= 2:
                    texts.append(t)
            elif etype == "MTEXT":
                t = entity.plain_mtext().strip()
                if t and len(t) >= 2:
                    texts.append(t)
            elif etype == "DIMENSION":
                val = entity.get_measurement()
                dimensions.append(f"{val:.2f}")
        except Exception:
            pass

    return {"texts": texts[:80], "dimensions": dimensions[:40], "layers": layers[:30]}


# ──────────────────────────────────────────────────────────────────────────────
# Função principal
# ──────────────────────────────────────────────────────────────────────────────

def parse_dwg(file_bytes: bytes, filename: str) -> dict:
    """
    Lê DWG/DXF com estratégia em camadas.
    Retorna: {'summary': str, 'image_bytes': Optional[bytes], 'error': Optional[str]}
    'image_bytes' pode ser o thumbnail embutido no DWG ou um render ezdxf.
    """
    result: dict = {"summary": "", "image_bytes": None, "error": None}
    suffix = Path(filename).suffix.lower()

    # ── Estratégia 1: ezdxf (DXF nativo + alguns DWG modernos) ──────────────
    doc = None
    with tempfile.NamedTemporaryFile(delete=False, suffix=suffix) as tmp:
        tmp.write(file_bytes)
        tmp_path = tmp.name

    try:
        try:
            doc = ezdxf.readfile(tmp_path)
        except Exception:
            try:
                doc, _ = ezdxf.recover.readfile(tmp_path)
            except Exception:
                doc = None
    finally:
        try:
            os.unlink(tmp_path)
        except Exception:
            pass

    if doc is not None:
        entities = extract_ezdxf_entities(doc)
        lines = [
            f"## Ficheiro AutoCAD: {Path(filename).name}",
            f"Versão DXF: {doc.dxfversion}", "",
            f"### Camadas ({len(entities['layers'])})",
        ]
        lines.extend(f"  - {l}" for l in entities["layers"])
        if entities["texts"]:
            lines += ["", f"### Textos e Anotações ({len(entities['texts'])})"]
            lines.extend(f"  • {t}" for t in entities["texts"])
        if entities["dimensions"]:
            lines += ["", f"### Dimensões ({len(entities['dimensions'])})"]
            lines.append("  " + ", ".join(entities["dimensions"]))

        result["summary"] = "\n".join(lines)
        result["image_bytes"] = render_dxf_to_image(doc)
        return result

    # ── Estratégia 2: DWG binário → extrair thumbnail embutido + metadados ──
    result["error"] = "Formato DWG binário proprietário — a usar extração de preview embutido."

    # Metadados do cabeçalho
    result["summary"] = read_dwg_metadata(file_bytes, filename)

    # Extrair imagens embutidas (thumbnails de pré-visualização)
    images = extract_embedded_images(file_bytes)
    if images:
        result["image_bytes"] = images[0]  # maior imagem = mais detalhe
        result["summary"] += f"\n\n**Preview encontrado**: {len(images)} imagem(ns) embutida(s) no DWG — a maior será analisada visualmente."
    else:
        result["summary"] += "\n\n⚠️ Nenhum preview embutido encontrado. Considere exportar o DWG como PDF no AutoCAD."

    return result
