# Distribución de fichas técnicas

Automatización de Sonder para distribuir fichas a varias ubicaciones a partir de una única carpeta de entrada. Belén y Sofía solo necesitan guardar sus archivos una vez, en la carpeta de tránsito que corresponda a la colección.

## 1. Qué hace el sistema

| Persona | Qué guarda en tránsito | Qué hace el distribuidor |
| --- | --- | --- |
| Belén | JPG o JPEG | Identifica el producto por el nombre y copia el JPG original a todos sus destinos, conservando el nombre histórico vigente si existe. |
| Sofía | PDF de una o varias páginas | Copia el PDF completo a todos sus destinos PDF, extrae las páginas vigentes como JPG, actualiza las fichas anteriores y gestiona las anulaciones. |

Las carpetas de tránsito **no son un archivo histórico**. En modo real, se elimina el archivo de entrada únicamente después de completar las operaciones y verificar que el original no cambió durante el procesamiento. Si hay un problema, se conserva para reintentar.

El programa se ejecuta una vez por invocación. Puede llamarse manualmente o desde el Programador de tareas de Windows; no queda esperando archivos en segundo plano por sí solo.

## 2. Organización de carpetas

Dentro del repositorio `Automatizaciones_Sonder`:

```text
Automatizaciones_Sonder/
├── .venv_38_32/                           # Entorno Python compartido (local)
└── Distribucion_Fichas_Tecnicas/          # Proyecto
    ├── Distribucion_Fichas_Tecnicas/      # Carpeta de tránsito
    │   ├── BELEN/
    │   │   ├── BASICOS/
    │   │   ├── 2026/
    │   │   │   ├── OTOÑO_INVIERNO/
    │   │   │   │   ├── ARGENTINA/
    │   │   │   │   └── ... otras líneas
    │   │   │   └── PRIMAVERA_VERANO/
    │   │   └── 2027/
    │   └── SOFIA/                         # Misma organización, sin PDF/JPG internos
    ├── Distribuidor_Fichas.py
    ├── configuracion_distribucion_fichas.ejemplo.ini
    ├── configuracion_distribucion_fichas.ini   # Privado, no versionado
    ├── Ejecutar_Distribuidor.bat
    ├── Instalar_Dependencias.bat
    ├── Compilar_32bits_ONEDIR.bat
    ├── Preparar_Prueba.py
    ├── pruebas_distribuidor.py
    ├── requirements_distribuidor.txt
    ├── README.md
    ├── Logs/                             # Se genera al ejecutar
    └── Distribuidor_Fichas/               # Ejecutable ONEDIR, al compilar
```

Los años del ejemplo son ilustrativos: el programa crea las carpetas del año actual y el siguiente según la fecha del equipo. También procesa años anteriores si sus carpetas de tránsito ya existen. No borra años antiguos. BASICOS no depende del año.

Las líneas de cada temporada se definen mediante las secciones del INI. Los archivos se guardan directamente en la última carpeta (por ejemplo, ARGENTINA). Los `.gitkeep` permiten conservar carpetas vacías en Git y el programa los ignora.

## 3. Configuración de rutas

El archivo privado `configuracion_distribucion_fichas.ini` contiene las rutas reales. No se debe subir a GitHub: el repositorio es público. La plantilla `configuracion_distribucion_fichas.ejemplo.ini` contiene rutas ficticias.

Ejemplo ilustrativo (no son rutas de la empresa):

```ini
[GENERAL]
carpeta_transito = Distribucion_Fichas_Tecnicas
jpg_lado_mayor = 2048
jpg_calidad = 95
segundos_estabilidad = 30

[BELEN\BASICOS]
destino_jpg_1 = C:\Ejemplo\JPG\Basicos
destino_jpg_2 = C:\Ejemplo\JPG_Producto

[SOFIA\{anio}\OTOÑO_INVIERNO\ARGENTINA]
destino_pdf_1 = C:\Ejemplo\PDF\{anio}\Argentina
destino_pdf_2 = C:\Ejemplo\PDF_Coleccion\{anio}\Argentina
destino_jpg_1 = C:\Ejemplo\JPG\{anio}\Argentina
destino_jpg_2 = C:\Ejemplo\JPG_Producto
```

