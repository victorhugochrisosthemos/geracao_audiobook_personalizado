import io
import os
import re
import time
from dataclasses import dataclass
from typing import List, Tuple

import fitz  # PyMuPDF
import requests
import streamlit as st


XAI_BASE_URL = "https://api.x.ai/v1"
WORDS_PER_MINUTE = 150
MAX_TTS_CHARS = 12000

CONTENT_OPTIONS = [
    {"label": "100% do conteúdo", "ratio": 1.00},
    {"label": "50% do conteúdo", "ratio": 0.50},
    {"label": "30% do conteúdo", "ratio": 0.30},
]

XAI_VOICES = ["eve", "ara", "leo", "rex", "sal"]


@dataclass
class Chapter:
    title: str
    text: str
    start_page: int
    end_page: int


st.set_page_config(
    page_title="Book2Audio Grok",
    page_icon="🎧",
    layout="wide",
)


CUSTOM_CSS = """
<style>
:root {
    --bg: #050b12;
    --panel: #0b1520;
    --blue: #2f8cff;
    --green: #20d18f;
    --text: #eef6ff;
    --muted: #9fb1c7;
    --border: rgba(47, 140, 255, 0.22);
}

html, body, [data-testid="stAppViewContainer"], .stApp {
    background: radial-gradient(circle at top, #11263a 0%, #07111b 42%, #050b12 100%) !important;
    color: var(--text) !important;
}

[data-testid="stSidebar"] {
    background: #070d15 !important;
    border-right: 1px solid rgba(47, 140, 255, 0.18);
}

[data-testid="stSidebar"] * {
    color: var(--text) !important;
}

h1, h2, h3, h4, h5, h6, p, label, span, div {
    color: var(--text);
}

.hero {
    text-align: center;
    padding: 56px 24px 28px 24px;
}

.hero h1 {
    color: var(--text);
    font-size: 46px;
    line-height: 1.1;
    font-weight: 850;
    margin-bottom: 14px;
}

.hero p {
    color: var(--muted);
    font-size: 20px;
    max-width: 780px;
    margin: 0 auto 28px auto;
}

.badge-row {
    display: flex;
    justify-content: center;
    gap: 10px;
    margin-bottom: 24px;
    flex-wrap: wrap;
}

.badge {
    padding: 9px 15px;
    border-radius: 999px;
    font-size: 13px;
    font-weight: 800;
    color: #061016;
    background: linear-gradient(135deg, var(--green), #9fffd7);
}

.badge.blue {
    background: linear-gradient(135deg, var(--blue), #9bc9ff);
}

.upload-card {
    background: linear-gradient(180deg, rgba(16, 28, 42, 0.96), rgba(11, 21, 32, 0.96));
    border: 1px solid var(--border);
    border-radius: 28px;
    padding: 30px;
    box-shadow: 0 24px 70px rgba(0, 0, 0, 0.34);
    max-width: 900px;
    margin: 0 auto 30px auto;
}

.metric-card {
    background: linear-gradient(180deg, rgba(16, 28, 42, 0.95), rgba(8, 18, 29, 0.95));
    border-radius: 18px;
    padding: 18px;
    border: 1px solid rgba(32, 209, 143, 0.22);
    box-shadow: 0 12px 32px rgba(0, 0, 0, 0.22);
}

.metric-card b {
    color: var(--green);
}

[data-testid="stFileUploader"] section {
    background: #0c1622 !important;
    border: 1px dashed rgba(47, 140, 255, 0.58) !important;
    border-radius: 18px !important;
}

[data-testid="stFileUploader"] section * {
    color: var(--text) !important;
}

.stButton button, .stDownloadButton button {
    background: linear-gradient(135deg, var(--blue), var(--green)) !important;
    color: #031018 !important;
    border: 0 !important;
    border-radius: 14px !important;
    font-weight: 850 !important;
    padding: 0.7rem 1.1rem !important;
}

.stButton button:hover, .stDownloadButton button:hover {
    filter: brightness(1.08);
}

.stTextInput input, .stNumberInput input, .stSelectbox div[data-baseweb="select"] > div {
    background: #0a1320 !important;
    color: var(--text) !important;
    border-color: rgba(47, 140, 255, 0.35) !important;
}

[data-testid="stAlert"] {
    background: #0d1b2a !important;
    color: var(--text) !important;
    border: 1px solid rgba(47, 140, 255, 0.24) !important;
}

hr {
    border-color: rgba(47, 140, 255, 0.20) !important;
}
</style>
"""

st.markdown(CUSTOM_CSS, unsafe_allow_html=True)


