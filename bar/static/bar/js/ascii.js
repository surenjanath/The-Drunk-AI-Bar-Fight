/* ASCII frame dictionary + Drunk Matrix sway.
   Avatars are pure text swapped inside <pre> tags — no DOM/CSS thrash.
   Uses portable ASCII so faces render on Windows / Edge / CRT fonts. */

(function (global) {
  "use strict";

  const REST = {
    brawler: [
      "   (>_<)   ",
      "  /|   |\\  ",
      "   |   |   ",
      "  _|   |_  ",
    ],
    scholar: [
      "   ( - - ) ",
      "  <)   (>  ",
      "   |   |   ",
      "  _|   |_  ",
    ],
    goon: [
      "   (@ @)   ",
      "  ~|   |~  ",
      "   |   |   ",
      "  _/   \\_  ",
    ],
    bartender: [
      "   (o_o)   ",
      "  =|###|=  ",
      "   |   |   ",
      "  _|   |_  ",
    ],
  };

  const ACTIONS = {
    table_slam: [
      ["  (>_<)ノ  ", "  /|   |\\  ", "  ┳━┳     ", "  _|   |_  "],
      ["  (>_<)ノ彡", "  /|   |\\  ", "   ╯︵ ┻━┻ ", "  _|   |_  "],
    ],
    throw_chair: [
      ["  (^_^)b   ", "  /|   |\\  ", "   ╯  []   ", "  _|   |_  "],
      ["  (^_^)b   ", "  /|   |\\  ", "     [] ╮  ", "  _|   |_  "],
    ],
    point_finger: [
      ["  (-_-)>>  ", "  /|   |\\  ", "   |   |   ", "  _|   |_  "],
      ["  (>_<)>>  ", "  /|   |\\  ", "   |   |   ", "  _|   |_  "],
    ],
    fists_up: [
      ["  >(•_•)<  ", "  \\|   |/  ", "   |   |   ", "  _|   |_  "],
      ["  >(•_•)<  ", "  \\|   |/  ", "   |   |   ", "  _|   |_  "],
    ],
    drink: [
      ["  (^_^)b   ", "  <)   (>  ", "   |   |   ", "  _|   |_  "],
      ["  (-_-)b~  ", "  <)   (>  ", "   |   |   ", "  _|   |_  "],
    ],
    stumble: [
      ["  ~(^_^)~  ", "  /|   |\\  ", "   \\   /   ", "  _/   \\_  "],
      ["  ~(^_^)~  ", "  /|   |\\  ", "   /   \\   ", "  _\\   /_  "],
    ],
    fall_over: [
      ["           ", "  x_x___   ", " (___)>>>  ", "           "],
      ["           ", "   ___x_x  ", "  <<<(___) ", "           "],
    ],
    shrug: [
      ["  \\(^_^)/  ", "   |   |   ", "   |   |   ", "  _|   |_  "],
    ],
    facepalm: [
      ["  (-_-)#   ", "  /|   |\\  ", "   |   |   ", "  _|   |_  "],
      ["  (>_<)#   ", "  /|   |\\  ", "   |   |   ", "  _|   |_  "],
    ],
    victory: [
      ["  \\(^o^)/  ", "  \\|   |/  ", "   |   |   ", "  _|   |_  "],
      ["  \\(^o^)/  ", "  \\|   |/  ", "   |   |   ", "  _/   \\_  "],
    ],
  };

  function poseFor(avatarKey, action, frameIdx) {
    if (action && ACTIONS[action]) {
      const seq = ACTIONS[action];
      return seq[frameIdx % seq.length];
    }
    return REST[avatarKey] || REST.brawler;
  }

  // Drunk Matrix: shift each line horizontally by a random offset scaled by
  // slur level, producing a swaying/wobbling avatar. Pure string padding.
  function drunkMatrix(lines, slurLevel) {
    if (!slurLevel || slurLevel <= 0) return lines.join("\n");
    const amp = Math.min(6, Math.ceil(slurLevel / 2));
    return lines
      .map(function (ln) {
        const shift = Math.round((Math.random() * 2 - 1) * amp);
        if (shift > 0) return " ".repeat(shift) + ln;
        if (shift < 0) return ln.slice(-shift);
        return ln;
      })
      .join("\n");
  }

  global.BarAscii = {
    REST: REST, ACTIONS: ACTIONS, poseFor: poseFor, drunkMatrix: drunkMatrix,
  };
})(window);
