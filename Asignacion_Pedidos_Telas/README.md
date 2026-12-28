# Asignación de pedidos a telas

[Guía paso a paso y explicación del código](REEDME.md)

## Preparar la entrega en Windows

1. Ejecutá Compilar_32bits_ONEDIR.bat desde esta carpeta en el equipo de desarrollo. Usa el entorno compartido de la raíz .venv_38_32 con Python 3.8 x86 y PyInstaller. Si aún no existe, se prepara con Crear_Entorno.bat en la raíz.
2. Copiá **toda la carpeta dist\Asignacion_Pedidos_Telas** al servidor, incluidos los archivos auxiliares. La compilación regenera esa carpeta. Conservá la configuración del servidor al actualizar.
3. En configuracion.ini junto al EXE indicá las rutas de gesinaN.mdb y Auditoria.mdb existentes. Se admiten rutas absolutas, UNC o relativas al ejecutable. Los valores iniciales buscan ambos archivos junto al EXE.
4. Abrí Asignacion_Pedidos_Telas.exe en la sesión gráfica de Windows del operador. El servidor no necesita Python. Requiere DAO de 32 bits (120 o 36) y permisos de escritura y bloqueo en ambas carpetas y de creación de tabla en Auditoria.

## Verificación inicial sobre copias

Al consultar se crea asign_pedido_tela si falta. Revisá que la configuración apunte a las copias antes de abrir. Los cuatro filtros aceptan listas separadas por comas. Buscar y Limpiar conservan la selección. La casilla superior afecta solo a los resultados del filtro activo.

Probá con dos partidas, una con pedido previo. Confirmá el nuevo número y revisá en Ver auditoría los valores anteriores, nuevos, fecha y usuario de Windows. Repetir el mismo pedido no genera cambios. El historial muestra los últimos 500 movimientos.

Se priorizan stock_materiaprima y cod_material. También se reconocen stock_materia_prima y cod_materia. Se valida que material, sub, color y partida identifiquen una fila y que coincida el pedido anterior. Las dos MDB participan en una transacción del mismo Workspace DAO. La auditoría conserva los códigos y pedidos como texto.

Las pruebas con python -m unittest usan SQLite en memoria para validar la lógica de lote. La integración DAO y el ejecutable se verifican en Windows.

## Inicio y búsqueda

La ventana abre sin consultar Access. Completá los filtros y pulsá Enter o Buscar. Buscar sin filtros trae todo el stock. Limpiar conserva las filas marcadas y quita los filtros y las demás filas sin iniciar una consulta. Mientras aparece «Consultando stock…» podés seguir usando el formulario. Si pedís otra búsqueda, se procesa la última al terminar la consulta en curso. La primera consulta comprueba la tabla de auditoría.
