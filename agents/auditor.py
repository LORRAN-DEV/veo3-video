"""
Agente Auditor
--------------
Valida o resultado final do pipeline e garante que o produto entregue
é o que foi planejado. Gera um relatório detalhado em JSON.

Verificações realizadas:
  1. Todos os segmentos do roteiro têm clip de vídeo
  2. Todos os segmentos têm áudio TTS
  3. O vídeo final existe e tem tamanho > 0
  4. A duração total está dentro de ±20% do alvo
  5. O SRT existe e tem entradas
  6. O SRT cobre o tempo total do vídeo (sem buracos grandes)
  7. Personagens com imagens de referência tiveram seus clips gerados
  8. Nenhum clip é significativamente mais curto que o áudio
"""

import json
import subprocess
from pathlib import Path

import config
from models.schema import AuditCheck, AuditReport, CharacterBible, Roteiro, TTSResult


# ---------------------------------------------------------------------------
# Entrypoint público
# ---------------------------------------------------------------------------

def run(
    roteiro: Roteiro,
    bible: CharacterBible,
    clip_paths: list[Path],
    tts_results: list[TTSResult],
    final_video: Path,
    srt_path: Path,
) -> AuditReport:
    checks: list[AuditCheck] = []
    failed_segments: list[int] = []

    # ── 1. Cobertura de clips ───────────────────────────────────────────────
    expected_ids = {s.id for s in roteiro.segments}
    generated_ids = {int(p.stem.split("_")[1]) for p in clip_paths if p.exists()}
    missing_clips = expected_ids - generated_ids

    checks.append(AuditCheck(
        name="all_segments_have_clips",
        passed=not missing_clips,
        message=(
            f"Todos os {len(expected_ids)} segmentos têm clip." if not missing_clips
            else f"Clips ausentes para segmentos: {sorted(missing_clips)}"
        ),
        severity="error" if missing_clips else "info",
    ))
    failed_segments.extend(missing_clips)

    # ── 2. Cobertura de áudio TTS ───────────────────────────────────────────
    tts_ids = {t.segment_id for t in tts_results}
    missing_tts = expected_ids - tts_ids

    checks.append(AuditCheck(
        name="all_segments_have_audio",
        passed=not missing_tts,
        message=(
            f"Todos os {len(expected_ids)} segmentos têm áudio." if not missing_tts
            else f"Áudio ausente para segmentos: {sorted(missing_tts)}"
        ),
        severity="error" if missing_tts else "info",
    ))

    # ── 3. Vídeo final existe ───────────────────────────────────────────────
    video_ok = final_video.exists() and final_video.stat().st_size > 10_000
    checks.append(AuditCheck(
        name="final_video_exists",
        passed=video_ok,
        message=(
            f"Vídeo final criado: {final_video.name} ({final_video.stat().st_size // 1024} KB)"
            if video_ok else "Vídeo final ausente ou vazio."
        ),
        severity="error" if not video_ok else "info",
    ))

    # ── 4. Duração total ────────────────────────────────────────────────────
    total_duration = 0.0
    target_duration = roteiro.target_duration_min * 60.0

    if video_ok:
        total_duration = _get_duration(final_video)
        diff_pct = abs(total_duration - target_duration) / max(target_duration, 1)
        duration_ok = diff_pct < 0.20

        checks.append(AuditCheck(
            name="duration_within_tolerance",
            passed=duration_ok,
            message=(
                f"Duração: {total_duration:.1f}s | Alvo: {target_duration:.0f}s "
                f"| Diferença: {diff_pct:.1%}"
            ),
            severity="warning" if not duration_ok else "info",
        ))

    # ── 5. SRT existe ───────────────────────────────────────────────────────
    srt_ok = srt_path.exists() and srt_path.stat().st_size > 0
    checks.append(AuditCheck(
        name="srt_exists",
        passed=srt_ok,
        message="Arquivo SRT gerado com sucesso." if srt_ok else "SRT ausente ou vazio.",
        severity="warning" if not srt_ok else "info",
    ))

    # ── 6. Cobertura de legendas ────────────────────────────────────────────
    if srt_ok and total_duration > 0:
        srt_coverage = _check_srt_coverage(srt_path, total_duration)
        checks.append(AuditCheck(
            name="srt_coverage",
            passed=srt_coverage >= 0.80,
            message=f"Cobertura de legendas: {srt_coverage:.1%} do vídeo",
            severity="warning" if srt_coverage < 0.80 else "info",
        ))

    # ── 7. Clips de personagens ─────────────────────────────────────────────
    chars_with_refs = [c for c in bible.characters if c.reference_image_path]
    if chars_with_refs:
        chars_ok = all(
            Path(c.reference_image_path).exists() for c in chars_with_refs
        )
        checks.append(AuditCheck(
            name="character_reference_images",
            passed=chars_ok,
            message=(
                f"{len(chars_with_refs)} personagem(ns) com imagem de referência gerada."
                if chars_ok else "Algumas imagens de referência de personagens estão ausentes."
            ),
            severity="warning" if not chars_ok else "info",
        ))

    # ── 8. Sync áudio × vídeo por segmento ─────────────────────────────────
    out_of_sync = []
    for clip in clip_paths:
        if not clip.exists():
            continue
        seg_id = int(clip.stem.split("_")[1])
        tts = next((t for t in tts_results if t.segment_id == seg_id), None)
        if tts:
            clip_dur = _get_duration(clip)
            if tts.duration > 0 and clip_dur < tts.duration * 0.85:
                out_of_sync.append(seg_id)

    checks.append(AuditCheck(
        name="audio_video_sync",
        passed=not out_of_sync,
        message=(
            "Todos os clips têm duração compatível com o áudio." if not out_of_sync
            else f"Clips possivelmente fora de sync: {out_of_sync}"
        ),
        severity="warning" if out_of_sync else "info",
    ))

    # ── Resultado final ─────────────────────────────────────────────────────
    has_errors = any(c.severity == "error" and not c.passed for c in checks)

    report = AuditReport(
        passed=not has_errors,
        total_duration=total_duration,
        target_duration=target_duration,
        segments_total=len(roteiro.segments),
        segments_completed=len(generated_ids),
        checks=checks,
        failed_segments=sorted(set(failed_segments)),
    )

    _save_report(report)
    return report


