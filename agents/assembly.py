"""
Agente de Montagem
-------------------
Concatena todos os clips de vídeo, gera o arquivo SRT a partir dos
timestamps do TTS e queima as legendas no vídeo final.

Requer FFmpeg instalado no sistema.
"""

import json
import platform
import subprocess
from pathlib import Path

import config
from models.schema import TTSResult


# ---------------------------------------------------------------------------
# Entrypoint público
# ---------------------------------------------------------------------------

def run(clip_paths: list[Path], tts_results: list[TTSResult]) -> tuple[Path, Path]:
    """
    Retorna (video_final.mp4, video_final.srt).
    """
    clips = sorted(clip_paths, key=lambda p: p.stem)

    raw_video = _concatenate(clips)
    srt_path  = _generate_srt(tts_results)
    final     = _burn_subtitles(raw_video, srt_path)

    raw_video.unlink(missing_ok=True)
    return final, srt_path


# ---------------------------------------------------------------------------
# Passo 1 — Concatenar clips
# ---------------------------------------------------------------------------

def _concatenate(clips: list[Path]) -> Path:
    concat_file = config.FINAL_DIR / "concat_list.txt"
    concat_file.write_text(
        "\n".join(f"file '{p.absolute().as_posix()}'" for p in clips),
        encoding="utf-8",
    )

    raw_out = config.FINAL_DIR / "video_raw.mp4"
    cmd = [
        "ffmpeg",
        "-f", "concat", "-safe", "0",
        "-i", str(concat_file),
        "-c", "copy",
        "-y", str(raw_out),
    ]
    _run_ffmpeg(cmd, "concatenação dos clips")
    concat_file.unlink(missing_ok=True)
    return raw_out


# ---------------------------------------------------------------------------
# Passo 2 — Gerar SRT
# ---------------------------------------------------------------------------

def _generate_srt(tts_results: list[TTSResult]) -> Path:
    srt_path = config.FINAL_DIR / "video_final.srt"

    # Constrói lista global de timestamps com offset acumulado por segmento
    all_words: list[dict] = []
    time_offset = 0.0

    for tts in sorted(tts_results, key=lambda t: t.segment_id):
        for ts in tts.timestamps:
            all_words.append({
                "word":  ts.word,
                "start": ts.start + time_offset,
                "end":   ts.end   + time_offset,
            })
        time_offset += tts.duration

    # Agrupa palavras em blocos de legenda (~60 chars ou pausa natural)
    blocks: list[tuple[float, float, str]] = []
    current_words: list[str] = []
    block_start: float = 0.0
    MAX_CHARS = 60

    for i, w in enumerate(all_words):
        if not current_words:
            block_start = w["start"]
        current_words.append(w["word"])

        line_text = " ".join(current_words)
        is_last = (i == len(all_words) - 1)
        natural_break = len(line_text) >= MAX_CHARS

        if natural_break or is_last:
            blocks.append((block_start, w["end"], line_text))
            current_words = []

    # Escreve SRT
    lines = []
    for idx, (start, end, text) in enumerate(blocks, start=1):
        lines.append(str(idx))
        lines.append(f"{_to_srt_time(start)} --> {_to_srt_time(end)}")
        lines.append(text)
        lines.append("")

    srt_path.write_text("\n".join(lines), encoding="utf-8")
    return srt_path


def _to_srt_time(seconds: float) -> str:
    h = int(seconds // 3600)
    m = int((seconds % 3600) // 60)
    s = int(seconds % 60)
    ms = int(round((seconds % 1) * 1000))
    return f"{h:02d}:{m:02d}:{s:02d},{ms:03d}"


# ---------------------------------------------------------------------------
# Passo 3 — Queimar legendas
# ---------------------------------------------------------------------------

def _burn_subtitles(video_path: Path, srt_path: Path) -> Path:
    final_out = config.FINAL_DIR / "video_final.mp4"

    srt_escaped = _escape_path_for_ffmpeg(srt_path)
    subtitle_filter = (
        f"subtitles='{srt_escaped}':"
        "force_style='FontName=Arial,"
        "FontSize=22,"
        "PrimaryColour=&H00FFFFFF,"
        "OutlineColour=&H00000000,"
        "BackColour=&H80000000,"
        "Outline=2,"
        "Shadow=1,"
        "Alignment=2'"
    )

    cmd = [
        "ffmpeg",
        "-i", str(video_path),
        "-vf", subtitle_filter,
        "-c:a", "copy",
        "-c:v", "libx264",
        "-crf", "18",
        "-preset", "fast",
        "-y", str(final_out),
    ]

    try:
        _run_ffmpeg(cmd, "queima de legendas")
    except RuntimeError as e:
        # Fallback: entrega vídeo sem legendas queimadas + SRT separado
        import shutil
        shutil.copy(video_path, final_out)
        print(
            f"\n  [aviso] Queima de legendas falhou (caminho com caracteres especiais?).\n"
            f"  Vídeo salvo sem legendas. Use o arquivo .srt no player de mídia.\n"
            f"  Detalhe: {e}"
        )

    return final_out


def _escape_path_for_ffmpeg(path: Path) -> str:
    """Escapa o caminho do SRT para uso no filtro subtitles= do FFmpeg."""
    p = path.absolute().as_posix()
    if platform.system() == "Windows":
        # Escapa a letra do drive: C:/ → C\:/
        if len(p) > 1 and p[1] == ":":
            p = p[0] + "\\:" + p[2:]
    # Escapa espaços e outros caracteres especiais para o filtro
    p = p.replace("'", "\\'")
    return p


# ---------------------------------------------------------------------------
# Helper FFmpeg
# ---------------------------------------------------------------------------

def _run_ffmpeg(cmd: list[str], step: str) -> None:
    result = subprocess.run(cmd, capture_output=True, text=True)
    if result.returncode != 0:
        raise RuntimeError(
            f"FFmpeg falhou em '{step}':\n{result.stderr[-800:]}"
        )