- Cada sección identifica una carpeta de origen relativa a la carpeta de tránsito.
- `{anio}` se sustituye por el año de esa carpeta; no lo uses en BASICOS.
- Cada `destino_jpg_N` o `destino_pdf_N` agrega una ruta de salida, sin un límite fijo de cantidad. Para agregar un tercer destino, por ejemplo, agregá `destino_jpg_3` en la sección correspondiente.
- Los destinos deben ser absolutos, únicos por formato y sección, existir previamente y ser accesibles. El programa no crea carpetas finales automáticamente. No pueden superponerse con el tránsito.
- Belén requiere destinos JPG y no admite destinos PDF. Sofía requiere al menos un destino de cada formato.
- Se puede modificar el INI sin modificar Python ni recompilar. Los cambios se aplican en la siguiente ejecución; no redistribuyen automáticamente archivos históricos.
- `jpg_lado_mayor` y `jpg_calidad` controlan la resolución y calidad de los JPG de Sofía. `segundos_estabilidad` evita procesar un archivo recién guardado. No modifica los JPG de Belén.

## 4. Funcionamiento paso a paso

### Antes de distribuir

1. Lee el INI y valida las rutas y parámetros.
2. Arma el conjunto de carpetas de tránsito correspondientes.
3. Examina los archivos de las carpetas finales, según la persona y el formato esperado.
4. Los ordena por fecha de modificación, del más antiguo al más nuevo.
5. Hace una copia temporal del archivo de entrada cuando ha pasado el tiempo de estabilidad.
6. Comprueba que el archivo no haya cambiado mientras se copiaba y que existan los destinos.

### Belén

1. Verifica que el contenido sea realmente JPEG.
2. Lee el código completo y el estado de anulación del nombre del JPG, sin analizar el texto ni las diagonales de la imagen. Si el nombre es desconocido o ambiguo, conserva el archivo en tránsito.
3. Inspecciona todas las rutas JPG para ese producto antes de escribir. Si hay una coincidencia histórica vigente, conserva su nombre exacto; si hay varias en un destino, bloquea la distribución de ese archivo.
4. Copia los bytes originales en el nombre existente si está vigente, o con el nombre estandarizado si es nuevo. Si la ficha recibida está marcada como eliminada, reemplaza la versión vigente o anulada con el JPG recibido y el sufijo `_eliminado.jpg`; si no había una versión previa, también lo distribuye.
5. Si el contenido ya es idéntico, evita una copia innecesaria. No modifica la resolución, calidad ni compresión del JPG.

### Sofía

1. Abre el PDF y recorre todas las páginas.
2. Busca el código principal en la parte superior derecha, en texto rojo de tamaño suficiente. No usa el nombre del PDF ni el número de página como código. También reconoce la indicación de taller externo en el encabezado, inmediatamente debajo del código.
3. Detecta una línea diagonal que atraviesa la página, primero a partir de líneas/anotaciones del PDF y, como respaldo, por análisis de la diagonal roja de la imagen. Si PyMuPDF produce un error al leer los vectores (por ejemplo, al combinar trazados), registra el fallo y utiliza la detección por imagen. Si tampoco puede analizar la imagen, el PDF se conserva en tránsito y no se modifican los destinos.
4. Agrupa las páginas por el **código completo normalizado**, incluyendo color, identificación infantil y taller externo si existen.
5. Decide qué páginas convertir y cuáles representan anulaciones, de acuerdo con la sección 6.
6. Renderiza y valida los JPG de las páginas vigentes en una carpeta temporal. Por defecto, el lado mayor es de 2048 píxeles, manteniendo la proporción, con calidad JPEG 95, perfil sRGB y sin submuestreo de color.
7. Inspecciona los nombres de todos los destinos JPG para los productos de ese PDF. Si existe una coincidencia antigua vigente, prepara su actualización sin renombrarla; si hay un conflicto, detiene el PDF antes de copiarlo o modificar JPG en cualquier destino.
8. Copia el PDF íntegro (todas las páginas, incluidas las tachadas) a todos los destinos PDF.
9. Ejecuta las actualizaciones, renombrados y anulaciones de los JPG previstos.

