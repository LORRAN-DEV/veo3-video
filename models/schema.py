"""
Modelos de dados centrais do pipeline.
Todos os agentes trocam dados usando esses modelos validados pelo Pydantic.
"""

from __future__ import annotations
from typing import Literal, Optional
from pydantic import BaseModel, Field


# ---------------------------------------------------------------------------
# Pesquisa e Ideia (IdeaCreator)
# ---------------------------------------------------------------------------

class YouTubeReference(BaseModel):
    """Vídeo popular encontrado no YouTube durante a pesquisa de referências."""
    title: str
    view_count: int
    duration_seconds: int
    channel: str
    url: str
    tags: list[str] = Field(default_factory=list)


class IdeaCard(BaseModel):
    """
    Ideia original gerada após análise do que já existe e performa no YouTube.
    Objetivo: criar algo novo com bases validadas pelo público.
    """
    topic: str
    original_angle: str         # diferencial — o que torna este vídeo único
    hook: str                   # frase de abertura que prende nos primeiros 10s
    target_audience: str
    narrative_style: str        # ex: "documentário reflexivo, 3 perspectivas narrativas"
    estimated_duration_min: int
    key_themes: list[str]
    references: list[YouTubeReference]
    research_query: str


# ---------------------------------------------------------------------------
# Personagens (CharacterCreator)
# ---------------------------------------------------------------------------

class CharacterAppearance(BaseModel):
    """Descrição visual 100% fixada — usada em todos os prompts do personagem."""
    age_range: str
    physical_description: str   # traços faciais, cor de cabelo, altura, compleição
    clothing: str                # vestimenta específica do período e papel
    distinctive_features: str   # elemento único que o diferencia visualmente
    art_style: str               # ex: "pintura a óleo realista, paleta terrosa"


class Character(BaseModel):
    """Personagem histórico ou ficcional com identidade visual fixada."""
    id: str                                       # slug único, ex: "romulo_augustulo"
    name: str                                     # ex: "Rômulo Augústulo"
    role: str                                     # papel histórico/narrativo
    period: str                                   # ex: "Século V d.C."
    appearance: CharacterAppearance
    reference_image_path: Optional[str] = None   # imagem gerada como âncora visual
    visual_prompt_token: str = ""                # bloco pronto p/ injetar em prompts de cena


class CharacterBible(BaseModel):
    """Bíblia visual do episódio — todos os personagens + estilo global."""
    episode_topic: str
    visual_style: str   # estilo aplicado a todo o vídeo
    characters: list[Character]

    def get(self, character_id: str) -> Optional[Character]:
        for c in self.characters:
            if c.id == character_id:
                return c
        return None

    def token_for(self, character_id: str) -> str:
        """Retorna o visual_prompt_token de um personagem, ou string vazia."""
        c = self.get(character_id)
        return c.visual_prompt_token if c else ""


# ---------------------------------------------------------------------------
# Roteiro (Storyteller)
# ---------------------------------------------------------------------------

class Segment(BaseModel):
    """Um bloco de narração + cena visual correspondente."""
    id: int
    voice: Literal["1st", "2nd", "3rd"]
    text: str                                           # texto narrado
    scene_description: str                              # descrição da cena visual
    characters: list[str] = Field(default_factory=list) # IDs de Character
    mood: str = "neutral"


class Roteiro(BaseModel):
    topic: str
    target_duration_min: int
    segments: list[Segment]


# ---------------------------------------------------------------------------
# Prompts de vídeo (PromptGenerator)
# ---------------------------------------------------------------------------

class VideoPrompt(BaseModel):
    segment_id: int
    prompt: str
    mode: Literal["text-to-video", "image-to-video"] = "text-to-video"
    reference_image_path: Optional[str] = None


# ---------------------------------------------------------------------------
# TTS (TTSAgent)
# ---------------------------------------------------------------------------

class WordTimestamp(BaseModel):
    word: str
    start: float   # segundos desde o início do segmento
    end: float


class TTSResult(BaseModel):
    segment_id: int
    audio_path: str
    duration: float
    timestamps: list[WordTimestamp]


# ---------------------------------------------------------------------------
# Auditoria (Auditor)
# ---------------------------------------------------------------------------

class AuditCheck(BaseModel):
    name: str
    passed: bool
    message: str
    severity: Literal["error", "warning", "info"] = "info"


class AuditReport(BaseModel):
    passed: bool
    total_duration: float
    target_duration: float
    segments_total: int
    segments_completed: int
    checks: list[AuditCheck]
    failed_segments: list[int] = Field(default_factory=list)
