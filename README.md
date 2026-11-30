# Cloe — Asistente Personal con IA

Asistente de escritorio para Linux con personalidad propia: una mascota flotante con la que puedes chatear, **hablar como en una llamada telefónica**, pedirle que mire tu pantalla, que use la terminal con seguridad, que controle tu PC, tu música, tu correo y tu agenda. Funciona **100 % local con Ollama** o con proveedores en la nube con nivel gratuito (**Groq / Gemini**).

<p align="center">
  <img src="docs/gifs/cloe_chat.gif" alt="Cloe respondiendo en la burbuja de chat con streaming, guardando un dato en memoria y mostrando el panel de ajustes" width="614"/>
</p>

## Índice

- [Qué puede hacer](#qué-puede-hacer)
- [Demostraciones](#demostraciones)
- [Instalación](#instalación)
- [Cómo usarla](#cómo-usarla)
- [Modo llamada en tiempo real](#modo-llamada-en-tiempo-real)
- [Seguridad](#seguridad)
- [Conectar Spotify y Google](#conectar-spotify-y-google)
- [Costos y privacidad](#costos-y-privacidad)
- [Solución de problemas](#solución-de-problemas)
- [Estructura del proyecto](#estructura-del-proyecto)
- [Documentación detallada](#documentación-detallada)

---

## Qué puede hacer

| Función | Qué hace | Pruébalo diciendo… |
|---|---|---|
| **Mascota flotante** | Orbe pixel-art siempre visible con expresiones kaomoji, monitor de RAM/CPU/GPU y dock de acciones | *(clic, doble clic o mantener presionado)* |
| **Chat con streaming** | Respuestas palabra por palabra con su personalidad (Modelfile) y memoria de la conversación | *"Explícame qué es una API"* |
| **Modo llamada** 📞 | Conversación de voz a voz en tiempo real con Gemini Live: responde en menos de un segundo y la puedes interrumpir | *(pulsa 📞 y habla)* |
| **Voz clásica** | Whisper (STT) + Kokoro / Piper / Edge-TTS; pulsar para hablar o charla continua manos libres | *(mantén presionado el orbe)* |
| **Visión de pantalla** | Captura tu escritorio y lo analiza (errores en la terminal, ventanas abiertas, documentos) | *"Mira mi pantalla, ¿qué error sale?"* |
| **Portapapeles** | Lee lo que copiaste y lo explica | *"Explícame lo que acabo de copiar"* |
| **Terminal segura** | Ejecuta comandos con un filtro de 3 niveles; lo delicado espera tu autorización | *"¿Qué procesos consumen más RAM?"* |
| **Control del PC** | Volumen (PipeWire/PulseAudio), abrir aplicaciones, batería/disco/RAM/temperatura | *"Sube el volumen al 70 %"* |
| **Clima y web** | Clima con Open-Meteo, búsqueda y noticias con DuckDuckGo / Google News, sin API keys | *"¿Qué clima hace mañana?"* |
| **Memoria persistente** | Recuerda datos tuyos entre sesiones (`memory.json`, local) | *"Recuerda que mi proyecto se llama Cloe"* |
| **Recordatorios y Pomodoro** | Temporizadores con anillo de progreso en el orbe | *"Recuérdame en 10 minutos tomar agua"* |
| **Spotify** | Reproducir, pausar, cola, recomendaciones, volumen | *"Pon algo de lo-fi"* |
| **Google Calendar y Gmail** | Agenda del día, crear eventos (entiende fechas en español), leer y enviar correos con tu autorización | *"¿Qué tengo mañana?"* · *"Agenda dentista el viernes a las 10"* |

---

## Demostraciones

**Terminal segura:** una consulta se ejecuta directo, un borrado espera tu autorización y va a la papelera, y `rm -rf ~` se bloquea siempre.

<p align="center">
  <img src="docs/gifs/cloe_terminal_segura.gif" alt="Cloe ejecuta una consulta de IP, pide autorización para borrar una carpeta y bloquea rm -rf ~" width="614"/>
</p>

**Modo llamada:** conversación por voz con transcripción en vivo. A mitad de una respuesta el usuario la interrumpe y Cloe se calla y lo escucha.

<p align="center">
  <img src="docs/gifs/cloe_modo_llamada.gif" alt="Llamada con Cloe: estados escuchando y hablando, transcripción en vivo e interrupción" width="614"/>
</p>

> Los GIFs se generan renderizando la **interfaz real** de Cloe con conversaciones guionizadas (sin LLM ni micrófono), con [`scripts/generar_gifs.py`](scripts/generar_gifs.py). Las capturas de abajo son de uso real.

<p align="center">
  <img src="assets/cloe_vision_pantalla.png" alt="Cloe analizando la pantalla y el contenido de la terminal del usuario" width="700"/>
</p>

---

## Instalación

Requisitos: **Linux** con PipeWire o ALSA, **Python 3.11+**. Probado en Ubuntu con Python 3.14 y PipeWire 1.6.

### 1. Clonar

```bash
git clone https://github.com/Brax05/Cloe---Asistente-Personal-con-IA.git
cd Cloe---Asistente-Personal-con-IA
```

### 2. Entorno virtual y dependencias

```bash
python3 -m venv .venv            # si falla por "ensurepip": sudo apt install python3-venv
.venv/bin/pip install -r requirements.txt
.venv/bin/pip install -r requirements-voice.txt   # voz y modo llamada (recomendado)
.venv/bin/python -m voice.setup_models            # descarga Piper y la voz en español
```

<details>
<summary>Alternativa con <code>uv</code> (más rápido, no necesita python3-venv)</summary>

```bash
uv venv .venv
uv pip install --python .venv/bin/python -r requirements.txt -r requirements-voice.txt
.venv/bin/python -m voice.setup_models
```
</details>

### 3. Elegir el cerebro de Cloe

```bash
cp .env.example .env
```

| Opción | Ventaja | Qué poner en `.env` |
|---|---|---|
| **Groq** (nube) | Muy rápido, no usa tu GPU | `GROQ_API_KEY=` clave gratis de [console.groq.com/keys](https://console.groq.com/keys) |
| **Gemini** (nube) | Necesaria para el **modo llamada** y buena visión | `GEMINI_API_KEY=` clave gratis de [aistudio.google.com/apikey](https://aistudio.google.com/apikey) |
| **Ollama** (local) | 100 % privado, sin internet | `CLOE_LLM_PROVIDER=ollama` y crea el modelo: `ollama create cloe -f Modelfile` |

Con `CLOE_LLM_PROVIDER=auto` (por defecto) usa Groq o Gemini si hay clave, y si no, Ollama. Las claves también se pueden pegar desde el panel ⚙️ de la GUI.

### 4. Iniciar

```bash
./run_gui.sh                  # mascota de escritorio (arranca Ollama si hace falta)
./run_chat.sh                 # chat en la terminal
./run_chat.sh --voz           # terminal + micrófono (Enter para hablar)
./run_chat.sh --voz-continua  # terminal manos libres
./run_chat.sh --llamada       # modo llamada en tiempo real
```

---

## Cómo usarla

<p align="center">
  <img src="assets/cloe_acciones_rapidas.png" alt="Panel lateral con chips de acción rápida y dock inferior" width="560"/>
</p>

### El orbe

| Gesto | Acción |
|---|---|
| Clic corto | La acaricias y se abre la burbuja de chat |
| **Mantener presionado** | Hablas mientras lo mantienes; al soltar, Cloe responde |
| **Doble clic** | Charla continua manos libres (voz clásica) |
| Arrastrar | Mover a Cloe por la pantalla |
| Clic derecho | Menú: burbuja, dormir, modo llamada, charla continua, voz, salir |

### El dock

| Botón | Acción |
|---|---|
| ♥ | Acariciar (sube el "ronroneo") |
| 🐟 | Darle atún (animación) |
| 🍅 | Pomodoro de 25 min con cuenta regresiva en el orbe |
| 🌙 | Dormir / No molestar: detiene toda actividad autónoma y cuelga llamadas |
| 🔊 | Activar o silenciar la voz de Cloe |
| 📞 | **Modo llamada** en tiempo real (vuelve a pulsar para colgar) |
| 💬 | Mostrar u ocultar la burbuja |

### La burbuja

- **Chips rápidos:** 👁 Pantalla, 📋 Copiado, ⛅ Clima, 💻 Mi PC, 🍅 Pomodoro.
- **Historial:** ver la conversación completa. 🗑 limpia el chat.
- **⚙️ Ajustes:** proveedor de IA (Groq, Gemini u Ollama), API key, motor de voz (Kokoro, Piper, Edge, espeak), timbre y velocidad.

<p align="center">
  <img src="assets/cloe_configuracion.png" alt="Panel de ajustes para elegir modelo de IA, motor de voz y velocidad" width="520"/>
</p>

### Frases para probar

- **Pantalla:** *"Cloe, mira mi pantalla y dime qué tengo abierto"* · *"¿Qué error sale en mi terminal?"*
- **Portapapeles:** copia algo con `Ctrl+C` y di *"explícame lo que acabo de copiar"*.
- **Terminal:** *"¿Qué archivos hay en Descargas?"* · *"Crea una carpeta llamada pruebas en el escritorio"* · *"Borra la carpeta pruebas"* · *"terminal: df -h"*
- **PC:** *"Sube el volumen al 70 %"* · *"Silencia el pc"* · *"Abre la calculadora"* · *"¿Cómo está la batería?"*
- **Clima y web:** *"¿Qué clima hace hoy?"* · *"Busca noticias de inteligencia artificial"*
- **Memoria:** *"Recuerda que soy alérgico a la nuez"* · *"Olvida lo de la nuez"*
- **Tiempo:** *"Recuérdame en 20 minutos sacar la ropa"* · *"Pon un pomodoro"*
- **Google:** *"¿Qué tengo en mi agenda hoy?"* · *"Agenda reunión con Ana mañana a las 4 de la tarde"* · *"Manda un correo a …"*

---

## Modo llamada en tiempo real

Pulsa **📞** y habla con Cloe como en una llamada. Usa un modelo **de voz a voz** (Gemini Live): escucha tu audio directamente y responde con audio en streaming, sin pasar por texto.

| Voz clásica | Modo llamada |
|---|---|
| Espera tu silencio, transcribe, piensa y lee (2 a 4 s) | Responde en **menos de un segundo** |
| No la puedes interrumpir | La **interrumpes** hablando encima |
| Voz sintética leyendo texto | Entonación natural: ríe, duda, reacciona |
| Puede ser 100 % local | Tu voz va a Google durante la llamada |

- Necesita `GEMINI_API_KEY` (gratis) y `requirements-voice.txt`.
- Activa la **cancelación de eco** de PipeWire solo durante la llamada, para que Cloe no se oiga por tus altavoces. No cambia tu configuración de audio.
- Durante la llamada puede usar la terminal segura, el volumen, las apps, el clima, la web, la memoria, Spotify y Google. Para acciones delicadas **tienes que decir tú** *"sí, autorizo"*: el modelo no puede autorizarse solo.
- Se reconecta sola si Google corta la sesión y cuelga sola a los 30 minutos (configurable).

Guía completa: **[docs/MODO_LLAMADA.md](docs/MODO_LLAMADA.md)**.

---

## Seguridad

Cloe puede tocar tu sistema, así que todo lo delicado pasa por un filtro:

| Nivel | Qué incluye | Qué hace Cloe |
|---|---|---|
| **Seguro** | Solo comandos de consulta de una lista blanca (`ls`, `du`, `df`, `ps`, `ss`, `ip addr`, `git status`, `mkdir`…) | Los ejecuta al momento |
| **Requiere autorización** | Todo lo demás: borrar, mover, `sudo`, instalar, redirecciones `>`, scripts, leer archivos con claves (`.ssh`, `.env`…) | Espera a que pulses **Autorizar** o digas *"autorizo"* |
| **Bloqueado** | Formatear discos, borrar el sistema, tu carpeta personal, tus carpetas principales o el propio proyecto | Nunca, ni con autorización |

- Los borrados van a la **papelera** (`gio trash`).
- Solo una orden clara (*"borra la carpeta X"*) cuenta como borrado. Si hay varias coincidencias, pregunta cuál.
- La autorización vale solo para tu **siguiente mensaje** y caduca a los 3 minutos.
- **Enviar correos** y **hacer llamadas telefónicas** también piden autorización.
- Las API keys nunca se pasan a los comandos que ejecuta.

Detalles: **[docs/SEGURIDAD.md](docs/SEGURIDAD.md)**.

---

## Conectar Spotify y Google

```bash
./conectar_cuentas.sh
```

El asistente revisa tus credenciales y abre el navegador para autorizar:

- **Spotify:** pon `SPOTIFY_CLIENT_ID` y `SPOTIFY_CLIENT_SECRET` en `.env` (de [developer.spotify.com/dashboard](https://developer.spotify.com/dashboard), con Redirect URI `http://localhost:8888/callback`).
- **Google:** descarga `credentials.json` (OAuth, "App de escritorio") de [Google Cloud Console](https://console.cloud.google.com/) con las APIs de Calendar y Gmail habilitadas, y ponlo en la carpeta del proyecto. El token se guarda en `token.json` (permisos `600`). Si tenías un `token.pickle` antiguo, se migra solo.

---

## Costos y privacidad

| Parte | Costo | Dónde van tus datos |
|---|---|---|
| Ollama (local) | Gratis | Nada sale de tu PC |
| Whisper, Piper, Kokoro | Gratis | Local |
| Edge-TTS | Gratis | Texto a Microsoft para sintetizar la voz |
| Groq | Nivel gratuito con límites | Conversación a Groq |
| Gemini (chat y modo llamada) | Nivel gratuito con límites. Si activas facturación: unos $0.014 USD por minuto de llamada | Conversación (y voz en el modo llamada) a Google. **En el nivel gratuito Google puede usarla para mejorar sus productos**; en el de pago no |
| Clima y búsqueda | Gratis | Consultas a Open-Meteo, DuckDuckGo y Google News |
| Memoria | Gratis | `memory.json`, local y fuera de git |

Precios oficiales: [aistudio.google.com/docs/pricing](https://aistudio.google.com/docs/pricing).

---

## Solución de problemas

| Problema | Solución |
|---|---|
| `python3 -m venv` falla con *ensurepip* | `sudo apt install python3-venv` o usa `uv venv` |
| "Ollama no está instalado" | Normal si usas Groq o Gemini. Para local: instala Ollama y `ollama create cloe -f Modelfile` |
| El micrófono no capta nada | `wpctl status` → `wpctl set-volume <ID_FUENTE> 1.0`. O elige el micro con `CLOE_MIC_TARGET` |
| Modo llamada: "necesita GEMINI_API_KEY" | Crea la clave gratis y pégala en ⚙️ eligiendo Gemini |
| Modo llamada: "ningún modelo disponible" | Tu clave no tiene acceso a ese modelo: prueba otro con `CLOE_LIVE_MODEL` |
| Modo llamada: Cloe se interrumpe sola | Baja el volumen de los altavoces o usa audífonos con `CLOE_LIVE_ECHO_CANCEL=off` |
| "No pude capturar tu pantalla" (Wayland) | Usa el chip 📋 Copiado o acepta el permiso de captura del portal |
| Cloe no responde a algo de la terminal | Escríbelo directo: `terminal: <comando>` |

Más ayuda de audio: [docs/VOZ_Y_LLAMADAS.md](docs/VOZ_Y_LLAMADAS.md).

---

## Estructura del proyecto

```
Cloe---Asistente-Personal-con-IA/
├── chat.py                    # Cerebro: proveedores (Groq/Gemini/Ollama), herramientas, modo terminal
├── tools.py                   # Herramientas de Spotify, Calendar, Gmail y llamadas
├── Modelfile                  # Personalidad de Cloe (system prompt)
├── gui/
│   └── desktop_pet.py         # Mascota de escritorio (PyQt6)
├── services/
│   ├── terminal_tools.py      # Terminal con lista blanca, bloqueos y autorización
│   ├── confirmation.py        # Acciones pendientes de autorización (terminal, correo, llamadas)
│   ├── live_toolbox.py        # Herramientas disponibles durante el modo llamada
│   ├── pc_control_tools.py    # Volumen, apps y estado del hardware
│   ├── vision_clipboard_tools.py  # Captura de pantalla y portapapeles
│   ├── web_weather_tools.py   # Clima (Open-Meteo) y búsqueda web
│   ├── memory_tools.py        # Memoria persistente, recordatorios y Pomodoro
│   ├── calendar_tools.py      # Google Calendar (fechas en español)
│   ├── gmail_tools.py         # Gmail
│   ├── spotify_tools.py       # Spotify
│   └── google_auth.py         # OAuth de Google (token.json)
├── voice/
│   ├── live.py                # Modo llamada: Gemini Live, audio en streaming, cancelación de eco
│   ├── stt.py · tts.py        # Whisper · Kokoro / Piper / Edge / espeak
│   ├── audio.py · io.py       # Micrófono, altavoz y fachada VoiceIO
│   └── setup_models.py        # Descarga de modelos de voz
├── tests/                     # Tests (pytest)
├── scripts/generar_gifs.py    # Regenera los GIFs de docs/gifs
├── docs/                      # Guías detalladas
├── run_gui.sh · run_chat.sh   # Lanzadores
└── conectar_cuentas.sh        # Asistente para Spotify y Google
```

---

## Documentación detallada

| Guía | Contenido |
|---|---|
| [docs/MODO_LLAMADA.md](docs/MODO_LLAMADA.md) | Cómo funciona la llamada, configuración, eco, herramientas, costos |
| [docs/SEGURIDAD.md](docs/SEGURIDAD.md) | Filtro de la terminal, autorizaciones, rutas protegidas, secretos |
| [docs/CONFIGURACION.md](docs/CONFIGURACION.md) | Todas las variables de `.env` |
| [docs/VOZ_Y_LLAMADAS.md](docs/VOZ_Y_LLAMADAS.md) | Voz clásica (Whisper, Piper, Kokoro), micrófono y telefonía |
| [docs/DESARROLLO.md](docs/DESARROLLO.md) | Arquitectura, tests y cómo regenerar los GIFs |

---

## Licencia y créditos

Copyright 2026 [Brax05](https://github.com/Brax05). Distribuido bajo la **[Licencia Apache 2.0](LICENSE)**.

Puedes usar, modificar y redistribuir Cloe (también en proyectos comerciales) **siempre que des crédito**:

1. Conserva los archivos [`LICENSE`](LICENSE) y [`NOTICE`](NOTICE) en tu copia o derivado. La sección 4 de la licencia obliga a mantener el contenido de `NOTICE` en tu distribución, tu documentación o la pantalla de créditos de tu programa.
2. Indica qué archivos modificaste.
3. Menciona el proyecto original con su enlace, por ejemplo:

```markdown
Basado en [Cloe — Asistente Personal con IA](https://github.com/Brax05/Cloe---Asistente-Personal-con-IA) de [Brax05](https://github.com/Brax05).
```

Las dependencias (PyQt6, edge-tts, Piper, etc.) tienen sus propias licencias; están listadas en [`NOTICE`](NOTICE).
