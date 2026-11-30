# Seguridad

Cloe puede ejecutar comandos, mover tu volumen, abrir aplicaciones, enviar correos y hacer llamadas. Esta guía explica qué hace sola, qué te pregunta y qué no hará nunca.

<p align="center">
  <img src="gifs/cloe_terminal_segura.gif" alt="Consulta segura, borrado con autorización y comando bloqueado" width="614"/>
</p>

## Terminal: tres niveles

Todo comando pasa por `classify_command_safety` en [`services/terminal_tools.py`](../services/terminal_tools.py), venga de una regla rápida, del LLM o del modo llamada.

### 1. Bloqueado: nunca se ejecuta, ni con autorización

- Formatear o particionar discos: `mkfs`, `fdisk`, `parted`, `wipefs`, `shred`, `dd of=/dev/…`.
- Bombas fork, `--no-preserve-root`, `curl … | bash`.
- Apagar o reiniciar: `shutdown`, `reboot`, `poweroff`.
- `chmod`/`chown -R` sobre `/`.
- **Borrar rutas protegidas** con `rm`, `rmdir`, `unlink`, `trash` o `gio trash`:
  - `/`, `/home`, `/etc`, `/usr`, `/var`, `/boot`, `/tmp` y otras carpetas del sistema;
  - tu carpeta personal y sus carpetas principales (Escritorio, Documentos, Descargas, Imágenes, Música, Vídeos);
  - `.ssh`, `.gnupg`, `.config`, `.local`;
  - el proyecto de Cloe;
  - **cualquier carpeta que contenga** alguna de las anteriores.

  También se detectan las variantes `~`, `~/`, `$HOME`, `*`, `.` (el comando se ejecuta en tu HOME) y comodines como `~/Escr*`.

### 2. Seguro: se ejecuta al momento

Solo si **todas** las partes del comando están en la lista blanca de consulta:

`ls`, `pwd`, `whoami`, `id`, `uname`, `date`, `uptime`, `df`, `du`, `free`, `ps`, `ss`, `ip` (sin `set`/`add`/`del`…), `lsblk`, `lscpu`, `cat`, `head`, `tail`, `wc`, `grep`, `rg`, `tree`, `stat`, `file`, `find` (sin `-delete`/`-exec`), `which`, `echo`, `sort`, `uniq`, `cut`, `sensors`, `top -b`, `git status/log/diff/show/…`, `mkdir`, `nvidia-smi`, `lsof`, `pgrep`…

Además debe cumplir:

- sin redirecciones que escriban (`>`, `>>`; se permite `2>/dev/null`);
- sin `$(…)`, comillas invertidas, procesos en segundo plano (`&`) ni subshells;
- sin opciones que escriban archivos (`--output`, `sort -o`, `uniq entrada salida`);
- sin rutas con credenciales: `.ssh`, `.env`, `token.json`, `credentials.json`, `/etc/shadow`, llaves privadas…

### 3. Requiere autorización: todo lo demás

Borrar, mover, copiar, `sudo`, instalar paquetes, `kill`, `chmod`, `git` que modifica, scripts (`python -c`, `bash`, `xargs`…), redirecciones, leer archivos con claves.

Cloe prepara el comando, te lo muestra y espera:

- **Autorizar:** pulsa ✅ en la tarjeta, o responde *"autorizo"*, *"sí"*, *"dale"*, *"hazlo"*…
- **Cancelar:** pulsa ❌, o responde *"no"*, *"cancela"*, *"mejor no"*…
- **Cualquier otra cosa** que digas descarta el comando sin ejecutarlo.
- Caduca a los **3 minutos**.
- Al ejecutarse se vuelve a comprobar: un comando bloqueado no se ejecuta aunque se autorice.

## Borrados

- Solo cuenta como borrado una **orden clara** al inicio del mensaje (*"borra la carpeta X"*, *"elimina el archivo notas.txt del escritorio"*). Preguntas como *"¿cómo elimino duplicados de una lista?"* o *"elimina los espacios de este texto"* no tocan archivos.
- Busca en Escritorio y Descargas, o en la carpeta que indiques. Primero por nombre exacto; si no, por nombres que **contengan** lo que dijiste (mínimo 4 letras).
- Si hay **varias coincidencias**, pregunta cuál en lugar de adivinar.
- Siempre pide autorización y usa **`gio trash`**, así que puedes recuperar lo borrado desde la papelera.

## Correos, llamadas y otras herramientas

| Acción | Qué pasa |
|---|---|
| `gmail_send` | El correo queda pendiente; se envía solo si autorizas |
| `phone_call` | La llamada queda pendiente y además debe estar en `CLOE_CALL_ALLOWLIST` |
| Abrir aplicaciones | Solo programas con una entrada `.desktop` (apps gráficas). `poweroff`, `rm`, `bash`… nunca |
| Volumen | Solo con órdenes claras (*"sube el volumen"*). *"Explícame más sobre el audio"* no lo toca |
| JSON de herramientas en el texto | Solo se ejecuta si nombra una herramienta real y activa |

## Modo llamada

El modelo de voz podría "creer" que dijiste que sí. Por eso `responder_autorizacion` comprueba la **transcripción de tu voz**:

- **Sí claro** (*"sí, autorizo"*, *"adelante"*): se ejecuta.
- **No claro** (*"no"*, *"cancela"*): se cancela.
- **Nada claro:** no se ejecuta y Cloe te vuelve a preguntar.

Ver [MODO_LLAMADA.md](MODO_LLAMADA.md).

## Secretos

- `.env`, `token.json`, `token.pickle`, `credentials.json`, `memory.json` y los modelos de voz están en `.gitignore`.
- El token de Google se guarda como JSON con permisos `600` (antes era `pickle`; se migra solo).
- Las variables `GROQ_API_KEY`, `GEMINI_API_KEY`, `SPOTIFY_CLIENT_*`, `OPENAI_API_KEY` y `ANTHROPIC_API_KEY` **se quitan del entorno** de los comandos de terminal: `echo $GROQ_API_KEY` no devuelve nada.
- La clave de Gemini viaja en una cabecera HTTP, no en la URL.

## Tests

[`tests/test_terminal_safety.py`](../tests/test_terminal_safety.py), [`tests/test_confirmation.py`](../tests/test_confirmation.py) y [`tests/test_live_call.py`](../tests/test_live_call.py) cubren cada regla anterior: más de 100 comandos clasificados y flujos de autorización. Si cambias el filtro, ejecuta `python -m pytest -q`.

## Límites honestos

El filtro reduce mucho el riesgo, pero no es un sandbox. Un comando autorizado se ejecuta con tus permisos de usuario. **Lee el comando antes de autorizarlo.**
