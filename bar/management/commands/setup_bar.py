"""Bootstrap the bar: admin user, default roster, AI-on settings."""

from django.contrib.auth import get_user_model
from django.core.management.base import BaseCommand

from bar.agents.personas import DEFAULT_ROSTER
from bar.models import Agent, SystemSettings


class Command(BaseCommand):
    help = "Create the admin user, default agent roster, and settings."

    def add_arguments(self, parser):
        parser.add_argument("--reset-roster", action="store_true",
                            help="Delete and recreate the default roster.")

    def handle(self, *args, **opts):
        User = get_user_model()
        if not User.objects.filter(username="admin").exists():
            User.objects.create_superuser("admin", "admin@bar.local", "admin123")
            self.stdout.write(self.style.SUCCESS("Created admin / admin123"))
        else:
            self.stdout.write("Admin user already exists.")

        # The bar runs on live AI only — enable it by default.
        s = SystemSettings.load()
        if not s.crewai_enabled:
            s.crewai_enabled = True
            s.save(update_fields=["crewai_enabled"])
        self.stdout.write("System settings ready (AI agents enabled).")

        if opts["reset_roster"]:
            Agent.objects.filter(
                slug__in=[r["slug"] for r in DEFAULT_ROSTER]).delete()

        SYNC_FIELDS = ("persona_prompt", "voice_profile", "voice_rate",
                       "voice_pitch", "allowed_tools")
        created = refreshed = 0
        for row in DEFAULT_ROSTER:
            obj, was_created = Agent.objects.get_or_create(
                slug=row["slug"], defaults=row)
            created += int(was_created)
            if not was_created:
                changed = False
                for f in SYNC_FIELDS:
                    if getattr(obj, f) != row[f]:
                        setattr(obj, f, row[f])
                        changed = True
                if changed:
                    obj.save(update_fields=list(SYNC_FIELDS))
                    refreshed += 1
        self.stdout.write(self.style.SUCCESS(
            f"Roster ready ({created} created, {refreshed} refreshed, "
            f"{Agent.objects.count()} total)."))
        self.stdout.write(self.style.SUCCESS(
            "The bar is open. Make sure Ollama is running, then head to /"))
