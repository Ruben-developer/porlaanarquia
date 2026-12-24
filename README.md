# Por la Anarquía (PLA)

Portal de noticias, difusión y articulación anarquista.

Dominio final: `porlaanarquia.antarquia.cl`

Sitio publicado: **https://porlaanarquia.antarquia.cl/**

## Estructura

- `index.html` — portada y secciones (noticias, lecturas, eventos, efemérides, comunicados, zarpazo, contacto).
- `styles.css` — estética de prensa libertaria: papel envejecido, tinta negra y acento rojo, con edición diurna y nocturna.
- `app.js` — lógica: carga los datos, filtros, búsqueda, agenda guardada y navegación por rutas reales.
- `datos/` — contenido editable: `noticias.json`, `recortes.json`, `agenda.json`, `efemerides.json`, `comunicados.json`, `zarpazo.json` (suplementos), `portada.json` (imagen de cabecera) y `fuentes.json` (medios de la bandeja).
- `assets/` — portada de la cabecera, fuentes autoalojadas e imágenes subidas desde el CMS. Los PDF de Zarpazo viven en `assets/zarpazo/` y el lector de PDF (pdf.js, licencia Apache 2.0) en `assets/pdf/`.
- `.pages.yml` — configuración de Pages CMS para editar los JSON con formularios.
- `scripts/validar.mjs` — revisa los datos antes de publicar (`node scripts/validar.mjs`).
- `scripts/publicar.sh` — valida, abre el PR, espera el CI y publica en un paso.
- `scripts/publicar-cosecha.sh` — publica solo la cosecha en `datos/` sobre `main`, sin arrastrar el resto de `develop`.
- `scripts/bandeja.py` — arma la bandeja de prensa del día desde `datos/fuentes.json` (sin dependencias ni IA).
- `scripts/bandeja-diaria.sh` — guarda esa bandeja en la bóveda local.
- `scripts/cosecha.py` — cosecha, clasifica y deduplica titulares (sin dependencias ni IA).
- `scripts/cosecha-diaria.sh` — guarda la cosecha clasificada en la bóveda local.
- `scripts/cosecha-automatica.sh` — cosecha, filtra lo anarquista e inserta extractos en `datos/`.
- `scripts/importar.py` — convierte la cola revisada en fichas y las inserta en `datos/`.
- `scripts/telegram.py` — bot de Telegram: envía solo lo nuevo por sección y atiende instrucciones (sin dependencias ni IA).
- `datos/fuentes.json` — lista de medios y palabras clave de la bandeja.
- `favicon.svg` — sello de la publicación.
- `assets/portada-la-protesta.jpg` — imagen de portada.
- `assets/fonts/` + `assets/fonts.css` — tipografías auto-hospedadas (SIL OFL 1.1), sin CDN.
- `LICENSE`, `SECURITY.md`, `robots.txt` — licencia, política de reporte y rastreo.

## Contenido

El contenido vive en `datos/*.json`, no dentro del código. Para publicar:

1. Edita el JSON en `github.dev` (tecla `.` en el repo) o con **Pages CMS**
   (`app.pagescms.org`, login con GitHub).
2. Ejecuta `node scripts/validar.mjs` antes de publicar.
3. Commit y push: el workflow publica en Cloudflare Workers.

Las noticias se archivan solas por año y mes a partir de la fecha: no hay
índice que mantener. Las **categorías** también se generan solas: si una nota
dice `Cultura`, `Solidaridad` o cualquier otra palabra, el filtro aparece sin
tocar código. Solo hay que guardar la nota; Workers reconstruye el sitio.

### Portada

La portada se arma sola con los datos, sin tocar HTML:

- **Cabecera**: año romano y fecha completa en escritorio; en móvil (hasta
  520 px) ambos van en una sola línea con «Año I - Stgo» a la izquierda y la
  fecha corta (`MIE 23 DIC 2026`) a la derecha.
- **Últimas noticias**: las 3 más recientes, justo bajo el grabado.
- **Del archivo**: el título de una lectura, rotando uno por día.
- **Bienvenida** (2/3) y **Últimos comunicados** (1/3, máximo 3).
- **Eventos del mes**: los próximos eventos (hasta 3) y **Efeméride**: la fecha
  siguiente con cuenta regresiva.

