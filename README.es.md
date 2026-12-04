![Hermes Panteón](docs/hermes-bots-030-nous.jpg)

# Hermes Panteón

**Tu propio panteón de agentes, sobre el bus nativo de Hermes.**

[English](README.md) · **Español**

Hermes 0.23.6 ya sabe hacer que sus perfiles se hablen: hay roster, hay una tool `message_agent`
que manda un DM a otro perfil, hay relay entre conexiones de Bot Mode, hay una tarjeta nativa de
"el compañero está trabajando" y hay frenos que impiden que dos bots se contesten en bucle para
siempre.

Lo que **no** hace es encendértelo. Hacen falta dos cosas:

1. que la sesión se titule **`Bot Chat`**, y
2. que al menos un perfil lleve **`ui_meta['hermes-bots']`** en su `profile.yaml`
   (`bots/roster_probe.py` → `is_bot_mode_managed`).

En una instalación nueva no hay ninguna de las dos, así que el bus existe y nadie lo usa.
**Hermes Panteón es la capa que abre esas dos puertas, gobierna lo que pasa después y te lo
muestra.** No reimplementa transporte, entrega ni memoria: eso es del core.

## Qué te da

| Verbo | Qué hace | Sobre qué |
|---|---|---|
| **Crear** | `/panteon create daedalus iris confirm` crea perfiles reales desde presets neutros (prompt de rol, descripción, clon de la config de tu perfil principal). Nunca sin `confirm`. | `profiles.create` |
| **Comunicar** | `/panteon enrol hephaestus dike confirm` escribe `ui_meta['hermes-bots']` para que el core les dé el roster y `message_agent`. `/panteon status` dice si el bus está encendido. | `bots/roster_probe.py` |
| **Delegar** | DM para pedir, tarjeta kanban para lo que hay que recordar y cerrar. La tarjeta muestra quién trabaja y quién espera a quién. | `message_agent`, kanban |
| **Gobernar** | Guardia delante de cada tool call del alcance: secretos, borrados, git destructivo, push a ramas protegidas, envíos externos, modelos caros, escritura directa en `kanban.db`, cerrar una tarjeta que un compañero aún tiene abierta. | `guard_rules`, `untrusted` |

## Instalar y encender

```bash
hermes plugins install Tormen28/hermes-bot-chat-agent
hermes plugins enable bot-chat-agent
```

Desde una carpeta local:

```bash
# Shorthand de GitHub (funciona en cualquier sistema)
hermes plugins install Tormen28/hermes-bot-chat-agent
```

En Windows, `hermes plugins install file:///C:/ruta` falla en v0.23 (git lo lee como
`/C:/ruta`). Usa el shorthand de GitHub, o copia la carpeta a mano y habilítala:

```bash
cp -r /ruta/a/hermes-bot-chat-agent "$HOME/AppData/Local/hermes/plugins/bot-chat-agent"   # Windows
cp -r /ruta/a/hermes-bot-chat-agent "$HOME/.hermes/plugins/bot-chat-agent"                # Linux/macOS
hermes plugins enable bot-chat-agent
```

Requiere Hermes **0.23.6 o superior**: ahí vive el bus de agentes.

Luego:

```
/panteon status                       # ¿está encendido el bus? ¿quién está dentro?
/panteon enrol hephaestus dike confirm
```

Abre un **Bot Chat** (la sesión titulada `Bot Chat`). Su prompt de sistema ya lleva el roster:

```
- @hephaestus — construye código, tests y builds
- @dike — audita, valida y revisa
```

A partir de ahí, cualquier dios enrolado puede mandar un DM a otro con `message_agent`, y la
respuesta vuelve como una notificación de segundo plano que el coordinador te transmite. Nada del
bus lo inventa este plugin: es el del core. El plugin escribe la marca y le enseña al modelo
cuándo usarlo.

La mitad Desktop (tarjeta de estado, creación de perfiles) es **opcional dentro de la app**:
**Plugins & skills → Hermes Panteón** → **On**. Sin ella sigues teniendo estilo, guardia y
los comandos de enrolamiento; lo único que no tienes es la tarjeta.

## Comandos

| Comando | Qué hace |
|---|---|
| `/panteon` (o `/pantheon`) | lista presets, qué perfiles existen, quién está en el equipo |
| `/panteon status` | si el bus está ENCENDIDO, quién está enrolado y quién está fuera |
| `/panteon enrol <nombres> confirm` | enciende perfiles en Bot Mode |
| `/panteon unenrol <nombres> confirm` | los apaga otra vez (conserva el resto del `profile.yaml`) |
| `/panteon plan <ids\|all>` | ensayo: qué se crearía |
| `/panteon create <ids\|all> confirm` | crea los perfiles |
| `/panteon team <ids\|all> confirm` | escribe `team.assignees` |
| `/panteon team off confirm` | vacía el equipo (modo solo) |
| `/panteon show <id>` | imprime el prompt de rol de un preset |

Presets: `daedalus` (código), `iris` (diseño), `athena` (investigación), `calliope` (escritura),
`dionysus` (juegos), `nike` (QA), `mnemosyne` (docs). Los nombres son deliberadamente neutros:
aquí no hay nada de tus proyectos, rutas ni claves.

## La guardia

Presets configurables (`strict`, `default`, `relaxed`) más booleanos por regla. **Bloquea o añade
una clave de idempotencia; nunca aprueba nada.** `scope: bot_chat` (por defecto) cubre el Bot Chat
y sus subagentes hijos; `scope: all` cubre todas las sesiones.

