# Asignación de pedidos a telas

Este formulario permite reunir partidas de varias búsquedas, asignarles un mismo número de pedido y consultar quién hizo cada cambio. Cada fila representa una combinación de material, subcódigo, color y partida. Dos materiales pueden compartir número de partida.

## Cómo usar el formulario

1. Abrí `Asignacion_Pedidos_Telas.exe`. Arriba a la derecha aparece el usuario de Windows que quedará en la auditoría. La tabla empieza vacía para que puedas escribir sin esperar la carga del stock.
2. Completá uno o varios de los cuatro filtros. Podés copiar una lista con comas, incluso con espacios entre valores. Dejá vacío cualquier campo que no quieras restringir.
3. Pulsá **Buscar** o Enter en un filtro. Todas las búsquedas muestran únicamente filas con `stock_aduanero > 0`, incluso si hay tubos. Sin filtros se consulta todo el stock disponible. Podés seguir escribiendo mientras se procesa la consulta.
   Los resultados se agrupan por `cod_material`, `cod_sub` y `cod_color` en orden ascendente. Dentro de cada grupo, las partidas aparecen de mayor a menor.
4. Marcá las filas haciendo clic en la fila o en su casilla. La casilla del encabezado marca o desmarca todos los resultados de la búsqueda actual, incluso los que están por debajo de la pantalla.
5. Cambiá los filtros y buscá otra vez. Las filas seleccionadas que quedan fuera del filtro aparecen primero, con una línea verde a la izquierda. El contador las separa de los resultados. Si una fila vuelve a coincidir, sigue marcada en su lugar entre los resultados.
6. Revisá el resumen de la derecha. Incluye **todas** las seleccionadas. El color naranja señala los pedidos existentes. Para quitar una fila, hacé clic otra vez. Si estaba fuera del filtro desaparece de la tabla. **Limpiar** borra los filtros y deja a la vista únicamente las filas marcadas.
7. Escribí el nuevo número en el campo inferior derecho. Pulsá **Asignar pedido** y revisá cuántas partidas cambiarán y cuántos pedidos serán reemplazados. Si cancelás, la selección se mantiene. Si el pedido ya coincide, esa fila no genera un cambio ni una entrada de auditoría.
8. Al confirmar correctamente, se libera la selección y se actualiza la búsqueda si sus filtros siguen vigentes. Si falla el guardado, se conservan las marcas para revisar el problema. Cerrar el programa descarta la selección pendiente.
9. Abrí **Ver auditoría** para consultar los últimos 500 movimientos. El número del botón cuenta los cambios guardados en esta sesión.

### Ejemplo de búsqueda

| Campo | Ejemplo | Condición |
| --- | --- | --- |
| cod_material | `001,013,004` | Cualquiera de esos tres materiales |
| cod_sub | `01,02` | Subcódigo 01 o 02 |
| cod_color | `014,020` | Color 014 o 020 |
| partida | `85621,85622` | Partida 85621 o 85622 |

Dentro de cada casilla alcanza con que coincida un valor. Entre casillas se deben cumplir todas las condiciones. Las listas se combinan libremente. Para elegir solo material 001 con color 014 y material 013 con color 020, hacé dos búsquedas y marcá las filas de cada una.

Las columnas **ancho_util** y **baño** muestran los campos `Ancho` y `baño` de Access. La columna **peso_st (kg)** muestra la suma de `stock_aduanero` y `tubos` cuando es positiva, redondeada a dos decimales. Si la suma es cero, negativa o nula, muestra 0.00. Las tres columnas son informativas. La única columna del stock que se modifica es `nro_pedido`.

## Preparación en Windows

1. En la computadora de desarrollo usá el entorno compartido `.venv_38_32` de la raíz. Si falta, ejecutá `Crear_Entorno.bat` desde la raíz con Python 3.8 de 32 bits instalado.
2. Ejecutá `Compilar_32bits_ONEDIR.bat`. PyInstaller genera `dist\Asignacion_Pedidos_Telas`. Conservá una copia del INI del servidor antes de actualizar.
3. Copiá la carpeta completa al servidor. El EXE incluye Python. Windows requiere DAO de 32 bits, versión 120 o 36, y permisos para escribir y crear archivos de bloqueo en las dos ubicaciones.
4. Editá `configuracion.ini` junto al EXE. Para una primera prueba usá dos copias independientes de los archivos existentes. Podés usar rutas absolutas, UNC o relativas a la carpeta del EXE. El usuario necesita permiso para crear la tabla en Auditoria.