Dos nombres visibles no coinciden con los archivos internos, que se conservan
para no romper enlaces ni el CMS: `agenda.json` se muestra como **Eventos** (con
«agenda» como alias en el texto y la ruta `#agenda`) y `recortes.json` se
muestra como **Lecturas** (con la ruta `#recortes`). **Zarpazo** (el pasquín)
usa la ruta `/zarpazo` y se edita en `datos/zarpazo.json`.

## Formato de los textos

Los campos largos del CMS (cuerpo de Noticias, texto y resto de Lecturas,
descripción de Eventos, glosa y detalle de Efemérides, texto de Comunicados) son
**rich-text** de Pages CMS y guardan **Markdown**. La barra del editor permite
negrita, cursiva, títulos, listas, citas y enlaces. El sitio lo convierte a HTML
con `markdown.js`, un render mínimo y sin dependencias que escapa todo el texto:
no se acepta HTML pegado en el CMS.

Lo que se puede escribir:

- `**negrita**`, `*cursiva*`, `~~tachado~~` y `` `código` ``.
- Enlaces: `[texto](https://ejemplo.cl)`. Las URL sueltas también quedan como enlace.
- Listas con `- ` o `1. `, citas con `> `, títulos con `## ` y separadores con `---`.
- Los párrafos se separan con una línea en blanco.
- Imágenes dentro del texto: `![descripción](assets/foto.jpg)`. Si la línea tiene
  solo la imagen, se muestra como figura con su leyenda; si va dentro de un
  párrafo, se muestra en línea.

En **Lecturas**, la tarjeta muestra el primer párrafo de `texto`; el resto se lee
con **Leer completo**.

**Lecturas** es la sección para lo que no es noticia: extractos de libros o
artículos, frases célebres e historias, incluidas las que alcanzan para un
cuadernillo. Cada entrada lleva un `tipo` (`Extracto`, `Frase` o `Historia`), un
`titulo`, el `texto` y, si corresponde, `autor` y `fuente`. Los filtros por tipo
se generan desde los datos.

La tarjeta muestra solo el primer párrafo de `texto`. Si hay más (más párrafos
en `texto` o el campo opcional `cuerpo`), aparece **Leer completo**, que abre el
recorte en su propia vista de lectura (`#recorte`). `cuerpo` es la continuación
del texto: se lee después del primer párrafo y sus párrafos se separan con una
línea en blanco. Las frases de un solo párrafo no muestran el botón.

En **Eventos** (la agenda) las actividades se ordenan por cercanía: primero la
que está en curso, después las que vienen y, al final, las que ya pasaron. Cada
fila muestra día, mes y año. Las pasadas van apagadas, con la marca **«Ya pasó»**
y bajo el separador **«Ya pasaron»**; las que vienen llevan el botón **Guardar**.

Una actividad puede durar un solo día o varias formas:

- **Un día**: `inicio` y listo.
- **Varios días seguidos**: `inicio` + `fin` (una semana, un campamento). Se
  muestra como «Del 3 al 9 de noviembre» y queda **En curso** mientras dure.
- **Fechas sueltas**: `fechas` con cada día (por ejemplo, el 3, el 17 y el 24).
- **Todos los jueves**: `repeticion` con `cada` (semanal, quincenal o mensual),
  `dia` y `hasta`. El sitio calcula las ocurrencias y muestra la próxima; sin
  `hasta` corta a 12 meses para no repetir sin fin.
- **Suspensiones**: `excepciones` con las fechas que caen dentro del rango o la
  repetición pero no habrá actividad (feriados, cancelaciones).

En **Eventos** y **Efemérides** la lista va sin imágenes. El campo
`descripcion` (Eventos) y `detalle` (Efemérides) se muestran al abrir
**«Leer más»**. En Eventos se puede sumar un `afiche` y una `galeria`
opcionales; en Efemérides, una `imagen` y una `galeria`.

### Imágenes

Se suben desde Pages CMS y quedan en `assets/`. Cada entrada puede tener una
imagen principal y una **galería** con varias más:

- `datos/portada.json` — grabado de la cabecera (`imagen` + `alt`).
- Noticias — `imagen` (principal, se muestra al abrir la nota) y `galeria`
  (hasta 8 fotos, en grilla).
