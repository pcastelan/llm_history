const SAFE_URL = /^(https?:\/\/|mailto:)\S+$/i;
const PUNCT = /[!-\/:-@\[-`{-~]/;
const SPACE = /\s/;
const ALNUM = /[\p{L}\p{N}]/u;

function element(tag, children, attrs = {}) {
  return { type: "element", tag, attrs, children };
}

export function plainNodes(source) {
  return source ? [{ type: "text", text: source, start: 0, end: source.length }] : [];
}

function splitLines(source) {
  const lines = [];
  let offset = 0;
  for (const text of source.split("\n")) {
    lines.push({ text, offset });
    offset += text.length + 1;
  }
  return lines;
}

class Inline {
  constructor(lines) {
    this.lines = lines;
    this.starts = [];
    let pos = 0;
    for (const line of lines) {
      this.starts.push(pos);
      pos += line.text.length + 1;
    }
    this.s = lines.map((l) => l.text).join("\n");
    this.noCloser = new Map();
    this.closing = new Int32Array(this.s.length).fill(-1);
    const open = [];
    for (let k = 0; k < this.s.length; k++) {
      const c = this.s[k];
      if (c === "\\" && PUNCT.test(this.s[k + 1] || "")) k++;
      else if (c === "[") open.push(k);
      else if (c === "]" && open.length) this.closing[open.pop()] = k;
    }
  }

  sourceAt(v) {
    let lo = 0;
    let hi = this.starts.length - 1;
    while (lo < hi) {
      const mid = (lo + hi + 1) >> 1;
      if (this.starts[mid] <= v) lo = mid;
      else hi = mid - 1;
    }
    return this.lines[lo].offset + (v - this.starts[lo]);
  }

  emit(from, to, out) {
    let a = from;
    while (a < to) {
      const nl = this.s.indexOf("\n", a);
      const b = nl === -1 || nl >= to ? to : nl;
      if (b > a) {
        const start = this.sourceAt(a);
        out.push({ type: "text", text: this.s.slice(a, b), start, end: start + (b - a) });
      }
      if (b < to) out.push(element("br", []));
      a = b + 1;
    }
  }

  knownMiss(key, from) {
    return from >= (this.noCloser.get(key) ?? Infinity);
  }

  recordMiss(key, from) {
    this.noCloser.set(key, Math.min(from, this.noCloser.get(key) ?? Infinity));
  }

  runLength(i, ch) {
    let j = i;
    while (j < this.s.length && this.s[j] === ch) j++;
    return j - i;
  }

  codeClose(from, n, to) {
    const key = `\`${n}@${to}`;
    if (this.knownMiss(key, from)) return -1;
    let j = from;
    while (j < to) {
      const k = this.s.indexOf("`", j);
      if (k === -1 || k >= to) break;
      const m = this.runLength(k, "`");
      if (m === n && k + m <= to) return k;
      j = k + m;
    }
    this.recordMiss(key, from);
    return -1;
  }

  canClose(j, delim, contentStart) {
    if (j <= contentStart || SPACE.test(this.s[j - 1])) return false;
    if (delim[0] === "_") {
      const after = this.s[j + delim.length];
      if (after !== undefined && ALNUM.test(after)) return false;
    }
    return true;
  }

  findCloser(from, delim, to) {
    const key = `${delim}@${to}`;
    if (this.knownMiss(key, from)) return -1;
    const ch = delim[0];
    let j = from;
    while (j < to) {
      const c = this.s[j];
      if (c === "\\" && j + 1 < to && PUNCT.test(this.s[j + 1])) {
        j += 2;
      } else if (c === "`") {
        const n = this.runLength(j, "`");
        const close = this.codeClose(j + n, n, to);
        j = close === -1 ? j + n : close + n;
      } else if (c === ch) {
        const m = this.runLength(j, ch);
        const fits = delim.length === 1 ? m === 1 : m >= 2;
        if (fits && j + delim.length <= to && this.canClose(j, delim, from)) return j;
        j += m;
      } else {
        j++;
      }
    }
    this.recordMiss(key, from);
    return -1;
  }

  linkAt(i, to) {
    const k = this.closing[i];
    if (k === -1 || k >= to || this.s[k + 1] !== "(") return null;
    let parens = 0;
    let close = k + 1;
    for (; close < to; close++) {
      const c = this.s[close];
      if (c === "\n" || c === " ") return null;
      if (c === "(") parens++;
      else if (c === ")" && --parens === 0) break;
    }
    if (close >= to) return null;
    const url = this.s.slice(k + 2, close);
    if (!SAFE_URL.test(url)) return null;
    return { textEnd: k, url, end: close + 1 };
  }

  parse(from, to) {
    const out = [];
    let textStart = from;
    let i = from;
    const flush = (end) => {
      if (end > textStart) this.emit(textStart, end, out);
    };
    while (i < to) {
      const c = this.s[i];
      if (c === "\\" && i + 1 < to && PUNCT.test(this.s[i + 1])) {
        flush(i);
        this.emit(i + 1, i + 2, out);
        i += 2;
        textStart = i;
      } else if (c === "`") {
        const n = this.runLength(i, "`");
        const close = this.codeClose(i + n, n, to);
        if (close === -1) {
          i += n;
          continue;
        }
        flush(i);
        let a = i + n;
        let b = close;
        if (b - a >= 2 && this.s[a] === " " && this.s[b - 1] === " " && this.s.slice(a, b).trim()) {
          a++;
          b--;
        }
        const code = [];
        this.emit(a, b, code);
        out.push(element("code", code));
        i = close + n;
        textStart = i;
      } else if (c === "[") {
        const link = this.linkAt(i, to);
        if (!link) {
          i++;
          continue;
        }
        flush(i);
        out.push(element("a", this.parse(i + 1, link.textEnd),
          { href: link.url, target: "_blank", rel: "noopener noreferrer" }));
        i = link.end;
        textStart = i;
      } else if (c === "*" || c === "_" || c === "~") {
        const n = this.runLength(i, c);
        const node = this.emphasis(i, n, c, to);
        if (!node) {
          i += n;
          continue;
        }
        flush(i);
        out.push(node.element);
        i = node.end;
        textStart = i;
      } else {
        i++;
      }
    }
    flush(to);
    return out;
  }

  emphasis(i, n, ch, to) {
    const options = ch === "~" ? (n === 2 ? ["~~"] : []) : n >= 2 ? [ch + ch, ch] : [ch];
    for (const delim of options) {
      const contentStart = i + delim.length;
      const next = this.s[contentStart];
      if (next === undefined || contentStart >= to || SPACE.test(next)) continue;
      if (ch === "_" && i > 0 && ALNUM.test(this.s[i - 1])) continue;
      const close = this.findCloser(contentStart, delim, to);
      if (close === -1) continue;
      const tag = ch === "~" ? "del" : delim.length === 2 ? "strong" : "em";
      return { element: element(tag, this.parse(contentStart, close)), end: close + delim.length };
    }
    return null;
  }
}

