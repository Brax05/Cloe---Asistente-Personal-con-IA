# Modo llamada en tiempo real

Habla con Cloe como en una llamada telefónica: responde en menos de un segundo, la puedes interrumpir y suena natural.

<p align="center">
  <img src="gifs/cloe_modo_llamada.gif" alt="Llamada con Cloe con transcripción en vivo e interrupción" width="614"/>
</p>

## Por qué suena distinto a la voz clásica

La voz clásica encadena cuatro pasos y cada uno suma espera:

```
tú hablas → 900 ms de silencio → Whisper transcribe → el LLM escribe → Piper lee → vuelve a escuchar
```

El modo llamada usa un modelo **de voz a voz** (Gemini Live). Escucha tu audio en streaming y responde con audio en streaming:

```
micrófono ──PCM 16 kHz──▶ Gemini Live ──PCM 24 kHz──▶ altavoz
     ▲                        │
     └── cancelación de eco ◀─┘   (el micro no oye a Cloe)
```

- **Detección de turno en el servidor:** Gemini decide cuándo terminaste de hablar.
- **Interrupción:** si hablas encima, el servidor avisa (`interrupted`) y Cloe vacía el altavoz en unos milisegundos.
- **Transcripción en vivo:** lo que dices y lo que responde aparecen en la burbuja y quedan en el historial. Al colgar puedes seguir la conversación por texto.

## Cómo usarla

