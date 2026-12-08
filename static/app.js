import { applyMatches, parseMarkdown, plainNodes } from "./markdown.js";

const PREVIEW_LENGTH = 120;
const DEBOUNCE_MS = 300;
const COPY_FEEDBACK_MS = 1500;
const FLASH_MS = 1500;
const SCROLL_ATTEMPTS = 5;
const FAVORITES_ID = "__favoritas__";
const ORDER_KEY = "claude-chats:order";
const ORDERS = new Set(["recent", "oldest"]);
const TAGS = new Set([
  "p", "h1", "h2", "h3", "h4", "h5", "h6", "strong", "em", "del", "code", "pre", "span", "a",
  "ul", "ol", "li", "blockquote", "hr", "br", "table", "thead", "tbody", "tr", "th", "td",
]);
const ATTRS = new Set(["href", "target", "rel", "class", "start"]);
const SAFE_HREF = /^(https?:|mailto:)/i;

const $ = (id) => document.getElementById(id);
const els = {
  project: $("project"),
  search: $("search"),
  counter: $("counter"),
  prev: $("prev"),
  next: $("next"),
  list: $("sessions"),
  session: $("session"),
  order: $("order"),
};

const state = {
  project: "",
  query: "",
  lastSearched: "",
  sessionId: null,
  loadedId: null,
  loadedQuery: null,
  data: null,
  view: null,
  favorites: new Set(),
  order: readOrder(),
  marks: [],
  current: -1,
  listSeq: 0,
  sessionSeq: 0,
  debounce: null,
};

function readOrder() {
  try {
    const saved = localStorage.getItem(ORDER_KEY);
    return ORDERS.has(saved) ? saved : "recent";
  } catch {
    return "recent";
  }
}

function saveOrder(order) {
  try {
    localStorage.setItem(ORDER_KEY, order);
  } catch {
    return;
  }
}

function el(tag, className, text) {
  const node = document.createElement(tag);
  if (className) node.className = className;
  if (text != null) node.textContent = text;
  return node;
}

async function getJSON(url) {
  const response = await fetch(url);
  if (!response.ok) throw new Error(`HTTP ${response.status}`);
  return response.json();
}

const DATE_FORMAT = new Intl.DateTimeFormat("pt-BR", {
  day: "2-digit", month: "2-digit", year: "numeric", hour: "2-digit", minute: "2-digit",
});
const TIMESTAMP_FORMAT = new Intl.DateTimeFormat("pt-BR", {
  day: "2-digit", month: "2-digit", hour: "2-digit", minute: "2-digit", second: "2-digit",
});

async function sendJSON(method, url, body) {
  const response = await fetch(url, {
    method,
    headers: { "Content-Type": "application/json" },
    body: JSON.stringify(body),
  });
  if (!response.ok) throw new Error(`HTTP ${response.status}`);
  return response.json();
}

function formatDate(date) {
  return DATE_FORMAT.format(date).replace(",", "");
}

function formatTimestamp(timestamp) {
  const date = new Date(timestamp);
  if (Number.isNaN(date.getTime())) return "";
  return TIMESTAMP_FORMAT.format(date).replace(",", "");
}

function preview(text) {
  const line = text.split("\n").find((l) => l.trim()) || "";
  const trimmed = line.trim();
  return trimmed.length > PREVIEW_LENGTH ? trimmed.slice(0, PREVIEW_LENGTH) + "…" : trimmed;
}

function hasQuery() {
  return state.query.trim() !== "";
}

async function loadProjects() {
  try {
    const projects = await getJSON("/api/projects");
    for (const p of projects) {
      const option = el("option", null, `${p.label} (${p.sessions})`);
      option.value = p.key;
      els.project.append(option);
    }
  } catch (error) {
    console.error(error);
  }
}

async function loadFavorites() {
  try {
    const { ids } = await getJSON("/api/favorites");
    state.favorites = new Set(ids);
  } catch (error) {
    console.error(error);
  }
}