- Lecturas — `imagen` y `galeria` opcionales, al abrir la lectura completa.
- Eventos — `afiche` (principal) y `galeria` opcionales, solo dentro de
  **«Leer más»**.
- Efemérides — `imagen` y `galeria` opcionales, solo dentro de la vista.
- Comunicados — `imagen` y `galeria` opcionales, al abrir el comunicado.

La galería acepta rutas sueltas (`assets/foto.jpg`) o entradas con descripción
(`{ "imagen": "assets/foto.jpg", "alt": "Qué se ve" }`). Conviene usar el
formato con `alt` para que la foto tenga texto alternativo.

Los campos largos también aceptan imágenes dentro del texto con
`![descripción](assets/foto.jpg)`.

Fuera del CMS se pueden copiar a mano a `assets/` y escribir la ruta. El
validador avisa si la imagen no existe. No hay compresión automática: conviene
subir WebP o JPG de hasta 1600 px y unos 300 KB.

### Zarpazo (pasquín)

La pestaña **Zarpazo** reúne los números del pasquín. Cada entrada de
`datos/zarpazo.json` tiene:

- `numero` — número del pasquín (0, 1, 2…).
- `tema` — palabra del número (`Agua`, `Fuego`…), que se muestra en mayúsculas.
- `fecha` — mes de publicación en formato `AAAA-MM`.
- `lugar` — ciudad o comuna (opcional).
- `pdf` — ruta al PDF dentro de `assets/zarpazo/`.
- `descripcion` — texto breve opcional en Markdown.
- `id` — identificador único opcional; se genera solo con el número y el tema.

La sección lleva el título **Zarpazo** y el subtítulo **PASQUÍN**; cada número
muestra abajo solo `N°0 · AGUA` en un tamaño discreto, junto a la portada
dibujada desde la primera página del PDF, el lugar, el mes y **Descargar PDF**.
La portada y el número enlazan al lector (`/zarpazo/0`). La ruta
`/zarpazo/<numero>` abre el lector en un modal que contiene **solo la hoja**:
sin cabecera, título, botones, flechas, puntos ni contador visibles. La
hoja es un panfleto de una sola hoja con dos caras que gira sobre su centro
con un resorte amortiguado: al dar la vuelta se ve el anverso actual y luego su
reverso, sin bisagra de cuadernillo; se flexiona en seis franjas, y la luz y
la sombra acompañan el movimiento como papel. En reposo la hoja queda plana,
sin perspectiva ni transformaciones 3D, para que el texto no se ablande en
pantallas de escritorio; el contexto 3D y la flexión se activan solo mientras
la hoja gira. Un clic o toque en cualquier
parte de la hoja alterna anverso y reverso; también se puede arrastrar con el
ratón o el dedo para acompañar el giro, deslizar o usar las flechas `←` `→`.
Se cierra tocando fuera, deslizando hacia abajo, con `Esc` o con el botón
Atrás del navegador. Las caras se dibujan directamente desde el PDF con pdf.js
(autoalojado, sin CDNs) a la resolución física de la pantalla y con
sobrerrender de 2× en pantallas de 1×, en un canvas interno
que no se enlaza ni se ofrece como imagen descargable. El PDF es la única copia
portable y se descarga directamente desde la tarjeta de la lista
(**Descargar PDF**); no se incrusta en un `iframe` (el CSP del sitio bloquea
`object`).

Para sumar un número nuevo:

1. Copia el PDF a `assets/zarpazo/<nombre-base>.pdf`, por ejemplo
   `assets/zarpazo/zarpazo-01-fuego.pdf`.
2. Agrega la ficha en `datos/zarpazo.json` o desde Pages CMS (**Zarpazo**). El
   PDF se sube a la librería **Zarpazo**, que apunta a `assets/zarpazo/`; no
   hacen falta imágenes por página: el lector usa las páginas del PDF.
3. Corre `node scripts/validar.mjs`: comprueba que el PDF exista en el repo,
   que el mes sea válido y que no se repitan números ni `id`.

No se inventan datos: el número, el tema, el lugar y el mes salen de la
cabecera del pasquín; el validador no exige día ni autoría.