### Después de distribuir

Las copias se verifican mediante SHA-256. Al actualizar una salida se escribe primero un temporal en el destino y se verifica antes de sustituir el archivo. Si solo cambia el nombre, se verifica también el contenido renombrado.

Se vuelve a verificar el archivo de origen. En modo `--aplicar`, se elimina de tránsito solo al terminar bien todas las operaciones. En simulación, únicamente se registra lo que se haría.

Si una escritura falla en mitad del proceso, es posible que algunos destinos ya se hayan actualizado. No hay una transacción única entre carpetas de red: el archivo de entrada permanece y se puede reintentar. Los archivos posteriores que compartan destinos quedan pendientes en esa ejecución, para no invertir el orden de las versiones.

### Optimizaciones de rendimiento

- **Detección de tachados:** utiliza la representación ligera de los trazados de PyMuPDF (`get_cdrawings`), conserva la matriz de rotación una vez por página y descarta trazos cortos antes de comprobar los candidatos con la misma geometría del detector anterior. Si la lectura vectorial falla, continúa usando el mismo respaldo por imagen.
- **Búsqueda de JPG:** un índice temporal en memoria reutiliza las identidades normalizadas durante el lote. Antes de cada búsqueda se enumeran los nombres reales del destino con `os.scandir`; solo se interpretan nombres nuevos o modificados y se eliminan las entradas que desaparecieron. Esto permite detectar cambios externos sin depender del mtime del directorio (que puede ser impreciso en SMB). Se conservan las verificaciones de coincidencias múltiples, nombres ambiguos y archivos regulares. El índice distingue las reglas de Belén y Sofía aunque compartan un destino. No se guarda en disco y retiene hasta ocho combinaciones de carpeta/persona y 100.000 nombres, descartando los menos utilizados si supera el límite.
- **Integridad:** se calcula una vez la huella SHA-256 de cada JPG que se distribuye y se reutiliza en sus destinos. Belén reutiliza la huella de la copia temporal del archivo recibido. Se mantienen las verificaciones del origen, de los temporales escritos y de cada copia final.
- **Medición:** el log informa tiempos por etapa y por archivo, además del total del lote. Esto permite identificar si el costo principal es la lectura de PDF, la búsqueda en red o la escritura.

Las optimizaciones de rendimiento no modifican la resolución, la calidad JPEG ni el orden cronológico. No se utiliza paralelismo ni se incorporan dependencias nuevas.

## 5. Códigos de producto y nombres de JPG (Belén y Sofía)

El código base incluye tres dígitos de producto, dos caracteres de modelo y dos de tela. Se conservan los ceros iniciales. El programa distingue la identidad del producto (para comparar), el nombre estándar (para archivos nuevos o anulados) y el nombre vigente histórico (que se conserva exactamente).

### Color

- **Belén:** el color es obligatorio, alfanumérico y sin longitud fija. Reconoce un código limpio o los prefijos `C=`, `c=`, `C-`, `c-`. Las cinco formas son equivalentes. Para archivos nuevos o anulados, el código de color se escribe limpio, sin prefijo.
- **Sofía:** reconoce `C=`, `c=`, `C-`, `c-` y genera la forma `C=` si hay color explícito. Puede no haber color. Se mantiene la compatibilidad con el cuarto bloque opcional alfanumérico de dos caracteres; ese bloque sin prefijo no se equipara automáticamente con un color explícito.
- Se admiten espacios alrededor del separador de color. Si Belén omite el color o lo presenta como una marca indistinguible de `N` o `TE`, se detiene ese archivo para revisión.

### Identificación infantil y taller externo

