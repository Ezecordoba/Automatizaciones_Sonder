# Adaptaciones para Python 3.8.10 — Sonder (Windows Server 2008 R2 SP1)

## Alcance
Los cuatro archivos `Actualizacion_*.py` se copiaron directamente de los últimos
archivos proporcionados por el usuario. **Se conservaron íntegros y en el mismo orden
sus comentarios, docstrings, funciones, consultas SQL, ciclos, controles y transacciones.**
Solo se modificó lo indicado abajo.

## Cambios de compatibilidad (en los cuatro scripts)

En Python 3.14 el registro se configuraba así:

```python
logging.basicConfig(filename=ARCHIVO_LOG, level=logging.INFO,
                    format="%(asctime)s | %(levelname)s | %(message)s",
                    encoding="utf-8")
```

El argumento `encoding=` de `logging.basicConfig()` **no existe en Python 3.8**
(se incorporó en Python 3.9). Se reemplaza por:

```python
logging.basicConfig(
    handlers=[logging.FileHandler(ARCHIVO_LOG, encoding="utf-8")],
    level=logging.INFO,
    format="%(asctime)s | %(levelname)s | %(message)s",
)
```

Los scripts de la etapa 2 usan `LOG` en lugar de `ARCHIVO_LOG`, pero el cambio es el mismo.

- Se conserva la escritura de logs en UTF-8 y el formato de sus mensajes.
- Se conserva el modo *append* predeterminado de `FileHandler`.
- El reemplazo **no modifica las consultas, cálculos ni transacciones Access**.
- Las líneas modificadas están identificadas con `# [COMPATIBILIDAD PYTHON 3.8.10]`.

## Corrección detectada en el archivo recibido (NO relacionada con Python 3.8)

`Actualizacion_Tablas_Pedidos(4).py` estaba apuntando a
`actualizacion_general.log`, aunque es la **etapa 2 de Pedidos**. Se corrigió
**únicamente** su variable `LOG` para que apunte a `actualizacion_pedidos.log`.
De esta manera el panel puede mostrar el avance en vivo del proceso correcto y
no se mezclan los registros de las dos actualizaciones.

**El nombre interno del logger y todas las operaciones de base se mantuvieron como
estaban en el archivo que proporcionaste.** Esta corrección está señalada con
`# [CORRECCIÓN INDEPENDIENTE DE PYTHON 3.8]`.

## Componentes auxiliares del paquete

- `configuracion_sonder.py`: sigue usando anotaciones `Optional[Path]` compatibles
  con Python 3.8. No se modificó respecto del paquete anterior.
- `Panel_Actualizaciones.py`: interfaz sin cuadros de confirmación, con ejecución
  separada de las etapas, monitoreo de logs y exclusión de ejecuciones simultáneas.
  Se conserva el panel que ya estaba adaptado para Python 3.8.
- `Compilar_64bits.bat`: crea entorno separado `venv` con Python 3.8 de 64 bits.
  No afecta tu instalación de Python 3.14.
- `requirements_py38.txt`: contiene `pyinstaller==5.13.2`, `pywin32==306`,
  `pyodbc==4.0.39`. La compilación y compatibilidad efectiva requieren pruebas
  en Windows Server 2008 R2 SP1.
- `Diagnostico_Access.py`: comprobación de componentes Access, sin actualizaciones.

## Verificaciones

1. Los cuatro archivos fueron analizados con la gramática de Python 3.8.
2. La secuencia completa de comentarios de cada archivo aportado se conserva
   (se añaden únicamente comentarios de compatibilidad y de corrección del log).
3. Las diferencias de texto respecto de los archivos originales son únicamente
   las modificaciones indicadas; ver `CAMBIOS_EXACTOS.patch`.
4. No se ejecutó una actualización real de Access ni se compilaron ejecutables
   Windows desde este entorno. Hay que probar en una copia aislada.

## Uso

Ejecutá `Compilar_64bits.bat` en tu PC moderna, donde ya instalaste Python 3.8.10
(64 bits). Una vez generada la carpeta `dist_2008R2_64bits`, verificá los
controladores DAO/ODBC de 64 bits disponibles en el servidor antes de ejecutar
cualquier actualización.

**ADVERTENCIA**: el panel conserva los botones sin confirmación; la etapa 2
agrega `--confirmar` y persiste cambios en la base que indique `configuracion.ini`.
No apuntar a la base productiva para las primeras pruebas.
