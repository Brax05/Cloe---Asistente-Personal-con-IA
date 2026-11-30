# Configuración (`.env`)

Copia la plantilla y edita lo que necesites:

```bash
cp .env.example .env
```

Todo es opcional salvo que lo indique la tabla. Las API keys y el proveedor de IA también se pueden cambiar desde ⚙️ en la GUI, que los guarda en `.env`.

## Cerebro (LLM)

| Variable | Por defecto | Descripción |
|---|---|---|
| `CLOE_LLM_PROVIDER` | `auto` | `auto` (Groq → Gemini → Ollama según qué claves haya), `groq`, `gemini` u `ollama` |
| `GROQ_API_KEY` | — | Clave gratuita de [console.groq.com/keys](https://console.groq.com/keys) |
| `CLOE_GROQ_MODEL` | `llama-3.3-70b-versatile` | Modelo de texto de Groq. Si falla, prueba otros de tu cuenta |
| `CLOE_GROQ_VISION_MODEL` | — | Modelo de Groq para "mira mi pantalla" (si no, elige uno con visión) |
| `GEMINI_API_KEY` | — | Clave gratuita de [aistudio.google.com/apikey](https://aistudio.google.com/apikey). También la usa el modo llamada |
| `CLOE_GEMINI_MODEL` | `gemini-2.5-flash` | Modelo de Gemini para el chat |
| `OLLAMA_HOST` | `http://127.0.0.1:11434` | Servidor de Ollama |
| `CLOE_OLLAMA_MODEL` | `cloe` | Modelo local (créalo con `ollama create cloe -f Modelfile`) |
| `TIMEZONE` | `America/Mexico_City` | Zona horaria para la agenda |

## Modo llamada (Gemini Live)

| Variable | Por defecto | Descripción |
|---|---|---|
| `CLOE_LIVE_MODEL` | `gemini-3.8-live` | Modelo de voz a voz |
| `CLOE_LIVE_FALLBACK_MODELS` | `gemini-2.5-flash-native-audio-preview-12-2025` | Respaldo si tu clave no accede al principal (separados por comas) |
| `CLOE_LIVE_VOICE` | `Kore` | Voz de Gemini |
| `CLOE_LIVE_ECHO_CANCEL` | `auto` | `auto`, `on` u `off` (usa `off` con audífonos) |
| `CLOE_LIVE_SILENCE_MS` | `0` | Silencio para cerrar tu turno; `0` usa el valor del servidor |
| `CLOE_LIVE_MAX_MINUTES` | `30` | Duración máxima de una llamada |

Más detalle en [MODO_LLAMADA.md](MODO_LLAMADA.md).

## Voz clásica: reconocimiento (Whisper)

| Variable | Por defecto | Descripción |
|---|---|---|
| `CLOE_STT_MODEL` | `small` | `tiny`, `base`, `small`, `medium`, `large-v3` (más grande = más preciso y más lento) |
| `CLOE_STT_DEVICE` | `auto` | `auto` (CUDA si puede, si no CPU), `cuda`, `cpu` |
| `CLOE_STT_COMPUTE_TYPE` | `auto` | `auto`, `float16`, `int8`, `float32` |
| `CLOE_STT_LANGUAGE` | `es` | Idioma esperado |
| `CLOE_STT_BEAM_SIZE` | `1` | Más alto = algo más preciso y más lento |
| `CLOE_STT_PROMPT` | *(frase de contexto)* | Texto que orienta a Whisper (nombres propios, jerga) |
| `CLOE_STT_DOWNLOAD_ROOT` | `voice/models/whisper` | Dónde se guardan los modelos |

## Voz clásica: síntesis (TTS)

| Variable | Por defecto | Descripción |
|---|---|---|
| `CLOE_TTS_ENGINE` | `kokoro` | `auto`, `edge`, `kokoro`, `piper`, `espeak`, `none`. Edge cae a Kokoro o Piper sin internet |
| `CLOE_KOKORO_VOICE` | `ef_dora` | `ef_dora` (femenina), `em_alex` (masculina) |
| `CLOE_KOKORO_SPEED` | `1.08` | Velocidad |
| `CLOE_KOKORO_LANG` | `es` | Idioma |
| `CLOE_KOKORO_MODEL` / `CLOE_KOKORO_VOICES` | `voice/models/kokoro/…` | Rutas de los modelos (`python -m voice.setup_models --kokoro`) |
| `CLOE_PIPER_VOICE` | `es_MX-claude-high` | Voz de Piper (`python -m voice.setup_models --voice NOMBRE`) |
| `CLOE_PIPER_LENGTH_SCALE` | `0.98` | Menor = habla más rápido |
| `CLOE_PIPER_NOISE_SCALE` / `CLOE_PIPER_NOISE_W` | `0.667` / `0.8` | Variación de entonación |
| `CLOE_PIPER_BIN` / `CLOE_PIPER_MODEL` / `CLOE_PIPER_CONFIG` / `CLOE_PIPER_ESPEAK_DATA` | `voice/vendor/…` | Rutas personalizadas de Piper |
| `CLOE_EDGE_VOICE` | `es-MX-DaliaNeural` | Voz de Edge-TTS |
| `CLOE_EDGE_RATE` / `CLOE_EDGE_PITCH` | `+6%` / `+2Hz` | Velocidad y tono de Edge |
| `CLOE_MAX_SPEAK_CHARS` | `1500` | Máximo de caracteres que lee en voz alta |
| `CLOE_CLEAN_TEXT` | `true` | Quitar kaomojis y markdown antes de hablar |
| `CLOE_SPEAK_SOLO` | `false` | Leer también los mensajes espontáneos de la mascota |

## Voz clásica: micrófono y detección de voz

| Variable | Por defecto | Descripción |
|---|---|---|
| `CLOE_MIC_TARGET` / `CLOE_SPEAKER_TARGET` | — | Fuente o salida concreta de PipeWire/ALSA (`wpctl status`). También las usa el modo llamada |
| `CLOE_VOICE_SILENCE_MS` | `600` | Silencio que cierra tu turno |
| `CLOE_VOICE_MIN_SPEECH_MS` | `240` | Voz mínima para considerar que hablaste |
| `CLOE_VOICE_MAX_RECORD_S` | `30` | Grabación máxima |
| `CLOE_VOICE_NO_SPEECH_TIMEOUT_S` | `8` | Cancela la escucha si no hablas |
| `CLOE_VOICE_THRESHOLD` | `0.010` | Umbral mínimo de voz (RMS en banda 300-3400 Hz) |
| `CLOE_VOICE_CALIBRATION_MS` | `300` | Calibración del ruido ambiente |
| `CLOE_VOICE_NOISE_MULT` / `CLOE_VOICE_NOISE_SUSTAIN` | `2.3` / `1.6` | Umbral = ruido × factor (al empezar / al continuar) |
| `CLOE_VOICE_START_FRAMES` | `3` | Cuadros seguidos sobre el umbral para empezar |
| `CLOE_VOICE_PEAK_RATIO` | `1.5` | Pico mínimo frente al umbral |
| `CLOE_VOICE_MAX_THRESHOLD` | `0.080` | Tope del umbral adaptativo |
| `CLOE_SAMPLE_RATE` / `CLOE_FRAME_MS` | `16000` / `30` | Parámetros de captura |

## Spotify y Google

| Variable | Por defecto | Descripción |
|---|---|---|
| `SPOTIFY_CLIENT_ID` / `SPOTIFY_CLIENT_SECRET` | — | De [developer.spotify.com/dashboard](https://developer.spotify.com/dashboard) |
| `SPOTIFY_REDIRECT_URI` | `http://localhost:8888/callback` | Debe coincidir con la de tu app de Spotify |
| `SPOTIFY_PLAYLIST_ID` | — | Playlist de contexto inicial (opcional) |
| `GOOGLE_CREDENTIALS_PATH` | `credentials.json` | Cliente OAuth "App de escritorio" |
| `GOOGLE_TOKEN_PATH` | `token.json` | Token guardado (permisos 600). Un `.pickle` antiguo se migra solo |

## Llamadas telefónicas reales (experimental)

| Variable | Por defecto | Descripción |
|---|---|---|
| `CLOE_CALL_PROVIDER` | `none` | `none`, `sip`, `webrtc`, `android`. Hoy no hay proveedor implementado |
| `CLOE_CALL_MAX_DURATION_S` | `300` | Duración máxima |
| `CLOE_CALL_ALLOWLIST` | — | Números permitidos, separados por comas |

No confundir con el **modo llamada**, que es hablar con Cloe por voz. Esto es que Cloe marque a un teléfono. Ver [VOZ_Y_LLAMADAS.md](VOZ_Y_LLAMADAS.md).