- `NIÑO`, `NIÑA`, `NIÑOS` y `N`, en cualquier combinación de mayúsculas y minúsculas, representan una única identidad infantil y se escriben `N` en el estándar. No se generan dos fichas separadas por sexo.
- `TE`, `TALLER EXTERNO` y `PARA TALLER EXTERNO`, sin distinguir mayúsculas y minúsculas, se escriben `TALLER EXTERNO`. Belén lo indica en el nombre del JPG; Sofía puede tenerlo en la línea del código o en texto muy próximo e inmediatamente debajo de él en la zona superior derecha. Una mención distante dentro del cuerpo de la ficha no se considera una etiqueta.
- Se admite como máximo un color y una marca de cada tipo en el código. Para archivos nuevos, el orden es **base + color + N + TALLER EXTERNO**, con `_eliminado` al final cuando corresponda.

Ejemplos ficticios (si el JPG aún no existe):

| Código leído | JPG nuevo de Belén | JPG nuevo de Sofía |
| --- | --- | --- |
| `123 A1 ZZ c=007` | `123 A1 ZZ 007.jpg` | `123 A1 ZZ C=007.jpg` |
| `123 A1 ZZ C-KD Niños TE` | `123 A1 ZZ KD N TALLER EXTERNO.jpg` | `123 A1 ZZ C=KD N TALLER EXTERNO.jpg` |
| `123 A1 ZZ KD Niño Taller Externo` | `123 A1 ZZ KD N TALLER EXTERNO.jpg` | El bloque sin prefijo no se equipara con C=KD |
| `123 A1 ZZ Niña` | No admitido sin color | `123 A1 ZZ N.jpg` |
| `123 A1 ZZ 04` | `123 A1 ZZ 04.jpg` | `123 A1 ZZ 04.jpg` (cuarto bloque previo) |

Para Sofía no hay OCR de páginas que contengan exclusivamente imágenes o texto convertido en curvas: se usa la capa de texto del PDF. Las etiquetas no reconocibles o los códigos que no pueden identificarse inequívocamente requieren revisión del archivo en tránsito.

### Compatibilidad con JPG históricos: proteger los nombres vigentes

No se realiza un renombrado masivo. **Solo se revisan las coincidencias de los códigos presentes en el archivo que acaba de ingresar, en sus destinos correspondientes.**

Al comparar nombres antiguos, se ignoran diferencias de caja y separadores (espacios, guiones, guiones bajos), y se reconocen las extensiones JPG/JPEG y las variantes de `eliminado`. El índice considera la regla de color específica de la persona.

- **Una coincidencia vigente:** actualizar los bytes utilizando exactamente el nombre que existe en ese destino, incluidas mayúsculas, minúsculas, extensión, prefijo de color e identificadores antiguos. No se renombra, para no afectar los procesos que dependen de ese nombre. Otro destino sin coincidencia puede recibir el nombre nuevo estandarizado.
- **Ninguna coincidencia:** crear el nombre estándar si corresponde a una imagen nueva. Una anulación de Sofía sin JPG previo solo genera un aviso.
- **Una coincidencia que se anula o ya está anulada:** se puede renombrar a la forma estándar con `_eliminado.jpg`. Belén reemplaza el contenido con su JPG recibido; Sofía conserva el contenido del JPG anterior.
- **Varias coincidencias dentro de un mismo destino:** error `CONFLICTO JPG` y archivo de entrada conservado, sin modificar ningún destino de ese archivo. Al unificar NIÑO y NIÑA en N, pueden surgir nuevas coincidencias múltiples; no se elige una automáticamente.
- Si `eliminado` aparece pegado al color y admite dos interpretaciones, se registra `NOMBRE JPG AMBIGUO` y se requiere revisión.
- La identidad comprende el color (según las reglas de cada persona), la marca infantil y taller externo. No se sobrescriben colores diferentes, fichas con/sin N o fichas con/sin taller externo.
- No se reactivan prendas anuladas. Una ficha vigente con una única coincidencia anulada produce un error para revisión.

