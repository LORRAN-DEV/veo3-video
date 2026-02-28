"""
Agente Gerador de Imagens
--------------------------
Gera a imagem base para cada segmento. Usada como frame de referência
visual antes de ser animada pelo video_generator.

Modo test : Pollinations.ai (totalmente gratuito, sem API key)
Modo prod : DALL-E 3 via OpenAI API
"""

import time
import urllib.parse
import urllib.request
from pathlib import Path

import config
from tenacity import retry, stop_after_attempt, wait_exponential


# ---------------------------------------------------------------------------
# Entrypoint público
# ---------------------------------------------------------------------------

def generate(prompt: str, segment_id: int) -> Path:
    output_path = config.IMAGES_DIR / f"image_{segment_id:05d}.jpg"

    if output_path.exists():
        return output_path  # reaproveita imagem já gerada

    if config.is_test():
        return _pollinations(prompt, segment_id, output_path)
    return _dalle(prompt, segment_id, output_path)


# ---------------------------------------------------------------------------
# Modo TEST — Pollinations.ai
# ---------------------------------------------------------------------------

@retry(stop=stop_after_attempt(3), wait=wait_exponential(multiplier=1, min=3, max=15))
def _pollinations(prompt: str, segment_id: int, output_path: Path) -> Path:
    """
    Pollinations.ai: API gratuita de geração de imagens, sem cadastro.
    Endpoint: https://image.pollinations.ai/prompt/{prompt}
    """
    encoded = urllib.parse.quote(prompt, safe="")
    url = (
        f"https://image.pollinations.ai/prompt/{encoded}"
        f"?width={config.TEST_IMAGE_WIDTH}"
        f"&height={config.TEST_IMAGE_HEIGHT}"
        f"&nologo=true"
        f"&seed={segment_id}"
        f"&model=flux"
    )

    req = urllib.request.Request(url, headers={"User-Agent": "veo3-pipeline/1.0"})
    with urllib.request.urlopen(req, timeout=90) as response:
        output_path.write_bytes(response.read())

    # Pequeno delay para não sobrecarregar a API gratuita
    time.sleep(1)
    return output_path


# ---------------------------------------------------------------------------
# Modo PROD — DALL-E 3
# ---------------------------------------------------------------------------

@retry(stop=stop_after_attempt(3), wait=wait_exponential(multiplier=2, min=5, max=30))
def _dalle(prompt: str, segment_id: int, output_path: Path) -> Path:
    config.require_key("OPENAI_API_KEY", config.OPENAI_API_KEY)

    try:
        import openai
    except ImportError:
        raise ImportError("openai não instalado. Execute: pip install openai")

    client = openai.OpenAI(api_key=config.OPENAI_API_KEY)

    # DALL-E 3 aceita 1024x1024, 1792x1024 ou 1024x1792
    size = "1792x1024"  # paisagem — melhor para vídeo 16:9

    response = client.images.generate(
        model="dall-e-3",
        prompt=prompt[:4000],   # limite de caracteres do DALL-E 3
        size=size,
        quality="standard",
        n=1,
    )

    image_url = response.data[0].url

    req = urllib.request.Request(image_url, headers={"User-Agent": "veo3-pipeline/1.0"})
    with urllib.request.urlopen(req, timeout=60) as resp:
        output_path.write_bytes(resp.read())

    return output_path