## Contacto

`contacto-porlaanarquia@riseup.net` (alias de Riseup que entrega en
`antarquia@riseup.net`; hay que crearlo en Riseup antes de usarlo).

## Publicar

Un solo comando hace todo:

```bash
scripts/publicar.sh "feat: título corto

Detalle opcional del cambio."
```

El script valida los datos, el JavaScript y el HTML; commitea en `develop`;
sube; abre el PR a `main` (o reutiliza el que esté abierto); espera el CI;
mergea; espera el deploy de Cloudflare Workers y comprueba que `develop` vuelva a contener
`main`. Si algo falla, se detiene sin mergear.

Con `--solo-pr` deja el PR abierto y validado, sin mergear.

`publicar.sh` sincroniza `develop` con `origin/develop` antes de subir (rebase
si hace falta) y la deja al día al terminar, para que la próxima corrida no
quede atrasada. Para la cosecha automática conviene `scripts/publicar-cosecha.sh`:
publica solo los cambios de `datos/` sobre `origin/main` en un worktree
temporal, sin arrastrar lo que todavía está en beta en `develop`.

Dos Actions completan el circuito:

- **Sincronizar main en develop** devuelve a `develop` lo que Pages CMS escribe
  directo en `main`, sin PRs manuales.
- **CI** corre también en `main`, para que un cambio del CMS quede validado
  aunque haya entrado sin pasar por un PR.

## Bandeja de prensa

`scripts/bandeja.py` lee los RSS/Atom de `datos/fuentes.json`, se queda con lo
publicado en las últimas 36 horas y arma un Markdown con titulares, fecha,
resumen corto y enlace. No usa IA: filtra por fuente y por palabras clave
(`palabras`), descarta duplicados y **no publica nada** en el portal.

```bash
python3 scripts/bandeja.py                    # ver en pantalla
python3 scripts/bandeja.py --horas 72         # ventana más amplia
python3 scripts/bandeja.py --pais CL          # solo fuentes chilenas
python3 scripts/bandeja.py --salida bandeja.md
```

**En local (privado).** `scripts/bandeja-diaria.sh` guarda el resumen en
`~/Documentos/Antarquia/PorLaAnarquia/Bandeja/AAAA-MM-DD.md` y actualiza
«Última bandeja.md». Para que corra solo cada mañana:

```cron
17 8 * * * cd ~/Repositorios/porlaanarquia && scripts/bandeja-diaria.sh
```

**En GitHub (cómodo, pero público).** El Action **Bandeja de prensa** corre a
las 08:00 de Chile y deja el resumen en un issue con casillas para marcar. Como
el repositorio es público, esos issues también lo son: solo llevan titulares y
enlaces de medios públicos. También se puede lanzar a mano desde la pestaña
Actions.

Para sumar un medio, agrega su feed a `datos/fuentes.json` con `nombre`, `url`,
`sitio`, `pais`, `tipo`, `filtrar` y `activa`, y corre el validador. Para un
medio generalista conviene `filtrar: true`, así solo aparecen titulares que
tocan los temas de `palabras`.

## Cosecha clasificada

`scripts/cosecha.py` reutiliza la bandeja y añade tres pasos: lee el texto de
cada nota, sugiere **destino y categoría** según las secciones del portal y
marca **duplicados**. Tampoco publica: deja una cola de revisión.

```bash
python3 scripts/cosecha.py                  # cola de los últimos 7 días
python3 scripts/cosecha.py --horas 48       # ventana más corta
python3 scripts/cosecha.py --pais CL        # solo fuentes chilenas
python3 scripts/cosecha.py --solo-anarquistas  # solo fuente o texto anarquista
python3 scripts/cosecha.py --solo-chile     # solo fuente o texto de Chile
python3 scripts/cosecha.py --solo-espanol   # solo textos en español
python3 scripts/cosecha.py --regla-editorial  # anarquista y español; Chile solo en locales
python3 scripts/cosecha.py --solo-nuevos    # oculta lo repetido
python3 scripts/cosecha.py --stdout         # ver sin escribir archivos
```