async function loadList() {
  const seq = ++state.listSeq;
  const params = new URLSearchParams();
  if (state.project) params.set("project", state.project);
  if (state.query) params.set("q", state.query);
  try {
    const sessions = await getJSON(`/api/sessions?${params}`);
    if (seq === state.listSeq) renderList(sessions);
  } catch (error) {
    if (seq === state.listSeq) els.list.replaceChildren(el("p", "empty", `Erro ao carregar a lista (${error.message}).`));
  }
}

function renderList(sessions) {
  if (!sessions.length) {
    els.list.replaceChildren(el("p", "empty", "Nenhuma sessão encontrada"));
    return;
  }
  const fragment = document.createDocumentFragment();
  for (const s of sessions) {
    const item = el("button", "item");
    item.type = "button";
    item.dataset.id = s.id;
    if (s.id === state.sessionId) item.classList.add("active");
    const top = el("div", "item-top");
    top.append(el("span", "item-title", s.title));
    if (s.hits != null) top.append(el("span", "hits", String(s.hits)));
    const meta = el("div", "item-meta");
    if (s.id === FAVORITES_ID) {
      item.classList.add("favorites");
      meta.append(el("span", "item-project", `${s.count} ${s.count === 1 ? "mensagem" : "mensagens"}`));
    } else {
      if (!state.project) meta.append(el("span", "item-project", s.project_label));
      meta.append(el("span", "item-date", formatDate(new Date(s.mtime * 1000))));
    }
    item.append(top, meta);
    item.addEventListener("click", () => {
      if (hasQuery()) els.search.focus();
      openSession(s.id);
    });
    fragment.append(item);
  }
  els.list.replaceChildren(fragment);
}

function markActive() {
  for (const item of els.list.querySelectorAll(".item")) {
    item.classList.toggle("active", item.dataset.id === state.sessionId);
  }
}

async function openSession(id) {
  const loaded = id === state.sessionId && id === state.loadedId && state.view;
  if (loaded && state.query === state.loadedQuery) return;
  if (loaded) {
    refreshMatches(id);
    return;
  }
  const switching = id !== state.sessionId;
  state.sessionId = id;
  markActive();
  const seq = ++state.sessionSeq;
  if (switching) {
    state.marks = [];
    state.current = -1;
    updateCounter();
    els.session.replaceChildren(el("p", "empty", "Carregando…"));
  }
  const query = state.query;
  const params = new URLSearchParams({ id });
  if (query) params.set("q", query);
  try {
    const data = await getJSON(`/api/session?${params}`);
    if (seq !== state.sessionSeq) return;
    showLoaded(id, data, query);
    goTo(0);
  } catch (error) {
    if (seq !== state.sessionSeq) return;
    state.loadedId = null;
    state.data = null;
    state.view = null;
    state.marks = [];
    updateCounter();
    els.session.replaceChildren(el("p", "empty", `Erro ao abrir a sessão (${error.message}).`));
  }
}

function showLoaded(id, data, query) {
  state.sessionId = id;
  markActive();
  renderSession(data);
  state.loadedId = id;
  state.loadedQuery = query;
}

async function refreshMatches(id) {
  const seq = ++state.sessionSeq;
  const query = state.query;
  const blocks = state.view.blocks;
  try {
    let perBlock = blocks.map(() => []);
    if (query.trim()) {
      const params = new URLSearchParams({ id, q: query });
      perBlock = (await getJSON(`/api/matches?${params}`)).matches;
    }
    if (seq !== state.sessionSeq) return;
    if (perBlock.length !== blocks.length) {
      state.loadedId = null;
      openSession(id);
      return;
    }
    updateMatches(perBlock);
    state.loadedQuery = query;
    goTo(0);
  } catch (error) {
    if (seq !== state.sessionSeq) return;
    console.error(error);
  }
}

function buildDom(nodes, parent, occurrences) {
  for (const node of nodes) {
    if (node.type === "text") {
      if (node.mark === undefined) {
        parent.append(node.text);
      } else {
        const mark = el("mark", null, node.text);
        (occurrences[node.mark] ||= []).push(mark);
        parent.append(mark);
      }
      continue;
    }
    const child = document.createElement(TAGS.has(node.tag) ? node.tag : "span");
    for (const [name, value] of Object.entries(node.attrs || {})) {
      if (!ATTRS.has(name) || (name === "href" && !SAFE_HREF.test(value))) continue;
      child.setAttribute(name, String(value));
    }
    buildDom(node.children, child, occurrences);
    parent.append(child);
  }
}