@st.cache_data(show_spinner=False)
def extract_pages_from_pdf(pdf_bytes: bytes) -> List[str]:
    pages = []

    with fitz.open(stream=pdf_bytes, filetype="pdf") as doc:
        for page in doc:
            pages.append(page.get_text("text"))

    return pages


def clean_text(text: str) -> str:
    text = re.sub(r"\n{3,}", "\n\n", text)
    text = re.sub(r"[ \t]{2,}", " ", text)
    return text.strip()


def create_chapter_from_page_range(
    pages: List[str],
    start_page: int,
    end_page: int,
) -> Chapter:
    start_index = max(0, start_page - 1)
    end_index = min(len(pages), end_page)

    selected_text = clean_text("\n\n".join(pages[start_index:end_index]))

    return Chapter(
        title=f"Páginas {start_page} a {end_page}",
        text=selected_text,
        start_page=start_page,
        end_page=end_page,
    )


def detect_chapters(pages: List[str]) -> List[Chapter]:
    chapter_pattern = re.compile(
        r"^\s*((cap[ií]tulo|chapter)\s+([0-9ivxlcdm]+|[a-z]+)|\d+\.\s+.+)$",
        re.IGNORECASE,
    )

    current_title = "Introdução / Pré-texto"
    current_text = []
    current_start_page = 1
    chapters: List[Chapter] = []

    for page_index, page_text in enumerate(pages, start=1):
        lines = [line.strip() for line in page_text.splitlines() if line.strip()]

        for line in lines:
            is_probable_title = len(line) <= 90 and bool(chapter_pattern.match(line))

            if is_probable_title and len(" ".join(current_text).split()) > 120:
                chapters.append(
                    Chapter(
                        title=current_title,
                        text=clean_text("\n".join(current_text)),
                        start_page=current_start_page,
                        end_page=page_index,
                    )
                )

                current_title = line
                current_text = []
                current_start_page = page_index

            elif (
                is_probable_title
                and current_title == "Introdução / Pré-texto"
                and len(current_text) < 40
            ):
                current_title = line
                current_start_page = page_index

            else:
                current_text.append(line)

    if current_text:
        chapters.append(
            Chapter(
                title=current_title,
                text=clean_text("\n".join(current_text)),
                start_page=current_start_page,
                end_page=len(pages),
            )
        )

    if len(chapters) <= 1:
        text = clean_text("\n".join(pages))
        words = text.split()
        chunk_size = 4500
        chapters = []

        for i in range(0, len(words), chunk_size):
            chunk = " ".join(words[i:i + chunk_size])

            chapters.append(
                Chapter(
                    title=f"Parte {len(chapters) + 1}",
                    text=chunk,
                    start_page=1,
                    end_page=len(pages),
                )
            )

    return chapters


def estimate_minutes(text: str, ratio: float = 1.0) -> int:
    words = len(text.split())
    return max(1, round((words * ratio) / WORDS_PER_MINUTE))


def build_duration_options(chapter: Chapter) -> List[dict]:
    options = []

    for item in CONTENT_OPTIONS:
        minutes = estimate_minutes(chapter.text, item["ratio"])

        options.append(
            {
                "label": f"Estimativa de {minutes} min — {item['label']}",
                "minutes": minutes,
                "ratio": item["ratio"],
            }
        )

    return options


def chunk_text(text: str, max_chars: int = MAX_TTS_CHARS) -> List[str]:
    paragraphs = [p.strip() for p in re.split(r"\n\s*\n", text) if p.strip()]
    chunks = []
    current = ""

    for paragraph in paragraphs:
        if len(paragraph) > max_chars:
            sentences = re.split(r"(?<=[.!?])\s+", paragraph)

            for sentence in sentences:
                if len(current) + len(sentence) + 1 <= max_chars:
                    current += (" " if current else "") + sentence
                else:
                    if current:
                        chunks.append(current.strip())

                    current = sentence

        elif len(current) + len(paragraph) + 2 <= max_chars:
            current += ("\n\n" if current else "") + paragraph

        else:
            if current:
                chunks.append(current.strip())

            current = paragraph

    if current:
        chunks.append(current.strip())

    return chunks


def check_xai_api(api_key: str) -> Tuple[bool, str]:
    if not api_key:
        return False, "Informe a chave da API da xAI/Grok."

    try:
        response = requests.get(
            f"{XAI_BASE_URL}/models",
            headers={"Authorization": f"Bearer {api_key}"},
            timeout=20,
        )

        if response.status_code == 200:
            return True, "Chave válida. A API da xAI respondeu corretamente."

        return False, f"Erro {response.status_code}: {response.text[:300]}"

    except Exception as exc:
        return False, f"Erro ao conectar na xAI: {exc}"


