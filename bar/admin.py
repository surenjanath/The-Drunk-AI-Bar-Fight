from django.contrib import admin

from .models import Agent, Debate, SystemSettings, Turn


@admin.register(Agent)
class AgentAdmin(admin.ModelAdmin):
    list_display = ("display_name", "archetype", "base_slur_level",
                    "voice_profile", "is_active", "order")
    list_editable = ("order", "is_active")
    prepopulated_fields = {"slug": ("display_name",)}
    search_fields = ("display_name", "persona_prompt")


class TurnInline(admin.TabularInline):
    model = Turn
    extra = 0
    fields = ("index", "display_name", "physical_action", "slur_level",
              "is_system", "dialogue")
    readonly_fields = fields


@admin.register(Debate)
class DebateAdmin(admin.ModelAdmin):
    list_display = ("id", "topic", "status", "used_ai",
                    "in_hall_of_fame", "votes", "created_at")
    list_filter = ("status", "used_ai", "in_hall_of_fame")
    search_fields = ("topic",)
    inlines = [TurnInline]


@admin.register(SystemSettings)
class SystemSettingsAdmin(admin.ModelAdmin):
    list_display = ("__str__", "crewai_enabled", "ollama_model",
                    "tts_enabled", "max_turns")
