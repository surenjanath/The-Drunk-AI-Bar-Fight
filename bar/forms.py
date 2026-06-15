from django import forms

from .models import Agent, SystemSettings


class AgentForm(forms.ModelForm):
    allowed_tools_csv = forms.CharField(
        required=False, label="Allowed tools",
        help_text="Comma-separated: web_search, wikipedia, conspiracy_db",
    )

    class Meta:
        model = Agent
        fields = [
            "display_name", "slug", "archetype", "persona_prompt",
            "voice_profile", "voice_rate", "voice_pitch",
            "base_slur_level", "avatar_key", "accent_color",
            "order", "is_active",
        ]
        widgets = {
            "persona_prompt": forms.Textarea(attrs={"rows": 5}),
        }

    def __init__(self, *args, **kwargs):
        super().__init__(*args, **kwargs)
        if self.instance and self.instance.pk:
            self.fields["allowed_tools_csv"].initial = ", ".join(
                self.instance.tool_list
            )

    def clean_allowed_tools_csv(self):
        raw = self.cleaned_data.get("allowed_tools_csv", "")
        return [t.strip() for t in raw.split(",") if t.strip()]

    def save(self, commit=True):
        obj = super().save(commit=False)
        obj.allowed_tools = self.cleaned_data.get("allowed_tools_csv", [])
        if commit:
            obj.save()
        return obj


class SystemSettingsForm(forms.ModelForm):
    class Meta:
        model = SystemSettings
        fields = [
            "crewai_enabled", "ollama_base_url", "ollama_model",
            "tts_enabled", "tts_engine", "default_topic",
            "max_turns", "bartender_every",
        ]
