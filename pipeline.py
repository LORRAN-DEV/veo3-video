"""
Pipeline Principal — Orquestrador
-----------------------------------
Executa todos os agentes em sequência, exibe progresso e salva o resultado.

Uso:
    python pipeline.py                              # modo test, tópico padrão
    python pipeline.py --topic "Revolução Francesa" # tópico customizado
    python pipeline.py --mode prod                  # usa APIs reais
    python pipeline.py --dry-run                    # mostra o plano sem executar
"""

import argparse
import json
import os
import sys
import time
from datetime import datetime
from pathlib import Path

from rich.console import Console
from rich.panel import Panel
from rich.rule import Rule
from rich.table import Table

# Aplica o modo antes de importar config
def _apply_mode(mode: str):
    os.environ["PIPELINE_MODE"] = mode

console = Console()


# ---------------------------------------------------------------------------
# Etapas do pipeline
# ---------------------------------------------------------------------------

def step_idea(topic: str) -> "IdeaCard":
    from agents import idea_creator
    console.print("\n[bold cyan]① Criador de Ideias[/] — pesquisando referências e gerando ideia original...")
    idea = idea_creator.run(topic)
    console.print(f"  [green]✓[/] Ângulo: {idea.original_angle[:80]}")
    console.print(f"  [green]✓[/] Hook: {idea.hook[:80]}")
    return idea


def step_storyteller(idea: "IdeaCard") -> "Roteiro":
    from agents import storyteller
    console.print("\n[bold cyan]② Storyteller[/] — gerando roteiro segmentado...")
    roteiro = storyteller.run(idea)
    console.print(f"  [green]✓[/] {len(roteiro.segments)} segmentos criados")
    for s in roteiro.segments:
        voice_label = {"1st": "1ª pessoa", "2nd": "2ª pessoa", "3rd": "3ª pessoa"}[s.voice]
        console.print(f"     [{s.id:02d}] [{voice_label}] {s.text[:70]}...")
    return roteiro


def step_characters(roteiro: "Roteiro") -> "CharacterBible":
    from agents import character_creator
    console.print("\n[bold cyan]③ Criador de Personagens[/] — construindo bíblia visual...")
    bible = character_creator.run(roteiro)

    if bible.characters:
        for c in bible.characters:
            ref = "✓ imagem ref." if c.reference_image_path else "sem ref."
            console.print(f"  [green]✓[/] {c.name} ({c.role}) — {ref}")
    else:
        console.print("  [dim]Nenhum personagem identificado neste roteiro.[/]")

    character_creator.save(bible)
    return bible


def step_prompts(roteiro: "Roteiro", bible: "CharacterBible") -> "list[VideoPrompt]":
    from agents import prompt_generator
    console.print("\n[bold cyan]④ Gerador de Prompts[/] — criando prompts cinematográficos...")
    prompts = prompt_generator.run(roteiro, bible)
    modes = {"text-to-video": 0, "image-to-video": 0}
    for p in prompts:
        modes[p.mode] += 1
    console.print(f"  [green]✓[/] {len(prompts)} prompts | text-to-video: {modes['text-to-video']} | image-to-video: {modes['image-to-video']}")
    return prompts


def step_tts(roteiro: "Roteiro") -> "list[TTSResult]":
    from agents import tts as tts_agent
    console.print("\n[bold cyan]⑤ TTS — Narração[/] — sintetizando áudio de cada segmento...")
    results = []
    total_dur = 0.0

    for seg in roteiro.segments:
        result = tts_agent.run(seg.id, seg.text)
        results.append(result)
        total_dur += result.duration
        console.print(f"  [green]✓[/] Segmento {seg.id:02d} — {result.duration:.1f}s")

    console.print(f"  [bold]Duração total de narração: {total_dur:.1f}s ({total_dur/60:.1f} min)[/]")
    return results


def step_images(prompts: "list[VideoPrompt]") -> None:
    from agents import image_generator
    console.print("\n[bold cyan]⑥ Gerador de Imagens[/] — criando frame base de cada cena...")

    for vp in prompts:
        path = image_generator.generate(vp.prompt, vp.segment_id)
        console.print(f"  [green]✓[/] Segmento {vp.segment_id:02d} — {path.name}")


def step_videos(
    prompts: "list[VideoPrompt]",
    tts_results: "list[TTSResult]",
) -> "list[Path]":
    from agents import video_generator
    console.print("\n[bold cyan]⑦ Gerador de Vídeo[/] — animando cada cena...")
    clip_paths = []

    tts_map = {t.segment_id: t for t in tts_results}

    for vp in prompts:
        tts = tts_map.get(vp.segment_id)
        if not tts:
            console.print(f"  [yellow]⚠[/] Segmento {vp.segment_id} sem áudio — pulado")
            continue

        path = video_generator.generate(vp, tts)
        clip_paths.append(path)
        console.print(f"  [green]✓[/] Segmento {vp.segment_id:02d} — {path.name}")

    return clip_paths