function inline(lines) {
  const parser = new Inline(lines);
  return parser.parse(0, parser.s.length);
}

const FENCE_OPEN = /^( {0,3})(`{3,}|~{3,})(.*)$/;
const HEADING = /^ {0,3}(#{1,6})(?=[ \t]|$)[ \t]*/;
const HEADING_CLOSE = /(?:^|[ \t]+)#+[ \t]*$/;
const HR = /^ {0,3}([-*_])(?:[ \t]*\1){2,}[ \t]*$/;
const QUOTE = /^ {0,3}> ?/;
const LIST_ITEM = /^( {0,3})([-*+]|(\d{1,9})[.)])( +|$)/;
const TABLE_DELIM = /^ {0,3}\|?[ \t]*:?-+:?[ \t]*(\|[ \t]*:?-+:?[ \t]*)*\|?[ \t]*$/;

function isBlank(line) {
  return !line.text.trim();
}

function sub(line, k) {
  return { text: line.text.slice(k), offset: line.offset + k };
}

function indentOf(line) {
  return line.text.length - line.text.trimStart().length;
}

function dedent(line, n) {
  let k = 0;
  while (k < n && line.text[k] === " ") k++;
  return sub(line, k);
}

function textNode(line, from, to) {
  return { type: "text", text: line.text.slice(from, to), start: line.offset + from, end: line.offset + to };
}

function isTableStart(lines, i) {
  return lines[i].text.includes("|") && i + 1 < lines.length && TABLE_DELIM.test(lines[i + 1].text) &&
    lines[i + 1].text.includes("-") && splitCells(lines[i]).length === splitCells(lines[i + 1]).length;
}

function interruptsParagraph(lines, i) {
  const text = lines[i].text;
  if (FENCE_OPEN.test(text) || HEADING.test(text) || HR.test(text) || QUOTE.test(text)) return true;
  const item = LIST_ITEM.exec(text);
  if (item && text.slice(item[0].length).trim() && (item[3] === undefined || Number(item[3]) === 1)) return true;
  return isTableStart(lines, i);
}

function parseFence(lines, i, open) {
  const indent = open[1].length;
  const fence = open[2];
  const children = [];
  const lang = /^[ \t]*(\S+)/.exec(open[3]);
  if (lang) {
    const from = indent + fence.length + lang[0].length - lang[1].length;
    children.push(element("span", [textNode(lines[i], from, from + lang[1].length)], { class: "code-lang" }));
  }
  const close = new RegExp(`^ {0,3}${fence[0] === "`" ? "`" : "~"}{${fence.length},}[ \\t]*$`);
  let j = i + 1;
  const content = [];
  while (j < lines.length && !close.test(lines[j].text)) content.push(dedent(lines[j++], indent));
  const code = [];
  content.forEach((line, k) => {
    const last = k === content.length - 1;
    const end = line.text.length + (last ? 0 : 1);
    if (end > 0) code.push({ type: "text", text: last ? line.text : line.text + "\n", start: line.offset, end: line.offset + end });
  });
  children.push(element("code", code));
  return { node: element("pre", children), next: j < lines.length ? j + 1 : j };
}

function parseHeading(line, match) {
  let content = sub(line, match[0].length);
  const closing = HEADING_CLOSE.exec(content.text);
  if (closing) content = { text: content.text.slice(0, closing.index), offset: content.offset };
  content = { text: content.text.trimEnd(), offset: content.offset };
  return element(`h${match[1].length}`, content.text ? inline([content]) : []);
}

function parseQuote(lines, i) {
  const inner = [];
  while (i < lines.length && QUOTE.test(lines[i].text)) {
    inner.push(sub(lines[i], QUOTE.exec(lines[i].text)[0].length));
    i++;
  }
  return { node: element("blockquote", parseBlocks(inner)), next: i };
}

function sameKind(a, b) {
  return (a[3] === undefined) === (b[3] === undefined);
}

function parseList(lines, i) {
  const first = LIST_ITEM.exec(lines[i].text);
  const ordered = first[3] !== undefined;
  const items = [];
  while (i < lines.length) {
    const marker = LIST_ITEM.exec(lines[i].text);
    if (!marker || !sameKind(marker, first) || HR.test(lines[i].text)) break;
    const width = marker[1].length + marker[2].length;
    const spaces = marker[4].length;
    const column = width + (spaces === 0 || spaces >= 5 ? 1 : spaces);
    const itemLines = [sub(lines[i], Math.min(width + spaces, column))];
    i++;
    while (i < lines.length) {
      const line = lines[i];
      if (isBlank(line)) {
        let j = i;
        while (j < lines.length && isBlank(lines[j])) j++;
        if (j < lines.length && indentOf(lines[j]) >= column) {
          while (i < j) itemLines.push(dedent(lines[i++], column));
          continue;
        }
        break;
      }
      if (indentOf(line) >= column) {
        itemLines.push(dedent(line, column));
      } else if (!isBlank(itemLines[itemLines.length - 1]) && !LIST_ITEM.test(line.text) && !interruptsParagraph(lines, i)) {
        itemLines.push(sub(line, indentOf(line)));
      } else {
        break;
      }
      i++;
    }
    const blocks = parseBlocks(itemLines);
    const paragraphs = blocks.filter((b) => b.tag === "p");
    items.push(element("li", paragraphs.length === 1
      ? blocks.flatMap((b) => (b.tag === "p" ? b.children : [b]))
      : blocks));
    let j = i;
    while (j < lines.length && isBlank(lines[j])) j++;
    const next = j < lines.length ? LIST_ITEM.exec(lines[j].text) : null;
    if (j > i && !(next && sameKind(next, first) && !HR.test(lines[j].text))) break;
    i = j;
  }
  const attrs = ordered && Number(first[3]) !== 1 ? { start: Number(first[3]) } : {};
  return { node: element(ordered ? "ol" : "ul", items, attrs), next: i };
}

function splitCells(line) {
  const text = line.text;
  const bounds = [];
  let from = 0;
  for (let k = 0; k < text.length; k++) {
    if (text[k] === "\\") k++;
    else if (text[k] === "|") {
      bounds.push([from, k]);
      from = k + 1;
    }
  }
  bounds.push([from, text.length]);
  if (bounds.length > 1 && !text.slice(...bounds[0]).trim()) bounds.shift();
  if (bounds.length > 1 && !text.slice(...bounds[bounds.length - 1]).trim()) bounds.pop();
  return bounds.map(([a, b]) => {
    const raw = text.slice(a, b);
    const lead = raw.length - raw.trimStart().length;
    return { text: raw.trim(), offset: line.offset + a + lead };
  });
}

function alignment(cell) {
  const t = cell.text;
  if (t.startsWith(":") && t.endsWith(":")) return "align-center";
  if (t.endsWith(":")) return "align-right";
  if (t.startsWith(":")) return "align-left";
  return null;
}

function tableRow(cells, tag, aligns) {
  return element("tr", aligns.map((align, k) => {
    const cell = cells[k];
    return element(tag, cell && cell.text ? inline([cell]) : [], align ? { class: align } : {});
  }));
}

function parseTable(lines, i) {
  const aligns = splitCells(lines[i + 1]).map(alignment);
  const head = element("thead", [tableRow(splitCells(lines[i]), "th", aligns)]);
  const rows = [];
  let j = i + 2;
  while (j < lines.length && !isBlank(lines[j]) && lines[j].text.includes("|")) {
    rows.push(tableRow(splitCells(lines[j]), "td", aligns));
    j++;
  }
  return { node: element("table", [head, element("tbody", rows)]), next: j };
}

function parseBlocks(lines) {
  const out = [];
  let i = 0;
  while (i < lines.length) {
    const line = lines[i];
    if (isBlank(line)) {
      i++;
      continue;
    }
    const fence = FENCE_OPEN.exec(line.text);
    if (fence && !(fence[2][0] === "`" && fence[3].includes("`"))) {
      const { node, next } = parseFence(lines, i, fence);
      out.push(node);
      i = next;
      continue;
    }
    const heading = HEADING.exec(line.text);
    if (heading) {
      out.push(parseHeading(line, heading));
      i++;
      continue;
    }
    if (HR.test(line.text)) {
      out.push(element("hr", []));
      i++;
      continue;
    }
    if (QUOTE.test(line.text)) {
      const { node, next } = parseQuote(lines, i);
      out.push(node);
      i = next;
      continue;
    }
    if (LIST_ITEM.test(line.text)) {
      const { node, next } = parseList(lines, i);
      out.push(node);
      i = next;
      continue;
    }
    if (isTableStart(lines, i)) {
      const { node, next } = parseTable(lines, i);
      out.push(node);
      i = next;
      continue;
    }
    const start = i;
    i++;
    while (i < lines.length && !isBlank(lines[i]) && !interruptsParagraph(lines, i)) i++;
    out.push(element("p", inline(lines.slice(start, i))));
  }
  return out;
}

export function parseMarkdown(source) {
  return parseBlocks(splitLines(source));
}

function collectTexts(nodes, out) {
  for (const node of nodes) {
    if (node.type === "text") out.push(node);
    else collectTexts(node.children, out);
  }
  return out;
}

function piece(node, from, to, mark) {
  const text = node.text.slice(from - node.start, to - node.start);
  const result = { type: "text", text, start: from, end: to };
  if (mark !== undefined) result.mark = mark;
  return result;
}

export function applyMatches(nodes, matches) {
  if (!matches.length) return nodes;
  const texts = collectTexts(nodes, []);
  const before = new Map();
  const after = [];
  let t = 0;
  matches.forEach(([start, end], i) => {
    while (t < texts.length && texts[t].end <= start) t++;
    if (t < texts.length && texts[t].start < end) return;
    if (t === texts.length) after.push(i);
    else before.set(t, [...(before.get(t) || []), i]);
  });
  const empty = (i, at) => ({ type: "text", text: "", start: at, end: at, mark: i });
  let k = 0;
  let p = 0;
  const rebuild = (list) => {
    const out = [];
    for (const node of list) {
      if (node.type !== "text") {
        out.push({ ...node, children: rebuild(node.children) });
        continue;
      }
      for (const i of before.get(k) || []) out.push(empty(i, node.start));
      while (p < matches.length && matches[p][1] <= node.start) p++;
      let cursor = node.start;
      for (let q = p; q < matches.length && matches[q][0] < node.end; q++) {
        const from = Math.max(cursor, matches[q][0]);
        const to = Math.min(node.end, matches[q][1]);
        if (to <= from) continue;
        if (from > cursor) out.push(piece(node, cursor, from));
        out.push(piece(node, from, to, q));
        cursor = to;
      }
      if (cursor < node.end) out.push(piece(node, cursor, node.end));
      k++;
      if (k === texts.length) for (const i of after) out.push(empty(i, node.end));
    }
    return out;
  };
  const result = rebuild(nodes);
  if (!texts.length) for (const i of after) result.push(empty(i, 0));
  return result;
}
