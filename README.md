![Hermes Panteón](docs/hermes-bots-030-nous.jpg)

# Hermes Panteón

**Your own pantheon of agents, on Hermes' native agent bus.**

**English** · [Español](#español)

Hermes 0.23.6 already knows how to make its profiles talk to each other: there is a roster, a
`message_agent` tool that DMs another profile, a relay between Bot Mode connections, a native
"teammate is working" card, and loop brakes that stop two bots ping-ponging forever.

What it does **not** do is turn that on for you. Two things must be true before any of it
appears:

1. the session is titled **`Bot Chat`** (the canonical Bot Mode conversation), and
2. at least one profile carries **`ui_meta['hermes-bots']`** in its `profile.yaml`
   (`bots/roster_probe.py` → `is_bot_mode_managed`).

On a fresh install neither is true, so the bus exists and nobody uses it. **Hermes Panteón is
the layer that opens those two doors, governs what happens once they are open, and shows you
the result.** It does not re-implement transport, delivery or memory — the core owns those.

## What you get

| Verb | What it does | On top of |
|---|---|---|
| **Create** | `/panteon create daedalus iris confirm` makes real profiles from neutral presets (role prompt, description, clone of your main profile's config). Never without `confirm`. | stock `profiles.create` |
| **Communicate** | `/panteon enrol hephaestus dike confirm` asks the Desktop half to write `ui_meta['hermes-bots']` through the core's own `profiles.configure` (lock, revision, atomic write), so the core hands those profiles the roster and the `message_agent` tool. `/panteon status` tells you whether the bus is on. | `bots/roster_probe.py` |
| **Delegate** | DM for requests, a kanban card for what must be remembered and closed. The card shows who is working and who is waiting on whom. | `message_agent`, kanban |
| **Govern** | A guard in front of every tool call in scope: secrets, deletes, destructive git, pushes to protected branches, outbound messages, expensive models, direct writes to `kanban.db`, closing a card a teammate still owns. | `guard_rules`, `untrusted` |

## Install and turn it on

```bash
hermes plugins install Tormen28/hermes-bot-chat-agent     # GitHub shorthand: latest
hermes plugins enable bot-chat-agent
```

From a local checkout:

```bash
# Git shorthand (works on every OS)
hermes plugins install Tormen28/hermes-bot-chat-agent
```

On Windows, `hermes plugins install file:///C:/path` fails in v0.23 (git reads it as
`/C:/path`). Use the GitHub shorthand, or copy the checkout by hand and enable it:

```bash
cp -r /path/to/hermes-bot-chat-agent "$HOME/AppData/Local/hermes/plugins/bot-chat-agent"   # Windows
cp -r /path/to/hermes-bot-chat-agent "$HOME/.hermes/plugins/bot-chat-agent"                # Linux/macOS
hermes plugins enable bot-chat-agent
```

Requires Hermes **0.23.6 or newer** — that is where the agent bus lives.

Then:

```
/panteon status                       # is the bus on, who is enrolled
/panteon enrol hephaestus dike confirm
```

Open a Bot Chat (the session titled `Bot Chat`). Its system prompt now carries the roster:

```
- @hephaestus — builds code, tests, builds
- @dike — audits, validates, reviews
```

From there any enrolled agent can `message_agent` any other, and the reply comes back as a
background completion the coordinator relays to you. Nothing about the bus is invented by this
plugin: it is the core's own. The plugin writes the marker and teaches the model when to use it.

The Desktop half (status card, profile creation) is **opt-in in the app**: **Plugins &
skills** → **Hermes Panteón** → **On**. Without it you still get style, guard and the enrolment
commands; you just do not get the card.

## Commands

| Command | What it does |
|---|---|
| `/panteon` (or `/pantheon`) | list presets, which profiles exist, who is in the team |
| `/panteon status` | is the bus ON, who is enrolled, who is off |
| `/panteon enrol <names> confirm` | turn profiles on in Bot Mode (queued for the Desktop, which writes it through `profiles.configure`; without the Desktop you get the manual step) |
| `/panteon unenrol <names> confirm` | turn them off again (removes only `ui_meta['hermes-bots']`, never the rest of `profile.yaml`) |
| `/panteon plan <ids\|all>` | dry run of what would be created |
| `/panteon create <ids\|all> confirm` | create profiles |
| `/panteon team <ids\|all> confirm` | write `team.assignees` |
| `/panteon team off confirm` | empty the team (single operator) |
| `/panteon show <id>` | print a preset's role prompt |

Presets: `daedalus` (code), `iris` (design), `athena` (research), `calliope` (writing),
`dionysus` (games), `nike` (QA), `mnemosyne` (docs). Names are deliberately neutral; nothing
here knows about your projects, paths or keys.

## Screenshots

| Working | Answer | Delegation done |
|---|---|---|
| ![Working bar](docs/screenshots/01-loading.png) | ![Answer, reasoning collapsed](docs/screenshots/02-answer.png) | ![Delegation](docs/screenshots/12-real-delegation-done.png) |

Some screenshots still show the 0.3.0 name; the behaviour they document (guard, style, card) is
unchanged. Screenshots 05–12 use a simulated model: they show the wiring, not LLM quality.

## The guard

Configurable presets (`strict`, `default`, `relaxed`) plus per-rule booleans. It **blocks or
adds an idempotency key; it never approves anything**. `scope: bot_chat` (default) covers the
Bot Chat session and its subagent children; `scope: all` covers every session.

| Rule | Blocks (examples) |
|---|---|
| secrets | reading `.env`, `auth.json`, SSH keys, `*.pem`; `printenv` |
| deletes | `rm`, `Remove-Item`, `del`, `rd /s`, `DROP TABLE`, `DELETE FROM`, `shutil.rmtree` — also through `/bin/rm`, `\rm`, `env rm`, `bash -c "…"`, `powershell -Command`, `eval`, `$(…)`, inline base64 and `-EncodedCommand` |
| destructive_git | `push --force`, `reset --hard`, `clean -f`, `branch -D`, `rebase` |
| protected_push | `git push … main`, merges into protected branches, `gh pr merge` |
| external_sends | `send_message`, `react_to_message`, outbound MCP tools; a local file leaving through the network (`curl -d @file`, `scp file user@host:`). Loopback allowed |
| expensive_models | `delegate_task` with a model matching the patterns |
| one_question_per_turn | a second `clarify` in the same turn |
| kanban_lock | writing `kanban.db`, mutating `hermes kanban` from the shell, impersonating the user, creating a card that is already finished. A missing `idempotency_key` on `kanban_create` is filled in, not blocked |
| obfuscated_exec | decoded or decompressed data piped into a shell/interpreter (`… \| base64 -d \| bash`, `eval "$(… \| base64 -d)"`) |
| memory_injection | instruction-like text written into `MEMORY.md`, `USER.md`, `SOUL.md`, `AGENTS.md`, memory tools |
| wait_for_god | `kanban_complete` (and review/archive) of a card assigned to `team.assignees`, or of an ancestor that still has such a card open, until that card is `done` |

The guard is a safety net based on patterns, not a sandbox: it analyses each command as written,
normalised and every nested payload it can recover. Payloads built at run time and
download-piped-into-shell are **not** covered. Keep Hermes's own approval settings on.

**Untrusted content.** Tool output that contains instruction-like text is wrapped as labelled
untrusted data by the `transform_tool_result` hook. Turn it off with
`untrusted.wrap_tool_results: false`.

It reads `state.db` and `kanban.db` **read-only**, never writes them, never reads `.env`,
`auth.json` or any credential store. No network calls, no telemetry.

## What this plugin no longer does (v1.0)

Removed because the core covers it, or because it duplicated the bus: a parallel delivery store
(1,705 lines), `durable_destination`, background tasks, the `team_flow` mailbox, the automatic
specialist offer (`panteon_auto`), the context engine, the cron bridge, the scheduled-task
mirror, local memory (`/memoria`, `/botmemory`) and the project card.

**Coming from 0.3:** nothing moves. The plugin id and the data directory are unchanged
(`<HERMES_HOME>/bot-chat-agent/`), so `hermes plugins update` swaps the code in place. Your
`memory.db` and `deliveries.db` stay on disk untouched — v1.0 simply stops reading them.

## Configuration

In `config.yaml` (all optional; defaults shown):

```yaml
plugins:
  entries:
    bot-chat-agent:
      settings:
        bot_chat_title: "Bot Chat"
        language: auto          # auto = follow the language you write in | en | es | fr | pt | de
        style: true
        scope: bot_chat         # bot_chat | all  (where the guard runs)
        preset: default         # strict | default | relaxed
        guard:
          secrets: true
          deletes: true
          destructive_git: true
          protected_push: true
          external_sends: true
          expensive_models: true
          one_question_per_turn: true
        protected_branches: [main, master]
        expensive_model_patterns: ['\bpro\b', 'opus', '\bultra\b', '-max\b']
        external_send_tools: [send_message, react_to_message]
        team:
          assignees: []         # Hermes profile names. Empty = single-operator.
        kanban_db: ""           # empty = <HERMES_HOME>/kanban.db
        status_panel:
          enabled: true
```

**Language.** The plugin answers in the language you write in (es / en / fr / pt / de, detected
offline and remembered per session). `language: es` forces one.

**Disable / uninstall.**

```bash
hermes plugins disable bot-chat-agent
hermes plugins remove bot-chat-agent
```

`plugins remove` takes out the Python half; your data in `<HERMES_HOME>/bot-chat-agent/` and the
Desktop half in `<HERMES_HOME>/desktop-plugins/bot-chat-agent/` stay until you delete them.

## Honest limits

- A DM to another profile starts **a full turn in that profile**: it costs tokens and time. The
  core's loop brakes (`gateway.bot_loop_guard`, `agent/bot_chain.py`) bound runaway exchanges,
  not the cost of a legitimate one.
- The roster only appears in a session titled `Bot Chat`. That is a core rule, not a plugin one.
- A newly created profile is visible to the model from the **next** turn.
- The Desktop status card is optional and only sees the delegations it can observe; the native
  teammate card is the source of truth for kanban work.
- The public Desktop SDK can collapse reasoning but cannot hide tool cards per session.

## Development

```bash
python -m pytest tests -q
hermes plugins validate . --install-deps
```

Current suite: **218 passed, 6 skipped** (POSIX-only tests skip on Windows with a reason).

## License

MIT. See [LICENSE](LICENSE).

---

## Español

**Tu propio panteón de agentes, sobre el bus nativo de Hermes.**

Hermes 0.23.6 ya sabe hacer que sus perfiles se hablen: hay roster, hay `message_agent`, hay
relay, hay tarjeta nativa de compañero trabajando y hay frenos anti-bucle. Lo que **no** hace es
encendértelo: hacen falta una sesión titulada **`Bot Chat`** y al menos un perfil con
**`ui_meta['hermes-bots']`** en su `profile.yaml`. En una instalación nueva no hay ninguna de las
dos, así que el bus existe y nadie lo usa. **Hermes Panteón abre esas dos puertas, gobierna lo
que pasa después y te lo muestra.**

### Cuatro verbos

| Verbo | Qué hace |
|---|---|
| **Crear** | `/panteon create daedalus iris confirm` crea perfiles reales desde presets neutros. Nunca sin `confirm`. |
| **Comunicar** | `/panteon enrol hephaestus dike confirm` pide a la mitad Desktop que escriba `ui_meta['hermes-bots']` con el `profiles.configure` del propio core (lock, revisión, escritura atómica), para que el core les dé el roster y `message_agent`. `/panteon status` dice si el bus está encendido. |
| **Delegar** | DM para pedir, tarjeta kanban para lo que hay que recordar y cerrar. |
| **Gobernar** | Guardia delante de cada tool call: secretos, borrados, git destructivo, push a ramas protegidas, envíos externos, modelos caros, escritura directa en `kanban.db`, cerrar una tarjeta que un compañero aún tiene abierta. |

### Instalar y encender

```bash
hermes plugins install Tormen28/hermes-bot-chat-agent
hermes plugins enable bot-chat-agent
```

```
/panteon status
/panteon enrol hephaestus dike confirm
```

Luego abre un **Bot Chat**. Cualquier dios enrolado puede mandar un DM a otro y la respuesta
vuelve como una notificación de segundo plano.

### Migración desde 0.3

Tus datos se **copian** (nunca se mueven ni se borran) de `<HERMES_HOME>/bot-chat-agent/` a
`<HERMES_HOME>/bot-chat-agent/` al cargar por primera vez, con un marcador
`MIGRATED-FROM-bot-chat-agent.txt`. Volver a 0.3 sigue encontrando su carpeta.

### Lo que ya no hace

Entrega paralela, `durable_destination`, tareas en segundo plano, el buzón `team_flow`, la oferta
automática de especialistas, el motor de contexto, el puente de cron, el espejo de tareas
programadas, la memoria propia (`/memoria`, `/botmemory`) y la tarjeta de proyecto. Todo eso lo
cubre el core o era duplicado del bus.

### Límites honestos

- Un DM arranca **un turno completo** en el otro perfil: cuesta tokens y tiempo. Los frenos del
  core acotan los bucles, no el coste de una delegación legítima.
- El roster solo aparece en una sesión titulada `Bot Chat`: es una regla del core.
- Un perfil recién creado es visible para el modelo desde el turno siguiente.
- La guardia es una red de seguridad, no una jaula: analiza comandos y bloquea lo que puede
  probar peligroso. Los payloads construidos en tiempo de ejecución y el «descarga y ejecuta» no
  están cubiertos.
- La tarjeta de estado del Desktop es opcional; la tarjeta nativa de compañeros es la fuente de
  verdad del trabajo kanban.

### Desarrollo

```bash
python -m pytest tests -q
hermes plugins validate . --install-deps
```

MIT.