Ejemplos ficticios: `123 A1 ZZ c-KD Niña - Taller externo.JPG` puede mantenerse exactamente así cuando llega una ficha equivalente de Belén. Si el mismo producto no existe en otro destino, se crea allí `123 A1 ZZ KD N TALLER EXTERNO.jpg`. Si luego se anula, se renombra a `123 A1 ZZ KD N TALLER EXTERNO_eliminado.jpg`.

## 6. Páginas tachadas y actualizaciones (Sofía)

| Situación en el PDF | Acción |
| --- | --- |
| Una página vigente de un código | Generar/actualizar su JPG. |
| Una o más páginas tachadas de un código, sin ninguna vigente | No convertirlas; renombrar el JPG anterior con `_eliminado`, si existe. |
| Páginas tachadas y una vigente con el mismo código completo | Generar el JPG de la vigente, sin anularlo. |
| Página tachada con un código y vigente con otro (por cambio de tela o color) | Anular el JPG anterior y crear/actualizar el del nuevo código. |
| Más de una página vigente del mismo código | Error; conservar el PDF en tránsito para revisión. |
| Una anulación sin JPG previo | Registrar un aviso; no fabricar una imagen tachada. |

Ejemplo ficticio: si `123 A1 ZZ C=007 N` está tachado y `123 A1 ZZ C=123 N` está vigente, el JPG previo se renombra a `123 A1 ZZ C=007 N_eliminado.jpg` y se genera `123 A1 ZZ C=123 N.jpg`.

El PDF completo siempre conserva las páginas tachadas.

### Anulaciones en JPG de Belén

Belén indica la anulación en el nombre del archivo (por ejemplo, `123 A1 ZZ c=007 niño eliminado.JPG`). Se copia esa imagen sin recomprimirla como `123 A1 ZZ 007 N_eliminado.jpg`, haya o no una versión previa. Si hay una única versión vigente o anulada con el mismo código completo, se normaliza y se reemplaza por la imagen recibida. Si existen varias coincidencias, se conserva el original en tránsito y no se modifica ningún destino. La detección de diagonales de Sofía no se aplica a los JPG de Belén.

## 7. Instalación y primer uso en Windows

El proyecto reutiliza Python 3.8 de 32 bits del entorno compartido `..\.venv_38_32\Scripts\python.exe`. Si no existe, ejecutá `Crear_Entorno.bat` en la raíz del repositorio. Después, desde la carpeta del proyecto:

```powershell
.\Instalar_Dependencias.bat
```

El instalador usa `requirements_distribuidor.txt`: PyMuPDF 1.22.3 y Pillow 9.5.0. La compilación usa PyInstaller del entorno compartido. No se necesitan nuevas dependencias para la normalización de nombres.

Colocá el INI privado junto al script y comprobá las rutas:

```powershell
.\Ejecutar_Distribuidor.bat --crear-estructura
.\Ejecutar_Distribuidor.bat --verificar-rutas
.\Ejecutar_Distribuidor.bat --simular
```

Cuando esté validado:

```powershell
.\Ejecutar_Distribuidor.bat --aplicar
```

| Argumento | Efecto |
| --- | --- |
| Sin argumentos o `--simular` | Lee los archivos y registra las operaciones, sin escribir en destinos ni borrar el tránsito. |
| `--aplicar` | Crea la estructura de tránsito necesaria, distribuye realmente y elimina los archivos procesados. |
| `--crear-estructura` | Crea solo las carpetas de tránsito configuradas. |
| `--verificar-rutas` | Informa cuáles destinos existen o son inaccesibles. |
| `--config <archivo.ini>` | Usa otro INI; se combina con cualquiera de los modos anteriores. |

### Pruebas locales aisladas

Podés usar un INI de prueba con rutas de tu PC, o generar un entorno local a partir de destinos UNC:

```powershell
..\.venv_38_32\Scripts\python.exe Preparar_Prueba.py
.\Ejecutar_Distribuidor.bat --config PRUEBA\configuracion_distribucion_fichas.ini --simular
```