def summarize_with_grok(
    api_key: str,
    model: str,
    chapter_title: str,
    text: str,
    target_minutes: int,
    ratio: float,
) -> str:
    if ratio >= 0.99:
        return text

    target_words = max(250, target_minutes * WORDS_PER_MINUTE)

    prompt = f"""
Você é um editor de audiobook educacional.

Transforme o capítulo abaixo em um roteiro narrativo em português.

Objetivo:
- Aproximadamente {target_minutes} minutos
- Cerca de {target_words} palavras
- Preservar a ideia geral
- Preservar sequência lógica
- Preservar conceitos essenciais
- Preservar exemplos importantes quando possível

Regras:
- Não use tópicos.
- Não invente conteúdo.
- Escreva como narração fluida.
- Quanto menor o tempo, mais sintético deve ser.

Título:
{chapter_title}

Texto do capítulo:
{text[:90000]}
""".strip()

    payload = {
        "model": model,
        "messages": [
            {
                "role": "system",
                "content": "Você cria roteiros de audiobook fiéis ao texto original.",
            },
            {
                "role": "user",
                "content": prompt,
            },
        ],
        "temperature": 0.25,
    }

    response = requests.post(
        f"{XAI_BASE_URL}/chat/completions",
        headers={
            "Authorization": f"Bearer {api_key}",
            "Content-Type": "application/json",
        },
        json=payload,
        timeout=180,
    )

    response.raise_for_status()
    data = response.json()

    return data["choices"][0]["message"]["content"].strip()


def tts_chunk_xai(
    api_key: str,
    text: str,
    voice_id: str,
    language: str = "pt",
) -> bytes:
    payload = {
        "text": text,
        "voice_id": voice_id,
        "language": language,
    }

    response = requests.post(
        f"{XAI_BASE_URL}/tts",
        headers={
            "Authorization": f"Bearer {api_key}",
            "Content-Type": "application/json",
        },
        json=payload,
        timeout=180,
    )

    response.raise_for_status()
    return response.content


def generate_audio_with_xai(
    api_key: str,
    text: str,
    voice_id: str,
    progress=None,
) -> bytes:
    chunks = chunk_text(text)
    audio_parts = []

    for idx, chunk in enumerate(chunks, start=1):
        if progress:
            progress.progress(
                idx / len(chunks),
                text=f"Gerando áudio {idx}/{len(chunks)}...",
            )

        audio_bytes = tts_chunk_xai(
            api_key=api_key,
            text=chunk,
            voice_id=voice_id,
            language="pt",
        )

        audio_parts.append(audio_bytes)
        time.sleep(0.2)

    return b"".join(audio_parts)


st.markdown(
    """
    <div class="hero">
        <h1>Gerar Audiobook de PDF</h1>
        <p>Envie o PDF do livro, detecte os capítulos automaticamente e gere áudio capítulo por capítulo usando a API da Grok Cloud/xAI.</p>
        <div class="badge-row">
            <span class="badge blue">PDF → capítulos</span>
            <span class="badge">Resumo por duração</span>
            <span class="badge blue">Grok TTS MP3</span>
        </div>
    </div>
    """,
    unsafe_allow_html=True,
)


with st.sidebar:
    st.header("Configurações")

    st.subheader("Grok Cloud / xAI")

    xai_api_key = st.text_input(
        "Chave de API da xAI",
        type="password",
    )

    grok_model = st.text_input(
        "Modelo Grok para resumo",
        value="grok-4-1-fast-non-reasoning",
        help="Usado apenas nas opções resumidas, como 50% e 30%.",
    )

    voice_id = st.selectbox(
        "Voz TTS da xAI",
        XAI_VOICES,
        index=0,
    )

    if st.button("Testar API"):
        ok, msg = check_xai_api(xai_api_key)

        if ok:
            st.success(msg)
        else:
            st.error(msg)

    st.caption(
        "A mesma chave é usada para resumo com Grok e geração de áudio com /v1/tts."
    )


st.markdown('<div class="upload-card">', unsafe_allow_html=True)

pdf_file = st.file_uploader(
    "Selecionar arquivo PDF",
    type=["pdf"],
)

st.caption("Ou arraste e solte o PDF aqui.")
st.markdown("</div>", unsafe_allow_html=True)


if not pdf_file:
    st.info("Envie um PDF para iniciar.")
    st.stop()


pdf_bytes = pdf_file.read()

