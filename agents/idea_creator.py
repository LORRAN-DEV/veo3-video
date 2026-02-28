"""
Agente Criador de Ideias
------------------------
Pesquisa os vídeos mais performáticos no YouTube sobre o tópico,
analisa padrões de sucesso e gera uma ideia ORIGINAL com ângulo diferenciado.

Modo test : retorna mock de data/sample_idea.json (sem chamadas externas)
Modo prod : usa yt-dlp para pesquisar + Claude para gerar a ideia
"""

import json
import subprocess
from pathlib import Path

import config
from models.schema import IdeaCard, YouTubeReference


# ---------------------------------------------------------------------------
# Entrypoint público
# ---------------------------------------------------------------------------

def run(topic: str) -> IdeaCard:
    if config.is_test():
        return _mock_idea()
    return _prod_idea(topic)


# ---------------------------------------------------------------------------
# Modo TEST — mock local
# ---------------------------------------------------------------------------

def _mock_idea() -> IdeaCard:
    path = config.DATA_DIR / "sample_idea.json"
    return IdeaCard(**json.loads(path.read_text(encoding="utf-8")))


# ---------------------------------------------------------------------------
# Modo PROD — yt-dlp + Claude
# ---------------------------------------------------------------------------

def _prod_idea(topic: str) -> IdeaCard:
    config.require_key("ANTHROPIC_API_KEY", config.ANTHROPIC_API_KEY)

    references = _search_youtube(topic)
    return _claude_generate_idea(topic, references)


def _search_youtube(topic: str, max_results: int = 10) -> list[YouTubeReference]:
    """
    Usa yt-dlp (gratuito, sem API key) para buscar os vídeos mais relevantes.
    Instale com: pip install yt-dlp
    """
    query = f"{topic} documentário história"
    cmd = [
        "yt-dlp",
        f"ytsearch{max_results}:{query}",
        "--dump-json",
        "--flat-playlist",
        "--no-download",
        "--quiet",
    ]

    try:
        result = subprocess.run(cmd, capture_output=True, text=True, timeout=60, check=True)
    except (subprocess.CalledProcessError, FileNotFoundError) as e:
        raise RuntimeError(
            "yt-dlp não encontrado ou falhou. Instale com: pip install yt-dlp\n"
            f"Detalhe: {e}"
        )

    refs = []
    for line in result.stdout.strip().splitlines():
        if not line.strip():
            continue
        try:
            v = json.loads(line)
            refs.append(YouTubeReference(
                title=v.get("title", ""),
                view_count=v.get("view_count") or 0,
                duration_seconds=v.get("duration") or 0,
                channel=v.get("uploader") or v.get("channel") or "",
                url=v.get("webpage_url") or v.get("url") or "",
                tags=v.get("tags") or [],
            ))
        except (json.JSONDecodeError, Exception):
            continue

    # Ordena por views decrescente
    return sorted(refs, key=lambda r: r.view_count, reverse=True)


def _claude_generate_idea(topic: str, refs: list[YouTubeReference]) -> IdeaCard:
    """Envia as referências para Claude e pede uma ideia original."""
    import anthropic

    refs_text = "\n".join(
        f"- [{r.view_count:,} views] \"{r.title}\" — {r.channel} ({r.duration_seconds // 60}min)"
        for r in refs[:8]
    )

    prompt = f"""Você é um estrategista de conteúdo para YouTube educativo/histórico em português.

TÓPICO: {topic}

VÍDEOS MAIS POPULARES sobre esse tópico no YouTube:
{refs_text}

Com base nessas referências, crie uma IDEIA ORIGINAL para um vídeo de 4-6 minutos que:
1. Aborde um ângulo que os vídeos populares NÃO exploraram profundamente
2. Use uma narrativa em 3 perspectivas: 3ª pessoa (fatos históricos), 2ª pessoa (provocação ao espectador), 1ª pessoa (opinião do narrador)
3. Tenha um hook forte nos primeiros 10 segundos
4. Seja factualmente preciso e cite padrões históricos que se repetem

Responda APENAS com JSON válido seguindo este schema:
{{
  "topic": string,
  "original_angle": string,
  "hook": string (1 frase impactante de abertura),
  "target_audience": string,
  "narrative_style": string,
  "estimated_duration_min": int,
  "key_themes": [string, ...],
  "research_query": "{topic} documentário história",
  "references": []
}}"""

    client = anthropic.Anthropic(api_key=config.ANTHROPIC_API_KEY)
    response = client.messages.create(
        model="claude-opus-4-6",
        max_tokens=1024,
        messages=[{"role": "user", "content": prompt}],
    )

    raw = response.content[0].text.strip()
    # Remove blocos de markdown se Claude embrulhar o JSON
    if raw.startswith("```"):
        raw = raw.split("```")[1]
        if raw.startswith("json"):
            raw = raw[4:]

    data = json.loads(raw)
    data["references"] = [r.model_dump() for r in refs[:5]]
    return IdeaCard(**data)