| Regla | Bloquea (ejemplos) |
|---|---|
| secrets | leer `.env`, `auth.json`, claves SSH, `*.pem`; `printenv` |
| deletes | `rm`, `Remove-Item`, `del`, `rd /s`, `DROP TABLE`, `DELETE FROM`, `shutil.rmtree` — también vía `/bin/rm`, `\rm`, `env rm`, `bash -c "…"`, `powershell -Command`, `eval`, `$(…)`, base64 en línea y `-EncodedCommand` |
| destructive_git | `push --force`, `reset --hard`, `clean -f`, `branch -D`, `rebase` |
| protected_push | `git push … main`, merges a ramas protegidas, `gh pr merge` |
| external_sends | `send_message`, `react_to_message`, tools MCP salientes; un archivo local saliendo por la red (`curl -d @file`, `scp file user@host:`). Loopback permitido |
| expensive_models | `delegate_task` con un modelo que encaje con los patrones |
| one_question_per_turn | un segundo `clarify` en el mismo turno |
| kanban_lock | escribir `kanban.db`, mutar `hermes kanban` desde la shell, hacerse pasar por el usuario, crear una tarjeta ya terminada. Si falta `idempotency_key` en `kanban_create` se rellena, no se bloquea |
| obfuscated_exec | datos decodificados o descomprimidos hacia un shell/intérprete (`… \| base64 -d \| bash`) |
| memory_injection | texto con forma de instrucción escrito en `MEMORY.md`, `USER.md`, `SOUL.md`, `AGENTS.md`, tools de memoria |
| wait_for_god | `kanban_complete` (y review/archive) de una tarjeta asignada a `team.assignees`, o de un ancestro con esa tarjeta abierta, hasta que esté `done` |

La guardia es una red de seguridad basada en patrones, no una jaula: analiza cada comando tal
como se escribe, normalizado y cada payload anidado que puede recuperar. Los payloads
construidos en tiempo de ejecución y el «descarga y ejecuta» **no** están cubiertos. Mantén
activos los ajustes de aprobación de Hermes.

**Contenido no confiable.** La salida de herramientas que contiene texto con forma de instrucción
se envuelve como dato no confiable etiquetado por el hook `transform_tool_result`. Se apaga con
`untrusted.wrap_tool_results: false`.

Lee `state.db` y `kanban.db` **solo en modo lectura**, nunca los escribe, nunca lee `.env`,
`auth.json` ni credenciales. Sin llamadas de red, sin telemetría.

## Lo que ya no hace (v1.0)

Se retiró porque el core lo cubre o porque duplicaba el bus: el almacén de entrega paralelo
(1.705 líneas), `durable_destination`, las tareas en segundo plano, el buzón `team_flow`, la
oferta automática de especialistas (`panteon_auto`), el motor de contexto, el puente de cron, el
espejo de tareas programadas, la memoria propia (`/memoria`, `/botmemory`) y la tarjeta de
proyecto.

**Si vienes de la 0.3:** no se mueve nada. El id del plugin y la carpeta de datos no cambian
(`<HERMES_HOME>/bot-chat-agent/`), así que `hermes plugins update` reemplaza el código en su
sitio. Tus `memory.db` y `deliveries.db` siguen en disco intactos — la 1.0 simplemente deja de
leerlos.

## Configuración

En `config.yaml` (todo opcional; valores por defecto):

```yaml
plugins:
  entries:
    bot-chat-agent:
      settings:
        bot_chat_title: "Bot Chat"
        language: auto          # auto = sigue el idioma en que escribes | en | es | fr | pt | de
        style: true
        scope: bot_chat         # bot_chat | all  (dónde corre la guardia)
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
          assignees: []         # nombres de perfil de Hermes. Vacío = modo solo.
        kanban_db: ""           # vacío = <HERMES_HOME>/kanban.db
        status_panel:
          enabled: true
```

**Idioma.** El plugin responde en el idioma en que escribes (es / en / fr / pt / de, detectado sin
red y recordado por sesión). `language: es` fuerza uno.

**Desactivar / desinstalar.**

```bash
hermes plugins disable bot-chat-agent
hermes plugins remove bot-chat-agent
```

`plugins remove` se lleva la mitad Python; tus datos en `<HERMES_HOME>/bot-chat-agent/` y la mitad
Desktop en `<HERMES_HOME>/desktop-plugins/bot-chat-agent/` se quedan hasta que los borres.

## Límites honestos

- Un DM arranca **un turno completo** en el otro perfil: cuesta tokens y tiempo. Los frenos del
  core (`gateway.bot_loop_guard`, `agent/bot_chain.py`) acotan los bucles, no el coste de una
  delegación legítima.
- El roster solo aparece en una sesión titulada `Bot Chat`: es una regla del core, no del plugin.
- Un perfil recién creado es visible para el modelo desde el turno **siguiente**.
- La tarjeta de estado del Desktop es opcional y solo ve las delegaciones que puede observar; la
  tarjeta nativa de compañeros es la fuente de verdad del trabajo kanban.
- El SDK público de Desktop puede colapsar el razonamiento pero aún no puede ocultar las
  tarjetas de herramientas por sesión.

## Desarrollo

```bash
python -m pytest tests -q
hermes plugins validate . --install-deps
```

Suite actual: **218 passed, 6 skipped** (los tests solo-POSIX se saltan en Windows con un
motivo).

## Licencia

MIT. Ver [LICENSE](LICENSE).