# ---------------------------------------------------------------------------
# Helpers
# ---------------------------------------------------------------------------

def _get_duration(path: Path) -> float:
    try:
        result = subprocess.run(
            ["ffprobe", "-v", "quiet", "-print_format", "json",
             "-show_format", str(path)],
            capture_output=True, text=True, check=True,
        )
        return float(json.loads(result.stdout)["format"]["duration"])
    except Exception:
        return 0.0


def _check_srt_coverage(srt_path: Path, total_duration: float) -> float:
    """Calcula a fração do vídeo coberta por legendas."""
    covered = 0.0
    content = srt_path.read_text(encoding="utf-8")

    for line in content.splitlines():
        if "-->" in line:
            parts = line.split("-->")
            try:
                start = _srt_to_seconds(parts[0].strip())
                end   = _srt_to_seconds(parts[1].strip())
                covered += max(0.0, end - start)
            except Exception:
                continue

    return min(covered / max(total_duration, 1.0), 1.0)


def _srt_to_seconds(t: str) -> float:
    t = t.replace(",", ".")
    parts = t.split(":")
    h, m, s = float(parts[0]), float(parts[1]), float(parts[2])
    return h * 3600 + m * 60 + s


def _save_report(report: AuditReport) -> None:
    from datetime import datetime
    ts = datetime.now().strftime("%Y%m%d_%H%M%S")
    path = config.LOGS_DIR / f"audit_{ts}.json"
    path.write_text(report.model_dump_json(indent=2), encoding="utf-8")
