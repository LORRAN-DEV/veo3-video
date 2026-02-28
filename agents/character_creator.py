"""
Agente Criador de Personagens
------------------------------
Lê o roteiro, identifica todos os personagens mencionados e constrói
uma Bíblia Visual: descrição física fixada + imagem de referência por personagem.

A consistência visual depende desta bíblia — cada cena com o mesmo personagem
recebe o mesmo visual_prompt_token, ancorando a aparência no gerador de vídeo.

Modo test : retorna mock de data/sample_bible.json
Modo prod : Claude gera descrições + image_generator cria imagens de referência
"""

import json
from pathlib import Path

import config
from models.schema import (
    Character,
    CharacterAppearance,
    CharacterBible,
    Roteiro,
)


# ---------------------------------------------------------------------------
# Entrypoint público
# ---------------------------------------------------------------------------

def run(roteiro: Roteiro) -> CharacterBible:
    if config.is_test():
        return _mock_bible()
    return _prod_bible(roteiro)


# ---------------------------------------------------------------------------
# Modo TEST — mock local
# ---------------------------------------------------------------------------

def _mock_bible() -> CharacterBible:
    path = config.DATA_DIR / "sample_bible.json"
    return CharacterBible(**json.loads(path.read_text(encoding="utf-8")))


# ---------------------------------------------------------------------------
# Modo PROD — Claude + gerador de imagens
# ---------------------------------------------------------------------------

def _prod_bible(roteiro: Roteiro) -> CharacterBible:
    config.require_key("ANTHROPIC_API_KEY", config.ANTHROPIC_API_KEY)

    character_ids = _extract_character_ids(roteiro)
    if not character_ids:
        return CharacterBible(
            episode_topic=roteiro.topic,
            visual_style=_default_visual_style(roteiro.topic),
            characters=[],
        )

    visual_style = _generate_visual_style(roteiro.topic)
    characters = []

    for char_id in character_ids:
        char = _generate_character(char_id, roteiro.topic, visual_style)
        char = _generate_reference_image(char)
        characters.append(char)

    return CharacterBible(
        episode_topic=roteiro.topic,
        visual_style=visual_style,
        characters=characters,
    )


def _extract_character_ids(roteiro: Roteiro) -> list[str]:
    """Coleta todos os IDs de personagens únicos mencionados no roteiro."""
    ids: set[str] = set()
    for seg in roteiro.segments:
        ids.update(seg.characters)
    return sorted(ids)


def _default_visual_style(topic: str) -> str:
    return (
        f"pintura histórica realista para documentário sobre {topic}, "
        "paleta terrosa com ocres e sépia, iluminação dramática chiaroscuro, "
        "texturas de pedra e pergaminho"
    )


def _generate_visual_style(topic: str) -> str:
    import anthropic

    client = anthropic.Anthropic(api_key=config.ANTHROPIC_API_KEY)
    response = client.messages.create(
        model="claude-opus-4-6",
        max_tokens=200,
        messages=[{
            "role": "user",
            "content": (
                f"Para um documentário histórico sobre '{topic}', descreva em 1-2 frases "
                "o estilo visual ideal para todas as imagens (paleta, iluminação, estilo artístico). "
                "Seja específico. Responda apenas com a descrição, sem introdução."
            ),
        }],
    )
    return response.content[0].text.strip()


def _generate_character(char_id: str, topic: str, visual_style: str) -> Character:
    """Usa Claude para criar a ficha visual completa do personagem."""
    import anthropic

    name_hint = char_id.replace("_", " ").title()

    prompt = f"""Você está criando a bíblia visual de personagens para um documentário histórico sobre '{topic}'.

Personagem: {name_hint} (ID: {char_id})
Estilo visual global do projeto: {visual_style}

Crie uma descrição visual DETALHADA e FIXADA para este personagem que será usada de forma consistente em TODAS as cenas.

Responda APENAS com JSON válido:
{{
  "id": "{char_id}",
  "name": string (nome completo e correto historicamente),
  "role": string (papel histórico em 1 frase),
  "period": string (ex: "Século V d.C."),
  "appearance": {{
    "age_range": string (ex: "40-50 anos"),
    "physical_description": string (traços faciais, cor de cabelo, altura — detalhado),
    "clothing": string (vestimenta específica do período e status),
    "distinctive_features": string (o que o torna único visualmente),
    "art_style": string (estilo de renderização, consistente com o projeto)
  }},
  "visual_prompt_token": string (prompt em inglês, auto-contido, pronto para injetar em qualquer cena de vídeo — inclui nome, idade, aparência, vestimenta, estilo)
}}"""

    client = anthropic.Anthropic(api_key=config.ANTHROPIC_API_KEY)
    response = client.messages.create(
        model="claude-opus-4-6",
        max_tokens=800,
        messages=[{"role": "user", "content": prompt}],
    )

    raw = response.content[0].text.strip()
    if raw.startswith("```"):
        raw = raw.split("```")[1]
        if raw.startswith("json"):
            raw = raw[4:]

    data = json.loads(raw)
    data.setdefault("reference_image_path", None)
    return Character(**data)


def _generate_reference_image(char: Character) -> Character:
    """
    Gera UMA imagem de referência para o personagem usando o image_generator.
    Esta imagem é usada como âncora visual em todos os clips do personagem.
    """
    from agents import image_generator

    portrait_prompt = (
        f"Portrait of {char.visual_prompt_token}, "
        "neutral background, centered composition, high detail, reference sheet style"
    )

    # ID negativo para não conflitar com IDs de segmento (uso -1, -2, etc.)
    ref_id = hash(char.id) % 9000 + 1000

    try:
        img_path = image_generator.generate(portrait_prompt, segment_id=ref_id)
        char.reference_image_path = str(img_path)
    except Exception as e:
        print(f"  [aviso] Imagem de referência para '{char.name}' falhou: {e}")

    return char


# ---------------------------------------------------------------------------
# Utilitário: salva a bíblia em disco para auditoria
# ---------------------------------------------------------------------------

def save(bible: CharacterBible) -> Path:
    out = config.LOGS_DIR / "character_bible.json"
    out.write_text(
        bible.model_dump_json(indent=2),
        encoding="utf-8",
    )
    return out
