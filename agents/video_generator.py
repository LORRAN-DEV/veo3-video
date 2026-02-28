"""
Agente Gerador de Vídeo
------------------------
Cria um clip de vídeo para cada segmento do roteiro.

Modo test : FFmpeg zoompan (efeito Ken Burns — anima imagem estática com zoom lento)
            Requer FFmpeg instalado no sistema.
Modo prod : Google Veo3 via Google AI Studio (Gemini API)
            Requer GOOGLE_API_KEY com acesso ao Veo3.

Notas sobre Veo3:
- Aceita apenas 5s ou 8s de duração
- Para áudios mais longos, gera múltiplos clips e concatena
- Suporta text-to-video e image-to-video
"""

import subprocess
import time
from pathlib import Path

import config
from models.schema import TTSResult, VideoPrompt
from tenacity import retry, stop_after_attempt, wait_exponential


# ---------------------------------------------------------------------------
# Entrypoint público
# ---------------------------------------------------------------------------

def generate(vp: VideoPrompt, tts: TTSResult) -> Path:
    """
    Gera o clip de vídeo para um segmento.
    A duração do clip é determinada pelo áudio do TTS.
    """
    output_path = config.CLIPS_DIR / f"clip_{vp.segment_id:03d}.mp4"

    if output_path.exists():
        return output_path  # reaproveita clip já gerado

    # Imagem base (necessária para test e para image-to-video no prod)
    image_path = config.IMAGES_DIR / f"image_{vp.segment_id:05d}.jpg"
    audio_path = Path(tts.audio_path)

    if config.is_test():
        return _ffmpeg_ken_burns(image_path, audio_path, output_path, tts.duration)
    return _veo3_generate(vp, audio_path, output_path, tts.duration)


# ---------------------------------------------------------------------------
# Modo TEST — FFmpeg Ken Burns (zoompan)
# ---------------------------------------------------------------------------

def _ffmpeg_ken_burns(
    image_path: Path,
    audio_path: Path,
    output_path: Path,
    duration: float,
) -> Path:
    """
    Anima uma imagem estática com efeito de zoom lento (Ken Burns).
    Sincroniza com o áudio de narração do segmento.
    """
    if not image_path.exists():
        raise FileNotFoundError(f"Imagem não encontrada: {image_path}")
    if not audio_path.exists():
        raise FileNotFoundError(f"Áudio não encontrado: {audio_path}")

    fps = config.VIDEO_FPS
    total_frames = max(int(duration * fps), fps)  # mínimo 1 segundo
    w, h = config.VIDEO_WIDTH, config.VIDEO_HEIGHT

    # Filtro zoompan: zoom de 1.0 até 1.3 ao longo do clip
    zoom_filter = (
        f"zoompan="
        f"z='min(zoom+0.0008,1.3)':"
        f"d={total_frames}:"
        f"x='iw/2-(iw/zoom/2)':"
        f"y='ih/2-(ih/zoom/2)':"
        f"s={w}x{h},"
        f"fps={fps}"
    )

    cmd = [
        "ffmpeg",
        "-loop", "1",
        "-i", str(image_path),
        "-i", str(audio_path),
        "-vf", zoom_filter,
        "-c:v", "libx264",
        "-c:a", "aac",
        "-pix_fmt", "yuv420p",
        "-t", str(duration),
        "-shortest",
        "-y",
        str(output_path),
    ]

    result = subprocess.run(cmd, capture_output=True, text=True)
    if result.returncode != 0:
        raise RuntimeError(f"FFmpeg falhou no segmento {output_path.name}:\n{result.stderr[-500:]}")

    return output_path


# ---------------------------------------------------------------------------
# Modo PROD — Veo3
# ---------------------------------------------------------------------------