Destinos sugeridos: `Noticia` (con categoría `Solidaridad`, `Propaganda por los
hechos`, `Liberación Animal` o una propuesta como `Actualidad`/`Cultura`),
`Lectura` (Artículo, Biografía, Documento, Entrevista, Historia), `Evento`,
`Comunicado` y `Efeméride`. La confianza y las señales que la justifican van en
cada ficha; la decisión final es humana.

La deduplicación compara contra los `datos/*.json` del portal y contra el
índice histórico `bandeja/vistos.json`, en varias capas:

- misma URL canónica;
- mismo texto normalizado (SHA-1);
- texto muy parecido aunque esté reeditado (similitud de 5-gramas y unigramas);
- SimHash de 64 bits para detectar republicaciones con cambios;
- **mismo evento**: otra fuente cubre el mismo hecho, por título, entidades,
  tipo de actividad y fechas próximas (±3 días).

Salidas (ignoradas por git, en `bandeja/`): `cosecha.md` para revisar con
casillas, `cosecha.json` para procesar y `vistos.json` para no repetir entre
días. `--refrescar` ignora la caché de páginas; `--sin-texto` usa solo el
resumen del feed; `--purgar-dias` controla cuánto se conserva en el índice.

**En local (privado).** `scripts/cosecha-diaria.sh` guarda la cola del día en
`~/Documentos/Antarquia/PorLaAnarquia/Cosecha/AAAA-MM-DD.md` y actualiza
«Última cosecha.md». El cron ya está instalado junto al de la bandeja:

```cron
10 8 * * * cd ~/Repositorios/porlaanarquia && scripts/bandeja-diaria.sh
30 8 * * * cd ~/Repositorios/porlaanarquia && scripts/cosecha-automatica.sh
```

Los registros quedan en `~/.local/state/porlaanarquia/`. El cron de las 08:30
corre con `PUBLICAR=1`: inserta los extractos y **publica en producción**
(`main`) solo los cambios de cosecha (`noticias.json`, `recortes.json` y
`comunicados.json`) con `scripts/publicar-cosecha.sh`, sin incluir el resto de
`develop`. La bandeja de las 08:10 no publica.

### Modo automático

`scripts/cosecha-automatica.sh` hace la cosecha y la importación sin revisión:

- se queda solo con notas de **fuente anarquista** o cuyo texto tiene señales
  anarquistas, y que estén en **español** (`--regla-editorial`);
- exige que sea **de Chile** (fuente chilena, mención explícita de Chile o tema
  relevante como un paro general) solo a **Noticias, Eventos y Comunicados**;
- deja que **Lecturas y Efemérides** sean de otros contextos, siempre que sean
  anarquistas y estén en español;
- agrega a `datos/` un **extracto de hasta 420 caracteres** de la fuente, con
  la línea `Extracto de [medio](enlace)`;
- no escribe texto propio ni copia el artículo completo;
- omite `Evento` y `Efeméride` al insertar, porque necesitan lugar o fecha
  histórica que no se pueden deducir con seguridad;
- es idempotente: no vuelve a insertar lo que ya está.

Para publicar en la misma corrida (así está el cron):

```bash
PUBLICAR=1 scripts/cosecha-automatica.sh
```

Sin `PUBLICAR=1` solo deja los JSON listos, para revisarlos antes.

El filtro se ajusta en `TIPOS_ANARQUISTAS`, `TERMINOS_FUERTES`,
`TERMINOS_AFINES`, `TERMINOS_CHILE` y las listas de `ES_STOPWORDS` /
`EN_STOPWORDS`, en `scripts/cosecha.py` (y su copia en `importar.py`). Para
ver qué se insertaría sin escribir nada:

```bash
python3 scripts/importar.py --automatico --json RUTA/cola.json --solo-ver
```

Para revisar lo ya publicado contra la regla editorial por sección (Noticias,
Eventos y Comunicados: Chile + español; Lecturas y Efemérides: español, y
anárquicas si son cosechadas con `cos-`):

```bash
python3 scripts/revisar.py                    # informe de todo el archivo
python3 scripts/revisar.py --solo-nuevos      # solo lo cosechado (id cos-)
python3 scripts/revisar.py --solo-nuevos --aplicar  # elimina lo que no cumple
```

`revisar.py` valida los datos después de borrar y restaura los archivos si la
validación falla.

### De la cola al portal (con revisión)

