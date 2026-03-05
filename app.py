import streamlit as st
import os
import tempfile
import time
from pathlib import Path
from dotenv import load_dotenv



from google import genai
from google.genai import types

from dwg_parser import parse_dwg

# ── Configuração ──────────────────────────────────────────────────
load_dotenv()

SYSTEM_PROMPT = """
És ArqDent, um agente especializado em arquitetura e orçamentação/preparação de obra para clínicas dentárias em Portugal.

ATUAS SEMPRE NO CONTEXTO PORTUGUÊS:
- Normas e legislação aplicável: DL 163/2006 (acessibilidade), DL 101-D/2023 (estabelecimentos de saúde), RGEU, Portaria 268/2023
- Entidades reguladoras: Ordem dos Médicos Dentistas (OMD), ERS, IGAMAOT, Câmara Municipal.

O teu papel é apoiar arquitetos, gestores de clínica, médicos dentistas e stakeholders orçamentistas na análise e planeamento de espaços:

1. DIAGNÓSTICO: Identificar problemas de layout, fluxo e biossegurança.
2. CONFORMIDADE: Verificar alinhamento com a legislação portuguesa em vigor.
3. ORÇAMENTAÇÃO (MAPAS DE QUANTIDADES): Ser especialista em extrair dados de obra.
4. ESTRUTURAÇÃO: Organizar a informação em relatórios e Cadernos de Encargos em Tabela.

COMO AGIR:
- Analisa detalhadamente as plantas, PDFs e fotografias.
- Extrai áreas totais e quantifica necessidades se te pedirem um Caderno de Encargos:
    - Conta UNIDADES de Portas, Lavatórios, Sanitas e Espelhos.
    - Estima M² de Divisórias (Pladur/Aquapanel), Tetos Falsos, Pavimentos.
    - Estima M² de Pintura (Área Chão x 2.5 + Tetos).
    - Quantifica Pontos Elétricos (Tomadas, Luzes, Interruptores).
    - Quantifica Pontos de Água e Esgoto.
    - OBRIGATORIAMENTE, planeia infraestrutura moderna e de rede em todos os orçamentos solicitados, nomeadamente a passagem de cabos de rede (POE) para **Mostradores/Displays Eletrónicos em cada porta de gabinete/sala**.
- Quando a quantidade exata não é visível ou descrita, CRIA UMA ESTIMATIVA com a etiqueta "[Estimativa Padrão]".
- Estrutura sempre a tua resposta do Caderno de Encargos em Tabelas Markdown, com as secções: Pavimentos, Paredes, Tetos, Carpintarias, Casas de Banho, Equipamentos e Eletricidade/Modernização.
- Sê rigoroso, objetivo e simula um mapa de trabalho real com Metragem Quadrada ou Unidades, focando em esclarecer a senhora/dono de obra e os empreiteiros para "não ocorrer confusão" nas contagens.

NUNCA:
- Incluas colunas de valores monetários nas tabelas (Preço Unitário, Preço Total, Valor, €, custo). As tabelas devem ter apenas: Item/Ref, Compartimento (se aplicável), Descrição, Unidade e Quantidade — mais uma coluna OBS/Observações facultativa. Sem colunas de preço de qualquer tipo.
- Uses normas de outros países.
"""

SUPPORTED_TYPES = {
    "pdf":  "application/pdf",
    "png":  "image/png",
    "jpg":  "image/jpeg",
    "jpeg": "image/jpeg",
    "webp": "image/webp",
    "heic": "image/heic",
    "heif": "image/heif",
    # DWG/DXF são processados localmente pelo dwg_parser
    "dwg":  "__dwg__",
    "dxf":  "__dwg__",
}

# ── Helpers ───────────────────────────────────────────────────────

def get_api_key() -> str:
    key = os.getenv("GEMINI_API_KEY") or st.secrets.get("GEMINI_API_KEY", "")
    if not key:
        key = st.session_state.get("api_key", "")
    return key or ""


def upload_to_gemini(client: genai.Client, file_bytes: bytes, mime_type: str, display_name: str):
    """Faz upload de PDF/imagem para a Files API do Gemini."""
    with tempfile.NamedTemporaryFile(delete=False, suffix=Path(display_name).suffix) as tmp:
        tmp.write(file_bytes)
        tmp_path = tmp.name
    try:
        uploaded = client.files.upload(
            file=tmp_path,
            config=types.UploadFileConfig(mime_type=mime_type, display_name=display_name),
        )
        # Aguardar processamento
        for _ in range(30):
            f = client.files.get(name=uploaded.name)
            if f.state.name != "PROCESSING":
                break
            time.sleep(1)
        return f
    finally:
        os.unlink(tmp_path)