`Preparar_Prueba.py` crea su propio tránsito, destinos e INI dentro de PRUEBA; no toca los destinos reales. Si ya existe un INI de prueba, lo conserva. Colocá copias de tus archivos de prueba en las carpetas de tránsito de PRUEBA y usá `--aplicar` con ese mismo INI cuando hayas revisado el log.

## 8. Ejecutable y Programador de tareas

```powershell
.\Compilar_32bits_ONEDIR.bat
```

Genera `Distribuidor_Fichas\Distribuidor_Fichas.exe` y sus bibliotecas. Conservá el directorio ONEDIR completo, junto al INI privado y la carpeta de tránsito. El EXE lee por defecto el INI al lado de la carpeta ONEDIR (o al lado del EXE, si tiene allí un INI).

Una vez verificado en el servidor, configurá el Programador de tareas:

- Programa: ruta absoluta al EXE.
- Argumentos: `--aplicar`.
- Iniciar en: carpeta del proyecto.
- Frecuencia: por ejemplo, cada minuto, ajustada al tiempo real de procesamiento.
- Cuenta de ejecución: con permisos de lectura/escritura en las carpetas de tránsito y todos los destinos UNC.
- Si la tarea ya está en ejecución, no iniciar una segunda instancia. El código también utiliza un bloqueo por carpeta de configuración.

La compilación y la compatibilidad de las DLL con Windows Server 2008 R2 deben verificarse en el entorno de destino; las pruebas de Python en otro sistema operativo no sustituyen esa comprobación.

## 9. Logs y resolución de problemas

El historial diario está en `Logs\Historial_AAAA-MM-DD.txt`, junto al INI seleccionado. También se muestra por consola.

| Mensaje | Qué significa / qué hacer |
| --- | --- |
| `SIMULAR` | Acción prevista, sin modificar archivos. |
| `TIEMPO` | Duración de cada etapa (incluidas aquellas en las que ocurre un error), de cada archivo y del lote completo. |
| `COPIAR`, `ACTUALIZAR`, `RENOMBRAR` | Operación de distribución o corrección de nombre. |
| `NOMBRE HISTORICO CONSERVADO` | Se actualiza con el nombre vigente exacto, sin modificarlo. |
| `SIN CAMBIOS` | La copia ya tiene el mismo contenido. |
| `TRANSITO ELIMINADO` | Se completaron todas las operaciones del archivo. |
| `PENDIENTE` | Archivo aún inestable; volver a ejecutar. |
| `CONFLICTO JPG` | Más de un nombre corresponde al mismo código completo en ese destino. Revisar los archivos. |
| `NOMBRE JPG AMBIGUO` | No se puede decidir de forma segura qué representa el nombre antiguo. Revisarlo manualmente. |
| `PRODUCTO ANULADO CON PAGINA VIGENTE` / `PRODUCTO ANULADO CON JPG VIGENTE` | Una reactivación no prevista; revisar el caso. |
| `CODIGO JPG DE ENTRADA NO RECONOCIDO` / `NOMBRE JPG DE ENTRADA AMBIGUO` | Belén debe revisar el nombre del JPG; se conserva en tránsito. |
| `ANULACION SIN JPG PREVIO` | Se registró una anulación, pero no había JPG que renombrar. |
| `PENDIENTE POR ARCHIVO ANTERIOR` | Otra ficha anterior con destinos compartidos falló; resolverla y reintentar. |
| `DETECCION VECTORIAL FALLIDA` / `RESPALDO IMAGEN` | Falló la lectura vectorial de una página; se utilizó la detección de la diagonal roja por imagen. Revisar el resultado en la prueba. |
| `ERROR` | Revisar el detalle (ruta, archivo, código o permiso); el archivo de origen permanece. |

El resumen final muestra los procesados o simulados, pendientes y errores. La salida del programa es 1 si hay errores y 0 si no los hay (los pendientes por estabilidad no cuentan como errores).

## 10. Estructura del código para mantenimiento