function fillBody(body, block) {
  const nodes = block.markdown ? parseMarkdown(block.text) : plainNodes(block.text);
  const occurrences = [];
  body.replaceChildren();
  buildDom(applyMatches(nodes, block.matches), body, occurrences);
  if (block.markdown) addCodeCopyButtons(body);
  return occurrences;
}

function addCodeCopyButtons(body) {
  for (const pre of body.querySelectorAll("pre")) {
    const code = pre.querySelector("code");
    if (!code) continue;
    const wrapper = el("div", "code-block");
    pre.replaceWith(wrapper);
    wrapper.append(pre, copyButton(code.textContent, "Copiar o código"));
  }
}

async function copyText(text) {
  if (navigator.clipboard && window.isSecureContext) {
    try {
      await navigator.clipboard.writeText(text);
      return true;
    } catch {
      return copyWithTextarea(text);
    }
  }
  return copyWithTextarea(text);
}

function copyWithTextarea(text) {
  const area = document.createElement("textarea");
  area.value = text;
  area.setAttribute("readonly", "");
  area.style.position = "fixed";
  area.style.opacity = "0";
  document.body.append(area);
  area.select();
  let copied = false;
  try {
    copied = document.execCommand("copy");
  } catch {
    copied = false;
  }
  area.remove();
  return copied;
}

function copyButton(text, title = "Copiar o texto sem formatação") {
  const button = el("button", "copy", "Copiar");
  button.type = "button";
  button.title = title;
  let timer = null;
  button.addEventListener("click", async (event) => {
    event.preventDefault();
    event.stopPropagation();
    const copied = await copyText(text);
    button.textContent = copied ? "Copiado" : "Não copiou";
    button.classList.toggle("done", copied);
    clearTimeout(timer);
    timer = setTimeout(() => {
      button.textContent = "Copiar";
      button.classList.remove("done");
    }, COPY_FEEDBACK_MS);
  });
  return button;
}

function favoriteId(block, sessionId) {
  if (!block.uid) return null;
  return `${block.source ? block.source.session_id : sessionId}/${block.uid}`;
}

function setStar(button, on) {
  button.textContent = on ? "★" : "☆";
  button.classList.toggle("on", on);
  button.title = on ? "Remover das favoritas" : "Favoritar";
}

function starButton(block, sessionId) {
  const id = favoriteId(block, sessionId);
  const button = el("button", "star");
  button.type = "button";
  button.dataset.fav = id;
  setStar(button, state.favorites.has(id));
  button.addEventListener("click", async (event) => {
    event.preventDefault();
    event.stopPropagation();
    const on = state.favorites.has(id);
    try {
      if (on) {
        await sendJSON("DELETE", "/api/favorites", { id });
        state.favorites.delete(id);
      } else {
        await sendJSON("POST", "/api/favorites", {
          session_id: block.source ? block.source.session_id : sessionId,
          uid: block.uid,
        });
        state.favorites.add(id);
      }
    } catch (error) {
      button.title = `Não deu certo (${error.message})`;
      return;
    }
    for (const other of document.querySelectorAll(".star")) {
      if (other.dataset.fav === id) setStar(other, state.favorites.has(id));
    }
    loadList();
    if (on && state.sessionId === FAVORITES_ID && state.view) removeFromView(id);
  });
  return button;
}

function sourceLine(block) {
  const line = el("div", "source");
  const { session_title: title, project_label: project } = block.source;
  line.append(el("span", null, `de ${title || block.source.session_id}${project ? ` · ${project}` : ""}`));
  const jump = el("button", "jump", "Ir pra conversa");
  jump.type = "button";
  jump.addEventListener("click", () => jumpTo(jump, block.source.session_id, block.uid));
  line.append(jump);
  return line;
}

