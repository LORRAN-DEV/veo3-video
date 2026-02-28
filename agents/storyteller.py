"""
Agente Storyteller
------------------
Recebe uma IdeaCard e gera o roteiro completo segmentado.
Alterna as vozes narrativas (1ª / 2ª / 3ª pessoa) conforme o estilo do projeto.

Modo test : carrega data/sample_roteiro.json
Modo prod : chama Claude para gerar o roteiro completo
"""

import json

import config
from models.schema import IdeaCard, Roteiro, Segment


# ---------------------------------------------------------------------------
# Entrypoint público
# ---------------------------------------------------------------------------

def run(idea: IdeaCard) -> Roteiro:
    if config.is_test():
        return _mock_roteiro()
    return _claude_roteiro(idea)


# ---------------------------------------------------------------------------
# Modo TEST
# ---------------------------------------------------------------------------

def _mock_roteiro() -> Roteiro:
    path = config.DATA_DIR / "sample_roteiro.json"
    return Roteiro(**json.loads(path.read_text(encoding="utf-8")))


# ---------------------------------------------------------------------------
# Modo PROD — Claude
# ---------------------------------------------------------------------------

def _claude_roteiro(idea: IdeaCard) -> Roteiro:
    config.require_key("ANTHROPIC_API_KEY", config.ANTHROPIC_API_KEY)
    import anthropic

    themes_text = "\n".join(f"- {t}" for t in idea.key_themes)
    duration_hint = idea.estimated_duration_min
    # ~8s por segmento, ~6s de narração por segmento = ~7 palavras/s = ~42 palavras/segmento
    n_segments = max(6, duration_hint * 60 // 12)

    prompt = f"""Você é um roteirista de documentários históricos em português brasileiro.

IDEIA DO EPISÓDIO:
- Tópico: {idea.topic}
- Ângulo original: {idea.original_angle}
- Hook de abertura: {idea.hook}
- Estilo narrativo: {idea.narrative_style}
- Duração estimada: {duration_hint} minutos
- Público: {idea.target_audience}

TEMAS A COBRIR:
{themes_text}

Crie um roteiro com {n_segments} segmentos alternando as vozes narrativas:
- "3rd" = narração objetiva em terceira pessoa (fatos históricos)
- "2nd" = segunda pessoa (dirige-se diretamente ao espectador, provoca reflexão)
- "1st" = primeira pessoa (opinião pessoal do narrador, análise)

Regras:
1. Cada segmento deve ter 2-4 frases no texto (narração de ~10-20 segundos)
2. Alterne as vozes: não use a mesma mais de 2 vezes seguidas
3. Abra com o hook fornecido no primeiro segmento (voz 3rd ou 2nd)
4. Cada scene_description deve ser detalhada o suficiente para gerar uma imagem (em inglês)
5. Use os IDs de personagens apenas quando explicitamente aparecerem na cena

Personagens disponíveis (use IDs exatos se aparecerem):
- Nenhum definido ainda — o CharacterCreator os criará depois

Responda APENAS com JSON válido:
{{
  "topic": "{idea.topic}",
  "target_duration_min": {duration_hint},
  "segments": [
    {{
      "id": 1,
      "voice": "3rd" | "2nd" | "1st",
      "text": string (texto em português para narração),
      "scene_description": string (descrição da cena em inglês, detalhada),
      "characters": [],
      "mood": "dramatic" | "melancholic" | "contemplative" | "epic" | "neutral"
    }},
    ...
  ]
}}"""

    client = anthropic.Anthropic(api_key=config.ANTHROPIC_API_KEY)
    response = client.messages.create(
        model="claude-opus-4-6",
        max_tokens=4096,
        messages=[{"role": "user", "content": prompt}],
    )

    raw = response.content[0].text.strip()
    if raw.startswith("```"):
        raw = raw.split("```")[1]
        if raw.startswith("json"):
            raw = raw[4:]
        raw = raw.rsplit("```", 1)[0]

    return Roteiro(**json.loads(raw))
