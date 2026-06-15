"""Data model for The Drunk AI Bar Fight.

Persists the agent roster, debate config, and full transcripts so arguments
can be replayed (the "Transcript Hall of Fame").
"""

from __future__ import annotations

import json

from django.conf import settings
from django.db import models
from django.utils import timezone


AVATAR_CHOICES = [
    ("brawler", "Brawler"),
    ("scholar", "Scholar"),
    ("goon", "Goon"),
    ("bartender", "Bartender"),
]

ARCHETYPE_CHOICES = [
    ("aggressive", "The Aggressive"),
    ("reasonable", "The Reasonable"),
    ("dumb", "The Dumb"),
    ("custom", "Custom"),
]

PHYSICAL_ACTIONS = [
    "idle", "table_slam", "point_finger", "drink", "stumble",
    "throw_chair", "shrug", "facepalm", "fists_up", "fall_over",
]


class Agent(models.Model):
    """A barfly persona in the roster (the 'Agent Studio')."""

    slug = models.SlugField(max_length=64, unique=True)
    display_name = models.CharField(max_length=80)
    archetype = models.CharField(
        max_length=20, choices=ARCHETYPE_CHOICES, default="custom"
    )
    persona_prompt = models.TextField(
        help_text="System prompt defining this agent's personality and stance."
    )
    voice_profile = models.CharField(
        max_length=80, default="en-US-GuyNeural",
        help_text="Edge-TTS voice id, e.g. en-US-GuyNeural.",
    )
    voice_rate = models.CharField(max_length=12, default="+0%")
    voice_pitch = models.CharField(max_length=12, default="+0Hz")
    allowed_tools = models.JSONField(default=list, blank=True)
    base_slur_level = models.PositiveSmallIntegerField(default=3)
    avatar_key = models.CharField(
        max_length=20, choices=AVATAR_CHOICES, default="brawler"
    )
    accent_color = models.CharField(max_length=16, default="#a3e635")
    order = models.PositiveSmallIntegerField(default=0)
    is_active = models.BooleanField(default=True)
    created_at = models.DateTimeField(auto_now_add=True)

    class Meta:
        ordering = ["order", "id"]

    def __str__(self) -> str:
        return f"{self.display_name} ({self.get_archetype_display()})"

    @property
    def speaker_id(self) -> str:
        return f"agent_{self.slug}"

    @property
    def tool_list(self) -> list:
        if isinstance(self.allowed_tools, list):
            return self.allowed_tools
        try:
            return json.loads(self.allowed_tools or "[]")
        except (TypeError, ValueError):
            return []


class Debate(models.Model):
    """One bar argument session."""

    STATUS = [
        ("idle", "Idle"),
        ("running", "Running"),
        ("finished", "Finished"),
        ("failed", "Failed"),
    ]

    topic = models.CharField(max_length=240)
    status = models.CharField(max_length=12, choices=STATUS, default="idle")
    max_turns = models.PositiveSmallIntegerField(default=12)
    used_ai = models.BooleanField(default=False)
    created_at = models.DateTimeField(auto_now_add=True)
    finished_at = models.DateTimeField(null=True, blank=True)
    created_by = models.ForeignKey(
        settings.AUTH_USER_MODEL, null=True, blank=True,
        on_delete=models.SET_NULL,
    )

    # Outcome
    winner_name = models.CharField(max_length=80, blank=True)
    verdict_text = models.TextField(blank=True)

    # Hall of Fame
    in_hall_of_fame = models.BooleanField(default=False)
    hall_title = models.CharField(max_length=160, blank=True)
    votes = models.PositiveIntegerField(default=0)

    class Meta:
        ordering = ["-created_at"]

    def __str__(self) -> str:
        return f"#{self.pk} {self.topic[:48]}"

    def mark_finished(self):
        self.status = "finished"
        self.finished_at = timezone.now()
        self.save(update_fields=["status", "finished_at"])


class Turn(models.Model):
    """A single line of dialogue (the strict output schema, persisted)."""

    debate = models.ForeignKey(
        Debate, related_name="turns", on_delete=models.CASCADE
    )
    index = models.PositiveIntegerField(default=0)
    agent = models.ForeignKey(
        Agent, null=True, blank=True, on_delete=models.SET_NULL
    )
    speaker_id = models.CharField(max_length=80)
    display_name = models.CharField(max_length=80)
    dialogue = models.TextField()
    physical_action = models.CharField(max_length=40, default="idle")
    slur_level = models.PositiveSmallIntegerField(default=0)
    accent_color = models.CharField(max_length=16, default="#a3e635")
    avatar_key = models.CharField(max_length=20, default="brawler")
    is_system = models.BooleanField(default=False)
    audio_url = models.CharField(max_length=300, blank=True)
    created_at = models.DateTimeField(auto_now_add=True)

    class Meta:
        ordering = ["debate_id", "index"]

    def __str__(self) -> str:
        return f"{self.display_name}: {self.dialogue[:40]}"

    def to_payload(self) -> dict:
        return {
            "speaker_id": self.speaker_id,
            "display_name": self.display_name,
            "dialogue": self.dialogue,
            "physical_action": self.physical_action,
            "slur_level": self.slur_level,
            "accent_color": self.accent_color,
            "avatar_key": self.avatar_key,
            "is_system": self.is_system,
            "audio_url": self.audio_url,
            "index": self.index,
        }


class SystemSettings(models.Model):
    """Singleton runtime config editable from the Configuration Hub."""

    crewai_enabled = models.BooleanField(default=False)
    ollama_base_url = models.CharField(
        max_length=200, default="http://127.0.0.1:11434"
    )
    ollama_model = models.CharField(max_length=80, default="llama3.2")
    tts_enabled = models.BooleanField(default=True)
    tts_engine = models.CharField(max_length=20, default="edge")
    default_topic = models.CharField(
        max_length=240, default="Did humans actually land on the Moon?"
    )
    max_turns = models.PositiveSmallIntegerField(default=12)
    bartender_every = models.PositiveSmallIntegerField(default=4)
    updated_at = models.DateTimeField(auto_now=True)

    class Meta:
        verbose_name = "System settings"
        verbose_name_plural = "System settings"

    def __str__(self) -> str:
        return "Bar configuration"

    @classmethod
    def load(cls) -> "SystemSettings":
        obj, _ = cls.objects.get_or_create(pk=1)
        return obj
