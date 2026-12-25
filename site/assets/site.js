// The pages work without this file: tabs become a list and the search box does nothing.
const spanish = document.documentElement.lang === "es";
const say = (en, es) => (spanish ? es : en);

// Tabs, from the panels' own titles.
for (const group of document.querySelectorAll(".tabs")) {
  const panels = [...group.querySelectorAll(":scope > .panel")];
  const list = document.createElement("div");
  list.className = "tablist";
  list.setAttribute("role", "tablist");
  const tabs = panels.map((panel) => {
    const tab = document.createElement("button");
    tab.type = "button";
    tab.textContent = panel.dataset.tab;
    tab.id = `tab-${panel.id}`;
    tab.setAttribute("role", "tab");
    tab.setAttribute("aria-controls", panel.id);
    panel.setAttribute("role", "tabpanel");
    panel.setAttribute("aria-labelledby", tab.id);
    list.append(tab);
    return tab;
  });
  const show = (chosen) => {
    panels.forEach((panel, i) => {
      panel.hidden = i !== chosen;
      tabs[i].setAttribute("aria-selected", i === chosen);
      tabs[i].tabIndex = i === chosen ? 0 : -1;
    });
  };
  tabs.forEach((tab, i) => tab.addEventListener("click", () => show(i)));
  list.addEventListener("keydown", (event) => {
    const step = { ArrowRight: 1, ArrowLeft: -1 }[event.key];
    if (!step) return;
    const next = (tabs.indexOf(document.activeElement) + step + tabs.length) % tabs.length;
    show(next);
    tabs[next].focus();
  });
  group.prepend(list);
  group.classList.add("on");
  const linked = panels.findIndex((panel) => `#${panel.id}` === location.hash);
  show(Math.max(0, linked));
}

for (const block of document.querySelectorAll("pre[data-copy]")) {
  const button = document.createElement("button");
  button.type = "button";
  button.className = "copy";
  button.textContent = say("Copy", "Copiar");
  button.addEventListener("click", async () => {
    try {
      await navigator.clipboard.writeText(block.innerText);
      button.textContent = say("Copied", "Copiado");
    } catch {
      getSelection().selectAllChildren(block);
      button.textContent = say("Selected", "Seleccionado");
    }
    setTimeout(() => (button.textContent = say("Copy", "Copiar")), 2000);
  });
  const box = document.createElement("div");
  box.className = "code";
  block.replaceWith(box);
  box.append(block, button);
}

// A link to one tool opens it.
const openLinked = () => {
  const linked = location.hash && document.getElementById(location.hash.slice(1));
  if (linked?.tagName === "DETAILS") linked.open = true;
};
addEventListener("hashchange", openLinked);
openLinked();

// The server's search, in unitedstats/core/search.py. tests/test_site.py compares them.
function plain(word) {
  if (word.length > 4 && word.endsWith("ies")) return word.slice(0, -3) + "y";
  if (word.length > 5 && word.endsWith("ches")) return word.slice(0, -2);
  if (word.length > 6 && /(iones|ores|anes|ades|ales)$/.test(word)) return word.slice(0, -2);
  if (word.length > 3 && word.endsWith("s") && !/(ss|us|is)$/.test(word)) return word.slice(0, -1);
  return word;
}

function best(index, question) {
  const text = question.toLowerCase().normalize("NFKD").replace(/\p{M}/gu, "");
  const asked = new Set();
  for (const found of text.match(/[\p{L}\p{N}]{2,}/gu) ?? []) {
    if (index.stop.includes(found)) continue;
    const word = plain(found);
    const key = Object.hasOwn(index.known, word) ? word : word.replace(/a$/, "o");
    const put = Object.hasOwn(index.known, key) ? index.known[key] : [word];
    put.forEach((each) => asked.add(each));
  }
  const scores = index.counts.map(() => 0);
  for (const word of asked) {
    const counts = index.counts.map((count) => (Object.hasOwn(count, word) ? count[word] : 0));
    const holding = counts.filter(Boolean).length;
    const rarity = Math.log(1 + (counts.length - holding + 0.5) / (holding + 0.5));
    counts.forEach((n, i) => {
      scores[i] += (rarity * n * (index.repeat + 1)) / (n + index.norms[i]);
    });
  }
  return scores
    .map((score, i) => [score, index.names[i]])
    .filter(([score]) => score > 0)
    .sort((a, b) => b[0] - a[0])
    .map(([, name]) => name);
}

const field = document.getElementById("q");
if (field) {
  const index = JSON.parse(document.getElementById("index").textContent);
  const all = document.getElementById("all");
  const results = document.getElementById("results");
  const found = document.getElementById("found");
  const search = () => {
    const asked = field.value.trim();
    results.replaceChildren();
    all.hidden = Boolean(asked);
    found.textContent = "";
    if (!asked) return;
    const names = best(index, asked).slice(0, 8);
    found.textContent = names.length ? found.dataset.some : found.dataset.none;
    for (const name of names) {
      const copy = document.getElementById(name).cloneNode(true);
      copy.removeAttribute("id");
      copy.lang = "en";
      results.append(copy);
    }
  };
  field.addEventListener("input", search);
  field.form.addEventListener("submit", (event) => event.preventDefault());
  for (const example of document.querySelectorAll(".tries button")) {
    example.addEventListener("click", () => {
      field.value = example.textContent;
      search();
    });
  }
}
