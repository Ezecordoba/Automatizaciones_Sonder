# -*- coding: utf-8 -*-
"""Vinculaciones explícitas material Excel -> material existente en Access.

No modifica planillas ni bases. Una vinculación se aplica por producto y por
los talles con el mismo código, sin inferir códigos anteriores automáticamente.
"""
from lector_estructuras import separar_producto


def codigo_producto(valor):
    """Convierte '021 AE BG 13' en una clave estable '021AEBG13'."""
    return ''.join(separar_producto(valor))


def clave_vinculo(producto, nuevo):
    """Identificación del grupo nuevo dentro de un producto completo."""
    return (codigo_producto(producto),) + tuple(nuevo)


def normalizar_vinculaciones(vinculaciones):
    """Valida correspondencias 1 a 1 y devuelve diccionario por grupo nuevo.

    No se admiten dos grupos nuevos que reemplacen el mismo material anterior.
    Las bajas de talles sobrantes siempre requieren un booleano explícito.
    """
    salida = {}
    anteriores_usados = set()
    for item in vinculaciones or ():
        producto = codigo_producto(item['producto'])
        nuevo = tuple(str(x).strip().upper() for x in item['nuevo'])
        anterior = tuple(str(x).strip().upper() for x in item['anterior'])
        if len(nuevo) != 3 or len(anterior) != 3:
            raise ValueError('Cada material requiere material, submaterial y color')
        if any(not s or len(s) != 3 for s in nuevo + anterior):
            raise ValueError('Los códigos deben tener exactamente tres caracteres')
        if '022' in (nuevo[0], anterior[0]):
            raise ValueError('El material 022 está excluido de las vinculaciones')
        if nuevo == anterior:
            raise ValueError('No hace falta vincular un material con el mismo código')
        key = (producto,) + nuevo
        old_key = (producto,) + anterior
        if key in salida:
            raise ValueError('Grupo nuevo vinculado más de una vez: {}'.format(key))
        if old_key in anteriores_usados:
            raise ValueError('Un material anterior no puede reemplazarse por dos materiales nuevos')
        anteriores_usados.add(old_key)
        salida[key] = {
            'producto': producto, 'nuevo': nuevo, 'anterior': anterior,
            'baja_sobrantes': item.get('baja_sobrantes') is True,
            # El flag antiguo 'baja_coexistentes' se ignora deliberadamente:
            # la coexistencia de claves diferentes nunca solicita una baja.
        }
    return salida


def grupo_registro(registro):
    """Clave del grupo al que pertenece una fila leída del Excel."""
    return (''.join((registro.cod_producto, registro.cod_modelo,
                     registro.cod_tela, registro.cod_color)),
            registro.cod_material, registro.cod_sub_material, registro.color)


def material_texto(material):
    return ' / '.join(material)
