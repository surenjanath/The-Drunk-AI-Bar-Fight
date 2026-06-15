from django.conf import settings


def branding(request):
    """Expose bar branding + AI status to every template."""
    return {
        "BAR_NAME": "THE DRUNK AI BAR FIGHT",
        "BAR_TAGLINE": "three intoxicated intelligences, one terrible argument",
        "CREWAI_ENABLED": getattr(settings, "CREWAI_ENABLED", False),
        "TTS_ENABLED": getattr(settings, "TTS_ENABLED", True),
    }
