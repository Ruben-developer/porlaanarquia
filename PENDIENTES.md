# Pendientes — Por la Anarquía

Portal de noticias y difusión anarquista.
Dominio final: `porlaanarquia.antarquia.cl`

## Hecho

- [x] Base del repositorio (git, README, `.gitignore`).
- [x] Maqueta de portada tipo prensa libertaria integrada: `index.html`, `styles.css`, `app.js`, `favicon.svg`.
- [x] Secciones navegables: Portada, Noticias, Recortes, Agenda, Efemérides, Comunicados, Contacto.
- [x] Modo diurno / nocturno, buscador y filtros, agenda guardada en `localStorage`.
- [x] Portada ajustada: nuevo lema, «Año I» dinámico, fecha a la derecha, imagen de *La Protesta* y título sin línea.
- [x] Cabecera móvil en una sola línea: «Año I - Stgo» a la izquierda y fecha corta (`MIE 23 DIC 2026`) a la derecha; en escritorio se mantiene la fecha completa.
- [x] Eliminado el aviso «Maqueta de rediseño» de la barra superior.
- [x] Portada a dos columnas (bienvenida 2/3, últimos comunicados 1/3) y textos de bienvenida nuevos.
- [x] Correo de contacto real: `contacto-porlaanarquia@riseup.net`.
- [x] Formulario de contacto funcional sin backend: arma un `mailto:` con asunto y cuerpo.
- [x] Contenido sacado de `app.js` a `datos/*.json` y cargado con `fetch`.
- [x] Archivo de noticias por año y mes (chips «Por año» y «Por mes»).
- [x] Configuración de Pages CMS (`.pages.yml`) y script de validación (`scripts/validar.mjs`).
- [x] Workflow de CI en `.github/workflows/ci.yml`: valida los JSON, el HTML y escanea secretos.
- [x] Workflow subido: el token de `gh` ya tiene el scope `workflow`.
- [x] Fuentes auto-hospedadas en `assets/fonts/` (se quitó Google Fonts).
- [x] CSP y `Referrer-Policy` en `index.html`; escapado completo de todo el contenido en `app.js`.
- [x] Imágenes en el CMS: portada editable (`datos/portada.json`), imagen opcional por nota, afiche en el detalle de Agenda e imagen en el detalle de Efemérides.
- [x] Sección **Recortes**: extractos, frases e historias, con filtros por `tipo`.
- [x] Formato en los textos del CMS: campos largos como `rich-text` (Markdown) y
      render propio (`markdown.js`) con negrita, cursiva, listas, citas, títulos y
      enlaces; se escapa el HTML. Sin dependencias.
- [x] Recortes largos: la tarjeta muestra el primer párrafo y «Leer completo»
      abre la historia en una vista de lectura propia (`#recorte`); el resto va
      en el campo opcional `cuerpo` o en los párrafos siguientes de `texto`.
- [x] «Leer más» en Agenda y Efemérides, con el detalle desplegable; las listas van sin imágenes.
- [x] Agenda: próximas primero y pasadas agrupadas al final, apagadas y marcadas «Ya pasó»; año visible en la fecha de cada actividad.
- [x] Categorías de Noticias dinámicas: los chips salen de las categorías escritas en las notas.
- [x] Contenido de ejemplo reducido; hoy hay 2 notas, 2 recortes (uno largo), 5 actividades, 4 efemérides y 2 comunicados.
- [x] Portada con «Últimas noticias» bajo el grabado, «Del archivo», eventos del mes y efeméride.
- [x] **Recortes → Lecturas** y **Agenda → Eventos** en la interfaz, conservando rutas y archivos.
- [x] **Publicación en un paso**: `scripts/publicar.sh` valida, abre el PR, espera el CI, mergea y verifica el deploy de Workers.
- [x] **Publicación separada de la cosecha**: `scripts/publicar-cosecha.sh` aplica solo los cambios de `datos/` sobre `origin/main` en un worktree temporal; el cron con `PUBLICAR=1` ya no arrastra `develop` ni Zarpazo.
- [x] `publicar.sh` sincroniza `develop` con `origin/develop` antes de subir y la deja al día al terminar (corrige el `non-fast-forward` del cron).
- [x] **Sincronización automática** `main → develop` y CI también en `main` (commits de Pages CMS).
- [x] **Bandeja de prensa** sin IA: `scripts/bandeja.py` lee RSS/Atom de `datos/fuentes.json`; versión local y Action diario.

## Correos

- [ ] Crear en Riseup el alias `contacto-porlaanarquia@riseup.net` (entrega en
      `antarquia@riseup.net`) y probar un envío real.

## Nombres

- [x] **Recortes → Lecturas** en la navegación, la sección y el CMS; la ruta
      `#recortes` y `datos/recortes.json` no cambian.
- [x] **Agenda → Eventos** en la navegación y la sección; «agenda» queda como
      alias en los textos y la ruta `#agenda` no cambia.

## Contenido real (antes de publicar)

