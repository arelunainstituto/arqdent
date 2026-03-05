# ArqDent — Agente de Arquitetura para Clínicas Dentárias

App Python com [Streamlit](https://streamlit.io) que usa a API Gemini para analisar plantas,
PDFs e fotografias de clínicas dentárias e gerar insights arquitetónicos.

---

## 🚀 Deploy Gratuito no Streamlit Community Cloud

### Pré-requisitos
- Conta GitHub (gratuita)
- Conta Streamlit Community Cloud (gratuita): [share.streamlit.io](https://share.streamlit.io)
- Chave API Gemini (gratuita): [aistudio.google.com/app/apikey](https://aistudio.google.com/app/apikey)

---

### Passo 1 — Colocar o projeto no GitHub

```bash
# Na pasta do projeto
git init
git add .
git commit -m "ArqDent: agente de arquitetura para clínicas dentárias"

# Criar repositório no GitHub e ligar
git remote add origin https://github.com/SEU_USERNAME/arqdent.git
git push -u origin main
```

> ⚠️ O `.gitignore` já exclui `.env` e `secrets.toml` — a chave API **não vai para o GitHub**.

---

### Passo 2 — Deploy no Streamlit Community Cloud

1. Aceder a **[share.streamlit.io](https://share.streamlit.io)**
2. Clicar em **"New app"**
3. Selecionar o repositório GitHub criado no Passo 1
4. Definir o ficheiro principal: `app.py`
5. Clicar em **"Advanced settings"** → secção **"Secrets"**
6. Colar o seguinte e substituir pela chave real:

```toml
GEMINI_API_KEY = "AIza_SUA_CHAVE_AQUI"
```

7. Clicar **"Deploy"** — a app fica online em ~2 minutos ✅

---

## 💻 Correr Localmente

```bash
# 1. Instalar dependências
pip install -r requirements.txt

# 2. Criar ficheiro .env a partir do exemplo
cp .env.example .env
# Editar .env e colocar a chave API real

# 3. Iniciar a app
streamlit run app.py
```

A app abre em: **http://localhost:8501**

---

## 📁 Estrutura do Projeto

```
agente de arquitetura/
├── app.py                          # App principal Streamlit
├── requirements.txt                # Dependências Python
├── .env.example                    # Template de variáveis de ambiente
├── .gitignore                      # Exclui .env e secrets do Git
├── .streamlit/
│   └── secrets.toml.example        # Template de secrets (para Streamlit Cloud)
├── proposito.md                    # Missão e contexto do agente
├── agente.md                       # Perfil, system prompt e exemplos
├── checklist_reforma.md            # Checklist técnico de reforma
├── normas_referencias.md           # Normas PT e BR
├── template_relatorio.md           # Template de relatório
└── arquivos que deve ser capaz de ler/   # Pasta de exemplo com ficheiros reais
```

---

## 📋 Ficheiros Suportados

| Tipo | Extensões |
|---|---|
| Projetos / Plantas | `.pdf` |
| Fotografias | `.jpg`, `.png`, `.webp`, `.heic` |
| ⚠️ AutoCAD | `.dwg` → exportar como PDF antes do upload |

---

## 🔑 Sobre a Chave API Gemini

- **Plano gratuito**: 15 pedidos/minuto, 1500/dia — suficiente para uso diário
- **Obter chave**: [aistudio.google.com/app/apikey](https://aistudio.google.com/app/apikey)
- **Guardar com segurança**: nunca colocar a chave no código ou no Git

---

## 🏗️ Plataformas de Deploy Alternativas (plano free)

| Plataforma | URL | Notas |
|---|---|---|
| **Streamlit Community Cloud** ⭐ | [share.streamlit.io](https://share.streamlit.io) | Gratuito, ideal para Streamlit |
| **Render** | [render.com](https://render.com) | Gratuito, adormece após inatividade |
| **Hugging Face Spaces** | [huggingface.co/spaces](https://huggingface.co/spaces) | Gratuito, suporta Streamlit/Gradio |
| **Railway** | [railway.app](https://railway.app) | $5 crédito grátis/mês |
