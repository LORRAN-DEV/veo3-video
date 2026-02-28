"""
Agente Gerador de Prompts
--------------------------
Converte cada segmento do roteiro em um prompt cinematográfico para o gerador de vídeo.
Injeta os visual_prompt_tokens dos personagens para garantir consistência visual.

Modo test : geração por template (sem LLM)
Modo prod : Claude refina os prompts para máxima qualidade
"""

import config
from models.schema import CharacterBible, Roteiro, Segment, VideoPrompt

# Mapeamento de mood → descrição de atmosfera cinematográfica
_MOOD_MAP = {
    "dramatic":     "dramatic intense atmosphere, high contrast lighting, cinematic tension",
    "melancholic":  "melancholic somber mood, muted desaturated colors, soft diffuse light",
    "contemplative":"contemplative peaceful atmosphere, wide open spaces, golden hour light",
    "epic":         "epic grand scale, impressive wide shot, sweeping cinematic vista",
    "neutral":      "neutral documentary style, balanced natural lighting",
}

_GLOBAL_STYLE = (
    "cinematic documentary style, 4K ultra high definition, "
    "historically accurate, dramatic professional lighting, "
    "photorealistic oil painting aesthetic"
)


# ---------------------------------------------------------------------------
# Entrypoint público
# ---------------------------------------------------------------------------

def run(roteiro: Roteiro, bible: CharacterBible) -> list[VideoPrompt]:
    if config.is_test():
        return [_template_prompt(seg, bible) for seg in roteiro.segments]
    return _claude_prompts(roteiro, bible)


# ---------------------------------------------------------------------------
# Modo TEST — template
# ---------------------------------------------------------------------------

def _template_prompt(seg: Segment, bible: CharacterBible) -> VideoPrompt:
    mood_desc = _MOOD_MAP.get(seg.mood, _MOOD_MAP["neutral"])

    # Injeta tokens dos personagens que aparecem na cena
    character_tokens = []
    for char_id in seg.characters:
        token = bible.token_for(char_id)
        if token:
            character_tokens.append(token)

    parts = [seg.scene_description]
    if character_tokens:
        parts.append("featuring: " + "; ".join(character_tokens))
    parts.extend([mood_desc, _GLOBAL_STYLE])

    prompt = ", ".join(parts)

    # Se o personagem tem imagem de referência, usa image-to-video
    ref_image = None
    if seg.characters:
        first_char = bible.get(seg.characters[0])
        if first_char and first_char.reference_image_path:
            ref_image = first_char.reference_image_path

    return VideoPrompt(
        segment_id=seg.id,
        prompt=prompt,
        mode="image-to-video" if ref_image else "text-to-video",
        reference_image_path=ref_image,
    )


# ---------------------------------------------------------------------------
# Modo PROD — Claude
# ---------------------------------------------------------------------------

def _claude_prompts(roteiro: Roteiro, bible: CharacterBible) -> list[VideoPrompt]:
    config.require_key("ANTHROPIC_API_KEY", config.ANTHROPIC_API_KEY)
    import anthropic

    client = anthropic.Anthropic(api_key=config.ANTHROPIC_API_KEY)
    prompts = []

    for seg in roteiro.segments:
        char_context = ""
        if seg.characters:
            tokens = [bible.token_for(c) for c in seg.characters if bible.token_for(c)]
            if tokens:
                char_context = "\nPersonagens na cena:\n" + "\n".join(f"- {t}" for t in tokens)

        message = client.messages.create(
            model="claude-opus-4-6",
            max_tokens=300,
            messages=[{
                "role": "user",
                "content": (
                    f"Crie um prompt cinematográfico em inglês para geração de vídeo histórico.\n"
                    f"Cena: {seg.scene_description}\n"
                    f"Mood: {seg.mood}\n"
                    f"Estilo global: {_GLOBAL_STYLE}"
                    f"{char_context}\n\n"
                    "Responda apenas com o prompt em inglês, sem explicações. "
                    "Máximo 120 palavras. Seja específico em iluminação, ângulo de câmera e atmosfera."
                ),
            }],
        )

        prompt_text = message.content[0].text.strip()

        ref_image = None
        if seg.characters:
            first_char = bible.get(seg.characters[0])
            if first_char and first_char.reference_image_path:
                ref_image = first_char.reference_image_path

        prompts.append(VideoPrompt(
            segment_id=seg.id,
            prompt=prompt_text,
            mode="image-to-video" if ref_image else "text-to-video",
            reference_image_path=ref_image,
        ))

    return prompts