- [x] Terminar de cargar las notas rescatadas del blog viejo.
- [x] Reemplazar las lecturas, actividades y comunicados que sigan siendo de ejemplo.
- [x] Quitar la nota al pie del lector: ya no queda ningún aviso de maqueta en el código. Todo el texto de ejemplo vive en `datos/*.json` y se puede borrar desde Pages CMS.
- [x] Probar Pages CMS de punta a punta: se subió `assets/1.png`, se editó una
      efeméride y se agregó la actividad «Comedor Vegano»; los commits del CMS
      (`b121380`, `b3d6779`, `ed4bd33`, `7125ba6`) y el deploy salieron bien.

## Zarpazo (pasquín)

- [x] Colección `datos/zarpazo.json` y sección **Zarpazo** (`/zarpazo`) con
      encabezado **Zarpazo** y subtítulo **PASQUÍN**; cada número muestra
      solo `N°0 · AGUA` en tipografía más pequeña, sin repetir «Zarpazo» ni
      «PASQUÍN», con portada, lectura al hacer clic en la portada o el número
      (`/zarpazo/0`) y **Descargar PDF** directo; sin botón «Leer» redundante,
      sin cantidad de caras ni textos de «suplemento».
- [x] Lector en modal (`/zarpazo/<numero>`, por ejemplo `/zarpazo/0`) que
      contiene solo la hoja, sin cabecera, botones ni contador: panfleto de una
      hoja con dos caras (anverso y reverso) que gira sobre su centro con un
      resorte amortiguado,
      flexión en seis franjas, luz y sombra dinámicas; un clic o toque en
      cualquier parte de la hoja alterna anverso y reverso, además de arrastrar,
      deslizar, teclado y cierre tocando fuera, deslizando hacia abajo, con
      `Esc` o Atrás; sin enlaces a imágenes y con el PDF como única copia desde
      la lista.
- [x] Zarpazo N°0 «Agua» (diciembre 2026, Puente Alto) con su PDF en
      `assets/zarpazo/`.
- [x] Lector con pdf.js 3.11.174 autoalojado en `assets/pdf/` (licencia Apache
      2.0): las caras y la portada se dibujan directamente desde el PDF a la
      resolución física de la pantalla, con sobrerrender de 2× en pantallas de
      1× para que el texto también se vea nítido en escritorio, sin WebP por
      página ni script de conversión.
- [x] Nitidez en escritorio: la hoja queda plana en reposo (sin perspectiva,
      `preserve-3d`, transforms ni `will-change`) y el contexto 3D con la
      flexión se activa solo durante el giro; así el texto en reposo se ve
      igual de nítido que una imagen fija.
- [x] Nombre visible **Zarpazo** con el descriptor **PASQUÍN**; lector PDF
      como experiencia principal y PDF como copia portable/imprimible.
- [x] Zarpazo revisado en beta y publicado en producción el 2026-12-29
      (lector PDF, tarjeta simplificada y cambio de nombre).

## Publicado en Cloudflare Workers

- [x] Repo público: https://github.com/Ruben-developer/porlaanarquia
- [x] Producción: `main` → **https://porlaanarquia.antarquia.cl/**
- [x] Beta: `develop` → **https://porlaanarquia-beta.antarquia.cl/**
- [x] Rutas reales (`/noticias`, `/agenda`...) con fallback SPA.
- [x] GitHub Pages retirado.

Para publicar:
```bash
cd /home/nbk/Repositorios/porlaanarquia
scripts/publicar.sh "feat: qué cambia"
```

## Archivo del WordPress (2016–2019)

- [x] Inventario de las 103 entradas de `porlaanarquia.wordpress.com` y de sus
      149 imágenes.
- [x] 111 imágenes pasadas por el filtro de grabado de `utils.antarquia.cl`;
      las 71 que quedaron en uso se guardan en `assets/` como WebP.
- [x] Triaje: 57 entradas conservadas y 17 descartadas (duplicados, avisos
      vencidos o entradas sin contenido propio). 29 ya estaban migradas.
- [x] Reparto: 7 notas en `datos/noticias.json`, 31 lecturas en
      `datos/recortes.json`, 13 actividades en `datos/agenda.json` y 6 avisos y
      convocatorias en `datos/comunicados.json`.
- [x] Reclasificación (2026-12-31): `wp-689`, `wp-651`, `wp-589` y `wp-576`
      pasaron de Comunicados a Eventos. `wp-689` se separó en dos actividades:
      el conversatorio del sábado 27 de abril de 2019 (con el afiche del 20 de
      abril en la galería) y la Jornada Ácrata del sábado 11 de mayo de 2019.
      La Jornada en Solidaridad con Franco Contreras incorpora su afiche.
      Quedan 7 comunicados y 26 actividades.
- [x] Tipos de Lecturas en `.pages.yml`: Extracto, Frase, Historia, Artículo,
      Biografía, Entrevista y Documento.
- [ ] 38 imágenes del WordPress viejo no se pudieron recuperar (403/410 en
      `fbcdn.net`, `editorialgatonegro` y otros). Quedan 15 entradas sin imagen.
- [ ] (Opcional) Revisar los textos migrados uno por uno: se limpió el HTML y se
      corrigieron acentos y mayúsculas de los títulos, pero no se reescribió el
      contenido.

