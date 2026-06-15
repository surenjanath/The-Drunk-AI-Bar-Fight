from django.urls import path

from . import views

app_name = "bar"

urlpatterns = [
    path("", views.landing, name="landing"),
    path("login/", views.login_view, name="login"),
    path("logout/", views.logout_view, name="logout"),

    path("bar/", views.terminal, name="terminal"),
    path("bar/start/", views.start_debate, name="start_debate"),
    path("bar/stream/<int:debate_id>/", views.stream, name="stream"),
    path("bar/audience/<int:debate_id>/", views.audience_comment,
         name="audience_comment"),
    path("bar/stop/<int:debate_id>/", views.stop_debate, name="stop_debate"),
    path("bar/random-topic/", views.random_topic, name="random_topic"),

    path("config/", views.configuration, name="config"),
    path("ollama/test/", views.test_ollama, name="test_ollama"),

    path("studio/", views.agent_studio, name="agent_studio"),
    path("studio/new/", views.agent_edit, name="agent_new"),
    path("studio/<int:pk>/", views.agent_edit, name="agent_edit"),
    path("studio/<int:pk>/delete/", views.agent_delete, name="agent_delete"),

    path("hall/", views.hall_of_fame, name="hall_of_fame"),
    path("hall/<int:debate_id>/save/", views.hall_save, name="hall_save"),
    path("hall/<int:debate_id>/vote/", views.hall_vote, name="hall_vote"),
    path("replay/<int:debate_id>/", views.replay, name="replay"),
    path("replay/<int:debate_id>/data/", views.replay_data, name="replay_data"),
]