No hay un servidor web ni base de datos: el distribuidor es un script principal que funciona con directorios, archivos temporales y un INI.

| Archivo | Responsabilidad |
| --- | --- |
| `Distribuidor_Fichas.py` | Implementa la lectura de configuración, el procesamiento y las operaciones de archivo. |
| `pruebas_distribuidor.py` | Pruebas automatizadas con PDF y JPG sintéticos, y una prueba opcional con un PDF real proporcionado localmente. |
| `Preparar_Prueba.py` | Genera estructura de prueba local e INI independiente. |
| `Ejecutar_Distribuidor.bat` | Invoca el script con el Python compartido, pasando los argumentos. |
| `Instalar_Dependencias.bat` | Instala y comprueba las dependencias en el entorno de 32 bits. |
| `Compilar_32bits_ONEDIR.bat` | Construye el ejecutable y sus bibliotecas. |
| `requirements_distribuidor.txt` | Versiones fijadas de las bibliotecas externas. |

Dentro de `Distribuidor_Fichas.py`, las funciones se organizan por responsabilidades:

| Grupo | Funciones principales | Qué resuelven |
| --- | --- | --- |
| Entrada y ejecución | `main`, `configurar_log`, `bloqueo`, `examinar`, `medir_etapa` | Interpretan argumentos, arman el log, impiden dos ejecuciones, recorren el tránsito y registran tiempos. |
| Configuración | `cargar_config`, `expandir_rutas`, `verificar_destinos` | Convierten el INI en rutas concretas y comprueban la estructura. |
| Distribución | `procesar`, `snapshot`, `verificar_origen`, `copiar_seguro`, `huella` | Coordinan las operaciones, protegen el archivo de entrada y verifican copias. |
| PDF | `analizar_pdf`, `codigo_pagina`, `detectar_tachado`, `diagonal_vectorial`, `diagonal_roja_raster`, `render_jpg` | Identifican los códigos, determinan tachados, agrupan páginas y generan JPG. |
| Nombres de Belén y Sofía | `normalizar_codigo`, `identidades_jpg`, `identificar_jpg_entrada` | Interpretan códigos según la persona, generan la identidad estándar y reconocen el estado de un JPG de entrada. |
| Plan de JPG | `IndiceJPG`, `planificar_jpgs`, `aplicar_plan_jpgs`, `renombrar_jpg` | Indexan nombres sin persistir datos, revisan coincidencias antes de escribir, detectan conflictos, preservan nombres vigentes y normalizan solo nuevos/anulados, reutilizando huellas. |
| JPG de Belén | `verificar_jpg` | Comprueba que el original sea JPEG, sin modificar su contenido. |

El recorrido principal es:

```text
main -> cargar_config -> expandir_rutas -> examinar -> procesar
                                                     |
                 BELEN -> verificar_jpg -> identificar_jpg_entrada
                         -> planificar_jpgs -> aplicar_plan_jpgs
                                                     |
                 SOFIA -> analizar_pdf -> planificar_jpgs
                         -> copiar PDF -> aplicar_plan_jpgs
                                                     |
                              verificar origen -> borrar si --aplicar
```

Si se necesitan nuevas variantes de códigos, el lugar principal a revisar es `normalizar_codigo`. Para cambios en reglas de archivos históricos, revisar `identidades_jpg` y `planificar_jpgs`. No es necesario tocar Python para cambiar destinos: se ajusta el INI.

### Ejecutar las pruebas

```powershell
..\.venv_38_32\Scripts\python.exe -m unittest -v pruebas_distribuidor
```

La prueba con un PDF real es opcional y se omite si no está definida la variable de entorno `PDF_PRUEBA`. Está diseñada para el PDF de referencia con 14 JPG esperados. Los demás casos son sintéticos, incluyendo sufijos, tachados, coincidencias históricas, conflictos, simulación, reintentos, rotación de páginas, actualización del índice ante cambios externos, reutilización de huellas y mediciones de tiempo. No se incluyen imágenes, PDF ni rutas privadas de la empresa en el repositorio.