@retry(stop=stop_after_attempt(3), wait=wait_exponential(multiplier=2, min=15, max=60))
def _veo3_generate(
    vp: VideoPrompt,
    audio_path: Path,
    output_path: Path,
    narration_duration: float,
) -> Path:
    config.require_key("GOOGLE_API_KEY", config.GOOGLE_API_KEY)

    try:
        from google import genai
        from google.genai import types
    except ImportError:
        raise ImportError("google-genai não instalado. Execute: pip install google-genai")

    client = genai.Client(api_key=config.GOOGLE_API_KEY)

    # Veo3 aceita apenas 5s ou 8s
    clip_duration = 8 if narration_duration >= 6.5 else 5

    # Se a narração for maior que 8s, gera múltiplos clips e concatena
    if narration_duration > 8.5:
        return _veo3_multi_clip(client, vp, audio_path, output_path, narration_duration)

    video_bytes = _veo3_single_clip(client, vp, clip_duration)

    # Clip Veo3 (sem áudio) + narração → merge com FFmpeg
    raw_clip = output_path.with_suffix(".raw.mp4")
    raw_clip.write_bytes(video_bytes)

    _merge_audio(raw_clip, audio_path, output_path, narration_duration)
    raw_clip.unlink(missing_ok=True)

    return output_path


def _veo3_single_clip(client, vp: VideoPrompt, duration: int) -> bytes:
    from google.genai import types

    generate_kwargs = dict(
        model="veo-3.0-generate-preview",
        prompt=vp.prompt,
        config=types.GenerateVideoConfig(
            duration_seconds=duration,
            aspect_ratio="16:9",
            number_of_videos=1,
        ),
    )

    # image-to-video: passa a imagem de referência
    if vp.mode == "image-to-video" and vp.reference_image_path:
        ref_path = Path(vp.reference_image_path)
        if ref_path.exists():
            image_bytes = ref_path.read_bytes()
            generate_kwargs["image"] = types.Image(
                image_bytes=image_bytes,
                mime_type="image/jpeg",
            )

    operation = client.models.generate_video(**generate_kwargs)

    while not operation.done:
        time.sleep(10)
        operation = client.operations.get(operation)

    video = operation.result.generated_videos[0].video
    return client.files.download(file=video)


def _veo3_multi_clip(client, vp, audio_path, output_path, duration):
    """Gera múltiplos clips de 8s para cobrir narrações longas."""
    n_clips = int(duration // 8) + (1 if duration % 8 > 0 else 0)
    clip_files = []

    for i in range(n_clips):
        part_path = config.CLIPS_DIR / f"clip_{vp.segment_id:03d}_part{i}.mp4"
        video_bytes = _veo3_single_clip(client, vp, 8)
        part_path.write_bytes(video_bytes)
        clip_files.append(part_path)

    # Concatena os clips parciais
    concat_list = config.CLIPS_DIR / f"concat_{vp.segment_id:03d}.txt"
    concat_list.write_text(
        "\n".join(f"file '{p.absolute()}'" for p in clip_files),
        encoding="utf-8",
    )

    raw_clip = output_path.with_suffix(".raw.mp4")
    subprocess.run([
        "ffmpeg", "-f", "concat", "-safe", "0",
        "-i", str(concat_list), "-c", "copy",
        "-y", str(raw_clip),
    ], check=True, capture_output=True)

    _merge_audio(raw_clip, audio_path, output_path, duration)
    raw_clip.unlink(missing_ok=True)
    concat_list.unlink(missing_ok=True)
    for f in clip_files:
        f.unlink(missing_ok=True)

    return output_path


def _merge_audio(video_path: Path, audio_path: Path, output_path: Path, duration: float):
    """Combina vídeo sem áudio com trilha de narração."""
    subprocess.run([
        "ffmpeg",
        "-i", str(video_path),
        "-i", str(audio_path),
        "-c:v", "copy",
        "-c:a", "aac",
        "-t", str(duration),
        "-shortest",
        "-y", str(output_path),
    ], check=True, capture_output=True)