function headerButtons(block, sessionId) {
  const buttons = [copyButton(block.text)];
  if (block.uid) buttons.push(starButton(block, sessionId));
  return buttons;
}

function renderBlock(block, view, index) {
  const body = el("div", block.markdown ? "text md" : "text");
  view.bodies[index] = body;
  view.occurrences[index] = fillBody(body, block);
  const time = block.timestamp ? formatTimestamp(block.timestamp) : "";
  const className = `block kind-${block.kind}`;
  const extra = block.source ? [sourceLine(block)] : [];
  if (block.collapsed && !block.source) {
    const details = el("details", className);
    const summary = el("summary");
    summary.append(el("span", "label", block.label), el("span", "preview", preview(block.text)));
    if (time) summary.append(el("span", "time", time));
    summary.append(...headerButtons(block, view.sessionId));
    details.append(summary, body);
    view.containers[index] = details;
    return details;
  }
  const section = el("section", className);
  const head = el("div", "head");
  head.append(el("span", "label", block.label));
  if (time) head.append(el("span", "time", time));
  head.append(...headerButtons(block, view.sessionId));
  section.append(head, ...extra, body);
  view.containers[index] = section;
  return section;
}

function removeFromView(id) {
  const blocks = state.view.blocks;
  const index = blocks.findIndex((b) => favoriteId(b, FAVORITES_ID) === id);
  if (index === -1) return;
  state.view.containers[index].remove();
  for (const list of [blocks, state.view.bodies, state.view.occurrences, state.view.containers]) list.splice(index, 1);
  state.view.order = blocks.map((_, i) => i);
  if (state.order === "recent") state.view.order.reverse();
  const meta = els.session.querySelector(".session-header .meta");
  if (meta) meta.textContent = `${blocks.length} ${blocks.length === 1 ? "mensagem" : "mensagens"}`;
  collectMarks();
  updateCounter();
}

function nextFrame() {
  return new Promise((resolve) => requestAnimationFrame(() => requestAnimationFrame(resolve)));
}

async function scrollToTop(element) {
  for (let attempt = 0; attempt < SCROLL_ATTEMPTS; attempt++) {
    element.scrollIntoView({ block: "start" });
    await nextFrame();
    const offset = element.getBoundingClientRect().top - els.session.getBoundingClientRect().top;
    if (Math.abs(offset) < 2) return;
  }
}

function replaceWithNotice(button, text) {
  button.replaceWith(el("span", "jump-notice", text));
}

async function jumpTo(button, sessionId, uid) {
  button.disabled = true;
  const query = state.query;
  const params = new URLSearchParams({ id: sessionId });
  if (query) params.set("q", query);
  let data;
  try {
    const response = await fetch(`/api/session?${params}`);
    if (response.status === 404) {
      replaceWithNotice(button, "A sessão original não existe mais.");
      return;
    }
    if (!response.ok) throw new Error(`HTTP ${response.status}`);
    data = await response.json();
  } catch (error) {
    button.disabled = false;
    button.title = `Não deu certo (${error.message})`;
    return;
  }
  const index = data.blocks.findIndex((b) => b.uid === uid);
  if (index === -1) {
    replaceWithNotice(button, "A mensagem não está mais na sessão original.");
    return;
  }
  state.sessionSeq++;
  showLoaded(sessionId, data, query);
  const target = state.view.containers[index];
  if (target.tagName === "DETAILS") target.open = true;
  for (let d = target.parentElement?.closest("details"); d; d = d.parentElement?.closest("details")) {
    d.open = true;
  }
  const after = state.marks.findIndex((pieces) => target.contains(pieces[0])
    || target.compareDocumentPosition(pieces[0]) & Node.DOCUMENT_POSITION_FOLLOWING);
  state.current = (after === -1 ? state.marks.length : after) - 1;
  updateCounter();
  target.classList.add("flash");
  await scrollToTop(target);
  setTimeout(() => target.classList.remove("flash"), FLASH_MS);
}

