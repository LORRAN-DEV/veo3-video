"""
Configuração central do pipeline.
Troque PIPELINE_MODE=test para PIPELINE_MODE=prod para usar APIs reais.
"""

import os
from pathlib import Path
from dotenv import load_dotenv

load_dotenv()

# ---------------------------------------------------------------------------
# Modo de operação
# ---------------------------------------------------------------------------

MODE: str = os.getenv("PIPELINE_MODE", "test")  # "test" | "prod"

# ---------------------------------------------------------------------------
# Diretórios
# ---------------------------------------------------------------------------

BASE_DIR = Path(__file__).parent
OUTPUT_DIR  = BASE_DIR / "output"
AUDIO_DIR   = OUTPUT_DIR / "audio"
IMAGES_DIR  = OUTPUT_DIR / "images"
CLIPS_DIR   = OUTPUT_DIR / "clips"
FINAL_DIR   = OUTPUT_DIR / "final"
LOGS_DIR    = BASE_DIR / "logs"
DATA_DIR    = BASE_DIR / "data"

for _d in [AUDIO_DIR, IMAGES_DIR, CLIPS_DIR, FINAL_DIR, LOGS_DIR, DATA_DIR]:
    _d.mkdir(parents=True, exist_ok=True)

# ---------------------------------------------------------------------------
# API Keys (só necessárias no modo prod)
# ---------------------------------------------------------------------------

ANTHROPIC_API_KEY   = os.getenv("ANTHROPIC_API_KEY", "")
GOOGLE_API_KEY      = os.getenv("GOOGLE_API_KEY", "")
ELEVENLABS_API_KEY  = os.getenv("ELEVENLABS_API_KEY", "")
ELEVENLABS_VOICE_ID = os.getenv("ELEVENLABS_VOICE_ID", "21m00Tcm4TlvDq8ikWAM")
OPENAI_API_KEY      = os.getenv("OPENAI_API_KEY", "")

# ---------------------------------------------------------------------------
# Configurações de teste (ferramentas gratuitas)
# ---------------------------------------------------------------------------

TEST_TTS_VOICE   = "pt-BR-AntonioNeural"   # voz edge-tts (Microsoft, gratuito)
TEST_IMAGE_WIDTH  = 1280
TEST_IMAGE_HEIGHT = 720

# ---------------------------------------------------------------------------
# Configurações de vídeo
# ---------------------------------------------------------------------------

VIDEO_WIDTH  = 1280
VIDEO_HEIGHT = 720
VIDEO_FPS    = 25

# Veo3 só aceita 5s ou 8s — para clips mais longos, gera múltiplos e concatena
VEO3_MAX_CLIP_DURATION = 8   # segundos

# ---------------------------------------------------------------------------
# Helpers
# ---------------------------------------------------------------------------

def is_test() -> bool:
    return MODE == "test"

def is_prod() -> bool:
    return MODE == "prod"

def require_key(key_name: str, value: str) -> str:
    """Garante que uma API key está configurada no modo prod."""
    if is_prod() and not value:
        raise EnvironmentError(
            f"Variável {key_name} é obrigatória no modo prod. Configure o arquivo .env"
        )
    return value