with st.spinner("Lendo PDF e detectando capítulos..."):
    pages = extract_pages_from_pdf(pdf_bytes)
    chapters = detect_chapters(pages)


col1, col2, col3 = st.columns(3)

with col1:
    st.markdown(
        f'<div class="metric-card"><b>Páginas</b><br>{len(pages)}</div>',
        unsafe_allow_html=True,
    )

with col2:
    st.markdown(
        f'<div class="metric-card"><b>Capítulos detectados</b><br>{len(chapters)}</div>',
        unsafe_allow_html=True,
    )

with col3:
    total_words = sum(len(ch.text.split()) for ch in chapters)
    st.markdown(
        f'<div class="metric-card"><b>Palavras estimadas</b><br>{total_words:,}</div>',
        unsafe_allow_html=True,
    )


st.divider()


selection_mode = st.radio(
    "Como deseja escolher o conteúdo do áudio?",
    [
        "Capítulo detectado automaticamente",
        "Range de páginas específico",
    ],
    horizontal=True,
)


if selection_mode == "Capítulo detectado automaticamente":
    chapter_labels = [
        f"{idx + 1}. {ch.title} — pág. {ch.start_page}-{ch.end_page}"
        for idx, ch in enumerate(chapters)
    ]

    selected_index = st.selectbox(
        "Escolha o capítulo para gerar áudio",
        range(len(chapters)),
        format_func=lambda i: chapter_labels[i],
    )

    selected_chapter = chapters[selected_index]

else:
    st.markdown("### Selecionar páginas manualmente")

    range_col1, range_col2 = st.columns(2)

    with range_col1:
        start_page = st.number_input(
            "Página inicial",
            min_value=1,
            max_value=len(pages),
            value=1,
            step=1,
        )

    with range_col2:
        end_page = st.number_input(
            "Página final",
            min_value=int(start_page),
            max_value=len(pages),
            value=min(len(pages), int(start_page) + 5),
            step=1,
        )

    selected_chapter = create_chapter_from_page_range(
        pages=pages,
        start_page=int(start_page),
        end_page=int(end_page),
    )

    if not selected_chapter.text.strip():
        st.error(
            "Não foi possível extrair texto desse intervalo de páginas. "
            "O PDF pode estar escaneado como imagem."
        )
        st.stop()


options = build_duration_options(selected_chapter)

st.markdown("### Opções de duração")

selected_option_index = st.radio(
    "Selecione a versão do áudio",
    range(len(options)),
    format_func=lambda i: options[i]["label"],
)

selected_option = options[selected_option_index]


if selected_option["ratio"] < 1:
    st.warning(
        "Esta versão reduz o conteúdo. A ideia geral será preservada, "
        "mas detalhes, exemplos e partes secundárias podem ser removidos."
    )
else:
    st.info(
        "Esta versão envia o texto completo do conteúdo selecionado para TTS, "
        "dividido em partes quando necessário."
    )


with st.expander("Prévia do texto selecionado"):
    preview = selected_chapter.text[:4000]
    st.write(preview + ("..." if len(selected_chapter.text) > 4000 else ""))


if not xai_api_key:
    st.error("Informe a chave da API da xAI/Grok na lateral antes de gerar o áudio.")
    st.stop()


if st.button("Gerar áudio", type="primary"):
    try:
        with st.spinner("Preparando roteiro..."):
            script_text = summarize_with_grok(
                api_key=xai_api_key,
                model=grok_model,
                chapter_title=selected_chapter.title,
                text=selected_chapter.text,
                target_minutes=selected_option["minutes"],
                ratio=selected_option["ratio"],
            )

        progress = st.progress(
            0,
            text="Iniciando geração de áudio...",
        )

        audio_bytes = generate_audio_with_xai(
            api_key=xai_api_key,
            text=script_text,
            voice_id=voice_id,
            progress=progress,
        )

        progress.empty()

        st.success("Áudio gerado com a API da Grok Cloud/xAI.")
        st.audio(audio_bytes, format="audio/mp3")

        safe_title = re.sub(
            r"[^a-zA-Z0-9_-]+",
            "_",
            selected_chapter.title,
        )[:60]

        st.download_button(
            "Baixar MP3",
            data=audio_bytes,
            file_name=f"{safe_title}.mp3",
            mime="audio/mpeg",
        )

        with st.expander("Roteiro usado no áudio"):
            st.write(script_text)

    except requests.exceptions.HTTPError as exc:
        st.error(f"Erro HTTP da API: {exc.response.text[:1000]}")

    except Exception as exc:
        st.error(f"Erro ao gerar áudio: {exc}")