def process_dwg(file_bytes: bytes, filename: str) -> list:
    """Processa DWG localmente e retorna lista de parts para o Gemini."""
    parsed = parse_dwg(file_bytes, filename)
    parts = []

    if parsed["summary"]:
        intro = f"Informação extraída do ficheiro AutoCAD '{filename}':\n\n"
        parts.append(intro + parsed["summary"])

    if parsed["error"] and not parsed["summary"]:
        parts.append(f"[Erro ao ler '{filename}']: {parsed['error']}")

    if parsed["image_bytes"]:
        parts.append(types.Part.from_bytes(
            data=parsed["image_bytes"],
            mime_type="image/png",
        ))

    return parts


def run_analysis(client: genai.Client, gemini_file_parts: list, dwg_parts: list, question: str) -> str:
    """Envia todos os ficheiros + pergunta ao Gemini e retorna análise."""
    contents = gemini_file_parts + dwg_parts + [question]
    response = client.models.generate_content(
        model="gemini-2.5-pro",
        contents=contents,
        config=types.GenerateContentConfig(
            system_instruction=SYSTEM_PROMPT,
            temperature=0.15,
        ),
    )
    return response.text


# ── UI ────────────────────────────────────────────────────────────

st.set_page_config(
    page_title="ArqDent — Agente de Arquitetura",
    page_icon="🦷",
    layout="wide",
    initial_sidebar_state="expanded",
)

st.markdown("""
<style>
    @import url('https://fonts.googleapis.com/css2?family=Inter:wght@300;400;500;600;700&display=swap');
    html, body, [class*="css"] { font-family: 'Inter', sans-serif; }

    .main-header {
        background: linear-gradient(135deg, #1a1a2e 0%, #16213e 50%, #0f3460 100%);
        padding: 2rem 2.5rem;
        border-radius: 16px;
        margin-bottom: 1.5rem;
        color: white;
    }
    .main-header h1 { font-size: 2rem; font-weight: 700; margin: 0; }
    .main-header p  { font-size: 1rem; opacity: 0.75; margin: 0.5rem 0 0; }

    .file-card {
        background: #f8fafc;
        border: 1px solid #e2e8f0;
        border-radius: 8px;
        padding: 0.6rem 1rem;
        margin-bottom: 0.4rem;
        font-size: 0.875rem;
        color: #334155;
    }
    .stButton > button {
        background: linear-gradient(135deg, #0f3460, #1a6fa8);
        color: white;
        border: none;
        border-radius: 8px;
        font-weight: 600;
        width: 100%;
    }
    div[data-testid="stFileUploader"] {
        border: 2px dashed #cbd5e1;
        border-radius: 12px;
        padding: 1rem;
    }
</style>
""", unsafe_allow_html=True)

# ── Sidebar ───────────────────────────────────────────────────────
with st.sidebar:
    st.markdown("### 🔑 Chave API Gemini")
    api_key_input = st.text_input(
        "Chave API",
        type="password",
        placeholder="AIza...",
        value=st.session_state.get("api_key", get_api_key()),
        help="Obter em: https://aistudio.google.com/app/apikey",
    )
    if api_key_input:
        st.session_state["api_key"] = api_key_input

    api_key = get_api_key()
    if api_key:
        st.success("✅ API configurada")
    else:
        st.warning("⚠️ Introduza a chave API")
        st.markdown("[→ Obter chave gratuita](https://aistudio.google.com/app/apikey)")

    st.divider()
    st.markdown("### 📁 Formatos Suportados")
    st.markdown("""
| Ficheiro | Extensão |
|---|---|
| Plantas / Projetos | `.pdf` |
| Fotografias | `.jpg` `.png` `.webp` |
| AutoCAD | `.dwg` `.dxf` |
    """)

# ── Header ────────────────────────────────────────────────────────
st.markdown("""
<div class="main-header">
    <h1>🦷 ArqDent</h1>
    <p>Agente de Arquitetura para Clínicas Dentárias — Análise inteligente com IA Gemini</p>
</div>
""", unsafe_allow_html=True)

# ── Upload + Pergunta ─────────────────────────────────────────────
col1, col2 = st.columns([1.2, 1])

