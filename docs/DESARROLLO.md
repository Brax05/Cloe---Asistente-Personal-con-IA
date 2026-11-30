# Desarrollo

## Arquitectura

```
                    ┌──────────────── gui/desktop_pet.py (PyQt6) ───────────────┐
                    │  orbe · burbuja · dock · tarjetas · modo llamada          │
                    └───────┬────────────────────────────────┬──────────────────┘
                            │ texto / voz clásica            │ 📞
                            ▼                                ▼
   chat.py ── run_tool_loop ──────────────────┐     voice/live.py ── LiveCallSession
     │  1. autorización pendiente             │       │  micro 16 kHz ─▶ Gemini Live ─▶ altavoz 24 kHz
     │  2. memoria · portapapeles             │       │  cancelación de eco (PipeWire)
     │  3. terminal · PC · clima/web          │       │  reconexión · respaldo de modelos
     │  4. LLM (Groq / Gemini / Ollama)       │       ▼
     │     + herramientas (JSON inline/nativo)│     services/live_toolbox.py
     ▼                                        │       (mismas herramientas + autorización hablada)
   tools.py (Spotify · Calendar · Gmail · llamadas)
   services/*  ◀──────────────────────────────┴──────────────────────────────┘
     terminal_tools · confirmation · pc_control · web_weather · memory · vision_clipboard
```

### Piezas clave

- **`chat.py`**
  - `run_tool_loop` resuelve, antes de llamar al LLM, las autorizaciones pendientes y las intenciones locales (terminal, PC, clima/web, memoria, portapapeles).
  - `_chat_step_stream` habla con el proveedor activo. A Groq y Gemini se les describen las herramientas en el system prompt y responden con JSON en el texto; Ollama usa tool calling nativo.
  - Solo se ejecutan los JSON que nombran una herramienta activa.
- **`services/confirmation.py`**
  - Una sola acción pendiente a la vez (terminal, correo o llamada), con caducidad.
  - `resolve_pending()` ejecuta, cancela o descarta según la respuesta del usuario.
- **`services/terminal_tools.py`**: clasificador de 3 niveles, detección de borrados y ejecución con el entorno sin secretos. Ver [SEGURIDAD.md](SEGURIDAD.md).
- **`voice/live.py`**: sesión asyncio en un hilo propio. Comunica todo a la GUI mediante eventos (`state`, `user_text`, `cloe_text`, `level`, `tool`, `info`, `error`), que la GUI recibe por una señal Qt.
- **`gui/desktop_pet.py`**: una única ventana (`CloePet`) con la burbuja a la izquierda y la mascota a la derecha. Las respuestas del LLM corren en `CloeWorker` (QThread).

## Tests

```bash
pip install -r requirements-dev.txt
python -m pytest -q
```

| Archivo | Qué cubre |
|---|---|
| `tests/test_terminal_safety.py` | Comandos bloqueados / seguros / con autorización, detección de borrados, ambigüedades, secretos |
| `tests/test_confirmation.py` | Respuestas de autorización, caducidad, botones viejos |
| `tests/test_live_call.py` | Modo llamada con servidor y SDK simulados: audio, interrupciones, reanudación, respaldo de modelos, herramientas y autorización hablada |
| `tests/test_pc_and_tools.py` | Volumen, lanzador de apps, Gmail con autorización, prompt de herramientas |
| `tests/test_calendar_dates.py` | Fechas en español para Calendar |

Los tests no usan red, micrófono ni GPU, y nunca ejecutan comandos reales que modifiquen archivos.

## Regenerar los GIFs

Los GIFs de `docs/gifs/` se generan renderizando la GUI real fuera de pantalla con conversaciones guionizadas:

```bash
pip install -r requirements-dev.txt   # incluye Pillow
QT_QPA_PLATFORM=offscreen python scripts/generar_gifs.py
```

El script sustituye la conexión a servicios, el LLM y la búsqueda de carátulas por datos de demostración, y oculta tu nombre de usuario (`/home/usuario`). Si cambias la interfaz, vuelve a ejecutarlo.

## Añadir una herramienta

1. **Chat:** añade la definición en `TOOL_DEFINITIONS` y el manejador en `ToolDispatcher` ([`tools.py`](../tools.py)). Las acciones con efectos fuera del PC (enviar, publicar, llamar) deben pasar por `confirmation.set_pending`.
2. **Modo llamada:** las herramientas de `ToolDispatcher` se exponen solas. Para una propia, añádela a `_BUILTIN_DECLARATIONS` y a `CloeLiveToolbox.execute` ([`services/live_toolbox.py`](../services/live_toolbox.py)).
3. Añade tests.

## Estilo

- Código, comentarios y mensajes en español.
- Nada de secretos en el repo: `.env`, tokens, `memory.json` y modelos están en `.gitignore`.
