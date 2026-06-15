/* The Drunk AI Bar Fight — terminal controller.
   SSE -> turn queue -> synchronized (audio + ASCII frames + text crawl).
   All dialogue is live AI; agents cut each other off; the Bartender judges. */

(function () {
  "use strict";

  const A = window.BarAscii;
  const cfg = window.BAR_CFG || {};
  const $ = function (id) { return document.getElementById(id); };
  const stage = $("stage"), crawl = $("crawl");
  const startBtn = $("startBtn"), stopBtn = $("stopBtn");
  const topicInput = $("topic"), statusEl = $("streamStatus");
  const audienceInput = $("audienceInput"), audienceBtn = $("audienceBtn");
  const tensionBar = $("tensionBar"), tensionVal = $("tensionVal");
  const verdictBox = $("verdict"), ollamaChip = $("ollamaChip");
  const musicBtn = $("musicBtn");
  const topicLock = $("topicLock"), topicAnchorText = $("topicAnchorText");
  const topicOpener = $("topicOpener");
  const copyBtn = $("copyBtn");
  const jumpBtn = $("jumpBtn");
  const beatLabel = $("beatLabel");
  const roundLabel = $("roundLabel");
  const simmerIndicator = $("simmerIndicator");
  const comfortBtn = $("comfortBtn");
  const AMB = window.BarAmbience;
  let transcriptLog = [];
  let streamLive = false;
  let crawlPinned = true;

  const BEAT_LABELS = {
    opening: "OPENING", clash: "CLASH", escalate: "ESCALATING",
    climax: "CLIMAX", last_call: "LAST CALL",
  };
  const SPEAKER_GLYPH = {
    "Aggressive Andy": "⚔", "Reasonable Rita": "◎", "Dumb Dave": "?", "The Bartender": "☕",
  };

  const FRAME_MS = 100, MIN_LINE_MS = 200, MS_PER_CHAR = 10;
  const GAP_MS = 0, INTERRUPT_GAP_MS = 0;

  const ACTION_LABELS = {
    idle: "", table_slam: "SLAMS TABLE", point_finger: "POINTS",
    drink: "TAKES A SWIG", stumble: "STUMBLES", throw_chair: "THROWS CHAIR",
    shrug: "SHRUGS", facepalm: "FACEPALMS", fists_up: "FISTS UP",
    fall_over: "FALLS OVER", victory: "WINS",
  };

  let queue = [], processing = false, source = null, currentDebateId = null;
  let tension = 0;

  function csrf() {
    const m = document.cookie.match(/csrftoken=([^;]+)/);
    return m ? m[1] : "";
  }
  function setStatus(text, on) {
    if (!statusEl) return;
    statusEl.textContent = text;
    statusEl.className = "chip " + (on ? "on" : "off");
  }
  function fighterFor(id) {
    return stage ? stage.querySelector('[data-speaker="' + id + '"]') : null;
  }
  function fighterByName(name) {
    return stage ? stage.querySelector('[data-name="' + (name || "") + '"]') : null;
  }
  function setDrunkMeter(fighter, level) {
    if (!fighter) return;
    const bar = fighter.querySelector(".meter > i");
    const drunkVal = fighter.querySelector(".drunk-val");
    const slur = Math.max(0, Math.min(10, level || 0));
    if (bar) bar.style.width = (slur * 10) + "%";
    if (drunkVal) drunkVal.textContent = slur + "/10";
  }
  function restPose(f) {
    f.classList.remove("speaking");
    const bub = f.querySelector("[data-bubble]");
    if (bub) { bub.textContent = ""; bub.classList.remove("show"); }
    f.querySelector("pre").textContent = A.poseFor(f.dataset.avatar, "idle", 0).join("\n");
    const al = f.querySelector("[data-action]"); if (al) al.textContent = "";
    setDrunkMeter(f, parseInt(f.dataset.baseSlur || "0", 10));
    if (stage) stage.classList.remove("has-active");
  }
  function restAll() {
    if (!stage) return;
    stage.querySelectorAll(".fighter").forEach(function (f) {
      f.classList.remove("winner"); restPose(f);
    });
  }
  function sleep(ms) { return new Promise(function (r) { setTimeout(r, ms); }); }
  function interruptPending() { return queue.length > 0 && queue[0].interrupt; }

  function setTension(v) {
    tension = Math.max(0, Math.min(100, v));
    if (tensionBar) tensionBar.style.width = tension + "%";
    if (tensionVal) tensionVal.textContent = Math.round(tension) + "%";
  }

  async function checkOllama() {
    if (!ollamaChip || !cfg.ollamaTestUrl) return;
    try {
      const d = await (await fetch(cfg.ollamaTestUrl)).json();
      if (d.online) {
        ollamaChip.className = "chip on";
        ollamaChip.innerHTML = '<span class="led"></span>OLLAMA ✓ ' + (d.model || "");
      } else {
        ollamaChip.className = "chip off";
        ollamaChip.innerHTML = '<span class="led"></span>OLLAMA OFFLINE';
      }
    } catch (e) {
      ollamaChip.className = "chip off";
      ollamaChip.innerHTML = '<span class="led"></span>OLLAMA ?';
    }
  }

  function updateHud(turn) {
    if (beatLabel && turn && turn.beat) {
      beatLabel.textContent = BEAT_LABELS[turn.beat] || turn.beat.toUpperCase();
    }
    if (roundLabel && turn && turn.round) {
      roundLabel.textContent = "ROUND " + turn.round;
    }
  }

  function setSimmer(on) {
    if (!simmerIndicator) return;
    simmerIndicator.hidden = !on;
  }

  function scrollCrawlIfPinned() {
    if (!crawl) return;
    if (crawlPinned) crawl.scrollTop = crawl.scrollHeight;
  }

  function showBubble(fighter, text) {
    const bub = fighter && fighter.querySelector("[data-bubble]");
    if (!bub) return;
    bub.textContent = (text || "").slice(0, 120);
    bub.classList.add("show");
  }

  async function typeLine(turn, durationMs, instant) {
    const wrap = document.createElement("div");
    wrap.className = "line" + (turn.is_system ? " system" : "");
    if (turn.interrupt) wrap.classList.add("interrupt");
    if (turn.topic_opener) wrap.classList.add("topic-opener-line");

    const glyph = document.createElement("span");
    glyph.className = "glyph";
    glyph.textContent = SPEAKER_GLYPH[turn.display_name] || "▸";

    const who = document.createElement("span");
    who.className = "who";
    who.style.color = turn.accent_color || "var(--phosphor)";
    who.textContent = turn.display_name + ": ";

    const txt = document.createElement("span");
    txt.className = "txt cursor";

    const act = ACTION_LABELS[turn.physical_action];
    if (act) {
      const badge = document.createElement("span");
      badge.className = "act-badge";
      badge.textContent = "[" + act + "] ";
      wrap.appendChild(glyph);
      wrap.appendChild(who);
      wrap.appendChild(badge);
      wrap.appendChild(txt);
    } else {
      wrap.appendChild(glyph);
      wrap.appendChild(who);
      wrap.appendChild(txt);
    }
    crawl.appendChild(wrap);

    if (instant) {
      txt.textContent = turn.dialogue || "";
      txt.classList.remove("cursor");
      crawl.scrollTop = crawl.scrollHeight;
      scrollCrawlIfPinned();
      return false;
    }

    const words = (turn.dialogue || "").split(" ");
    const per = Math.max(16, Math.floor(durationMs / Math.max(1, words.length)));
    let out = "";
    for (let i = 0; i < words.length; i++) {
      out += (i ? " " : "") + words[i];
      txt.textContent = out;
      scrollCrawlIfPinned();
      if (i > 0 && i < words.length - 1 && interruptPending()) {
        txt.textContent = out + "—!";
        txt.classList.remove("cursor");
        return true;
      }
      await sleep(per);
    }
    txt.classList.remove("cursor");
    return false;
  }

  async function playTurn(turn) {
    setSimmer(false);
    updateHud(turn);
    const fighter = fighterFor(turn.speaker_id) || fighterFor("agent_bartender");
    if (stage) stage.classList.add("has-active");
    if (fighter) {
      fighter.classList.add("speaking");
      showBubble(fighter, turn.dialogue);
      setDrunkMeter(fighter, turn.slur_level || 0);
      fighter.dataset.baseSlur = String(turn.slur_level || 0);
      const al = fighter.querySelector("[data-action]");
      if (al) al.textContent = ACTION_LABELS[turn.physical_action] || "";
    }
    if (!turn.is_system) {
      const target = (turn.slur_level || 0) * 10 + (turn.interrupt ? 15 : 0);
      setTension(tension * 0.55 + Math.min(100, target) * 0.45);
    }

    let audio = null;
    let durationMs = Math.max(MIN_LINE_MS, (turn.dialogue || "").length * MS_PER_CHAR);
    const hasAudio = !!turn.audio_url;
    if (hasAudio) {
      if (AMB) AMB.duck();
      audio = new Audio(turn.audio_url);
      await new Promise(function (res) {
        audio.addEventListener("loadedmetadata", res, { once: true });
        audio.addEventListener("error", res, { once: true });
        setTimeout(res, 120);
      });
      if (audio.duration && isFinite(audio.duration))
        durationMs = Math.max(MIN_LINE_MS, audio.duration * 1000);
      audio.play().catch(function () {});
    }

    let frame = 0, anim = null;
    if (fighter) {
      const pre = fighter.querySelector("pre");
      const avatar = fighter.dataset.avatar;
      anim = setInterval(function () {
        pre.textContent = A.drunkMatrix(
          A.poseFor(avatar, turn.physical_action, frame++), turn.slur_level || 0);
      }, FRAME_MS);
    }

    const cut = await typeLine(turn, durationMs, hasAudio);
    if (cut && audio) { try { audio.pause(); } catch (e) {} }
    else if (audio && !audio.ended) {
      await new Promise(function (res) {
        audio.addEventListener("ended", res, { once: true });
      });
    }
    if (anim) clearInterval(anim);
    if (fighter) restPose(fighter);
    if (AMB) AMB.unduck();
    await sleep(interruptPending() ? INTERRUPT_GAP_MS : GAP_MS);
  }

  async function processQueue() {
    if (processing) return;
    processing = true;
    setSimmer(false);
    while (queue.length) { await playTurn(queue.shift()); }
    processing = false;
    if (streamLive && queue.length === 0) setSimmer(true);
  }

  function statBar(label, val, max) {
    const pct = Math.min(100, Math.round((val / Math.max(max, 1)) * 100));
    return '<div class="stat-row"><span class="stat-name">' + escapeHtml(label) +
      '</span><span class="stat-bar"><i style="width:' + pct + '%"></i></span>' +
      '<span class="stat-num">' + val + '</span></div>';
  }

  function showVerdict(winner, text, stats) {
    if (!verdictBox) return;
    banner("  ╔══════════════════════════╗\n  ║      L A S T   C A L L    ║\n  ╚══════════════════════════╝");
    $("verdictWinner").textContent = winner ? ("🏆 " + winner) : "🤷 Nobody wins a bar fight";
    $("verdictText").textContent = text || "";
    if (stats) {
      let maxLines = 1, html = "";
      Object.keys(stats).forEach(function (n) {
        maxLines = Math.max(maxLines, stats[n].lines || 0);
      });
      Object.keys(stats).forEach(function (n) {
        const s = stats[n];
        html += '<div class="stat-block"><b>' + escapeHtml(n) + "</b>";
        html += statBar("lines", s.lines, maxLines);
        html += statBar("interrupts", s.interrupts, 5);
        html += statBar("slams", s.slams, 4);
        html += "</div>";
      });
      $("verdictStats").innerHTML = html;
    }
    verdictBox.classList.add("show");
    if (stage) stage.classList.add("has-active");
    if (winner) {
      const f = fighterByName(winner);
      if (f) {
        f.classList.add("winner");
        let frame = 0;
        const pre = f.querySelector("pre");
        setInterval(function () {
          pre.textContent = A.poseFor(f.dataset.avatar, "victory", frame++).join("\n");
        }, 320);
      }
    }
  }

  function handlePayload(data) {
    if (data.event === "start") {
      const anchor = data.topic_anchor || data.topic;
      if (topicLock && topicAnchorText) {
        topicAnchorText.textContent = anchor;
        topicLock.hidden = false;
        topicLock.classList.add("live");
        setTimeout(function () { topicLock.classList.remove("live"); }, 6500);
      }
      if (topicOpener) {
        if (data.topic_setter) {
          topicOpener.textContent = data.topic_setter + " kicks it off";
          topicOpener.hidden = false;
        } else {
          topicOpener.hidden = true;
        }
      }
      if (topicInput && data.topic) topicInput.value = data.topic;
      transcriptLog = [];
      streamLive = true;
      if (beatLabel) beatLabel.textContent = "OPENING";
      if (roundLabel) roundLabel.textContent = "ROUND 1";
      const opener = data.topic_setter ? (" — " + data.topic_setter + " opens") : "";
      banner("// BRAWL #" + data.debate_id + opener + " :: " + anchor + " [LIVE AI]");
    } else if (data.event === "turn") {
      if (data.dialogue) {
        transcriptLog.push((data.display_name || "?") + ": " + data.dialogue);
      }
      queue.push(data); processQueue();
    } else if (data.event === "verdict") {
      const check = setInterval(function () {
        if (!processing && queue.length === 0) {
          clearInterval(check);
          showVerdict(data.winner, data.verdict, data.stats);
          setStatus(data.stopped ? "STOPPED" : "FINISHED", false);
          streamLive = false;
          setSimmer(false);
          endControls();
        }
      }, 150);
    } else if (data.event === "error") {
      streamLive = false;
      setSimmer(false);
      banner("!! " + data.message);
      setStatus("ERROR", false); endControls();
    }
  }

  function banner(text) {
    const div = document.createElement("div");
    div.className = "line system";
    div.innerHTML = '<span class="who">' + escapeHtml(text) + "</span>";
    crawl.appendChild(div); crawl.scrollTop = crawl.scrollHeight;
  }
  function escapeHtml(s) {
    return String(s).replace(/[&<>"]/g, function (c) {
      return { "&": "&amp;", "<": "&lt;", ">": "&gt;", '"': "&quot;" }[c];
    });
  }

  function liveControls() {
    startBtn.disabled = true; startBtn.classList.remove("live");
    if (stopBtn) { stopBtn.disabled = false; stopBtn.classList.add("live"); }
  }
  function endControls() {
    startBtn.disabled = false;
    if (stopBtn) { stopBtn.disabled = true; stopBtn.classList.remove("live"); }
  }

  async function startBrawl() {
    if (AMB) AMB.start();
    if (source) { source.close(); source = null; }
    queue = []; crawl.innerHTML = ""; restAll(); setTension(0);
    if (verdictBox) verdictBox.classList.remove("show");
    liveControls();
    setStatus("CONNECTING…", true);
    checkOllama();
    const body = new URLSearchParams();
    body.set("topic", topicInput ? topicInput.value : "");
    const resp = await fetch(cfg.startUrl, {
      method: "POST",
      headers: { "X-CSRFToken": csrf(), "Content-Type": "application/x-www-form-urlencoded" },
      body: body.toString(),
    });
    const json = await resp.json();
    currentDebateId = json.debate_id;
    setStatus("LIVE", true);
    banner("// the AI is thinking… (first line can take a few seconds)");
    source = new EventSource(cfg.streamUrlBase + currentDebateId + "/");
    source.onmessage = function (e) {
      try { handlePayload(JSON.parse(e.data)); } catch (err) {}
    };
    source.onerror = function () { if (source) { source.close(); source = null; } };
  }

  async function stopBrawl() {
    if (!currentDebateId) return;
    if (stopBtn) stopBtn.disabled = true;
    banner("// you yelled LAST CALL — wrapping it up…");
    await fetch(cfg.stopUrlBase + currentDebateId + "/", {
      method: "POST", headers: { "X-CSRFToken": csrf() },
    }).catch(function () {});
  }

  async function sendAudience() {
    if (!audienceInput || !currentDebateId) return;
    const comment = audienceInput.value.trim();
    if (!comment) return;
    await fetch(cfg.audienceUrlBase + currentDebateId + "/", {
      method: "POST",
      headers: { "X-CSRFToken": csrf(), "Content-Type": "application/x-www-form-urlencoded" },
      body: "comment=" + encodeURIComponent(comment),
    });
    audienceInput.value = "";
    banner("// you shouted: " + comment);
  }

  async function diceTopic() {
    const dice = document.querySelector(".chip-dice");
    if (dice) { dice.classList.add("loading"); dice.textContent = "🎲 THINKING…"; }
    try {
      const r = await fetch(cfg.randomTopicUrl + "?current=" +
                            encodeURIComponent(topicInput ? topicInput.value : ""));
      const d = await r.json();
      if (topicInput && d.topic) topicInput.value = d.topic;
      if (dice) {
        dice.textContent = d.ai ? "🎲 AI TOPIC ✓" : "🎲 AI TOPIC (offline)";
        setTimeout(function () { dice.textContent = "🎲 AI TOPIC"; }, 1800);
      }
    } catch (e) {
      if (dice) dice.textContent = "🎲 AI TOPIC";
    } finally {
      if (dice) dice.classList.remove("loading");
    }
  }

  function wireMusic() {
    if (!musicBtn || !AMB) return;
    musicBtn.addEventListener("click", function () {
      AMB.start();
      var on = AMB.toggle();
      musicBtn.className = "chip chip-btn " + (on ? "on" : "off");
      musicBtn.innerHTML = '<span class="led"></span>' + (on ? "♫ BAR" : "♫ MUTED");
    });
  }

  function wireComfort() {
    if (!comfortBtn) return;
    comfortBtn.addEventListener("click", function () {
      document.body.classList.toggle("comfort-mode");
      var on = document.body.classList.contains("comfort-mode");
      comfortBtn.className = "chip chip-btn " + (on ? "on" : "");
      comfortBtn.innerHTML = '<span class="led"></span>' + (on ? "CRT OFF" : "CRT");
    });
  }

  function wireJump() {
    if (!crawl) return;
    crawl.addEventListener("scroll", function () {
      const atBottom = crawl.scrollHeight - crawl.scrollTop - crawl.clientHeight < 40;
      crawlPinned = atBottom;
    });
    if (jumpBtn) {
      jumpBtn.addEventListener("click", function () {
        crawlPinned = true;
        crawl.scrollTop = crawl.scrollHeight;
      });
    }
  }

  function wireCopy() {
    if (!copyBtn) return;
    copyBtn.addEventListener("click", function () {
      const text = transcriptLog.join("\n");
      if (!text) return;
      navigator.clipboard.writeText(text).then(function () {
        copyBtn.textContent = "✓ COPIED";
        setTimeout(function () { copyBtn.textContent = "⎘ COPY"; }, 1400);
      }).catch(function () {});
    });
  }

  function wireChips() {
    const box = $("chips");
    if (!box) return;
    box.addEventListener("click", function (e) {
      const el = e.target.closest(".chip-topic");
      if (!el) return;
      if (el.dataset.dice) { diceTopic(); return; }
      if (el.dataset.topic && topicInput) topicInput.value = el.dataset.topic;
    });
  }

  async function bootSequence() {
    const lines = [
      "> booting THE DRUNK AI BAR FIGHT…",
      "> connecting to local AI cores …",
      "> calibrating drunk matrix … OK",
      "> wiping last night off the floor … OK",
      "> ready. pick a topic and hit START THE BRAWL.",
    ];
    for (let i = 0; i < lines.length; i++) {
      const div = document.createElement("div");
      div.className = "line boot-line";
      div.textContent = lines[i];
      crawl.appendChild(div); crawl.scrollTop = crawl.scrollHeight;
      await sleep(240);
      div.classList.add("done");
    }
  }

  async function replay(turns, topic, winner, verdict) {
    queue = []; crawl.innerHTML = ""; restAll(); setTension(0);
    if (verdictBox) verdictBox.classList.remove("show");
    banner("// REPLAY — " + topic);
    turns.forEach(function (t) { queue.push(t); });
    await processQueue();
    const check = setInterval(function () {
      if (!processing && queue.length === 0) {
        clearInterval(check);
        if (verdict) showVerdict(winner, verdict, null);
      }
    }, 150);
  }

  if (startBtn) startBtn.addEventListener("click", startBrawl);
  if (stopBtn) stopBtn.addEventListener("click", stopBrawl);
  if (audienceBtn) audienceBtn.addEventListener("click", sendAudience);
  if (audienceInput) audienceInput.addEventListener("keydown", function (e) {
    if (e.key === "Enter") sendAudience();
  });
  wireChips();
  wireMusic();
  wireComfort();
  wireJump();
  wireCopy();
  restAll();
  setTension(0);
  checkOllama();
  if (crawl) bootSequence();
  window.BarTerminal = { replay: replay, start: startBrawl };
})();