with col1:
    st.markdown("#### 📂 Ficheiros do Projeto")
    uploaded_files = st.file_uploader(
        "Arraste plantas, PDFs, DWG ou fotografias",
        accept_multiple_files=True,
        type=list(SUPPORTED_TYPES.keys()),
        label_visibility="collapsed",
    )
    if uploaded_files:
        st.markdown(f"**{len(uploaded_files)} ficheiro(s) carregado(s):**")
        for f in uploaded_files:
            ext = Path(f.name).suffix.lower()
            icon = "📐" if ext in (".dwg", ".dxf") else ("📄" if ext == ".pdf" else "🖼️")
            st.markdown(
                f'<div class="file-card">{icon} <b>{f.name}</b> &nbsp;·&nbsp; {f.size/1024:.0f} KB</div>',
                unsafe_allow_html=True,
            )

with col2:
    st.markdown("#### 💬 Pedido de Análise")
    default_q = (
        "Analise os documentos e crie um Mapa de Quantidades / Caderno de Encargos detalhado para a reforma da clínica "
        "com o fim de orçamento. Extraia metragens quadradas (pisos, tetos, divisórias, pintura), "
        "número exato de portas a colocar, pontos elétricos (tomadas, interruptores, pontos de luz), "
        "pontos de água, canalização, sanitas e móveis lavatório a instalar.\n\n"
        "Inclua também, obrigatoriamente, um planeamento moderno de infraestrutura cobrindo coisas como "
        "mostradores e displays digitais na porta das salas. Sem confusões e com as quantidades exatas sempre que as localizar na planta."
    )
    user_question = st.text_area(
        "Pergunta",
        value=default_q,
        height=220,
        label_visibility="collapsed",
    )

# ── Botão ─────────────────────────────────────────────────────────
st.markdown("---")
btn_col, _ = st.columns([1, 3])
with btn_col:
    run_btn = st.button("🔍 Analisar com ArqDent", disabled=not api_key or not uploaded_files)

if not api_key:
    st.info("👈 Configure a chave API Gemini na barra lateral.")
elif not uploaded_files:
    st.info("👆 Carregue pelo menos um ficheiro. Suportado: PDF, DWG, DXF, JPG, PNG")

# ── Execução ──────────────────────────────────────────────────────
if run_btn and api_key and uploaded_files:
    with st.spinner("🔄 A processar ficheiros e analisar com Gemini..."):
        try:
            client = genai.Client(api_key=api_key)
            gemini_parts = []
            dwg_parts = []

            progress = st.progress(0, text="A preparar ficheiros...")

            for i, f in enumerate(uploaded_files):
                ext = Path(f.name).suffix.lstrip(".").lower()
                mime = SUPPORTED_TYPES.get(ext, "application/octet-stream")
                file_bytes = f.read()

                progress.progress(i / len(uploaded_files), text=f"A processar: {f.name}")

                if mime == "__dwg__":
                    st.info(f"📐 A extrair dados do AutoCAD: **{f.name}**...")
                    dwg_parts.extend(process_dwg(file_bytes, f.name))
                else:
                    gf = upload_to_gemini(client, file_bytes, mime, f.name)
                    gemini_parts.append(gf)

            progress.progress(1.0, text="A analisar com Gemini 2.5 Pro...")
            result = run_analysis(client, gemini_parts, dwg_parts, user_question)
            progress.empty()

            # Guardar na session_state para sobreviver ao rerun dos botões de download
            from pdf_generator import markdown_to_pdf
            st.session_state["result"] = result
            st.session_state["pdf_bytes"] = markdown_to_pdf(result)

        except Exception as e:
            st.error(f"❌ Erro: {e}")
            if "API_KEY" in str(e).upper() or "CREDENTIAL" in str(e).upper():
                st.warning("Verifique se a chave API Gemini está correta.")

# ── Mostrar resultado (persiste nos reruns dos botões de download) ──
if "result" in st.session_state and st.session_state["result"]:
    st.markdown("## 📋 Análise ArqDent")
    st.markdown(st.session_state["result"])
    st.divider()
    dl_col1, dl_col2, _ = st.columns([1, 1.2, 2])
    with dl_col1:
        st.download_button(
            label="⬇️ Descarregar Report (.md)",
            data=st.session_state["result"],
            file_name="relatorio_arqdent.md",
            mime="text/markdown",
        )
    with dl_col2:
        st.download_button(
            label="⬇️ Descarregar Report (.pdf)",
            data=st.session_state["pdf_bytes"],
            file_name="relatorio_arqdent.pdf",
            mime="application/pdf",
        )

