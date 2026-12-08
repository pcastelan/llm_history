# llm_history

> Projeto independente, sem afiliação com a Anthropic. Claude e Claude Code são marcas da Anthropic.

Visualizador local das sessões do [Claude Code](https://claude.com/claude-code). Lê os arquivos `.jsonl` que o Claude Code grava em `~/.claude/projects/` e mostra uma janela no navegador onde você:

- vê as sessões da mais recente para a mais antiga, com título, projeto e data;
- filtra por projeto ou vê todos juntos;
- busca uma palavra em todas as conversas (ou só no projeto escolhido) e navega pelas ocorrências como no Ctrl+F do navegador.

Mostra tudo o que aconteceu na sessão: suas mensagens, as respostas, o raciocínio, as chamadas e os resultados de ferramentas, os hooks e as conversas dos subagentes. Blocos longos começam recolhidos e abrem sozinhos quando a ocorrência atual está dentro deles.

As respostas do Claude e o raciocínio aparecem com o markdown renderizado (títulos, negrito, listas, blocos de código, tabelas e links), e a busca continua destacando o texto dentro da formatação. Suas mensagens e as saídas de ferramentas aparecem como texto cru.

O seletor ao lado da busca escolhe a ordem da conversa: **mais recentes primeiro** (o padrão) ou mais antigas primeiro. A escolha fica salva no navegador, e a navegação pelas ocorrências segue a ordem da tela.

Cada bloco tem um botão **Copiar**, que copia o texto cru (sem renderizar o markdown), e uma estrela pra **favoritar**. As favoritas aparecem em "★ Favoritas", no topo da lista: ali dá pra reler, buscar, copiar e voltar pra mensagem na conversa original ("Ir pra conversa"). Cada favorita guarda uma cópia do texto, então continua existindo mesmo que a sessão original seja apagada.

**Nada em `~/.claude` é alterado.** A única coisa que a ferramenta grava é o arquivo de favoritas (`cache/favorites.json`, dentro do projeto e fora do git). Se esse arquivo for corrompido, ele é renomeado para `favorites.corrupt-<data>.json` e a lista recomeça vazia, sem perder o original.

## Requisitos

Python 3.12 ou mais novo. Não tem dependências para instalar.

## Instalação

```bash
git clone https://github.com/pcastelan/llm_history.git
cd llm_history
```

## Uso

```bash
python3 chats.py
```

Depois abra `http://localhost:8765`. A primeira indexação roda em segundo plano e leva alguns segundos; depois disso as buscas são instantâneas. Sessões novas e sessões em andamento aparecem ao recarregar a lista.

### Rodar em segundo plano

Do jeito acima, o terminal fica preso até você apertar Ctrl+C. Para iniciar o servidor em segundo plano e liberar o terminal, adicione estas funções ao `~/.bashrc` (ou `~/.zshrc`, ou a outro arquivo que ele carregue) e troque o valor de `CLAUDE_CHATS_DIR` pela pasta onde você clonou o projeto:

```bash
CLAUDE_CHATS_DIR="$HOME/llm_history"

_claude_history_pid() {
  local pid
  pid=$(cat /tmp/claude-history.pid 2> /dev/null) || return 1
  ps -p "$pid" -o command= 2> /dev/null | grep -q "chats.py" && echo "$pid"
}

claude_history() {
  local log=/tmp/claude-history.log pid
  if pid=$(_claude_history_pid); then
    echo "Já está rodando: $(grep -m 1 "claude-chats em" "$log")"
    return 0
  fi
  ( nohup python3 "$CLAUDE_CHATS_DIR/chats.py" < /dev/null > "$log" 2>&1 & echo $! > /tmp/claude-history.pid )
  pid=$(cat /tmp/claude-history.pid)
  for _ in $(seq 20); do
    grep -q "claude-chats em" "$log" && break
    kill -0 "$pid" 2> /dev/null || break
    sleep 0.2
  done
  if kill -0 "$pid" 2> /dev/null; then
    grep -m 1 "claude-chats em" "$log"
  else
    echo "Não subiu. Log:"
    cat "$log"
    rm -f /tmp/claude-history.pid
    return 1
  fi
}

claude_history_stop() {
  local pid
  if pid=$(_claude_history_pid); then
    kill "$pid" && echo "claude-chats parado."
  else
    echo "claude-chats não estava rodando."
  fi
  rm -f /tmp/claude-history.pid
}
```

Abra um terminal novo (ou rode `source ~/.bashrc`) e use:

```bash
claude_history         # inicia e mostra a URL, ex.: claude-chats em http://localhost:8765
claude_history_stop    # para o servidor
```

- Rodar `claude_history` de novo com o servidor no ar só mostra a URL, sem abrir um segundo servidor.
- Se o servidor não subir (por exemplo, porta ocupada), a função mostra o erro. A saída completa fica em `/tmp/claude-history.log`.
- O `claude_history_stop` só encerra o processo que o `claude_history` iniciou. O número dele fica em `/tmp/claude-history.pid`, e a função confere que ele ainda é o `chats.py` antes de encerrar.
- Se você já tinha um alias chamado `claude_history`, apague-o antes. Num terminal que já estava aberto, rode também `unalias claude_history`; sem isso, carregar as funções dá erro de sintaxe.
- No WSL, fechar todos os terminais pode fazer o Windows desligar o WSL depois de um tempo, e o servidor para junto. É só rodar `claude_history` de novo.

### Atalhos

| Tecla | Ação |
|---|---|
| Ctrl+F | Foca o campo de busca |
| Enter | Próxima ocorrência (ou busca na hora, se você acabou de digitar) |
| Shift+Enter | Ocorrência anterior |

A busca é por texto literal e não diferencia maiúsculas de minúsculas.

## Configuração

Tudo tem valor padrão, então o `.env` é opcional. Para mudar algo, copie o exemplo e descomente o que quiser:

```bash
cp .env.example .env
```

| Variável | Padrão | Para quê |
|---|---|---|
| `CLAUDE_PROJECTS_DIR` | `~/.claude/projects` | Onde ficam as sessões do Claude Code |
| `HOST` | `127.0.0.1` | Endereço em que o servidor escuta |
| `PORT` | `8765` | Porta do servidor |
| `FAVORITES_FILE` | `cache/favorites.json` | Onde as favoritas são salvas (relativo à pasta do projeto) |

Variáveis de ambiente têm prioridade sobre o `.env`, por exemplo `PORT=9000 python3 chats.py`.

## Testes

```bash
python3 -m unittest discover -s tests -v
node --test "tests/js/*.test.mjs"
```

O Node (22 ou mais novo) só é necessário para os testes do renderizador de markdown; para usar a ferramenta basta o Python.