1. Crea una API key gratuita en [aistudio.google.com/apikey](https://aistudio.google.com/apikey).
2. En la GUI abre ⚙️, elige **Gemini** y pégala (o ponla en `.env` como `GEMINI_API_KEY=`).
3. Instala las dependencias de voz: `pip install -r requirements-voice.txt` (incluye `google-genai`).
4. Pulsa **📞** en el dock (o clic derecho → *Modo llamada*). Pulsa otra vez para colgar.

Desde la terminal: `./run_chat.sh --llamada` (Ctrl+C para colgar).

Durante la llamada:

- Puedes **escribir** en la burbuja y Cloe lo recibe dentro de la misma conversación.
- La charla continua y "mantener para hablar" se desactivan, porque la llamada ya escucha todo el tiempo.
- 🌙 Dormir cuelga la llamada.

## Cancelación de eco

Con altavoces, el micrófono oye la voz de Cloe y el servidor creería que la estás interrumpiendo. Para evitarlo, al empezar la llamada Cloe lanza una **instancia propia de PipeWire** con el módulo `echo-cancel` (WebRTC):

- Usa como referencia la salida de audio predeterminada y entrega un micrófono "limpio" (`cloe_aec_source`).
- **No cambia** tus dispositivos predeterminados.
- Desaparece al colgar.

| `CLOE_LIVE_ECHO_CANCEL` | Comportamiento |
|---|---|
| `auto` (por defecto) | Intenta cancelar el eco. Si no puede, silencia el micro mientras Cloe habla (y entonces no la puedes interrumpir) |
| `on` | Exige cancelación de eco; si falla, la llamada no empieza |
| `off` | Micrófono abierto siempre. Úsalo **con audífonos** |

Requiere PipeWire con `libspa-aec-webrtc` (viene en Ubuntu reciente). Con ALSA puro se usa el modo de silenciar el micro.

## Herramientas durante la llamada

| Herramienta | Ejemplo |
|---|---|
| `usar_terminal` | *"¿Cuánto espacio me queda?"*, *"borra la carpeta pruebas del escritorio"* |
| `responder_autorizacion` | *"Sí, autorizo"* / *"No, cancela"* |
| `controlar_pc` | *"Sube el volumen a 60"*, *"abre Firefox"*, *"¿cómo está la batería?"* |
| `clima` | *"¿Qué clima hace en Monterrey?"* |
| `buscar_web` | *"Busca noticias de la F1"* |
| `memoria` | *"Recuerda que mi gato se llama Milo"* |
| Spotify, Calendar, Gmail | Si los conectaste con `./conectar_cuentas.sh` |

**Autorizaciones en voz:** los comandos delicados, los correos y las llamadas telefónicas quedan pendientes y Cloe te pregunta. Solo se ejecutan si **la transcripción de lo que tú dijiste** contiene un sí claro (*"sí, autorizo"*, *"adelante"*, *"hazlo"*). Si el modelo intenta autorizar sin que lo digas, la acción no se ejecuta. También puedes pulsar **Autorizar** / **Cancelar** en la tarjeta.

## Configuración

| Variable | Por defecto | Para qué |
|---|---|---|
| `GEMINI_API_KEY` | — | Obligatoria |
| `CLOE_LIVE_MODEL` | `gemini-3.8-live` | Modelo principal |
| `CLOE_LIVE_FALLBACK_MODELS` | `gemini-2.5-flash-native-audio-preview-12-2025` | Se prueban en orden si tu clave no tiene acceso al principal (separados por comas) |
| `CLOE_LIVE_VOICE` | `Kore` | Voz de Gemini (Kore, Aoede, Leda, Puck, Charon…) |
| `CLOE_LIVE_ECHO_CANCEL` | `auto` | Ver tabla de arriba |
| `CLOE_LIVE_SILENCE_MS` | `0` (servidor) | Silencio para dar por terminado tu turno. Súbelo si te corta al pensar |
| `CLOE_LIVE_MAX_MINUTES` | `30` | Fusible: cuelga sola tras este tiempo |
| `CLOE_MIC_TARGET` / `CLOE_SPEAKER_TARGET` | — | Micrófono o altavoz concretos de PipeWire/ALSA |

## Sesiones largas

- Google cierra la conexión más o menos cada 10 minutos. Cloe guarda el identificador de **reanudación de sesión** y se reconecta sin perder el contexto.
- Se activa la **compresión de contexto** (ventana deslizante), así que la llamada no tiene límite de duración por tokens.
- Si la red va lenta, se descarta audio viejo del micro en vez de acumular retraso.

## Costos y privacidad

- **Nivel gratuito:** $0, con límites de uso que Google no detalla. Si se agotan, Cloe te avisa.
- **Nivel de pago** (si activas facturación en Google Cloud): $0.005 USD por minuto de tu voz y $0.018 USD por minuto de voz de Cloe. Eso da aproximadamente **$0.014 USD por minuto** de conversación.
- **Privacidad:** tu voz se envía a Google durante la llamada. En el **nivel gratuito** Google indica que puede usar los datos para mejorar sus productos; en el de pago no.

Precios y fechas de retiro de modelos: [aistudio.google.com/docs/pricing](https://aistudio.google.com/docs/pricing) · [aistudio.google.com/docs/deprecations](https://aistudio.google.com/docs/deprecations).

## Problemas frecuentes

| Síntoma | Qué hacer |
|---|---|
| "Ninguno de estos modelos de Gemini Live está disponible" | Tu clave no tiene acceso. Prueba otro con `CLOE_LIVE_MODEL` |
| "Se agotó la cuota gratuita" | Espera un rato o activa facturación |
| Cloe se interrumpe sola | Baja el volumen de los altavoces, usa audífonos con `CLOE_LIVE_ECHO_CANCEL=off` o revisa que exista `libspa-aec-webrtc` |
| Te corta cuando haces pausas | `CLOE_LIVE_SILENCE_MS=900` (o más) |
| No te escucha | `wpctl status` y sube el volumen de la fuente; o fija `CLOE_MIC_TARGET` |
| Responde en otro idioma | Gemini detecta el idioma solo. Cloe tiene instrucción de hablar en español de México salvo que le hables en otro |

## Implementación

- [`voice/live.py`](../voice/live.py): `LiveCallSession` (asyncio en un hilo propio), `MicStream` / `SpeakerStream` (`pw-record` / `pw-play`, con `arecord` / `aplay` como respaldo), `EchoCanceller`, reconexión y respaldo de modelos.
- [`services/live_toolbox.py`](../services/live_toolbox.py): declaraciones de herramientas, estilo de llamada del system prompt y verificación de autorizaciones habladas.
- Tests: [`tests/test_live_call.py`](../tests/test_live_call.py). Simulan el servidor y el SDK, sin red ni micrófono.

Escrito desde cero con la documentación oficial de la Live API y el SDK `google-genai` (Apache 2.0).
