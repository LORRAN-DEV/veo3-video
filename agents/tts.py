"""
Agente TTS (Text-to-Speech)
----------------------------
Converte o texto de cada segmento em áudio com timestamps por palavra.
Os timestamps são usados para gerar o arquivo SRT sincronizado.

Modo test : edge-tts (Microsoft Edge TTS — gratuito, sem API key)
            Instale com: pip install edge-tts
Modo prod : ElevenLabs API
"""

import asyncio
from pathlib import Path

import config
from models.schema import TTSResult, WordTimestamp


# ---------------------------------------------------------------------------
# Entrypoint público
# ---------------------------------------------------------------------------

def run(segment_id: int, text: str) -> TTSResult:
    output_path = config.AUDIO_DIR / f"audio_{segment_id:03d}.mp3"

    if output_path.exists():
        # Reaproveita arquivo já gerado (útil para reruns parciais)
        duration = _get_audio_duration(output_path)
        return TTSResult(
            segment_id=segment_id,
            audio_path=str(output_path),
            duration=duration,
            timestamps=[],  # timestamps não recuperáveis de arquivo existente
        )

    if config.is_test():
        return _edge_tts(segment_id, text, output_path)
    return _elevenlabs_tts(segment_id, text, output_path)


# ---------------------------------------------------------------------------
# Modo TEST — edge-tts
# ---------------------------------------------------------------------------

def _edge_tts(segment_id: int, text: str, output_path: Path) -> TTSResult:
    try:
        import edge_tts
    except ImportError:
        raise ImportError("edge-tts não instalado. Execute: pip install edge-tts")

    async def _synthesize() -> tuple[float, list[WordTimestamp]]:
        communicate = edge_tts.Communicate(text, config.TEST_TTS_VOICE)
        audio_chunks: list[bytes] = []
        word_timestamps: list[WordTimestamp] = []

        async for chunk in communicate.stream():
            if chunk["type"] == "audio":
                audio_chunks.append(chunk["data"])
            elif chunk["type"] == "WordBoundary":
                # edge-tts retorna offset em unidades de 100 nanosegundos
                start = chunk["offset"] / 10_000_000
                duration_s = chunk["duration"] / 10_000_000
                word_timestamps.append(WordTimestamp(
                    word=chunk["text"],
                    start=start,
                    end=start + duration_s,
                ))

        output_path.write_bytes(b"".join(audio_chunks))

        total = word_timestamps[-1].end if word_timestamps else 0.0
        return total, word_timestamps

    try:
        loop = asyncio.get_event_loop()
        if loop.is_closed():
            loop = asyncio.new_event_loop()
            asyncio.set_event_loop(loop)
        duration, timestamps = loop.run_until_complete(_synthesize())
    except RuntimeError:
        # Fallback para ambientes com loop já em execução
        duration, timestamps = asyncio.run(_synthesize())

    return TTSResult(
        segment_id=segment_id,
        audio_path=str(output_path),
        duration=duration,
        timestamps=timestamps,
    )


# ---------------------------------------------------------------------------
# Modo PROD — ElevenLabs
# ---------------------------------------------------------------------------

def _elevenlabs_tts(segment_id: int, text: str, output_path: Path) -> TTSResult:
    config.require_key("ELEVENLABS_API_KEY", config.ELEVENLABS_API_KEY)

    try:
        import requests
    except ImportError:
        raise ImportError("requests não instalado. Execute: pip install requests")

    url = f"https://api.elevenlabs.io/v1/text-to-speech/{config.ELEVENLABS_VOICE_ID}/with-timestamps"
    headers = {
        "xi-api-key": config.ELEVENLABS_API_KEY,
        "Content-Type": "application/json",
    }
    payload = {
        "text": text,
        "model_id": "eleven_multilingual_v2",
        "voice_settings": {"stability": 0.5, "similarity_boost": 0.8},
    }

    response = requests.post(url, json=payload, headers=headers, timeout=60)
    response.raise_for_status()
    data = response.json()

    # Salva áudio
    import base64
    audio_bytes = base64.b64decode(data["audio_base64"])
    output_path.write_bytes(audio_bytes)

    # Extrai timestamps
    timestamps = []
    alignment = data.get("alignment", {})
    chars = alignment.get("characters", [])
    starts = alignment.get("character_start_times_seconds", [])
    ends = alignment.get("character_end_times_seconds", [])

    # Agrupa caracteres em palavras
    current_word = ""
    word_start = 0.0
    for ch, s, e in zip(chars, starts, ends):
        if ch == " " or ch == "\n":
            if current_word:
                timestamps.append(WordTimestamp(word=current_word, start=word_start, end=e))
                current_word = ""
        else:
            if not current_word:
                word_start = s
            current_word += ch
    if current_word:
        timestamps.append(WordTimestamp(word=current_word, start=word_start, end=ends[-1]))

    duration = ends[-1] if ends else 0.0

    return TTSResult(
        segment_id=segment_id,
        audio_path=str(output_path),
        duration=duration,
        timestamps=timestamps,
    )


# ---------------------------------------------------------------------------
# Helper: duração de áudio via FFprobe
# ---------------------------------------------------------------------------

def _get_audio_duration(path: Path) -> float:
    import subprocess, json
    try:
        result = subprocess.run(
            ["ffprobe", "-v", "quiet", "-print_format", "json", "-show_format", str(path)],
            capture_output=True, text=True, check=True,
        )
        return float(json.loads(result.stdout)["format"]["duration"])
    except Exception:
        return 0.0