def step_assembly(
    clip_paths: "list[Path]",
    tts_results: "list[TTSResult]",
) -> "tuple[Path, Path]":
    from agents import assembly
    console.print("\n[bold cyan]⑧ Montagem[/] — concatenando clips, gerando SRT e queimando legendas...")
    final_video, srt_path = assembly.run(clip_paths, tts_results)
    console.print(f"  [green]✓[/] Vídeo: {final_video}")
    console.print(f"  [green]✓[/] SRT:   {srt_path}")
    return final_video, srt_path


def step_audit(
    roteiro: "Roteiro",
    bible: "CharacterBible",
    clip_paths: "list[Path]",
    tts_results: "list[TTSResult]",
    final_video: "Path",
    srt_path: "Path",
) -> "AuditReport":
    from agents import auditor
    console.print("\n[bold cyan]⑨ Auditor[/] — verificando qualidade do produto final...")
    report = auditor.run(roteiro, bible, clip_paths, tts_results, final_video, srt_path)

    for check in report.checks:
        icon = "[green]✓[/]" if check.passed else ("[red]✗[/]" if check.severity == "error" else "[yellow]⚠[/]")
        console.print(f"  {icon} {check.name}: {check.message}")

    return report


# ---------------------------------------------------------------------------
# Resumo final
# ---------------------------------------------------------------------------

def print_final_summary(report: "AuditReport", final_video: "Path", elapsed: float):
    status = "[bold green]APROVADO[/]" if report.passed else "[bold red]COM FALHAS[/]"

    table = Table(title="Relatório de Auditoria", show_lines=True)
    table.add_column("Verificação", style="cyan")
    table.add_column("Status", justify="center")
    table.add_column("Detalhe")

    for c in report.checks:
        if c.passed:
            status_cell = "[green]OK[/]"
        elif c.severity == "error":
            status_cell = "[red]ERRO[/]"
        else:
            status_cell = "[yellow]AVISO[/]"
        table.add_row(c.name, status_cell, c.message[:80])

    console.print()
    console.print(table)
    console.print()
    console.print(Panel(
        f"Status: {status}\n"
        f"Vídeo:  {final_video}\n"
        f"Duração: {report.total_duration:.1f}s ({report.total_duration/60:.1f} min)\n"
        f"Segmentos: {report.segments_completed}/{report.segments_total}\n"
        f"Tempo total do pipeline: {elapsed:.0f}s",
        title="Resultado Final",
        border_style="green" if report.passed else "red",
    ))

    if report.failed_segments:
        console.print(f"\n[red]Segmentos com falha:[/] {report.failed_segments}")
        console.print("[dim]Reexecute o pipeline para regenerar apenas os segmentos falhos.[/]")


# ---------------------------------------------------------------------------
# Main
# ---------------------------------------------------------------------------

def main():
    parser = argparse.ArgumentParser(description="Pipeline de geração de vídeos com IA")
    parser.add_argument("--topic",   default="A Queda do Império Romano", help="Tópico do vídeo")
    parser.add_argument("--mode",    default="test", choices=["test", "prod"], help="Modo de operação")
    parser.add_argument("--dry-run", action="store_true", help="Mostra o plano sem executar")
    args = parser.parse_args()

    _apply_mode(args.mode)

    import config  # reimporta após setar o modo

    console.print(Rule("[bold blue]Pipeline de Geração de Vídeo com IA[/]"))
    console.print(f"  Modo:   [bold]{config.MODE.upper()}[/]")
    console.print(f"  Tópico: {args.topic}")
    console.print(f"  Saída:  {config.FINAL_DIR}")

    if args.dry_run:
        console.print("\n[yellow]Modo DRY-RUN — nenhuma chamada externa será feita.[/]")
        console.print("Etapas que seriam executadas:")
        steps = [
            "① IdeaCreator  → pesquisa YouTube + gera IdeaCard",
            "② Storyteller  → gera Roteiro segmentado",
            "③ CharCreator  → constrói CharacterBible + imagens de ref.",
            "④ PromptGen    → cria VideoPrompts com tokens de personagem",
            "⑤ TTS          → sintetiza narração + timestamps",
            "⑥ ImageGen     → gera frame base (Pollinations / DALL-E)",
            "⑦ VideoGen     → anima cada frame (FFmpeg / Veo3)",
            "⑧ Assembly     → concatena, gera SRT, queima legendas",
            "⑨ Auditor      → valida duração, cobertura, sync",
        ]
        for s in steps:
            console.print(f"  [dim]{s}[/]")
        return

    start = time.time()

    try:
        idea       = step_idea(args.topic)
        roteiro    = step_storyteller(idea)
        bible      = step_characters(roteiro)
        prompts    = step_prompts(roteiro, bible)
        tts_res    = step_tts(roteiro)
        _          = step_images(prompts)
        clip_paths = step_videos(prompts, tts_res)
        final, srt = step_assembly(clip_paths, tts_res)
        report     = step_audit(roteiro, bible, clip_paths, tts_res, final, srt)

        print_final_summary(report, final, time.time() - start)

    except KeyboardInterrupt:
        console.print("\n[yellow]Pipeline interrompido pelo usuário.[/]")
        sys.exit(0)
    except Exception as e:
        console.print(f"\n[bold red]Erro crítico:[/] {e}")
        import traceback
        console.print(traceback.format_exc())
        sys.exit(1)


if __name__ == "__main__":
    main()