function renderSession(data) {
  const fragment = document.createDocumentFragment();
  const header = el("header", "session-header");
  const count = data.blocks.length;
  const meta = data.id === FAVORITES_ID
    ? `${count} ${count === 1 ? "mensagem" : "mensagens"}`
    : [data.project_label, formatDate(new Date(data.mtime * 1000))].filter(Boolean).join(" · ");
  header.append(el("h1", null, data.title), el("div", "meta", meta));
  fragment.append(header);
  const order = data.blocks.map((_, i) => i);
  if (state.order === "recent") order.reverse();
  const view = { sessionId: data.id, blocks: data.blocks, order, bodies: [], occurrences: [], containers: [] };
  let groupName = null;
  let groupNode = null;
  for (const index of order) {
    const block = data.blocks[index];
    let parent = fragment;
    if (block.group) {
      if (block.group !== groupName) {
        groupName = block.group;
        groupNode = el("details", "group");
        groupNode.append(el("summary", null, block.group));
        fragment.append(groupNode);
      }
      parent = groupNode;
    } else {
      groupName = null;
      groupNode = null;
    }
    parent.append(renderBlock(block, view, index));
  }
  els.session.scrollTop = 0;
  els.session.replaceChildren(fragment);
  state.data = data;
  state.view = view;
  collectMarks();
}

function updateMatches(perBlock) {
  const view = state.view;
  perBlock.forEach((matches, index) => {
    const block = view.blocks[index];
    if (!block.matches.length && !matches.length) return;
    block.matches = matches;
    view.occurrences[index] = fillBody(view.bodies[index], block);
  });
  collectMarks();
}

function collectMarks() {
  state.marks = state.view.order.flatMap((index) => state.view.occurrences[index]);
  state.current = -1;
}

function goTo(index) {
  const total = state.marks.length;
  if (!total) {
    updateCounter();
    return;
  }
  for (const piece of state.marks[state.current] || []) piece.classList.remove("current");
  state.current = ((index % total) + total) % total;
  const pieces = state.marks[state.current];
  for (const piece of pieces) piece.classList.add("current");
  const mark = pieces[0];
  for (let d = mark.parentElement.closest("details"); d; d = d.parentElement?.closest("details")) {
    d.open = true;
  }
  mark.scrollIntoView({ block: "center" });
  updateCounter();
}

function updateCounter() {
  if (!state.sessionId || !hasQuery()) {
    els.counter.textContent = "";
  } else if (!state.marks.length) {
    els.counter.textContent = "0 resultados";
  } else {
    els.counter.textContent = `${state.current + 1} / ${state.marks.length}`;
  }
}

function runSearch() {
  clearTimeout(state.debounce);
  state.debounce = null;
  state.lastSearched = state.query;
  loadList();
  if (state.sessionId) openSession(state.sessionId);
  else updateCounter();
}

els.search.addEventListener("input", () => {
  state.query = els.search.value;
  clearTimeout(state.debounce);
  state.debounce = setTimeout(runSearch, DEBOUNCE_MS);
});

els.search.addEventListener("keydown", (event) => {
  if (event.key !== "Enter") return;
  event.preventDefault();
  if (state.query !== state.lastSearched || state.debounce) {
    runSearch();
    return;
  }
  goTo(state.current + (event.shiftKey ? -1 : 1));
});

els.prev.addEventListener("click", () => goTo(state.current - 1));
els.next.addEventListener("click", () => goTo(state.current + 1));

els.order.value = state.order;
els.order.addEventListener("change", () => {
  state.order = ORDERS.has(els.order.value) ? els.order.value : "recent";
  saveOrder(state.order);
  if (state.data) {
    renderSession(state.data);
    goTo(0);
  }
});

els.project.addEventListener("change", () => {
  state.project = els.project.value;
  loadList();
});

document.addEventListener("keydown", (event) => {
  if ((event.ctrlKey || event.metaKey) && event.key.toLowerCase() === "f") {
    event.preventDefault();
    els.search.focus();
    els.search.select();
  }
});

els.list.replaceChildren(el("p", "empty", "Carregando sessões…"));
loadFavorites();
loadProjects();
loadList();