```ini
[ACCESS]
ruta_mdb = gesinaN.mdb
ruta_mdb_auditoria = Auditoria.mdb
```

5. Probá una partida sin pedido y otra con pedido. Verificá en las copias que el stock refleje el nuevo valor y que la auditoría tenga una entrada por cada cambio. Después configurá las rutas definitivas.

## Cómo está construido el programa

### Pantalla y selección

`Asignacion_Pedidos_Telas.py` contiene la clase `Panel`. Una clase agrupa los datos de la ventana y las funciones que responden a las acciones del usuario.

- `dibujar`, `tabla` y `resumen` pintan la interfaz en un lienzo de Tkinter. Solo dibujan las filas visibles. La consulta completa queda en memoria para permitir desplazarse y seleccionar todo.
- `buscar` toma una copia de los cuatro filtros. `iniciar` lanza la consulta en un hilo de trabajo. Una cola entrega el resultado a `recibir` en el hilo de la ventana. Si pediste otra búsqueda, se procesa la más reciente. Limpiar descarta la respuesta pendiente.
- `filas` es la lista mostrada. `marcadas` guarda posiciones y `orden` las ordena. Al cambiar de búsqueda, `vaciar` conserva las filas elegidas. `recibir` compara sus cuatro identificadores y el pedido original con los resultados nuevos, reconstruye las marcas y antepone las que quedaron fuera. `fuera` cuenta esas filas. Así se evita confundir la primera fila de una consulta con la primera de otra.
- `alternar` cambia una marca. `todas` actúa sobre las coincidencias actuales. `actualizar` recalcula el resumen. `asignar` valida el número, excluye los pedidos idénticos, pide confirmación y entrega a la base solo los cinco datos necesarios.

### Acceso a las bases y auditoría

`datos.py` concentra el acceso a archivos MDB mediante DAO, el componente de Windows que permite abrir y modificar las bases de Access.

1. `conexion` lee el INI y abre ambas bases en el mismo espacio de trabajo de DAO. Crea `asign_pedido_tela` en Auditoria si falta. No crea los archivos MDB.
2. `esquema` reconoce `stock_materiaprima` o `stock_materia_prima` y admite `cod_materia` como alternativa a `cod_material`.
3. `condiciones_busqueda` separa las listas, quita espacios y valores repetidos y prepara parámetros para las condiciones SQL IN. Combina los campos con AND. Los códigos de texto conservan los ceros iniciales. Los campos numéricos se convierten a enteros.
4. `buscar` devuelve material, subcódigo, color, partida, pedido, ancho, baño y peso calculado, en ese orden. `buscar_en_hilo` prepara y libera la conexión con los componentes de Windows del hilo de búsqueda.
5. `guardar` y `aplicar` usan una transacción para el lote. Cada actualización comprueba los cuatro identificadores y el pedido original. Si hay duplicados, otra persona cambió el pedido o falla la auditoría, se solicita revertir todo el lote. Para revisar una fila desactualizada, desmarcala y volvé a buscarla antes de reintentar.
6. La auditoría guarda los códigos y pedidos como texto. Conserva `cod_material`, `cod_sub`, `cod_color`, `partida`, `nro_pedido_viejo`, `nro_pedido_nuevo`, `ultima_actualizacion` y `usuario`. La fecha incluye la hora.

### Pruebas

Desde esta carpeta ejecutá `..\.venv_38_32\Scripts\python.exe -m unittest -v`. El archivo `test_datos.py` verifica filtros y cambios de lote con SQLite en memoria. `test_panel.py` simula búsquedas, selección entre filtros y guardados con interfaz gráfica. Estas pruebas no modifican las bases reales. Para comprobar el controlador DAO y los nombres de los campos, usá las copias de Windows indicadas arriba.

### Error de codificación al buscar

El programa admite configuracion.ini en UTF-8 con o sin BOM, ANSI de Windows occidental (CP1252) y UTF-16 con BOM. Si una versión anterior muestra un error de UTF-8, hacé una copia del INI junto al ejecutable y guardá el original como UTF-8 desde el Bloc de notas. Comprobá que se mantengan los acentos y la extensión .ini. No hace falta modificar las bases.
