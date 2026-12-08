import { test } from "node:test";
import assert from "node:assert/strict";
import { applyMatches, parseMarkdown, plainNodes } from "../../static/markdown.js";

const VOID_TAGS = new Set(["br", "hr"]);

function escape(text) {
  return text.replace(/&/g, "&amp;").replace(/</g, "&lt;").replace(/>/g, "&gt;").replace(/"/g, "&quot;");
}

function html(nodes) {
  return nodes.map((node) => {
    if (node.type === "text") {
      return node.mark === undefined ? escape(node.text) : `[${node.mark}:${escape(node.text)}]`;
    }
    const attrs = Object.keys(node.attrs || {}).sort().map((k) => ` ${k}="${escape(String(node.attrs[k]))}"`).join("");
    if (VOID_TAGS.has(node.tag)) return `<${node.tag}${attrs}>`;
    return `<${node.tag}${attrs}>${html(node.children)}</${node.tag}>`;
  }).join("");
}

const md = (source) => html(parseMarkdown(source));

function textNodes(nodes, out = []) {
  for (const node of nodes) {
    if (node.type === "text") out.push(node);
    else textNodes(node.children, out);
  }
  return out;
}

function assertMapped(source) {
  let last = 0;
  for (const node of textNodes(parseMarkdown(source))) {
    assert.equal(node.text, source.slice(node.start, node.end), `${JSON.stringify(source)} @${node.start}`);
    assert.ok(node.start >= last, `${JSON.stringify(source)} fora de ordem @${node.start}`);
    last = node.start;
  }
}

const INLINE_SAMPLES = [
  "a **b** *c* ~~d~~ `e`",
  "**a *b* c**",
  "snake_case_name", "2 * 3 * 4", "$a->b", "{{ $x }}", "app/foo_bar_baz.py e snake_case",
  "\\*nao\\* e \\`x\\`",
  "``a`b`` e ` c `", "`sem fim",
  "**sem fim e *x",
  "[site](https://x.dev) [mail](mailto:a@b.c) [mau](javascript:alert(1))",
  "<b>oi</b> <img src=x onerror=y>",
  "linha 1\nlinha 2\n\nnovo",
  "**a\nb** e `c`\n\\_x\\_",
];

test("ênfase, tachado e código", () => {
  assert.equal(md("a **b** *c* ~~d~~ `e`"), "<p>a <strong>b</strong> <em>c</em> <del>d</del> <code>e</code></p>");
});

test("aninhamento", () => assert.equal(md("**a *b* c**"), "<p><strong>a <em>b</em> c</strong></p>"));

test("texto que parece markdown fica como está", () => {
  for (const s of ["snake_case_name", "2 * 3 * 4", "$a->b", "{{ $x }}", "app/foo_bar_baz.py e snake_case"]) {
    assert.equal(md(s), `<p>${s.replace(/&/g, "&amp;").replace(/>/g, "&gt;")}</p>`, s);
  }
});

test("escapes", () => assert.equal(md("\\*nao\\* e \\`x\\`"), "<p>*nao* e `x`</p>"));

test("código com crases dentro e sem fechamento", () => {
  assert.equal(md("``a`b`` e ` c `"), "<p><code>a`b</code> e <code>c</code></p>");
  assert.equal(md("`sem fim"), "<p>`sem fim</p>");
});

test("ênfase sem par fica literal", () => assert.equal(md("**sem fim e *x"), "<p>**sem fim e *x</p>"));

test("links seguros e inseguros", () => {
  assert.equal(md("[site](https://x.dev) [mail](mailto:a@b.c) [mau](javascript:alert(1))"),
    '<p><a href="https://x.dev" rel="noopener noreferrer" target="_blank">site</a> ' +
    '<a href="mailto:a@b.c" rel="noopener noreferrer" target="_blank">mail</a> [mau](javascript:alert(1))</p>');
});

test("html vira texto", () => assert.equal(md("<b>oi</b> <img src=x onerror=y>"),
  "<p>&lt;b&gt;oi&lt;/b&gt; &lt;img src=x onerror=y&gt;</p>"));

test("quebras de linha e parágrafos", () => {
  assert.equal(md("linha 1\nlinha 2\n\nnovo"), "<p>linha 1<br>linha 2</p><p>novo</p>");
});

test("plainNodes", () => {
  assert.deepEqual(plainNodes("a*b*"), [{ type: "text", text: "a*b*", start: 0, end: 4 }]);
  assert.deepEqual(plainNodes(""), []);
});

test("invariante de posição", () => {
  for (const s of INLINE_SAMPLES) assertMapped(s);
});

const FENCE = "```";

const SAMPLE_MESSAGE = [
  "Ajustei os três pontos. Não testei na tela.",
  "",
  "- **\"Próxima etapa\" agora valida nome e e-mail.** O formulário ganhou a classe `signup-form__identity`, e a checagem de campos vazios passou a valer em todas as etapas, não só na primeira.",
  "- **Linhas em branco:** tirei as que sobraram no `signup-step.html` e no `signup-form.html`.",
  "- **Formatação:** voltei `!empty` para `! empty` e `!$isNew` para `! $isNew`, como o resto do projeto escreve.",
  "",
  "Tudo desde o último commit (`1a2b3c4d5`) ainda está sem commit. Se quiser separar em commits:",
  "",
  FENCE,
  "feat(signup): validate name and email on every step",
  "style(signup): remove leftover blank lines",
  FENCE,
  "",
  "**Para avisar o time ao liberar a branch:**",
  "- Rodar `npm run migrate` e depois `npm run seed:demo`.",
  "- Sair e entrar de novo no painel, porque o menu fica guardado na sessão.",
  "- Quem já tinha rodado as migrations antigas fica com duas colunas sobrando: `users.legacy_id` e `addresses.street_type`.",
].join("\n");

const BLOCK_SAMPLES = [
  "# Título\n## Sub ##\n####### não",
  `${FENCE}php\n$x = 1;\n$y = 2;\n${FENCE}\ndepois`,
  "~~~\n**não é negrito**\n~~~",
  `${FENCE}\nsem fim\n# nem título`,
  "- a\n- b\n  - c\n\n3. tres\n4. quatro",
  "- item\n  continua\n- **forte**",
  "Texto:\n- a\n- b",
  `- passo:\n  ${FENCE}bash\n  ls\n  ${FENCE}`,
  "> citação\n> **forte**",
  "a\n\n---\n\nb\n***",
  "| a | b |\n|---|:-:|\n| 1 | `2` |\n| só |",
  SAMPLE_MESSAGE,
  ...INLINE_SAMPLES,
];

test("títulos", () => assert.equal(md("# Título\n## Sub ##\n####### não"), "<h1>Título</h1><h2>Sub</h2><p>####### não</p>"));

test("código cercado", () => {
  assert.equal(md(`${FENCE}php\n$x = 1;\n$y = 2;\n${FENCE}\ndepois`),
    '<pre><span class="code-lang">php</span><code>$x = 1;\n$y = 2;</code></pre><p>depois</p>');
  assert.equal(md("~~~\n**não é negrito**\n~~~"), "<pre><code>**não é negrito**</code></pre>");
  assert.equal(md(`${FENCE}\nsem fim\n# nem título`), "<pre><code>sem fim\n# nem título</code></pre>");
});

test("listas", () => {
  assert.equal(md("- a\n- b\n  - c\n\n3. tres\n4. quatro"),
    '<ul><li>a</li><li>b<ul><li>c</li></ul></li></ul><ol start="3"><li>tres</li><li>quatro</li></ol>');
  assert.equal(md("- item\n  continua\n- **forte**"), "<ul><li>item<br>continua</li><li><strong>forte</strong></li></ul>");
  assert.equal(md("Texto:\n- a\n- b"), "<p>Texto:</p><ul><li>a</li><li>b</li></ul>");
  assert.equal(md(`- passo:\n  ${FENCE}bash\n  ls\n  ${FENCE}`),
    '<ul><li>passo:<pre><span class="code-lang">bash</span><code>ls</code></pre></li></ul>');
});

test("citação", () => assert.equal(md("> citação\n> **forte**"), "<blockquote><p>citação<br><strong>forte</strong></p></blockquote>"));

test("linha horizontal", () => assert.equal(md("a\n\n---\n\nb\n***"), "<p>a</p><hr><p>b</p><hr>"));

test("tabela", () => {
  assert.equal(md("| a | b |\n|---|:-:|\n| 1 | `2` |\n| só |"),
    '<table><thead><tr><th>a</th><th class="align-center">b</th></tr></thead>' +
    '<tbody><tr><td>1</td><td class="align-center"><code>2</code></td></tr>' +
    '<tr><td>só</td><td class="align-center"></td></tr></tbody></table>');
});

test("mensagem típica do Claude", () => {
  assert.equal(md(SAMPLE_MESSAGE).match(/<(ul|pre|strong|code)>/g).length > 5, true);
  assertMapped(SAMPLE_MESSAGE);
});

test("invariante de posição em blocos", () => {
  for (const s of BLOCK_SAMPLES) assertMapped(s);
});

test("bloco grande é rápido", () => {
  const big = Array.from({ length: 2000 }, (_, i) => `- item **${i}** com \`code\` e *x* ${"texto ".repeat(12)}`).join("\n");
  const t0 = performance.now();
  parseMarkdown(big);
  assert.ok(performance.now() - t0 < 500);
});

function everyMatch(source, query) {
  const out = [];
  let i = source.indexOf(query);
  while (i !== -1) {
    out.push([i, i + query.length]);
    i = source.indexOf(query, i + query.length);
  }
  return out;
}

function sorted(matches) {
  const out = [];
  for (const m of [...matches].sort((a, b) => a[0] - b[0] || a[1] - b[1])) {
    if (!out.length || m[0] >= out[out.length - 1][1]) out.push(m);
  }
  return out;
}

function collectMarks(nodes, out = []) {
  for (const node of nodes) {
    if (node.type === "text") {
      if (node.mark !== undefined) out.push(node.mark);
    } else {
      collectMarks(node.children, out);
    }
  }
  return out;
}

const hl = (s, m) => html(applyMatches(parseMarkdown(s), m));

test("texto cru", () => assert.equal(html(applyMatches(plainNodes("abc abc"), [[0, 3], [4, 7]])), "[0:abc] [1:abc]"));

test("ocorrência atravessando a formatação", () => assert.equal(hl("a **bold** b", [[0, 7]]), "<p>[0:a ]<strong>[0:bol]d</strong> b</p>"));

test("ocorrência em sintaxe escondida", () => {
  assert.equal(hl("**x**", [[0, 2]]), "<p><strong>[0:]x</strong></p>");
  assert.equal(hl("**x**", [[3, 5]]), "<p><strong>x[0:]</strong></p>");
  assert.equal(hl("```\nls\n```", [[0, 3], [7, 10]]), "<pre><code>[0:]ls[1:]</code></pre>");
});

test("ocorrência dentro de código e link", () => {
  assert.equal(hl("use `App\\Models` [aqui](https://x.dev)", [[5, 15], [18, 22]]),
    '<p>use <code>[0:App\\Models]</code> <a href="https://x.dev" rel="noopener noreferrer" target="_blank">[1:aqui]</a></p>');
});

test("toda ocorrência aparece exatamente uma vez, em ordem", () => {
  for (const s of BLOCK_SAMPLES) {
    const matches = sorted(everyMatch(s, "a").concat(everyMatch(s, "**")));
    const marks = collectMarks(applyMatches(parseMarkdown(s), matches));
    assert.deepEqual([...new Set(marks)], matches.map((_, i) => i), s);
    assert.deepEqual(marks, [...marks].sort((a, b) => a - b), s);
  }
});

test("não altera a árvore original", () => {
  const nodes = parseMarkdown("**a** b");
  const before = JSON.stringify(nodes);
  applyMatches(nodes, [[2, 3]]);
  assert.equal(JSON.stringify(nodes), before);
});

test("bloco sem texto visível ainda mostra a ocorrência", () => {
  assert.equal(hl("---", [[0, 3]]), "<hr>[0:]");
});

test("crase solta no fim não desfaz código anterior", () => {
  assert.equal(md("Os arquivos *.blade.php ficam em `resources/views` e o `app"),
    "<p>Os arquivos *.blade.php ficam em <code>resources/views</code> e o `app</p>");
  assert.equal(md("_`v` `"), "<p>_<code>v</code> `</p>");
});

test("muitos [ sem fechamento não ficam lentos", () => {
  const source = "arr[i ".repeat(10000);
  const t0 = performance.now();
  const nodes = parseMarkdown(source);
  assert.ok(performance.now() - t0 < 500, `${Math.round(performance.now() - t0)} ms`);
  assert.equal(textNodes(nodes).map((n) => n.text).join(""), source);
});
