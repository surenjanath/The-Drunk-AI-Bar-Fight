/* Procedural dive-bar ambience — crowd murmur + occasional glass clink.
   No external audio files required. Ducks when dialogue TTS plays. */

(function (global) {
  "use strict";

  var ctx = null;
  var master = null;
  var murmur = null;
  var clinkTimer = null;
  var enabled = true;
  var started = false;
  var BASE_VOL = 0.14;
  var DUCK_VOL = 0.04;

  function ensureCtx() {
    if (ctx) return ctx;
    var AC = global.AudioContext || global.webkitAudioContext;
    if (!AC) return null;
    ctx = new AC();
    master = ctx.createGain();
    master.gain.value = BASE_VOL;
    master.connect(ctx.destination);
    return ctx;
  }

  function startMurmur() {
    if (!ctx || murmur) return;
    var bufferSize = 2 * ctx.sampleRate;
    var noise = ctx.createBuffer(1, bufferSize, ctx.sampleRate);
    var data = noise.getChannelData(0);
    var last = 0;
    for (var i = 0; i < bufferSize; i++) {
      var white = Math.random() * 2 - 1;
      last = (last + 0.02 * white) / 1.02;
      data[i] = last * 3.5;
    }
    var src = ctx.createBufferSource();
    src.buffer = noise;
    src.loop = true;
    var filter = ctx.createBiquadFilter();
    filter.type = "bandpass";
    filter.frequency.value = 420;
    filter.Q.value = 0.6;
    var trem = ctx.createGain();
    trem.gain.value = 0.35;
    src.connect(filter);
    filter.connect(trem);
    trem.connect(master);
    src.start(0);
    murmur = { src: src, trem: trem };
    // Slow swell like a restless crowd.
    (function pulse() {
      if (!murmur || !ctx) return;
      var t = ctx.currentTime;
      murmur.trem.gain.cancelScheduledValues(t);
      murmur.trem.gain.setValueAtTime(0.28, t);
      murmur.trem.gain.linearRampToValueAtTime(0.42, t + 2.8);
      murmur.trem.gain.linearRampToValueAtTime(0.3, t + 5.6);
      setTimeout(pulse, 5600);
    })();
  }

  function clink() {
    if (!ctx || !enabled) return;
    var t = ctx.currentTime;
    var osc = ctx.createOscillator();
    var g = ctx.createGain();
    osc.type = "sine";
    osc.frequency.setValueAtTime(1800 + Math.random() * 900, t);
    osc.frequency.exponentialRampToValueAtTime(600, t + 0.08);
    g.gain.setValueAtTime(0.0001, t);
    g.gain.exponentialRampToValueAtTime(0.06, t + 0.01);
    g.gain.exponentialRampToValueAtTime(0.0001, t + 0.12);
    osc.connect(g);
    g.connect(master);
    osc.start(t);
    osc.stop(t + 0.15);
  }

  function scheduleClinks() {
    clearTimeout(clinkTimer);
    if (!enabled) return;
    clinkTimer = setTimeout(function () {
      if (Math.random() < 0.55) clink();
      scheduleClinks();
    }, 4000 + Math.random() * 8000);
  }

  function setVolume(v) {
    if (master) master.gain.value = v;
  }

  function start() {
    if (started) return;
    if (!ensureCtx()) return;
    if (ctx.state === "suspended") ctx.resume();
    startMurmur();
    scheduleClinks();
    started = true;
  }

  function stop() {
    enabled = false;
    clearTimeout(clinkTimer);
    if (master) setVolume(0);
  }

  function toggle() {
    enabled = !enabled;
    if (!started && enabled) start();
    setVolume(enabled ? BASE_VOL : 0);
    if (enabled) scheduleClinks();
    else clearTimeout(clinkTimer);
    return enabled;
  }

  function duck() {
    if (!enabled || !master) return;
    setVolume(DUCK_VOL);
  }

  function unduck() {
    if (!enabled || !master) return;
    setVolume(BASE_VOL);
  }

  global.BarAmbience = {
    start: start,
    stop: stop,
    toggle: toggle,
    duck: duck,
    unduck: unduck,
    isEnabled: function () { return enabled; },
  };
})(window);