## Bandeja de prensa

- [x] Revisar la lista de `datos/fuentes.json`: quedaron 15 medios activos.
      Se descartaron dominios caídos o secuestrados (`hommodolars.org`,
      `accion-directa.org`, `contrainfo.org`, `documentacion.cl`,
      `instintosalvaje.noblogs.org`, `grupogomezrojas.noblogs.org`,
      `periodicoacracia.com`) y feeds demasiado generalistas para Chile.
- [x] Cosecha clasificada y deduplicada: `scripts/cosecha.py` lee el texto de
      cada nota, propone destino y categoría, y compara contra el portal y el
      índice histórico (texto exacto, casi duplicado, SimHash y mismo evento).
- [x] Destino diario local: crons instalados a las 08:10 (bandeja) y 08:30
      (cosecha automática), con registro en `~/.local/state/porlaanarquia/`.
      El Action público de la bandeja sigue activo; ninguno publica solo.
- [x] Modo automático sin revisión: `scripts/cosecha-automatica.sh` exige
      fuente o texto anarquista y español para todo, y relación con Chile solo
      a Noticias, Eventos y Comunicados (`--regla-editorial`); inserta solo un
      extracto con crédito y enlace, omite Evento/Efeméride y valida con
      rollback. `PUBLICAR=1` publica en la misma corrida (activado en cron).
- [x] Limpieza de lo cosechado que no cumplía Chile + español: se eliminaron
      10 noticias (CNT/España y CrimethInc./inglés); las 4 lecturas españolas
      anarquistas se restauraron al aclarar que Lecturas y Efemérides pueden
      ser internacionales. Quedaron la editorial de El Sol Ácrata y el
      comunicado de Solidaridad Obrera.
- [x] Regla editorial por secciones aplicada en `cosecha.py`, `importar.py` y
      `revisar.py`: Noticias, Eventos y Comunicados exigen Chile (o tema
      relevante) y español; Lecturas y Efemérides solo exigen español (y
      anarquismo si son cosechadas con `cos-`).
- [x] Archivo histórico revisado bajo la regla por secciones: se eliminaron
      los dos locales claramente no chilenos (comunicado de la Federación
      Anarquista de Turín y evento de Montevideo/Uruguay) y se conservó todo el
      archivo internacional de Lecturas y Efemérides en español. La auditoría
      actual no detecta registros fuera de la regla.
- [x] Auditoría reutilizable: `scripts/revisar.py` informa y, con `--aplicar`,
      elimina lo que no cumpla la regla por sección, con validación y rollback.
- [x] Post-revisión semiautomática: `scripts/importar.py` crea fichas desde
      las casillas marcadas, las inserta en `datos/*.json` con validación y
      rollback, y no publica. La publicación sigue manual con `publicar.sh`.
- [ ] Revisar una semana de cosecha automática: proporción de aciertos,
      clasificación Noticia/Lectura y calidad de los extractos; ajustar
      `TIPOS_ANARQUISTAS`, `TERMINOS_FUERTES` y `TERMINOS_AFINES`.
- [x] Decidir si se activa `PUBLICAR=1` en el cron: activado a las 08:30 para
      insertar y publicar en producción (`main`). La bandeja de las 08:10 sigue
      sin publicar.
- [ ] Probar el circuito completo con una revisión real: marcar casillas,
      completar una ficha, `--aplicar` y publicar.
- [ ] Revisar la cola `bandeja/cosecha.md` durante una semana y ajustar las
      señales de clasificación; hoy `Actualidad` y `Cultura` son categorías
      propuestas, no categorías existentes en `datos/noticias.json`.
- [ ] Ajustar `palabras` después de una semana, viendo qué titulares sobran.
- [ ] (Opcional) Resumen de una línea por titular con un modelo local pequeño;
      hoy el filtro es por fuente y palabras, sin IA, para que sea predecible.

## Bot de Telegram

- [x] Bot `scripts/telegram.py` (sin dependencias ni IA): detecta fichas nuevas
      por sección en `datos/*.json`, envía un boletín breve con enlaces y
      créditos, incluye las efemérides del día y no repite lo ya enviado.
      Credenciales en `~/.config/porlaanarquia/` (fuera de git) y estado en
      `~/.local/state/porlaanarquia/telegram-estado.json`.
- [x] Instrucciones por chat autorizado: `/ayuda`, `/estado`, `/nuevo`, `/hoy`,
      `/secciones`, `/activar`, `/desactivar`, `/pausar` y `/reanudar`.
- [x] Cron instalado: boletín diario a las 13:00 y
      escucha de instrucciones cada 2 minutos, con registro en
      `~/.local/state/porlaanarquia/telegram.log`.
- [ ] Revisar durante unos días el boletín real y ajustar longitud o frecuencia
      si hiciera falta.

## Después

- [ ] Desactivar Web Analytics en Cloudflare: el CSP bloquea su script y deja
      un error en la consola. El sitio no usa analítica a propósito.
- [ ] (Opcional) Cerrar el WordPress viejo cuando el sitio nuevo esté verificado.