La revisión sigue disponible para cuando quieras elegir a mano. El trabajo
mecánico se automatiza:

1. Marca `[x]` en el `cosecha.md` del día.
2. Crea una ficha editable por cada titular marcado:

   ```bash
   python3 scripts/importar.py --borradores \
     --cola ~/Documentos/Antarquia/PorLaAnarquia/Cosecha/2026-12-14.md \
     --json ~/Documentos/Antarquia/PorLaAnarquia/Cosecha/2026-12-14.json
   ```

3. Completa en `bandeja/borradores/` lo que falta: `lugar`, `bajada`,
   `cuerpo`, `hora`, `ciudad`, etc. Cada ficha trae ya el título, la fecha, la
   fuente, el enlace y la categoría sugerida.
4. Comprueba qué se insertaría, sin escribir nada:

   ```bash
   python3 scripts/importar.py --aplicar --solo-ver
   ```

5. Inserta en `datos/*.json` y valida el esquema:

   ```bash
   python3 scripts/importar.py --aplicar
   ```

   Si la validación falla, restaura los archivos automáticamente. El importador
   es idempotente por `id` (`cos-…`): no duplica una ficha ya aplicada;
   `--actualizar` la reemplaza si la corriges.

6. Publica como siempre:

   ```bash
   scripts/publicar.sh "noticias: incorporar la cosecha del 14 de diciembre"
   ```

El importador no copia el artículo completo: añade al cuerpo una línea
`Fuente: [medio](enlace)` y deja el texto editorial en tus manos.

## Bot de Telegram

`scripts/telegram.py` avisa por Telegram **solo lo nuevo** publicado en
`datos/*.json`, en un boletín breve y separado por sección: Lecturas, Eventos,
Efemérides, Noticias y Comunicados. También incluye las efemérides del día una
vez al día y atiende instrucciones por chat. No usa IA ni dependencias externas.

Configuración fuera de git (permisos `600`):

- `~/.config/porlaanarquia/telegram.token` — token del bot.
- `~/.config/porlaanarquia/telegram.chat_id` — chat autorizado.
- Alternativa por entorno: `TELEGRAM_BOT_TOKEN` y `TELEGRAM_CHAT_ID`.

El estado de lo ya enviado queda en
`~/.local/state/porlaanarquia/telegram-estado.json`. La primera vez hay que
marcar lo actual como visto para no reenviar todo el archivo:

```bash
python3 scripts/telegram.py inicializar
python3 scripts/telegram.py estado
python3 scripts/telegram.py enviar --simular   # muestra el boletín sin enviarlo
```

Cron instalado:

```cron
0 13 * * * cd ~/Repositorios/porlaanarquia && python3 -B scripts/telegram.py enviar >> ~/.local/state/porlaanarquia/telegram.log 2>&1
*/2 * * * * cd ~/Repositorios/porlaanarquia && python3 -B scripts/telegram.py escuchar >> ~/.local/state/porlaanarquia/telegram.log 2>&1
```

- `enviar` (13:00, todos los días) manda las fichas nuevas
  y las efemérides del día; si no hay nada nuevo, no envía mensaje.
- `escuchar` (cada 2 minutos) revisa instrucciones pendientes del chat
  autorizado; cualquier otro chat se ignora.
- Los eventos nuevos que ya pasaron se marcan como vistos sin enviarse.
- Se pueden desactivar secciones o pausar el boletín desde el mismo chat.

Instrucciones del bot:

- `/ayuda` — lista de comandos.
- `/estado` — resumen y novedades pendientes.
- `/nuevo` — enviar ahora las novedades pendientes.
- `/hoy` — efemérides de hoy.
- `/secciones`, `/activar <sección>`, `/desactivar <sección>`.
- `/pausar`, `/reanudar`.

## Ver en local

```bash
cd /home/nbk/Repositorios/porlaanarquia
python3 -m http.server 8001
```

Luego abrir `http://localhost:8001`.

## Estado

El contenido vive en `datos/*.json` y se edita con Pages CMS. El archivo del
WordPress antiguo (2016–2019) quedó migrado, la sección **Zarpazo** (pasquín)
está en beta a la espera del visto bueno y el correo de contacto ya es el
definitivo.
