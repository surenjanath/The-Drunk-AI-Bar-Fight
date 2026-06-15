"""Views: pages, the SSE debate stream, config hub, agent studio, hall of fame."""

from __future__ import annotations

import json
import random as _random

from django.contrib import messages
from django.contrib.auth import authenticate, login, logout
from django.contrib.auth.decorators import login_required
from django.http import (HttpResponseBadRequest, JsonResponse,
                         StreamingHttpResponse)
from django.shortcuts import get_object_or_404, redirect, render
from django.views.decorators.http import require_POST

from .agents import ollama_client
from .agents import conversation
from .agents import topics as topic_bank
from .forms import AgentForm, SystemSettingsForm
from .models import Agent, Debate, Turn
from .services import debate_engine
from .services.config import runtime_config


# --- Public pages -----------------------------------------------------------
def landing(request):
    return render(request, "bar/landing.html", {
        "roster": Agent.objects.filter(is_active=True),
        "hall": Debate.objects.filter(in_hall_of_fame=True)[:5],
    })


def login_view(request):
    if request.user.is_authenticated:
        return redirect("bar:terminal")
    if request.method == "POST":
        user = authenticate(
            request,
            username=request.POST.get("username"),
            password=request.POST.get("password"),
        )
        if user:
            login(request, user)
            return redirect("bar:terminal")
        messages.error(request, "ACCESS DENIED — bad credentials.")
    return render(request, "bar/login.html")


def logout_view(request):
    logout(request)
    return redirect("bar:landing")


# --- The bar (main stage) ---------------------------------------------------
@login_required
def terminal(request):
    cfg = runtime_config()
    chips = _random.sample(topic_bank.TOPICS, min(5, len(topic_bank.TOPICS)))
    return render(request, "bar/terminal.html", {
        "roster": Agent.objects.filter(is_active=True),
        "default_topic": cfg.default_topic,
        "topic_chips": chips,
        "cfg": cfg,
    })


@login_required
@require_POST
def start_debate(request):
    cfg = runtime_config()
    topic = conversation.normalize_debate_topic(
        (request.POST.get("topic") or cfg.default_topic).strip())
    debate = Debate.objects.create(
        topic=topic, max_turns=cfg.max_turns, created_by=request.user,
    )
    return JsonResponse({"debate_id": debate.id, "topic": debate.topic})


@login_required
def stream(request, debate_id):
    debate = get_object_or_404(Debate, pk=debate_id)

    def event_source():
        try:
            for payload in debate_engine.run_debate(debate):
                yield f"data: {json.dumps(payload)}\n\n"
        except Exception as exc:  # pragma: no cover
            yield f"data: {json.dumps({'event': 'error', 'message': str(exc)})}\n\n"

    resp = StreamingHttpResponse(event_source(),
                                 content_type="text/event-stream")
    resp["Cache-Control"] = "no-cache"
    resp["X-Accel-Buffering"] = "no"
    return resp


@login_required
@require_POST
def audience_comment(request, debate_id):
    comment = (request.POST.get("comment") or "").strip()
    if not comment:
        return HttpResponseBadRequest("empty")
    debate_engine.submit_audience_comment(debate_id, comment)
    return JsonResponse({"ok": True})


@login_required
@require_POST
def stop_debate(request, debate_id):
    debate_engine.request_stop(debate_id)
    return JsonResponse({"ok": True})


def random_topic(request):
    current = request.GET.get("current", "")
    result = topic_bank.generate_random_topic(exclude=current)
    return JsonResponse(result)


# --- Configuration Hub ------------------------------------------------------
@login_required
def configuration(request):
    cfg = runtime_config()
    if request.method == "POST":
        form = SystemSettingsForm(request.POST, instance=cfg)
        if form.is_valid():
            form.save()
            messages.success(request, "Bar configuration saved.")
            return redirect("bar:config")
    else:
        form = SystemSettingsForm(instance=cfg)
    return render(request, "bar/config.html", {"form": form, "cfg": cfg})


@login_required
def test_ollama(request):
    online = ollama_client.is_online()
    return JsonResponse({"online": online, "model": runtime_config().ollama_model})


# --- Agent Studio -----------------------------------------------------------
@login_required
def agent_studio(request):
    return render(request, "bar/agent_studio.html", {
        "agents": Agent.objects.all(),
    })


@login_required
def agent_edit(request, pk=None):
    instance = get_object_or_404(Agent, pk=pk) if pk else None
    if request.method == "POST":
        form = AgentForm(request.POST, instance=instance)
        if form.is_valid():
            form.save()
            messages.success(request, "Agent saved.")
            return redirect("bar:agent_studio")
    else:
        form = AgentForm(instance=instance)
    return render(request, "bar/agent_edit.html",
                  {"form": form, "agent": instance})


@login_required
@require_POST
def agent_delete(request, pk):
    get_object_or_404(Agent, pk=pk).delete()
    messages.success(request, "Agent removed from the roster.")
    return redirect("bar:agent_studio")


# --- Hall of Fame -----------------------------------------------------------
def hall_of_fame(request):
    return render(request, "bar/hall_of_fame.html", {
        "debates": Debate.objects.filter(in_hall_of_fame=True),
        "recent": Debate.objects.filter(status="finished")[:10],
    })


@login_required
@require_POST
def hall_save(request, debate_id):
    debate = get_object_or_404(Debate, pk=debate_id)
    debate.in_hall_of_fame = True
    debate.hall_title = (request.POST.get("title") or debate.topic)[:160]
    debate.save(update_fields=["in_hall_of_fame", "hall_title"])
    messages.success(request, "Inducted into the Hall of Fame.")
    return redirect("bar:hall_of_fame")


@require_POST
def hall_vote(request, debate_id):
    debate = get_object_or_404(Debate, pk=debate_id)
    debate.votes = (debate.votes or 0) + 1
    debate.save(update_fields=["votes"])
    return JsonResponse({"votes": debate.votes})


def replay(request, debate_id):
    debate = get_object_or_404(Debate, pk=debate_id)
    return render(request, "bar/terminal.html", {
        "roster": Agent.objects.filter(is_active=True),
        "replay_debate": debate,
        "default_topic": debate.topic,
        "topic_chips": _random.sample(topic_bank.TOPICS,
                                      min(5, len(topic_bank.TOPICS))),
        "cfg": runtime_config(),
    })


def replay_data(request, debate_id):
    debate = get_object_or_404(Debate, pk=debate_id)
    turns = [t.to_payload() for t in debate.turns.all()]
    return JsonResponse({
        "topic": debate.topic, "turns": turns,
        "winner": debate.winner_name, "verdict": debate.verdict_text,
    })
