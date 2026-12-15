// Find in transcript: highlights matching words and steps between them.
import { $, reducedMotion } from "./dom.js";
import { t, tn } from "./i18n.js";
import { state } from "./state.js";

let matches = []; // word nodes, in reading order
let activeMatch = -1;

// Case- and diacritics-insensitive (also drops Hebrew niqqud, which are combining marks).
const fold = (text) => text.normalize("NFD").replace(/\p{M}/gu, "").toLocaleLowerCase();

export function runFind() {
  const kept = matches[activeMatch];
  for (const node of $("segments").querySelectorAll(".word.match")) node.classList.remove("match", "active");
  matches = [];
  const query = fold($("find").value.trim());
  if (query) {
    for (const row of state.rows) {
      for (const word of row.words) {
        if (!fold(word.node.textContent).includes(query)) continue;
        word.node.classList.add("match");
        matches.push(word.node);
      }
    }
  }
  activeMatch = matches.indexOf(kept);
  if (activeMatch >= 0) matches[activeMatch].classList.add("active");
  renderFindCount();
}

export function renderFindCount() {
  const typed = $("find").value.trim() !== "";
  $("find-count").textContent = !typed ? "" : matches.length ? tn("find.count", matches.length) : t("find.none");
}

export function stepMatch(delta) {
  if (!matches.length) return;
  if (activeMatch >= 0) matches[activeMatch].classList.remove("active");
  const count = matches.length;
  activeMatch = activeMatch < 0 ? (delta > 0 ? 0 : count - 1) : (activeMatch + delta + count) % count;
  const node = matches[activeMatch];
  node.classList.add("active");
  node.scrollIntoView({ block: "center", behavior: reducedMotion() ? "auto" : "smooth" });
}
