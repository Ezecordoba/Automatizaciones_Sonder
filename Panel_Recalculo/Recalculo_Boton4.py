import argparse
import threading
import re
import csv
import hashlib
import json
from datetime import datetime
from decimal import Decimal, ROUND_HALF_EVEN
import logging
import os
from pathlib import Path
import shutil
import struct
import sys
import time
import uuid

DB_FAIL_ON_ERROR = 128  # DAO dbFailOnError
MAX_KIB = 1980000

PASOS_SQL = {
    1: (23,
        'Borrar planchado 022/031',
        """ 
        DELETE * FROM materiales_necesarios  
        WHERE 
            materiales_necesarios.cod_material = '022' AND 
            materiales_necesarios.Cod_sub_material = '031' AND 
            materiales_necesarios.color = '000' 
        """),

    2: (27,
        'Borrar collareta 022/009',
        """ 
        DELETE * FROM materiales_necesarios 
        WHERE 
            materiales_necesarios.cod_material = '022' AND 
            materiales_necesarios.Cod_sub_material = '009' AND 
            materiales_necesarios.color = '000' 
        """),

    3: (32,
        'Generar planchado 022/031',
        """
        INSERT INTO materiales_necesarios (
            cod_producto, 
            cod_modelo, 
            cod_tela, 
            cod_talle, 
            cod_color, 
            letra, 
            cod_material, 
            Cod_sub_material, 
            color, cantidad, 
            ultimo_precio, 
            cod_usuario, 
            fecha_carga
            )
        SELECT 
            PRENDAS.cod_producto,
            PRENDAS.cod_modelo, 
            PRENDAS.cod_tela, 
            PRENDAS.cod_talle, 
            PRENDAS.cod_color, 
            PRENDAS.letra, 
            '022' AS Expr1, 
            '031' AS Expr2, 
            '000' AS Expr3, 
            (RUTA_TAREA.TIEMPO) AS 2222, 
            0 AS Expr4, 
            0 AS Expr5, 
            Now() AS Expr7  
        FROM PRENDAS 
        INNER JOIN Ruta_Tarea 
            ON PRENDAS.cod_ruta = Ruta_Tarea.cod_ruta  
        WHERE 
            Ruta_Tarea.tiempo <> 0 AND
            Ruta_Tarea.nro_tarea=990
        """),

    4: (54,
        'Borrar horno 022/022',
        """ 
        DELETE * FROM materiales_necesarios 
        WHERE 
            materiales_necesarios.cod_material = '022' AND 
            materiales_necesarios.Cod_sub_material = '022' AND 
            materiales_necesarios.color = '000'
        """),

    5: (58,
        'Generar horno 022/022',
        """
        INSERT INTO materiales_necesarios ( 
            cod_producto, 
            cod_modelo, 
            cod_tela,
            cod_talle, 
            cod_color, 
            letra, 
            cod_material, 
            Cod_sub_material, 
            color, 
            cantidad, 
            ultimo_precio, 
            cod_usuario, 
            fecha_carga
            )   
        SELECT 
            materiales_necesarios.cod_producto, 
            materiales_necesarios.cod_modelo, 
            materiales_necesarios.cod_tela, 
            materiales_necesarios.cod_talle, 
            materiales_necesarios.cod_color, 
            materiales_necesarios.letra, 
            '022' AS Expr1, 
            '022' AS Expr2, 
            '000' AS Expr3, 
            Sum((sub_material.Tiemp2206 * materiales_necesarios.cantidad) + (sub_material.Tiemp2226 * materiales_necesarios.cantidad)) AS 2206,
            0 AS Expr4, 
            0 AS Expr5, 
            Now() AS Expr7  
        FROM materiales_necesarios 
        INNER JOIN sub_material ON 
            materiales_necesarios.cod_material = sub_material.cod_material AND 
            materiales_necesarios.Cod_sub_material = sub_material.cod_sub_material AND 
            materiales_necesarios.color = sub_material.cod_color 
        WHERE 
            (Sub_material.Tiemp2206 <> 0 OR Sub_material.Tiemp2226 <> 0) AND
            Sub_material.cod_material <> '092'  
        GROUP BY 
            materiales_necesarios.cod_producto, 
            materiales_necesarios.cod_modelo, 
            materiales_necesarios.cod_tela, 
            materiales_necesarios.cod_talle, 
            materiales_necesarios.cod_color, 
            materiales_necesarios.letra
        """),

    6: (65,
        'Borrar sublimado 022/036',
        """ 
        DELETE * FROM materiales_necesarios  
        WHERE 
            materiales_necesarios.cod_material = '022' AND 
            materiales_necesarios.Cod_sub_material = '036' AND 
            materiales_necesarios.color = '000' 
        """),

    7: (70,
        'Generar sublimado 022/036',
        """ 
        INSERT INTO materiales_necesarios ( 
            cod_producto, 
            cod_modelo, 
            cod_tela, 
            cod_talle,
            cod_color, 
            letra, 
            cod_material, 
            Cod_sub_material, 
            color, 
            cantidad, 
            ultimo_precio, 
            cod_usuario, 
            fecha_carga) 
        SELECT 
            materiales_necesarios.cod_producto, 
            materiales_necesarios.cod_modelo, 
            materiales_necesarios.cod_tela, 
            materiales_necesarios.cod_talle,
            materiales_necesarios.cod_color, 
            materiales_necesarios.letra, 
            '022' AS Expr1, 
            '036' AS Expr2, 
            '000' AS Expr3, 
            Sum(sub_material.Tiemp2236 * materiales_necesarios.cantidad) AS 2222, 
            0 AS Expr4, 
            0 AS Expr5, 
            Now() AS Expr7  
        FROM (
            materiales_necesarios 
            INNER JOIN sub_material ON 
            materiales_necesarios.color = sub_material.cod_color AND 
            materiales_necesarios.Cod_sub_material = sub_material.cod_sub_material AND 
            materiales_necesarios.cod_material = sub_material.cod_material
        ) 
        LEFT JOIN PRENDAS ON 
            materiales_necesarios.cod_producto = PRENDAS.cod_producto AND 
            materiales_necesarios.cod_modelo = PRENDAS.cod_modelo AND 
            materiales_necesarios.cod_tela = PRENDAS.cod_tela AND 
            materiales_necesarios.cod_talle = PRENDAS.cod_talle AND 
            materiales_necesarios.cod_color = PRENDAS.cod_color AND 
            materiales_necesarios.letra = PRENDAS.letra 
        WHERE 
            Sub_material.Tiemp2236 <> 0  AND 
            PRENDAS.planchado=True 
        GROUP BY 
            materiales_necesarios.cod_producto, 
            materiales_necesarios.cod_modelo, 
            materiales_necesarios.cod_tela, 
            materiales_necesarios.cod_talle, 
            materiales_necesarios.cod_color, 
            materiales_necesarios.letra
        """),

    8: (81,
        'Borrar estampados equipos sin E2',
        """
        DELETE materiales_necesarios.*  
        FROM materiales_necesarios 
        INNER JOIN PRENDAS ON 
            materiales_necesarios.letra = PRENDAS.letra AND 
            materiales_necesarios.cod_color = PRENDAS.cod_color AND 
            materiales_necesarios.cod_talle = PRENDAS.cod_talle AND 
            materiales_necesarios.cod_tela = PRENDAS.cod_tela AND 
            materiales_necesarios.cod_modelo = PRENDAS.cod_modelo AND 
            materiales_necesarios.cod_producto = PRENDAS.cod_producto 
        WHERE 
            materiales_necesarios.cod_material = '010' AND 
            materiales_necesarios.Cod_sub_material IN('027','028','029','030','092','093','094','128','095','096') AND 
            (materiales_necesarios.color = '000' OR materiales_necesarios.color = '013') AND 
            materiales_necesarios.cod_color IN('E0','E1','E3','E4','E5','E6','E7','E8','E9','0E') AND 
            PRENDAS.planchado = True 
        """),
        
    9: (86,
        'Borrar estampados especiales E2 y material 048/002',
        """
        DELETE materiales_necesarios.*  
        FROM materiales_necesarios 
        INNER JOIN PRENDAS ON
            materiales_necesarios.letra = PRENDAS.letra AND
            materiales_necesarios.cod_color = PRENDAS.cod_color AND
            materiales_necesarios.cod_talle = PRENDAS.cod_talle AND
            materiales_necesarios.cod_tela = PRENDAS.cod_tela AND
            materiales_necesarios.cod_modelo = PRENDAS.cod_modelo AND
            materiales_necesarios.cod_producto = PRENDAS.cod_producto
        WHERE
            ((materiales_necesarios.cod_material = '010' AND 
            materiales_necesarios.Cod_sub_material IN('143','144','145') AND 
            materiales_necesarios.color = '000') OR
            (materiales_necesarios.cod_material = '048' AND 
            materiales_necesarios.Cod_sub_material = '002' AND 
            materiales_necesarios.color = '000')
            ) AND 
            materiales_necesarios.cod_color = 'E2' 
        """),

    10: (91,
        'Generar estampados equipos',
        """ 
        INSERT INTO materiales_necesarios ( 
            cod_producto, 
            cod_modelo, 
            cod_tela, 
            cod_talle, 
            cod_color, 
            letra, 
            cod_material, 
            Cod_sub_material, 
            color, cantidad, 
            ultimo_precio, 
            cod_usuario, 
            fecha_carga
        )   
        SELECT 
            materiales_necesarios.cod_producto, 
            materiales_necesarios.cod_modelo, 
            materiales_necesarios.cod_tela, 
            materiales_necesarios.cod_talle,
            materiales_necesarios.cod_color, 
            materiales_necesarios.letra,
            colorestampasequipos.cod_mat, 
            colorestampasequipos.cod_sub, 
            colorestampasequipos.cod_color, 
            colorestampasequipos.cantidad, 
            Last(sub_material.precio) AS ÚltimoDeprecio, 
            0 AS Expr5, 
            Now() AS Expr7  
        FROM ((
            materiales_necesarios LEFT JOIN PRENDAS ON
                materiales_necesarios.cod_producto = PRENDAS.cod_producto AND 
                materiales_necesarios.cod_modelo = PRENDAS.cod_modelo AND 
                materiales_necesarios.cod_tela = PRENDAS.cod_tela AND
                materiales_necesarios.cod_talle = PRENDAS.cod_talle AND 
                materiales_necesarios.cod_color = PRENDAS.cod_color AND 
                materiales_necesarios.letra = PRENDAS.letra
            ) 
            RIGHT JOIN colorestampasequipos ON 
            materiales_necesarios.cod_color = colorestampasequipos.color_prenda
        ) 
        INNER JOIN sub_material ON 
            colorestampasequipos.cod_color = sub_material.cod_color AND 
            colorestampasequipos.cod_sub = sub_material.cod_sub_material AND 
            colorestampasequipos.cod_mat = sub_material.cod_material 
        WHERE 
            PRENDAS.planchado = True
        GROUP BY 
            materiales_necesarios.cod_producto, 
            materiales_necesarios.cod_modelo, 
            materiales_necesarios.cod_tela, 
            materiales_necesarios.cod_talle, 
            materiales_necesarios.cod_color, 
            materiales_necesarios.letra, 
            colorestampasequipos.cod_mat, 
            colorestampasequipos.cod_sub, 
            colorestampasequipos.cod_color, 
            colorestampasequipos.cantidad
        """),

    11: (99,
        'Borrar transferencia especial equipos',
        """
        DELETE  materiales_necesarios.*  
        FROM materiales_necesarios 
        LEFT JOIN PRENDAS ON 
            materiales_necesarios.letra = PRENDAS.letra AND 
            materiales_necesarios.cod_color = PRENDAS.cod_color AND 
            materiales_necesarios.cod_talle = PRENDAS.cod_talle AND 
            materiales_necesarios.cod_tela = PRENDAS.cod_tela AND 
            materiales_necesarios.cod_modelo = PRENDAS.cod_modelo AND 
            materiales_necesarios.cod_producto = PRENDAS.cod_producto  
        WHERE 
            materiales_necesarios.cod_color = '0E' AND 
            materiales_necesarios.cod_material = '010' AND
            materiales_necesarios.cod_sub_material = '096' AND 
            materiales_necesarios.color = '013' AND 
            PRENDAS.cod_rubro IN (302,307,308,332)
        """),

    12: (107,
        'Borrar estampa 022/006',
        """ 
        DELETE  *  FROM materiales_necesarios  
        WHERE 
            materiales_necesarios.cod_material = '022' AND 
            materiales_necesarios.Cod_sub_material = '006' AND 
            materiales_necesarios.color = '000'
        """),

    13: (111,
        'Generar estampa 022/006',
        """ 
        INSERT INTO materiales_necesarios ( 
            cod_producto, 
            cod_modelo, 
            cod_tela, 
            cod_talle, 
            cod_color, 
            letra, 
            cod_material, 
            Cod_sub_material, 
            color, 
            cantidad, 
            ultimo_precio, 
            cod_usuario, 
            fecha_carga)   
        SELECT 
            materiales_necesarios.cod_producto,
            materiales_necesarios.cod_modelo, 
            materiales_necesarios.cod_tela, 
            materiales_necesarios.cod_talle, 
            materiales_necesarios.cod_color, 
            materiales_necesarios.letra, 
            '022' AS Expr1, 
            '006' AS Expr2, 
            '000' AS Expr3, 
            Sum((sub_material.Tiemp2206 * materiales_necesarios.cantidad) + (sub_material.Tiemp2226 * materiales_necesarios.cantidad)) AS 2206, 
            0 AS Expr4, 
            0 AS Expr5,
            Now() AS Expr7  
            FROM materiales_necesarios 
        INNER JOIN sub_material ON 
            materiales_necesarios.cod_material = sub_material.cod_material AND 
            materiales_necesarios.Cod_sub_material = sub_material.cod_sub_material AND 
            materiales_necesarios.color = sub_material.cod_color  
        WHERE 
            (Sub_material.Tiemp2206 <> 0 OR Sub_material.Tiemp2226 <> 0) AND 
            Sub_material.cod_material <> '092'  
        GROUP BY 
            materiales_necesarios.cod_producto, 
            materiales_necesarios.cod_modelo, 
            materiales_necesarios.cod_tela, 
            materiales_necesarios.cod_talle, 
            materiales_necesarios.cod_color, 
            materiales_necesarios.letra
        """),

    14: (121,
        'Borrar estampa 022/026',
        """
        DELETE * FROM materiales_necesarios
        WHERE
            materiales_necesarios.cod_material = '022'
            AND materiales_necesarios.Cod_sub_material = '026'
            AND materiales_necesarios.color = '000'
        """),

    15: (125,
        'Generar estampa 022/026',
        """
        INSERT INTO materiales_necesarios (
            cod_producto,
            cod_modelo,
            cod_tela,
            cod_talle,
            cod_color,
            letra,
            cod_material,
            Cod_sub_material,
            color,
            cantidad,
            ultimo_precio,
            cod_usuario,
            fecha_carga
        )
        SELECT
            materiales_necesarios.cod_producto,
            materiales_necesarios.cod_modelo,
            materiales_necesarios.cod_tela,
            materiales_necesarios.cod_talle,
            materiales_necesarios.cod_color,
            materiales_necesarios.letra,
            '022' AS Expr1,
            '026' AS Expr2,
            '000' AS Expr3,
            Sum(sub_material.Tiemp2226 * materiales_necesarios.cantidad) AS 2226,
            0 AS Expr4,
            0 AS Expr5,
            Now() AS Expr7
        FROM materiales_necesarios
        INNER JOIN sub_material
            ON materiales_necesarios.cod_material = sub_material.cod_material
            AND materiales_necesarios.Cod_sub_material = sub_material.cod_sub_material
            AND materiales_necesarios.color = sub_material.cod_color
        WHERE
            Sub_material.Tiemp2226 <> 0
        GROUP BY
            materiales_necesarios.cod_producto,
            materiales_necesarios.cod_modelo,
            materiales_necesarios.cod_tela,
            materiales_necesarios.cod_talle,
            materiales_necesarios.cod_color,
            materiales_necesarios.letra
        """),

    16: (135,
        'Borrar tampografia 022/024',
        """
        DELETE * FROM materiales_necesarios
        WHERE
            materiales_necesarios.cod_material = '022'
            AND materiales_necesarios.Cod_sub_material = '024'
            AND materiales_necesarios.color = '000'
        """),

    17: (139,
        'Generar tampografia 022/024',
        """
        INSERT INTO materiales_necesarios (
            cod_producto,
            cod_modelo,
            cod_tela,
            cod_talle,
            cod_color,
            letra,
            cod_material,
            Cod_sub_material,
            color,
            cantidad,
            ultimo_precio,
            cod_usuario,
            fecha_carga
        )
        SELECT
            materiales_necesarios.cod_producto,
            materiales_necesarios.cod_modelo,
            materiales_necesarios.cod_tela,
            materiales_necesarios.cod_talle,
            materiales_necesarios.cod_color,
            materiales_necesarios.letra,
            '022' AS Expr1,
            '024' AS Expr2,
            '000' AS Expr3,
            Sum(sub_material.Tiemp2224 * materiales_necesarios.cantidad) AS 2224,
            0 AS Expr4,
            0 AS Expr5,
            Now() AS Expr7
        FROM materiales_necesarios
        INNER JOIN sub_material
            ON materiales_necesarios.cod_material = sub_material.cod_material
            AND materiales_necesarios.Cod_sub_material = sub_material.cod_sub_material
            AND materiales_necesarios.color = sub_material.cod_color
        WHERE
            Sub_material.Tiemp2224 <> 0
        GROUP BY
            materiales_necesarios.cod_producto,
            materiales_necesarios.cod_modelo,
            materiales_necesarios.cod_tela,
            materiales_necesarios.cod_talle,
            materiales_necesarios.cod_color,
            materiales_necesarios.letra
        """),

    18: (149,
        'Borrar termoestampado 022/016',
        """
        DELETE * FROM materiales_necesarios
        WHERE
            materiales_necesarios.cod_material = '022'
            AND materiales_necesarios.Cod_sub_material = '016'
            AND materiales_necesarios.color = '000'
        """),

    19: (153,
        'Generar termoestampado 022/016',
        """
        INSERT INTO materiales_necesarios (
            cod_producto,
            cod_modelo,
            cod_tela,
            cod_talle,
            cod_color,
            letra,
            cod_material,
            Cod_sub_material,
            color,
            cantidad,
            ultimo_precio,
            cod_usuario,
            fecha_carga
        )
        SELECT
            materiales_necesarios.cod_producto,
            materiales_necesarios.cod_modelo,
            materiales_necesarios.cod_tela,
            materiales_necesarios.cod_talle,
            materiales_necesarios.cod_color,
            materiales_necesarios.letra,
            '022' AS Expr1,
            '016' AS Expr2,
            '000' AS Expr3,
            Sum(materiales_necesarios.cantidad * sub_material.Tiemp2216) AS cant,
            1 AS Expr5,
            0 AS Expr6,
            Now() AS Expr7
        FROM (materiales_necesarios
        INNER JOIN sub_material
            ON materiales_necesarios.color = sub_material.cod_color
            AND materiales_necesarios.Cod_sub_material = sub_material.cod_sub_material
            AND materiales_necesarios.cod_material = sub_material.cod_material)
        INNER JOIN PRENDAS
            ON materiales_necesarios.letra = PRENDAS.letra
            AND materiales_necesarios.cod_color = PRENDAS.cod_color
            AND materiales_necesarios.cod_talle = PRENDAS.cod_talle
            AND materiales_necesarios.cod_tela = PRENDAS.cod_tela
            AND materiales_necesarios.cod_modelo = PRENDAS.cod_modelo
            AND materiales_necesarios.cod_producto = PRENDAS.cod_producto
        WHERE
            materiales_necesarios.letra = '*'
            AND sub_material.termoestamp = TRUE
            AND PRENDAS.termoest = TRUE
            AND sub_material.Tiemp2216 > 0
        GROUP BY
            materiales_necesarios.cod_producto,
            materiales_necesarios.cod_modelo,
            materiales_necesarios.cod_tela,
            materiales_necesarios.cod_talle,
            materiales_necesarios.cod_color,
            materiales_necesarios.letra ;
        """),

    20: (162,
        'Borrar estamperia externa 022/023',
        """
        DELETE * FROM materiales_necesarios
        WHERE
            materiales_necesarios.cod_material = '022'
            AND materiales_necesarios.Cod_sub_material = '023'
            AND materiales_necesarios.color = '000'
        """),

    21: (165,
        'Generar estamperia externa 022/023',
        """
        INSERT INTO materiales_necesarios (
            cod_producto,
            cod_modelo,
            cod_tela,
            cod_talle,
            cod_color,
            letra,
            cod_material,
            Cod_sub_material,
            color,
            cantidad,
            ultimo_precio,
            cod_usuario,
            fecha_carga
        )
        SELECT
            materiales_necesarios.cod_producto,
            materiales_necesarios.cod_modelo,
            materiales_necesarios.cod_tela,
            materiales_necesarios.cod_talle,
            materiales_necesarios.cod_color,
            materiales_necesarios.letra,
            '022' AS Expr1,
            '023' AS Expr2,
            '000' AS Expr3,
            Sum(sub_material.Tiemp2206 * materiales_necesarios.cantidad) AS Expr4,
            0.0001 AS Expr5,
            0 AS Expr6,
            Now AS Expr7
        FROM materiales_necesarios
        INNER JOIN sub_material
            ON materiales_necesarios.cod_material = sub_material.cod_material
            AND materiales_necesarios.Cod_sub_material = sub_material.cod_sub_material
            AND materiales_necesarios.color = sub_material.cod_color
        WHERE
            materiales_necesarios.cod_material = '092'
            AND sub_material.Tiemp2206 <> 0
        GROUP BY
            materiales_necesarios.cod_producto,
            materiales_necesarios.cod_modelo,
            materiales_necesarios.cod_tela,
            materiales_necesarios.cod_talle,
            materiales_necesarios.cod_color,
            materiales_necesarios.letra
        """),

    22: (173,
        'Borrar indirecto provisional 098/001/001',
        """
        DELETE * FROM materiales_necesarios
        WHERE
            materiales_necesarios.cod_material = '098'
            AND materiales_necesarios.Cod_sub_material = '001'
            AND materiales_necesarios.color = '001'
        """),

    23: (177,
        'Generar indirecto provisional 098/001/001',
        """
        INSERT INTO materiales_necesarios (
            cod_producto,
            cod_modelo,
            cod_tela,
            cod_talle,
            cod_color,
            letra,
            cod_material,
            Cod_sub_material,
            color,
            cantidad,
            ultimo_precio,
            cod_usuario,
            fecha_carga
        )
        SELECT
            materiales_necesarios.cod_producto,
            materiales_necesarios.cod_modelo,
            materiales_necesarios.cod_tela,
            materiales_necesarios.cod_talle,
            materiales_necesarios.cod_color,
            materiales_necesarios.letra,
            '098' AS Expr1,
            '001' AS Expr2,
            '001' AS Expr3,
            0 AS Expr4,
            0.0001 AS Expr5,
            0 AS Expr6,
            Now() AS Expr7
        FROM (materiales_necesarios
        INNER JOIN sub_material
            ON materiales_necesarios.color = sub_material.cod_color
            AND materiales_necesarios.cod_sub_material = sub_material.cod_sub_material
            AND materiales_necesarios.cod_material = sub_material.cod_material)
        INNER JOIN PRENDAS
            ON materiales_necesarios.letra = PRENDAS.letra
            AND materiales_necesarios.cod_color = PRENDAS.cod_color
            AND materiales_necesarios.cod_talle = PRENDAS.cod_talle
            AND materiales_necesarios.cod_tela = PRENDAS.cod_tela
            AND materiales_necesarios.cod_modelo = PRENDAS.cod_modelo
            AND materiales_necesarios.cod_producto = PRENDAS.cod_producto
        WHERE
            PRENDAS.sin_cos_ind = TRUE
        GROUP BY
            materiales_necesarios.cod_producto,
            materiales_necesarios.cod_modelo,
            materiales_necesarios.cod_tela,
            materiales_necesarios.cod_talle,
            materiales_necesarios.cod_color,
            materiales_necesarios.letra,
            PRENDAS.cost_sin_ind
        """),

    24: (188,
        'Reiniciar PRENDAS.costos',
        """
        UPDATE PRENDAS
        SET
            costos = 0
        """),

    25: (190,
        'Borrar collareta 022/013',
        """
        DELETE * FROM materiales_necesarios
        WHERE
            materiales_necesarios.cod_material = '022'
            AND materiales_necesarios.Cod_sub_material = '013'
            AND materiales_necesarios.color = '000'
        """),

    26: (193,
        'Generar collareta 022/013',
        """
        INSERT INTO materiales_necesarios (
            cod_producto,
            cod_modelo,
            cod_tela,
            cod_talle,
            cod_color,
            letra,
            cod_material,
            Cod_sub_material,
            color,
            cantidad,
            ultimo_precio,
            cod_usuario,
            fecha_carga
        )
        SELECT
            materiales_necesarios.cod_producto,
            materiales_necesarios.cod_modelo,
            materiales_necesarios.cod_tela,
            materiales_necesarios.cod_talle,
            materiales_necesarios.cod_color,
            materiales_necesarios.letra,
            '022' AS Expr1,
            '013' AS Expr2,
            '000' AS Expr3,
            (Sum(IIf(materiales_necesarios.anchovtc > 0, materiales_necesarios.cantidad *((sub_material.ancho / materiales_necesarios.anchovtc) * sub_material.rinde), 0))) * 0.10 AS Expr4,
            0.0001 AS Expr5,
            0 AS Expr6,
            Now() AS Expr7
        FROM materiales_necesarios
        INNER JOIN sub_material
            ON materiales_necesarios.color = sub_material.cod_color
            AND materiales_necesarios.Cod_sub_material = sub_material.cod_sub_material
            AND materiales_necesarios.cod_material = sub_material.cod_material
        WHERE
            Sub_material.insumo = 0
            AND Sub_material.cod_material = '001'
        GROUP BY
            materiales_necesarios.cod_producto,
            materiales_necesarios.cod_modelo,
            materiales_necesarios.cod_tela,
            materiales_necesarios.cod_talle,
            materiales_necesarios.cod_color,
            materiales_necesarios.letra
        """),

    27: (205,
        'Borrar broches 022/015',
        """
        DELETE * FROM materiales_necesarios
        WHERE
            materiales_necesarios.cod_material = '022'
            AND materiales_necesarios.Cod_sub_material = '015'
            AND materiales_necesarios.color = '000'
        """),

    28: (208,
        'Generar broches 022/015',
        """
        INSERT INTO materiales_necesarios (
            cod_producto,
            cod_modelo,
            cod_tela,
            cod_talle,
            cod_color,
            letra,
            cod_material,
            Cod_sub_material,
            color,
            cantidad,
            ultimo_precio,
            cod_usuario,
            fecha_carga
        )
        SELECT
            materiales_necesarios.cod_producto,
            materiales_necesarios.cod_modelo,
            materiales_necesarios.cod_tela,
            materiales_necesarios.cod_talle,
            materiales_necesarios.cod_color,
            materiales_necesarios.letra,
            '022' AS Expr1,
            '015' AS Expr2,
            '000' AS Expr3,
            0 AS Expr4,
            1 AS Expr5,
            0 AS Expr6,
            Now() AS Expr7
        FROM materiales_necesarios
        INNER JOIN sub_material
            ON materiales_necesarios.cod_material = sub_material.cod_material
            AND materiales_necesarios.Cod_sub_material = sub_material.cod_sub_material
            AND materiales_necesarios.color = sub_material.cod_color
        WHERE
            Sub_material.tiemp2215 > 0
            AND materiales_necesarios.cod_material <> '098'
        GROUP BY
            materiales_necesarios.cod_producto,
            materiales_necesarios.cod_modelo,
            materiales_necesarios.cod_tela,
            materiales_necesarios.cod_talle,
            materiales_necesarios.cod_color,
            materiales_necesarios.letra
        """),

    29: (216,
        'Borrar collareta cordon 022/034',
        """
        DELETE * FROM materiales_necesarios
        WHERE
            materiales_necesarios.cod_material = '022'
            AND materiales_necesarios.Cod_sub_material = '034'
            AND materiales_necesarios.color = '000'
        """),

    30: (219,
        'Generar collareta cordon 022/034',
        """
        INSERT INTO materiales_necesarios (
            cod_producto,
            cod_modelo,
            cod_tela,
            cod_talle,
            cod_color,
            letra,
            cod_material,
            Cod_sub_material,
            color,
            cantidad,
            ultimo_precio,
            cod_usuario,
            fecha_carga
        )
        SELECT
            materiales_necesarios.cod_producto,
            materiales_necesarios.cod_modelo,
            materiales_necesarios.cod_tela,
            materiales_necesarios.cod_talle,
            materiales_necesarios.cod_color,
            materiales_necesarios.letra,
            '022' AS Expr1,
            '034' AS Expr2,
            '000' AS Expr3,
            (Sum(IIf(materiales_necesarios.anchovtc > 0, materiales_necesarios.cantidad * ((sub_material.ancho / materiales_necesarios.anchovtc) * sub_material.rinde), 0))) * 0.10 AS Expr4,
            1 AS Expr5,
            0 AS Expr6,
            Now() AS Expr7
        FROM materiales_necesarios
        INNER JOIN sub_material
            ON materiales_necesarios.cod_material = sub_material.cod_material
            AND materiales_necesarios.Cod_sub_material = sub_material.cod_sub_material
            AND materiales_necesarios.color = sub_material.cod_color
        WHERE
            Sub_material.tiemp2227 > 0
            AND materiales_necesarios.cod_material = '001'
        GROUP BY
            materiales_necesarios.cod_producto,
            materiales_necesarios.cod_modelo,
            materiales_necesarios.cod_tela,
            materiales_necesarios.cod_talle,
            materiales_necesarios.cod_color,
            materiales_necesarios.letra
        """),

    31: (228,
        'Vaciar TmpPren22 (primera)',
        """
        DELETE * FROM TmpPren22
        """),

    32: (229,
        'Calcular TmpPren22 (primera)',
        """
        INSERT INTO TmpPren22 (
            cod_producto,
            cod_modelo,
            cod_tela,
            cod_talle,
            cod_color,
            letra,
            cant
        )
        SELECT
            materiales_necesarios.cod_producto,
            materiales_necesarios.cod_modelo,
            materiales_necesarios.cod_tela,
            materiales_necesarios.cod_talle,
            materiales_necesarios.cod_color,
            materiales_necesarios.letra,
            Sum(materiales_necesarios.cantidad * sub_material.tiemp2215) AS cant
        FROM materiales_necesarios
        INNER JOIN sub_material
            ON materiales_necesarios.color = sub_material.cod_color
            AND materiales_necesarios.Cod_sub_material = sub_material.cod_sub_material
            AND materiales_necesarios.cod_material = sub_material.cod_material
        WHERE
            Sub_material.Tiemp2215 > 0
            AND materiales_necesarios.cod_material <> '098'
        GROUP BY
            materiales_necesarios.cod_producto,
            materiales_necesarios.cod_modelo,
            materiales_necesarios.cod_tela,
            materiales_necesarios.cod_talle,
            materiales_necesarios.cod_color,
            materiales_necesarios.letra
        """),

    33: (236,
        'Aplicar TmpPren22 a 022/015 (primera)',
        """
        UPDATE materiales_necesarios
        INNER JOIN TmpPren22
            ON materiales_necesarios.cod_producto = TmpPren22.cod_producto
            AND materiales_necesarios.cod_modelo = TmpPren22.cod_modelo
            AND materiales_necesarios.cod_tela = TmpPren22.cod_tela
            AND materiales_necesarios.cod_talle = TmpPren22.cod_talle
            AND materiales_necesarios.cod_color = TmpPren22.cod_color
            AND materiales_necesarios.letra = TmpPren22.letra
        SET
            materiales_necesarios.cantidad = TmpPren22.cant
        WHERE
            materiales_necesarios.cod_material = '022'
            AND materiales_necesarios.Cod_sub_material = '015'
        """),

    34: (241,
        'Actualizar Ruta_Tarea 998',
        """
        UPDATE materiales_necesarios, sub_material, Ruta_Tarea, prendas
        SET
            ruta_tarea.tiempo = materiales_necesarios.cantidad
        WHERE
            materiales_necesarios.cod_material = Sub_material.cod_material
            AND materiales_necesarios.cod_sub_material = sub_material.cod_sub_material
            AND materiales_necesarios.color = sub_material.cod_color
            AND materiales_necesarios.cod_color = PRENDAS.cod_color
            AND materiales_necesarios.cod_talle = PRENDAS.cod_talle
            AND materiales_necesarios.cod_tela = PRENDAS.cod_tela
            AND materiales_necesarios.cod_modelo = PRENDAS.cod_modelo
            AND materiales_necesarios.cod_producto = PRENDAS.cod_producto
            AND PRENDAS.cod_ruta = Ruta_Tarea.cod_ruta
            AND materiales_necesarios.cod_material = '022'
            AND materiales_necesarios.Cod_sub_material = '015'
            AND Ruta_Tarea.nro_tarea = 998
        """),

    35: (248,
        'Actualizar Ruta_Tarea 999',
        """
        UPDATE 
            materiales_necesarios, 
            sub_material, 
            Ruta_Tarea, 
            prendas
        SET
            ruta_tarea.tiempo = sub_material.Tiemp2215
        WHERE
            materiales_necesarios.cod_material = Sub_material.cod_material
            AND materiales_necesarios.cod_sub_material = sub_material.cod_sub_material
            AND materiales_necesarios.color = sub_material.cod_color
            AND materiales_necesarios.cod_color = PRENDAS.cod_color
            AND materiales_necesarios.cod_talle = PRENDAS.cod_talle
            AND materiales_necesarios.cod_tela = PRENDAS.cod_tela
            AND materiales_necesarios.cod_modelo = PRENDAS.cod_modelo
            AND materiales_necesarios.cod_producto = PRENDAS.cod_producto
            AND PRENDAS.cod_ruta = Ruta_Tarea.cod_ruta
            AND materiales_necesarios.cod_material = '023'
            AND Ruta_Tarea.nro_tarea = 999
        """),

    36: (255,
        'Actualizar Ruta_Tarea 997',
        """
        UPDATE 
            materiales_necesarios, 
            sub_material, 
            Ruta_Tarea, 
            prendas
        SET
            ruta_tarea.tiempo = sub_material.Tiemp2215
        WHERE
            materiales_necesarios.cod_material = Sub_material.cod_material
            AND materiales_necesarios.cod_sub_material = sub_material.cod_sub_material
            AND materiales_necesarios.color = sub_material.cod_color
            AND materiales_necesarios.cod_color = PRENDAS.cod_color
            AND materiales_necesarios.cod_talle = PRENDAS.cod_talle
            AND materiales_necesarios.cod_tela = PRENDAS.cod_tela
            AND materiales_necesarios.cod_modelo = PRENDAS.cod_modelo
            AND materiales_necesarios.cod_producto = PRENDAS.cod_producto
            AND PRENDAS.cod_ruta = Ruta_Tarea.cod_ruta
            AND materiales_necesarios.cod_material = '010'
            AND Ruta_Tarea.nro_tarea = 997
        """),

    37: (262,
        'Actualizar Ruta_Tarea 995',
        """
        UPDATE 
            materiales_necesarios, 
            sub_material, 
            Ruta_Tarea, 
            prendas
        SET
            ruta_tarea.tiempo = sub_material.Tiemp2215
        WHERE
            materiales_necesarios.cod_material = Sub_material.cod_material
            AND materiales_necesarios.cod_sub_material = sub_material.cod_sub_material
            AND materiales_necesarios.color = sub_material.cod_color
            AND materiales_necesarios.cod_color = PRENDAS.cod_color
            AND materiales_necesarios.cod_talle = PRENDAS.cod_talle
            AND materiales_necesarios.cod_tela = PRENDAS.cod_tela
            AND materiales_necesarios.cod_modelo = PRENDAS.cod_modelo
            AND materiales_necesarios.cod_producto = PRENDAS.cod_producto
            AND PRENDAS.cod_ruta = Ruta_Tarea.cod_ruta
            AND materiales_necesarios.cod_material = '005'
            AND Ruta_Tarea.nro_tarea = 995
        """),

    38: (270,
        'Actualizar Ruta_Tarea 992',
        """
        UPDATE 
            materiales_necesarios, 
            sub_material, 
            ruta_tarea, 
            prendas, 
            subrub_p
        SET
            Ruta_Tarea.tiempo = subrub_p.tiempo2227
        WHERE
            prendas.cod_subrub = subrub_p.cod_subrub
            AND materiales_necesarios.color = [Sub_material].[cod_color]
            AND materiales_necesarios.cod_sub_material = [sub_material].[cod_sub_material]
            AND materiales_necesarios.cod_material = [sub_material].[cod_material]
            AND materiales_necesarios.letra = [PRENDAS].[letra]
            AND materiales_necesarios.cod_color = [PRENDAS].[cod_color]
            AND materiales_necesarios.cod_talle = [PRENDAS].[cod_talle]
            AND materiales_necesarios.cod_tela = [PRENDAS].[cod_tela]
            AND materiales_necesarios.cod_modelo = [PRENDAS].[cod_modelo]
            AND materiales_necesarios.cod_producto = [PRENDAS].[cod_producto]
            AND prendas.cod_ruta = [Ruta_Tarea].[cod_ruta]
            AND sub_material.Tiemp2227 > 0
            AND ruta_tarea.nro_tarea = 992
            AND subrub_p.tiempo2227 > 0
        """),

    39: (278,
        'Borrar pasado cordones 022/027',
        """
        DELETE * FROM materiales_necesarios
        WHERE
            materiales_necesarios.cod_material = '022'
            AND materiales_necesarios.Cod_sub_material = '027'
            AND materiales_necesarios.color = '000'
        """),

    40: (282,
        'Generar pasado cordones 022/027',
        """
        INSERT INTO materiales_necesarios (
            cod_producto,
            cod_modelo,
            cod_tela,
            cod_talle,
            cod_color,
            letra,
            cod_material,
            Cod_sub_material,
            color,
            cantidad,
            ultimo_precio,
            cod_usuario,
            fecha_carga
        )
        SELECT
            materiales_necesarios.cod_producto,
            materiales_necesarios.cod_modelo,
            materiales_necesarios.cod_tela,
            materiales_necesarios.cod_talle,
            materiales_necesarios.cod_color,
            materiales_necesarios.letra,
            '022' AS Expr1,
            '027' AS Expr2,
            '000' AS Expr3,
            subrub_p.tiempo2227 AS Expr4,
            1 AS Expr5,
            0 AS Expr6,
            Now() AS Expr7
        FROM ((
            materiales_necesarios
            INNER JOIN sub_material
            ON materiales_necesarios.color = sub_material.cod_color
            AND materiales_necesarios.cod_sub_material = sub_material.cod_sub_material
            AND materiales_necesarios.cod_material = sub_material.cod_material
            )
            INNER JOIN PRENDAS
                ON materiales_necesarios.letra = PRENDAS.letra
                AND materiales_necesarios.cod_color = PRENDAS.cod_color
                AND materiales_necesarios.cod_talle = PRENDAS.cod_talle
                AND materiales_necesarios.cod_tela = PRENDAS.cod_tela
                AND materiales_necesarios.cod_modelo = PRENDAS.cod_modelo
                AND materiales_necesarios.cod_producto = PRENDAS.cod_producto
        )
        INNER JOIN subrub_p
            ON PRENDAS.cod_subrub = subrub_p.cod_subrub
        WHERE
            Sub_material.Tiemp2227 > 0
            AND subrub_p.tiempo2227 > 0
        GROUP BY
            materiales_necesarios.cod_producto,
            materiales_necesarios.cod_modelo,
            materiales_necesarios.cod_tela,
            materiales_necesarios.cod_talle,
            materiales_necesarios.cod_color,
            materiales_necesarios.letra,
            subrub_p.tiempo2227
        """),

    41: (299,
        'Borrar revisado 022/028',
        """
        DELETE * FROM materiales_necesarios
        WHERE
            materiales_necesarios.cod_material = '022'
            AND materiales_necesarios.Cod_sub_material = '028'
            AND materiales_necesarios.color = '000'
        """),

    42: (307,
        'Vaciar tmp_22_ruta',
        """
        DELETE * FROM tmp_22_ruta
        """),

    43: (308,
        'Reconstruir tmp_22_ruta',
        """
        INSERT INTO tmp_22_ruta (
            cod_mat,
            cod_sub_mat,
            tiempos,
            cod_ruta,
            cod_color
        )
        SELECT
            TAREAS.Material,
            TAREAS.SubMat,
            Sum(Ruta_Tarea.tiempo) AS cant,
            Ruta_Tarea.cod_ruta,
            '000' AS Expr1
        FROM Ruta_Tarea
        INNER JOIN TAREAS
            ON Ruta_Tarea.nro_tarea = TAREAS.nro_tarea
        GROUP BY
            Ruta_Tarea.cod_ruta,
            '000',
            TAREAS.Material,
            TAREAS.SubMat,
            Ruta_Tarea.tiempo
        HAVING
            TAREAS.Material = '022'
            AND TAREAS.SubMat = '028'
        """),

    44: (314,
        'Generar revisado 022/028',
        """
        INSERT INTO materiales_necesarios (
            cod_producto,
            cod_modelo,
            cod_tela,
            cod_talle,
            cod_color,
            letra,
            cod_material,
            Cod_sub_material,
            color,
            cantidad,
            ultimo_precio,
            cod_usuario,
            Fecha_carga
        )
        SELECT
            PRENDAS.cod_producto,
            PRENDAS.cod_modelo,
            PRENDAS.cod_tela,
            PRENDAS.cod_talle,
            PRENDAS.cod_color,
            PRENDAS.letra,
            tmp_22_ruta.cod_mat,
            tmp_22_ruta.cod_sub_mat,
            tmp_22_ruta.cod_color,
            Max(tmp_22_ruta.tiempos) AS tiemp,
            sub_material.precio,
            175 AS Expr1,
            Now() AS Expr2
        FROM (
            tmp_22_ruta
            INNER JOIN PRENDAS
                ON tmp_22_ruta.cod_ruta = PRENDAS.cod_ruta
        )
        INNER JOIN sub_material
            ON tmp_22_ruta.cod_mat = sub_material.cod_material
            AND tmp_22_ruta.cod_sub_mat = sub_material.cod_sub_material
            AND tmp_22_ruta.cod_color = sub_material.cod_color
        GROUP BY
            PRENDAS.cod_producto,
            PRENDAS.cod_modelo,
            PRENDAS.cod_tela,
            PRENDAS.cod_talle,
            PRENDAS.cod_color,
            PRENDAS.letra,
            tmp_22_ruta.cod_mat,
            tmp_22_ruta.cod_sub_mat,
            tmp_22_ruta.cod_color,
            sub_material.precio
        """),

    45: (322,
        'Borrar planchado final 022/025',
        """
        DELETE * FROM materiales_necesarios
        WHERE
            materiales_necesarios.cod_material = '022'
            AND materiales_necesarios.Cod_sub_material = '025'
            AND materiales_necesarios.color = '000'
        """),

    46: (331,
        'Generar planchado final 022/025',
        """
        INSERT INTO materiales_necesarios (
            cod_producto,
            cod_modelo,
            cod_tela,
            cod_talle,
            cod_color,
            letra,
            cod_material,
            Cod_sub_material,
            color,
            cantidad,
            ultimo_precio,
            cod_usuario,
            fecha_carga
        )
        SELECT
            materiales_necesarios.cod_producto,
            materiales_necesarios.cod_modelo,
            materiales_necesarios.cod_tela,
            materiales_necesarios.cod_talle,
            materiales_necesarios.cod_color,
            materiales_necesarios.letra,
            '022' AS Expr1,
            '025' AS Expr2,
            '000' AS Expr3,
            subrub_p.tiempo2225,
            0 AS Expr5,
            0 AS Expr6,
            Now() AS Expr7
        FROM ((((
                    materiales_necesarios
                    INNER JOIN PRENDAS
                        ON materiales_necesarios.letra = PRENDAS.letra
                        AND materiales_necesarios.cod_color = PRENDAS.cod_color
                        AND materiales_necesarios.cod_talle = PRENDAS.cod_talle
                        AND materiales_necesarios.cod_tela = PRENDAS.cod_tela
                        AND materiales_necesarios.cod_modelo = PRENDAS.cod_modelo
                        AND materiales_necesarios.cod_producto = PRENDAS.cod_producto
                    )
                INNER JOIN subrub_p
                    ON PRENDAS.cod_subrub = subrub_p.cod_subrub
                )
                INNER JOIN telas_prod
                ON materiales_necesarios.cod_tela = telas_prod.cod_tela
                )
            INNER JOIN Compo_Tela
                ON telas_prod.cod_compo = Compo_Tela.cod_compo
            )
        INNER JOIN sub_material
            ON materiales_necesarios.color = sub_material.cod_color
            AND materiales_necesarios.cod_sub_material = sub_material.cod_sub_material
            AND materiales_necesarios.cod_material = sub_material.cod_material
        WHERE
            subrub_p.tiempo2225 > 0
            AND Compo_Tela.desc_compo IN ('ALGODÓN', 'ALGODÓN/POLIESTER')
            AND materiales_necesarios.cod_sub_material <> '565'
            AND materiales_necesarios.cod_sub_material <> '0CJ'
            AND materiales_necesarios.cod_sub_material <> '9CJ'
            AND materiales_necesarios.cod_sub_material <> '9EM'
            AND materiales_necesarios.cod_sub_material <> '0EM'
            AND materiales_necesarios.cod_sub_material <> '0EY'
            AND materiales_necesarios.cod_sub_material <> '065'
            AND materiales_necesarios.cod_material = '001'
            AND sub_material.placha_pren = TRUE
        GROUP BY
            materiales_necesarios.cod_producto,
            materiales_necesarios.cod_modelo,
            materiales_necesarios.cod_tela,
            materiales_necesarios.cod_talle,
            materiales_necesarios.cod_color,
            materiales_necesarios.letra,
            subrub_p.tiempo2225
        """),

    47: (386,
        'Borrar no recuperables 091/001',
        """
        DELETE * FROM materiales_necesarios
        WHERE
            cod_material = '091'
            AND cod_sub_material = '001'
            AND color = '001'
        """),

    48: (387,
        'Generar no recuperables 091/001',
        """
        INSERT INTO materiales_necesarios (
            cod_producto,
            cod_modelo,
            cod_tela,
            cod_talle,
            cod_color,
            letra,
            cod_material,
            cod_sub_material,
            color,
            cantidad,
            ultimo_precio,
            cod_usuario,
            Fecha_carga,
            total_muestra,
            total_cargado,
            completo,
            Observaciones,
            desperdicio,
            m2,
            cantmoldes,
            metrolineal,
            anchovtc,
            AnchoUtil,
            cant_rinde_prov
        )
        SELECT
            materiales_necesarios.cod_producto,
            materiales_necesarios.cod_modelo,
            materiales_necesarios.cod_tela,
            materiales_necesarios.cod_talle,
            materiales_necesarios.cod_color,
            materiales_necesarios.letra,
            '091' AS cod_mat,
            '001' AS cod_sub_material,
            '001' AS color,
            (materiales_necesarios.cantidad * PRENDAS.Cost_no_rec) + PRENDAS.Costos_extra AS cantidad,
            materiales_necesarios.ultimo_precio,
            materiales_necesarios.cod_usuario,
            materiales_necesarios.Fecha_carga,
            materiales_necesarios.total_muestra,
            materiales_necesarios.total_cargado,
            materiales_necesarios.completo,
            materiales_necesarios.Observaciones,
            materiales_necesarios.desperdicio,
            materiales_necesarios.m2,
            materiales_necesarios.cantmoldes,
            materiales_necesarios.metrolineal,
            materiales_necesarios.anchovtc,
            materiales_necesarios.AnchoUtil,
            materiales_necesarios.cant_rinde_prov
        FROM PRENDAS
        INNER JOIN materiales_necesarios
            ON PRENDAS.cod_producto = materiales_necesarios.cod_producto
            AND PRENDAS.cod_modelo = materiales_necesarios.cod_modelo
            AND PRENDAS.cod_tela = materiales_necesarios.cod_tela
            AND PRENDAS.cod_talle = materiales_necesarios.cod_talle
            AND PRENDAS.cod_color = materiales_necesarios.cod_color
            AND PRENDAS.letra = materiales_necesarios.letra
        WHERE
            materiales_necesarios.cod_material = '091'
            AND materiales_necesarios.cod_sub_material = '000'
            AND PRENDAS.Cost_no_rec <> 0
            AND materiales_necesarios.color = '001'
        """),

    49: (393,
        'Vaciar TmpPren22 (segunda)',
        """
        DELETE * FROM TmpPren22
        """),

    50: (394,
        'Calcular TmpPren22 (segunda)',
        """
        INSERT INTO TmpPren22 (
            cod_producto,
            cod_modelo,
            cod_tela,
            cod_talle,
            cod_color,
            letra,
            cant
        )
        SELECT
            materiales_necesarios.cod_producto,
            materiales_necesarios.cod_modelo,
            materiales_necesarios.cod_tela,
            materiales_necesarios.cod_talle,
            materiales_necesarios.cod_color,
            materiales_necesarios.letra,
            Sum(materiales_necesarios.cantidad * sub_material.tiemp2215) AS cant
        FROM materiales_necesarios
        INNER JOIN sub_material
            ON materiales_necesarios.color = sub_material.cod_color
            AND materiales_necesarios.Cod_sub_material = sub_material.cod_sub_material
            AND materiales_necesarios.cod_material = sub_material.cod_material
        WHERE
            Sub_material.Tiemp2215 > 0
        GROUP BY
            materiales_necesarios.cod_producto,
            materiales_necesarios.cod_modelo,
            materiales_necesarios.cod_tela,
            materiales_necesarios.cod_talle,
            materiales_necesarios.cod_color,
            materiales_necesarios.letra
        """),

    51: (400,
        'Aplicar TmpPren22 a 022/015 (segunda)',
        """
        UPDATE materiales_necesarios
        INNER JOIN TmpPren22
            ON materiales_necesarios.cod_producto = TmpPren22.cod_producto
            AND materiales_necesarios.cod_modelo = TmpPren22.cod_modelo
            AND materiales_necesarios.cod_tela = TmpPren22.cod_tela
            AND materiales_necesarios.cod_talle = TmpPren22.cod_talle
            AND materiales_necesarios.cod_color = TmpPren22.cod_color
            AND materiales_necesarios.letra = TmpPren22.letra
        SET
            materiales_necesarios.cantidad = TmpPren22.cant
        WHERE
            materiales_necesarios.cod_material = '022'
            AND materiales_necesarios.Cod_sub_material = '015'
        """),

    52: (405,
        'Reiniciar PRENDAS.cost_sin_ind',
        """
        UPDATE PRENDAS
        SET
            cost_sin_ind = 0
        """),

    53: (408,
        'Eliminar materiales 098 provisionales',
        """
        DELETE
        FROM materiales_necesarios
        WHERE
            materiales_necesarios.cod_material = '098'
        """),

    54: (412,
        'Desperdicio por tela',
        """
        UPDATE materiales_necesarios
        INNER JOIN teladesperdi
            ON materiales_necesarios.Cod_sub_material = teladesperdi.cod_tela
        SET
            materiales_necesarios.desperdicio = ((materiales_necesarios.cantidad * teladesperdi.porcentage) / 100),
            materiales_necesarios.cant_rinde_prov = materiales_necesarios.cant_rinde_prov +((materiales_necesarios.cant_rinde_prov * teladesperdi.porcentage) / 100)
        WHERE
            materiales_necesarios.cod_material = '001'
        """),

    55: (420,
        'Desperdicio por producto-modelo-tela',
        """
        UPDATE (materiales_necesarios
        INNER JOIN teladesperdipmt
            ON materiales_necesarios.cod_sub_material = teladesperdipmt.tela
            AND materiales_necesarios.cod_tela = teladesperdipmt.cod_tela
            AND materiales_necesarios.cod_modelo = teladesperdipmt.cod_mod
            AND materiales_necesarios.cod_producto = teladesperdipmt.cod_prod)
        INNER JOIN sub_material
            ON materiales_necesarios.cod_material = sub_material.cod_material
            AND materiales_necesarios.cod_sub_material = sub_material.cod_sub_material
            AND materiales_necesarios.color = sub_material.cod_color
        SET
            materiales_necesarios.desperdicio = ((materiales_necesarios.cantidad * teladesperdipmt.porcentage) / 100),
            materiales_necesarios.cant_rinde_prov = materiales_necesarios.cant_rinde_prov + ((materiales_necesarios.cant_rinde_prov * teladesperdipmt.porcentage) / 100)
        WHERE
            materiales_necesarios.cod_material = '001'
            AND sub_material.insumo = 1
        """),

    56: (425,
        'Vaciar UltimoPrecioMateria',
        """
        DELETE * FROM ultimoPrecioMateria
        """),

    57: (426,
        'Cargar precios 022',
        """
        INSERT INTO UltimoPrecioMateria (
            cod_material,
            cod_sub_material,
            cod_color,
            precio_2,
            cod_proveedor,
            fecha
        )
        SELECT
            MaxContPrecio.cod_material,
            MaxContPrecio.cod_sub_material,
            MaxContPrecio.cod_color,
            precio_prove.precio_2,
            precio_prove.Proveedor,
            precio_prove.fecha
        FROM MaxContPrecio
        INNER JOIN precio_prove
            ON MaxContPrecio.cod_material = precio_prove.cod_material
            AND MaxContPrecio.cod_sub_material = precio_prove.cod_sub_material
            AND MaxContPrecio.cod_color = precio_prove.cod_color
            AND MaxContPrecio.MáxDecontador = precio_prove.contador
        WHERE
            MaxContPrecio.cod_material = '022'
        """),

    58: (430,
        'Actualizar precios 022',
        """
        UPDATE UltimoPrecioMateria
        INNER JOIN materiales_necesarios
            ON UltimoPrecioMateria.cod_color = materiales_necesarios.color
            AND UltimoPrecioMateria.cod_sub_material = materiales_necesarios.Cod_sub_material
            AND UltimoPrecioMateria.cod_material = materiales_necesarios.cod_material
        SET
            materiales_necesarios.ultimo_precio = [UltimoPrecioMateria].[precio_2]
        """),

    59: (436,
        'Vaciar costos parciales',
        """
        DELETE * FROM tmp_costos_prendas
        """),

    60: (438,
        'Calcular costos directos',
        """
        INSERT INTO Tmp_costos_prendas (
            Cod_prod,
            cod_modelo,
            cod_tela,
            cod_talle,
            cod_color,
            letra,
            cost,
            cost_p
        )
        SELECT
            materiales_necesarios.cod_producto,
            materiales_necesarios.cod_modelo,
            materiales_necesarios.cod_tela,
            materiales_necesarios.cod_talle,
            materiales_necesarios.cod_color,
            materiales_necesarios.letra,
            Sum(([cantidad] + [desperdicio]) * [ultimo_precio]) AS cost,
            Sum((IIf(cant_rinde_prov <> 0, [cant_rinde_prov], [cantidad])) * [ultimo_precio]) AS cost_p
        FROM materiales_necesarios
        INNER JOIN PRENDAS
            ON materiales_necesarios.letra = PRENDAS.letra
            AND materiales_necesarios.cod_color = PRENDAS.cod_color
            AND materiales_necesarios.cod_talle = PRENDAS.cod_talle
            AND materiales_necesarios.cod_tela = PRENDAS.cod_tela
            AND materiales_necesarios.cod_modelo = PRENDAS.cod_modelo
            AND materiales_necesarios.cod_producto = PRENDAS.cod_producto
        WHERE
            materiales_necesarios.ultimo_precio <> 0.00001
            AND materiales_necesarios.cod_material <> '098'
        GROUP BY
            materiales_necesarios.cod_producto,
            materiales_necesarios.cod_modelo,
            materiales_necesarios.cod_tela,
            materiales_necesarios.cod_talle,
            materiales_necesarios.cod_color,
            materiales_necesarios.letra
        """),

    61: (446,
        'Aplicar costos directos a PRENDAS',
        """
        UPDATE PRENDAS
        INNER JOIN Tmp_costos_prendas
            ON PRENDAS.letra = Tmp_costos_prendas.letra
            AND PRENDAS.cod_color = Tmp_costos_prendas.cod_color
            AND PRENDAS.cod_talle = Tmp_costos_prendas.cod_talle
            AND PRENDAS.cod_tela = Tmp_costos_prendas.cod_tela
            AND PRENDAS.cod_modelo = Tmp_costos_prendas.cod_modelo
            AND PRENDAS.cod_producto = Tmp_costos_prendas.Cod_prod
        SET
            PRENDAS.cost_sin_ind = [Tmp_costos_prendas].[cost],
            PRENDAS.cost_rinde_prov = [Tmp_costos_prendas].[cost_p] ;
        """),

    64: (559,
        'Vaciar costos parciales final',
        """
        DELETE * FROM tmp_costos_prendas
        """),

    65: (561,
        'Calcular costos finales',
        """
        INSERT INTO Tmp_costos_prendas (
            Cod_prod,
            cod_modelo,
            cod_tela,
            cod_talle,
            cod_color,
            letra,
            cost,
            cost_p
        )
        SELECT
            materiales_necesarios.cod_producto,
            materiales_necesarios.cod_modelo,
            materiales_necesarios.cod_tela,
            materiales_necesarios.cod_talle,
            materiales_necesarios.cod_color,
            materiales_necesarios.letra,
            Sum(([cantidad] + [desperdicio]) * [ultimo_precio]) AS cost,
            Sum(IIf([cant_rinde_prov] > 0, [cant_rinde_prov] * [ultimo_precio],([cantidad] + [desperdicio]) * [ultimo_precio])) AS cost_p
        FROM materiales_necesarios
        INNER JOIN PRENDAS
            ON materiales_necesarios.letra = PRENDAS.letra
            AND materiales_necesarios.cod_color = PRENDAS.cod_color
            AND materiales_necesarios.cod_talle = PRENDAS.cod_talle
            AND materiales_necesarios.cod_tela = PRENDAS.cod_tela
            AND materiales_necesarios.cod_modelo = PRENDAS.cod_modelo
            AND materiales_necesarios.cod_producto = PRENDAS.cod_producto
        WHERE
            materiales_necesarios.ultimo_precio <> 0.00001
        GROUP BY
            materiales_necesarios.cod_producto,
            materiales_necesarios.cod_modelo,
            materiales_necesarios.cod_tela,
            materiales_necesarios.cod_talle,
            materiales_necesarios.cod_color,
            materiales_necesarios.letra
        """),

    66: (568,
        'Aplicar costos finales a PRENDAS',
        """
        UPDATE PRENDAS
        INNER JOIN Tmp_costos_prendas
            ON PRENDAS.letra = Tmp_costos_prendas.letra
            AND PRENDAS.cod_color = Tmp_costos_prendas.cod_color
            AND PRENDAS.cod_talle = Tmp_costos_prendas.cod_talle
            AND PRENDAS.cod_tela = Tmp_costos_prendas.cod_tela
            AND PRENDAS.cod_modelo = Tmp_costos_prendas.cod_modelo
            AND PRENDAS.cod_producto = Tmp_costos_prendas.Cod_prod
        SET
            PRENDAS.costos = [Tmp_costos_prendas].[cost],
            PRENDAS.cost_rinde_prov = [Tmp_costos_prendas].[cost_P] ;
        """),

    67: (572,
        'Vaciar Tmp_costos_prendas final',
        """
        DELETE * FROM tmp_costos_prendas
        """),

    68: (574,
        'Limpiar indirectos ficticios 098',
        """
        DELETE * FROM materiales_necesarios
        WHERE
            materiales_necesarios.cod_producto = '000'
            AND materiales_necesarios.cod_modelo = '00'
            AND materiales_necesarios.cod_tela = '00'
            AND materiales_necesarios.cod_talle = '00'
            AND materiales_necesarios.cod_material = '098'
            AND (materiales_necesarios.cod_color = '64' OR materiales_necesarios.cod_color = '65')
        """),

    69: (578,
        'Borrar 098 en prendas sin indirectos',
        """
        DELETE materiales_necesarios.*
        FROM materiales_necesarios
        INNER JOIN PRENDAS
            ON materiales_necesarios.letra = PRENDAS.letra
            AND materiales_necesarios.cod_color = PRENDAS.cod_color
            AND materiales_necesarios.cod_talle = PRENDAS.cod_talle
            AND materiales_necesarios.cod_tela = PRENDAS.cod_tela
            AND materiales_necesarios.cod_modelo = PRENDAS.cod_modelo
            AND materiales_necesarios.cod_producto = PRENDAS.cod_producto
        WHERE
            materiales_necesarios.cod_material = '098'
            AND PRENDAS.sin_cos_ind = TRUE
        """),

    70: (584,
        'Limpiar 022 ficticios',
        """
        DELETE materiales_necesarios.*
        FROM materiales_necesarios
        WHERE
            materiales_necesarios.cod_material = '022'
            AND materiales_necesarios.cod_modelo = '99'
            AND materiales_necesarios.cod_tela = '99'
            AND materiales_necesarios.cod_talle = '99'
            AND materiales_necesarios.cod_color = '99'
        """)
}

ETAPAS = {'01 Preparacion de materiales y tiempos': [1,
                                                     2,
                                                     3,
                                                     4,
                                                     5,
                                                     6,
                                                     7,
                                                     8,
                                                     9,
                                                     10,
                                                     11,
                                                     12,
                                                     13,
                                                     14,
                                                     15,
                                                     16,
                                                     17,
                                                     18,
                                                     19,
                                                     20,
                                                     21,
                                                     22,
                                                     23],
 '02 Rutas y materiales derivados': [24,
                                     25,
                                     26,
                                     27,
                                     28,
                                     29,
                                     30,
                                     31,
                                     32,
                                     33,
                                     34,
                                     35,
                                     36,
                                     37,
                                     38,
                                     39,
                                     40,
                                     41,
                                     42,
                                     43,
                                     44,
                                     45,
                                     46,
                                     47,
                                     48,
                                     49,
                                     50,
                                     51],
 '03 Desperdicios y precios': [52, 
                               53, 
                               54, 
                               55, 
                               56, 
                               57, 
                               58],
 '04 Costos directos': [59, 
                        60, 
                        61],
 '05 Costos indirectos por prenda': ['BUCLE'],
 '06 Costos finales y limpieza': [64, 
                                  65, 
                                  66, 
                                  67, 
                                  68, 
                                  69, 
                                  70]
}


def directorio_logs():
    directorio = (Path(sys.executable).resolve().parent if getattr(sys, 'frozen', False)
                  else Path(__file__).resolve().parent)
    # Mismo esquema PyInstaller --onedir del Panel_Actualizaciones:
    # distribucion/Recalculo_Boton4/Recalculo_Boton4.exe -> distribucion/logs.

    if getattr(sys, 'frozen', False) and directorio.name == Path(sys.executable).stem:
        directorio = directorio.parent

    carpeta = directorio / 'logs'
    carpeta.mkdir(parents=True, exist_ok=True)

    return carpeta


def configurar_log():
    carpeta = directorio_logs()
    archivo = carpeta / 'Recalculo_Boton4.log'
    logger = logging.getLogger()
    logger.setLevel(logging.INFO)

    for anterior in list(logger.handlers):
        logger.removeHandler(anterior)
        anterior.close()
    # stdout es capturado por el panel con UTF-8, independientemente de la pagina de Windows.

    if hasattr(sys.stdout, 'reconfigure'):
        sys.stdout.reconfigure(encoding='utf-8', errors='backslashreplace')
    formato = logging.Formatter('%(asctime)s | %(levelname)s | %(message)s',
                                datefmt='%d/%m/%Y %H:%M:%S')

    for handler in (logging.FileHandler(str(archivo), encoding='utf-8'),
                    logging.StreamHandler(sys.stdout)):
        handler.setFormatter(formato)
        logger.addHandler(handler)

    return carpeta


def validar_base(ruta):
    # Comprobar forma de ruta original ANTES de resolve: Path.resolve puede
    # cambiar representaciones de rutas UNC en ciertas instalaciones.
    texto = str(ruta)

    if texto.startswith('\\\\'):
        raise ValueError('Solo se admite una copia local; no ejecutar sobre recursos de red.')
    ruta = ruta.resolve()
    texto = str(ruta).lower()

    if not ruta.is_file() or ruta.suffix.lower() != '.mdb' or 'gesina' not in ruta.stem.lower():
        raise ValueError('Indicar una COPIA local existente de gesinaN (*.mdb).')

    if ruta.stat().st_size / 1024 > MAX_KIB:
        raise ValueError('La base excede el limite MDB de Visual Basic (aprox. 2GB).')

    if struct.calcsize('P') * 8 != 32:
        raise RuntimeError('Este proceso necesita Python de 32 bits (.venv_38_32).')

    if ruta.with_suffix('.ldb').exists() or ruta.with_suffix('.laccdb').exists():
        raise RuntimeError('La MDB tiene archivo de bloqueo; cerrar Access antes de continuar.')

    return ruta


def iniciar_dao():
    try:
        import win32com.client
    except ImportError as exc:
        raise RuntimeError('Falta pywin32: python -m pip install pywin32==306') from exc

    errores = []

    for progid in ('DAO.DBEngine.36', 'DAO.DBEngine.120'):

        try:
            motor = win32com.client.Dispatch(progid)
            logging.info('MOTOR | %s | exclusivamente DAO, sin ODBC', progid)
            return motor
        except Exception as exc:
            errores.append('{}: {}'.format(progid, exc))

    raise RuntimeError('No se pudo abrir DAO de 32 bits: {}'.format(' | '.join(errores)))


def esc(valor):
    """Literal Access de texto. Conserva ceros a la izquierda de las claves."""

    if valor is None:
        raise ValueError('Clave NULL: Visual Basic tambien depende de que sea no nula.')
    return "'{}'".format(str(valor).replace("'", "''"))


def literal_numero(valor):
    """Formato numerico SQL independiente del separador decimal de Windows."""

    if valor is None:
        raise ValueError('Valor numerico NULL no admitido.')
    return format(Decimal(str(valor)), 'f')


def escalar(db, sql):
    rs = db.OpenRecordset(sql)

    try:

        if rs.EOF:
            return None

        return rs.Fields(0).Value
    finally:
        rs.Close()


def verificar_lectura(motor, archivo):

    if not archivo.is_file() or archivo.stat().st_size == 0:
        raise RuntimeError('La MDB de trabajo no existe o esta vacia.')
    db = motor.OpenDatabase(str(archivo), False, True)

    try:

        for tabla, campo in (('PRENDAS', 'costos'),
                             ('materiales_necesarios', 'cantidad'),
                             ('Ruta_Tarea', 'tiempo'),
                             ('VerificacionRecalculo', 'Tipo')):
            rs = db.OpenRecordset('SELECT TOP 1 [{}] FROM [{}]'.format(campo, tabla))
            rs.Close()

    finally:
        db.Close()


# CONTROL INICIAL MDB (Jet: limite fisico aprox. 2.147 GB / 2147.48 MB).
# El umbral de 1800 MB decimales (1.800 GB) se aplica SOLO antes de iniciar.
# Durante las consultas se registra el tamaño pico sin detener el Boton 4.
# Jet puede fallar si alcanza su limite fisico, aunque este control no interrumpa.
# Mantener la escala binaria en los calculos internos para no alterar limites.
BYTES_MIB = 1024 * 1024
BYTES_MB = 1000 * 1000       # Presentacion decimal en logs: MB
BYTES_GB = 1000 * 1000 * 1000  # Presentacion decimal en logs: GB
LIMITE_JET_BYTES = 2048 * BYTES_MIB
LIMITE_PREVENTIVO_BYTES = 1_800_000_000  # 1800 MB decimales = 1.800 GB

VIGILANTE_ACTIVO = None

class VigilanteMDB:
    """Mide tamaño pico real de la copia MDB sin interrumpir el recálculo.

    El umbral de entrada se valida antes de iniciar; durante la ejecucion
    solo se registran tamaños y avisos. Nunca se escribe la MDB original.
    """
    def __init__(self, ruta, limite_mib=LIMITE_PREVENTIVO_BYTES / BYTES_MIB, intervalo=0.15):
        self.ruta = Path(ruta)
        self.umbral = int(limite_mib * BYTES_MIB)
        self.intervalo = intervalo
        self.pico = 0
        self.pico_hora = None
        self.pico_etapa = 0
        self.etapa_actual = None
        self.alerta = False
        self.aviso_emitido = False
        self._stop = threading.Event()
        self._hilo = None

    def iniciar(self):
        self.muestrear()
        self.comprobar('antes de abrir MDB')
        self._hilo = threading.Thread(target=self._vigilar, name='MDB-vigilante')
        self._hilo.daemon = True
        self._hilo.start()

    def _vigilar(self):
        while not self._stop.wait(self.intervalo):
            self.muestrear()

    def muestrear(self):
        try:
            actual = self.ruta.stat().st_size
        except OSError:
            return
        if actual > self.pico:
            self.pico = actual
            self.pico_hora = time.strftime('%H:%M:%S')
        if self.etapa_actual is not None and actual > self.pico_etapa:
            self.pico_etapa = actual
        if actual >= self.umbral:
            self.alerta = True

    def iniciar_etapa(self, numero):
        self.etapa_actual = numero
        self.pico_etapa = 0
        self.muestrear()

    def comprobar(self, contexto):
        self.muestrear()
        if self.alerta and not self.aviso_emitido:
            logging.warning('AVISO TAMANO MDB: %s | pico %.2f MB >= umbral inicial %.2f MB | '
                            'se continua el Boton 4 sin detenerse por este umbral',
                            contexto, self.pico/BYTES_MB, self.umbral/BYTES_MB)
            self.aviso_emitido = True

    def detener(self):
        self._stop.set()
        if self._hilo is not None:
            self._hilo.join(timeout=2)
        self.muestrear()
        logging.info('TAMANO MAXIMO OBSERVADO | %.2f MB | %.3f GB | hora=%s '
                     '| margen respecto al limite Jet=%.2f MB | umbral_inicial=%.2f MB | superado=%s',
                     self.pico/BYTES_MB, self.pico/BYTES_GB, self.pico_hora,
                     (LIMITE_JET_BYTES-self.pico)/BYTES_MB, self.umbral/BYTES_MB, self.alerta)


# OPTIMIZACIONES EXPERIMENTALES SIN INDICES NI TABLAS ADICIONALES.
# Cada alternativa es optativa. La linea SQL original se conserva en PASOS_SQL.
# En modo SIN optimizaciones, el comportamiento es identico al script validado.

def _filtro_distintos(a, b):
    """Desigualdad incluyendo NULL, compatible con SQL de Jet/Access.

    No usar solo a<>b: Access devuelve Null si uno es Null.
    """
    return ('''
            (({a} <> {b}) OR 
            ({a} IS NULL AND {b} IS NOT NULL) OR 
            ({a} IS NOT NULL AND {b} IS NULL))
            ''').format(a=a, b=b)


def _sql_optimizada(numero, original, opciones):
    """Genera SQL alternativa para el ensayo; no crea tablas ni indices."""
    if numero == 58 and 'precios' in opciones:
        # Evitar reescribir precios identicos sin cambiar la semantica NULL.
        return original.strip().rstrip(';') + ' WHERE ' + _filtro_distintos(
            '[materiales_necesarios].[ultimo_precio]',
            '[UltimoPrecioMateria].[precio_2]') + ';', 'PRECIO SOLO CAMBIADO'

    if numero in (61, 66) and 'costos' in opciones:
        destino = ('cost_sin_ind', 'cost_rinde_prov') if numero == 61 else ('costos','cost_rinde_prov')
        origen = ('cost','cost_p')
        condicion = ' OR '.join(_filtro_distintos('[PRENDAS].[{}]'.format(d),
                                                   '[Tmp_costos_prendas].[{}]'.format(o))
                                for d,o in zip(destino,origen))
        return original.strip().rstrip(';') + ' WHERE ' + condicion + ';', 'COSTOS SOLO CAMBIADOS'

    if numero == 54 and 'desperdicio' in opciones:
        # Si porcentaje=0 y desperdicio=0, la expresion calculada es
        # desperdicio=0 y cant_rinde_prov+(cant_rinde_prov*0)/100=valor anterior.
        # No omitir filas si uno de esos valores es NULL.
        return original.strip().rstrip(';') + (
            ' AND (teladesperdi.porcentage <> 0 '
            'OR teladesperdi.porcentage IS NULL '
            'OR materiales_necesarios.desperdicio <> 0 '
            'OR materiales_necesarios.desperdicio IS NULL '
            'OR materiales_necesarios.cantidad IS NULL);'), 'OMITIR DESPERDICIO SIN CAMBIO'

    if numero in (5, 13) and 'tiempos' in opciones:
        # Filtra previamente los submateriales que aportan tiempos.
        # SELECT sobre sub_material (SIN tabla nueva, SIN indice nuevo).
        return _join_submaterial_filtrado(
            original,
            """
            SELECT 
                [cod_material],
                [cod_sub_material],
                [cod_color],
                [Tiemp2206],
                [Tiemp2226] 
                FROM [sub_material] 
            WHERE 
                ([Tiemp2206] <> 0 OR [Tiemp2226] <> 0) AND 
                [cod_material] <> '092'
            """), 'SUBMATERIAL PREFILTRADO TIEMPOS A/B'

    if numero == 26 and 'collareta' in opciones:
        return _join_submaterial_filtrado(
            original,
            """
            SELECT 
                [cod_material],
                [cod_sub_material],
                [cod_color],
                [insumo],
                [ancho],
                [rinde] 
            FROM [sub_material] 
            WHERE 
                [insumo]=0 AND 
                [cod_material]='001'
            """), 'SUBMATERIAL PREFILTRADO COLLARETA A/B'

    if numero == 10 and 'estampados' in opciones:
        # El WHERE PRENDAS.planchado=True elimina todas las filas que
        # producen NULL por los OUTER JOIN. Relacionalmente equivalen a INNER.
        # Puede cambiar Last(precio) si sub_material tuviera varios precios
        # para una misma clave: comparar ANTES de adoptar.
        return _sql_10_inner(), 'OUTER JOIN => INNER JOIN (A/B)'

    return original, None


def _join_submaterial_filtrado(original, subconsulta):
    """Un cambio aislado de plan de acceso: tabla derivada sin materializar.

    Jet puede aplicar los filtros por su cuenta en la SQL original. No
    suponer ganancia: comparar tiempo, afectados y valores contra referencia.
    """
    from_original = re.compile(r'\bINNER\s+JOIN\s+sub_material\s+ON\b', re.I)

    if not from_original.search(original):
        raise RuntimeError('No se encontro JOIN esperado con sub_material.')

    sql = re.sub(r'\bsub_material\.', 'SMF.', original, flags=re.I)
    sql, cuantas = from_original.subn('INNER JOIN (' + subconsulta + ') AS SMF ON', sql)

    if cuantas != 1:
        raise RuntimeError('Cambio de JOIN ambiguo: {} ocurrencias'.format(cuantas))

    return sql


def _sql_10_inner():
    clave = ('cod_producto','cod_modelo','cod_tela','cod_talle','cod_color','letra')
    mkey = ', '.join('M.[{}]'.format(x) for x in clave)
    join_mp = ' AND '.join('M.[{0}]=P.[{0}]'.format(x) for x in clave)
    join_cs = ' AND '.join('C.[{}]=S.[{}]'.format(c,s) for c,s in (
        ('cod_color','cod_color'),('cod_sub','cod_sub_material'),('cod_mat','cod_material')))

    return (
        """
        INSERT INTO [materiales_necesarios] 
            ([cod_producto],
            [cod_modelo],
            [cod_tela],
            [cod_talle],
            [cod_color],
            [letra],
            [cod_material],
            [Cod_sub_material],
            [color],[cantidad],
            [ultimo_precio],
            [cod_usuario],
            [fecha_carga]) 
        SELECT 
            {},
            C.[cod_mat],
            C.[cod_sub],
            C.[cod_color],
            C.[cantidad],
            Last(S.[precio]),
            0,
            Now() 
        FROM (((
                    [materiales_necesarios] AS M 
                    INNER JOIN [PRENDAS] AS P ON {}) 
                INNER JOIN [colorestampasequipos] AS C ON M.[cod_color]=C.[color_prenda]) 
            INNER JOIN [sub_material] AS S ON {}) 
        WHERE P.[planchado] = True 
        GROUP BY 
            {},
            C.[cod_mat],
            C.[cod_sub],
            C.[cod_color],
            C.[cantidad]
        """
    ).format(mkey,join_mp,join_cs,mkey)


def ejecutar_sql(db, num, tiempos, opciones=None):
    if VIGILANTE_ACTIVO is not None:
        VIGILANTE_ACTIVO.comprobar('antes SQL {}'.format(num))
 
    linea, etiqueta, original = PASOS_SQL[num]
    sql, descripcion_opt = _sql_optimizada(num, original, opciones or set())
    inicio = time.perf_counter()
 
    if descripcion_opt:
        logging.info('OPTIMIZACION SQL %02d | %s', num, descripcion_opt)
 
    logging.info('    INICIO | SQL %02d - %s', num, etiqueta)
 
    try:
        db.Execute(sql, DB_FAIL_ON_ERROR)
        afectados = int(db.RecordsAffected)
        duracion = time.perf_counter() - inicio
        logging.info('    FIN | SQL %02d - %s | %.2f s', num, etiqueta, duracion)
        tiempos.append((num, linea, etiqueta, round(duracion, 3), 1, afectados, 'OK' + (' OPT: '+descripcion_opt if descripcion_opt else '')))
 
        if VIGILANTE_ACTIVO is not None:
            VIGILANTE_ACTIVO.comprobar('despues SQL {}'.format(num))
 
    except Exception:
        duracion = time.perf_counter() - inicio
        tiempos.append((num, linea, etiqueta, round(duracion, 3), 1, '', 'ERROR'))
        logging.exception('ERROR SQL %02d | VB linea %s | %s | %.2f s',
                          num, linea, etiqueta, duracion)
        raise


def redondear_vba(valor):
    if valor is None:
        raise ValueError('Round VBA recibio NULL; no es seguro asumir cero.')
    # VBA Round() utiliza redondeo bancario (empate al par).
 
    return Decimal(str(valor)).quantize(Decimal('0.001'), rounding=ROUND_HALF_EVEN)


def filtros_clave(clave):
    columnas = ('cod_producto', 'cod_modelo', 'cod_tela',
                'cod_talle', 'cod_color', 'letra')
    return ' AND '.join('[{}]={}'.format(c, esc(v)) for c, v in zip(columnas, clave))


def cargar_indicadores(db, filtro):
    """Lee el RegInd DAO en el orden que ofrezca el motor, como en VB."""
    sql = ("""
           SELECT 
            [cod_material], 
            [color] 
           FROM [materiales_necesarios] 
           WHERE 
            {} AND 
            (([cod_material]='022' AND [cod_sub_material]='001') OR
                ([cod_material]='091' AND [cod_sub_material]='000')
            )
           """.format(filtro))
    
    rs = db.OpenRecordset(sql)
    
    try:
  
        if rs.EOF:
            return []
  
        rs.MoveLast()
        count = int(rs.RecordCount)
        rs.MoveFirst()
        resultado = []
  
        for _ in range(count):
            resultado.append((rs.Fields('cod_material').Value, rs.Fields('color').Value))
            rs.MoveNext()
  
        return resultado
    finally:
        rs.Close()


def calcular_indirectos(db, cada, tiempos):
    """Conserva condiciones, porcentajes y estado acumulado CostInd/porc del VB.

    DAO original ejecuta consultas SELECT por prenda sin importar toda
    materiales_necesarios a memoria. No se aplica una transaccion gigante.
    """
    inicio = time.perf_counter()
    num_prendas = num_insert = num_update = anomalas = 0
    codigo, porcentaje = '', Decimal('0')
    # Modo original siempre emplea SQL INSERT como el VB.
    logging.info('ESCRITURA INDIRECTOS | SQL INSERT (modo original)')

    rs_prendas = None
  
    try:
        rs_prendas = db.OpenRecordset(
            'SELECT [cod_producto],[cod_modelo],[cod_tela],[cod_talle],'
            '[cod_color],[letra],[cost_sin_ind],[cost_rinde_prov] '
            'FROM [PRENDAS] WHERE [cost_sin_ind]>0')
  
        if not rs_prendas.EOF:
            rs_prendas.MoveFirst()
  
        while not rs_prendas.EOF:
            clave = tuple(rs_prendas.Fields(i).Value for i in range(6))
  
            if any(x is None for x in clave):
                raise RuntimeError('PRENDAS tiene clave NULL: {}'.format(clave))
            directos = rs_prendas.Fields(6).Value
            rendimientos = rs_prendas.Fields(7).Value
            filtro = filtros_clave(clave)
            indicadores = cargar_indicadores(db, filtro)
  
            if len(indicadores) >= 2:
                hubo_091 = False
  
                for material, color in indicadores:
  
                    if material in ('091', '092'):
                        hubo_091 = True
  
                        if color == '000':
                            codigo, porcentaje = '004', Decimal('33')
                        else:
                            codigo, porcentaje = '005', Decimal('20')
  
                if not hubo_091:
                    anomalas += 1
  
            elif len(indicadores) == 1:
                material, color = indicadores[0]
  
                if material == '022':
                    codigo, porcentaje = '001', Decimal('43')
                elif color == '001':
                    codigo, porcentaje = '002', Decimal('13.5')
                else:
                    codigo, porcentaje = '003', Decimal('27')
  
            else:
                codigo, porcentaje = '001', Decimal('43')

            cantidad = redondear_vba(float(directos) * float(porcentaje) / 100.0)
            rs_existe = db.OpenRecordset(
                """
                SELECT TOP 1 [cod_material] 
                FROM [materiales_necesarios] 
                WHERE {} AND [cod_material]='098'
                """.format(filtro))
  
            try:
                existe = not rs_existe.EOF
            finally:
                rs_existe.Close()
  
            if existe:
                db.Execute("""
                           UPDATE [materiales_necesarios] 
                           SET [cantidad]={} 
                           WHERE {}  AND [cod_material]='098'
                           """.format(literal_numero(cantidad), filtro),
                           DB_FAIL_ON_ERROR)
                num_update += 1
            else:
                if rendimientos is None:
                    raise RuntimeError('PRENDAS.cost_rinde_prov NULL; el VB no dispone de valor.')
                rendimiento = redondear_vba(float(rendimientos) * (float(porcentaje) / 100.0))
                campos = ("""
                          [cod_producto],
                          [cod_modelo],
                          [cod_tela],
                          [cod_talle],
                          [cod_color],
                          [letra],
                          [cod_material],
                          [cod_sub_material],
                          [color],
                          [cantidad],
                          [ultimo_precio],
                          [cod_usuario],
                          [fecha_carga],
                          [total_muestra],
                          [total_cargado],
                          [completo],
                          [observaciones],
                          [desperdicio],
                          [m2],
                          [cantmoldes],
                          [metrolineal],
                          [cant_rinde_prov]
                          """)
                
                valores = (','.join(esc(x) for x in clave) +
                           ",'098',{},'000',{},1,0,Now(),0,0,0,' ',0,0,0,0,{}".format(
                               esc(codigo), literal_numero(cantidad),
                               literal_numero(rendimiento)))
                
                db.Execute('INSERT INTO [materiales_necesarios] ({}) VALUES ({})'.format(
                           campos, valores), DB_FAIL_ON_ERROR)
                
                num_insert += 1
            
            num_prendas += 1
            
            if num_prendas % cada == 0:
                logging.info('PROGRESO INDIRECTOS | prendas=%d | INSERT=%d | UPDATE=%d | %.1f s',
                             num_prendas, num_insert, num_update, time.perf_counter()-inicio)
    
            rs_prendas.MoveNext()
    
        total_s = time.perf_counter() - inicio
        logging.info('COSTOS INDIRECTOS | %.2f s | prendas=%d | INSERT=%d | UPDATE=%d | anomalas=%d',
                     total_s, num_prendas, num_insert, num_update, anomalas)
   
        if anomalas:
            logging.warning('RegInd con varios registros sin material 091/092 en %d prendas. '
                            'Conservado estado anterior de CostInd/porc como en VB.', anomalas)
   
        tiempos.append(('BUCLE', 452, 'Bucle indirectos DAO', round(total_s, 3),
                        num_prendas, num_insert+num_update, 'OK'))
   
    except Exception:
        tiempos.append(('BUCLE', 452, 'Bucle indirectos DAO',
                        round(time.perf_counter()-inicio, 3), num_prendas,
                        num_insert+num_update, 'ERROR'))
        logging.exception('ERROR | bucle indirectos DAO | prendas procesadas=%d', num_prendas)
        raise
    finally:
        rs_prendas.Close()


def clave_cache(clave):
    """Equivalencia de claves Access (texto no sensible a mayusculas).

    No altera las claves utilizadas en los INSERT/UPDATE originales.
    """
    return tuple(str(v).rstrip().casefold() if isinstance(v, str) else v
                 for v in clave)


def precargar_indicadores(db):
    """Lee una vez los materiales que clasifican los indirectos.

    En el VB original, RegInd consulta exclusivamente 022/001 y 091/000.
    Conservamos todos los registros, incluso duplicados, porque RecordCount
    decide ramas de negocio. No se agrega ORDER BY.
    """
    import collections
    inicio = time.perf_counter()
    cache = collections.defaultdict(list)
    sql = (
        'SELECT [cod_producto],[cod_modelo],[cod_tela],[cod_talle],'
        '[cod_color],[letra],[cod_material],[color] '
        'FROM [materiales_necesarios] '
        "WHERE (([cod_material]='022' AND [cod_sub_material]='001') "
        "OR ([cod_material]='091' AND [cod_sub_material]='000'))"
    )
    rs = db.OpenRecordset(sql)
    cantidad = 0
  
    try:
  
        while not rs.EOF:
            clave = tuple(rs.Fields(i).Value for i in range(6))
  
            if not any(x is None for x in clave):
                k = clave_cache(clave)
                cache[k].append((rs.Fields(6).Value, rs.Fields(7).Value))
  
            cantidad += 1
            rs.MoveNext()
 
    finally:
        rs.Close()
 
    logging.info('PRECARGA CLASIFICADORES | filas=%d | claves=%d | %.2f s',
                 cantidad, len(cache), time.perf_counter()-inicio)
    return cache


def calcular_indirectos_rapido(db, cada, tiempos, escritura):
    """Optimiza solamente las consultas repetidas del ciclo de indirectos.

    Mantiene: recorrido original de PRENDAS, clasificacion original, redondeo,
    campos insertados, operaciones INSERT/UPDATE y estado acumulado del VB.

    Seguridad: si quedan 098 antes del bucle, abandona la precarga y ejecuta
    el algoritmo original; si hay multiples 091 de colores diferentes para
    una clave, consulta RegInd como en el original para preservar su orden.
    """
    inicio = time.perf_counter()
    existentes = escalar(db,
        "SELECT Count(*) FROM [materiales_necesarios] WHERE [cod_material]='098'")
 
    if existentes:
        logging.warning('PRECARGA DESACTIVADA | %s materiales 098 preexistentes; '
                        'ejecutando bucle original', existentes)
        return calcular_indirectos(db, cada, tiempos)

    clasificaciones = precargar_indicadores(db)
    num_prendas = num_insert = num_update = anomalas = ambiguas = 0
    codigo, porcentaje = '', Decimal('0')
    vistos = set()
    campos = ("""
              [cod_producto],
              [cod_modelo],
              [cod_tela],
              [cod_talle],
              [cod_color],
              [letra],
              [cod_material],
              [cod_sub_material],
              [color],
              [cantidad],
              [ultimo_precio],
              [cod_usuario],
              [fecha_carga],
              [total_muestra],
              [total_cargado],
              [completo],
              [observaciones],
              [desperdicio],
              [m2],
              [cantmoldes],
              [metrolineal],
              [cant_rinde_prov]
              """)

    rs_escritura = None

    if escritura == 'dynaset':
        # Vista vacia y actualizable: no lee 1.7 millones de materiales.
        # DAO dbOpenDynaset=2; requiere validar la equivalencia antes de aplicar.
        rs_escritura = db.OpenRecordset(
            'SELECT * FROM [materiales_necesarios] WHERE 1=0', 2)

        if not rs_escritura.Updatable:
            rs_escritura.Close()
            raise RuntimeError('El dynaset de materiales_necesarios no es editable.')

        logging.info('ESCRITURA INDIRECTOS | DAO Dynaset AddNew/Update experimental')

    else:
        logging.info('ESCRITURA INDIRECTOS | SQL INSERT como en version validada')

    rs_prendas = None

    try:
        rs_prendas = db.OpenRecordset(
            'SELECT [cod_producto],[cod_modelo],[cod_tela],[cod_talle],'
            '[cod_color],[letra],[cost_sin_ind],[cost_rinde_prov] '
            'FROM [PRENDAS] WHERE [cost_sin_ind]>0')

        if not rs_prendas.EOF:
            rs_prendas.MoveFirst()

        while not rs_prendas.EOF:
            clave = tuple(rs_prendas.Fields(i).Value for i in range(6))

            if any(x is None for x in clave):
                raise RuntimeError('PRENDAS tiene clave NULL: {}'.format(clave))

            directos = rs_prendas.Fields(6).Value
            rendimientos = rs_prendas.Fields(7).Value
            key = clave_cache(clave)
            indicadores = clasificaciones.get(key, ())

            if len(indicadores) >= 2:
                # Cuando 091 tiene diferentes colores, el ultimo 091 recorrido
                # en DAO es determinante. Usamos el SELECT original por clave.
                colores_091 = {color for mat, color in indicadores if mat in ('091', '092')}

                if len(colores_091) > 1:
                    indicadores = cargar_indicadores(db, filtros_clave(clave))
                    ambiguas += 1

                hubo_091 = False

                for material, color in indicadores:

                    if material in ('091', '092'):
                        hubo_091 = True

                        if color == '000':
                            codigo, porcentaje = '004', Decimal('33')
                        else:
                            codigo, porcentaje = '005', Decimal('20')

                if not hubo_091:
                    anomalas += 1

            elif len(indicadores) == 1:
                material, color = indicadores[0]

                if material == '022':
                    codigo, porcentaje = '001', Decimal('43')
                elif color == '001':
                    codigo, porcentaje = '002', Decimal('13.5')
                else:
                    codigo, porcentaje = '003', Decimal('27')

            else:
                codigo, porcentaje = '001', Decimal('43')

            cantidad = redondear_vba(float(directos) * float(porcentaje) / 100.0)

            if key in vistos:
                # Igual que en el original para claves repetidas.
                filtro = filtros_clave(clave)
                db.Execute("""
                           UPDATE [materiales_necesarios] 
                           SET [cantidad]={} 
                           WHERE {} AND [cod_material]='098'
                           """.format(literal_numero(cantidad), filtro), 
                           DB_FAIL_ON_ERROR)
                num_update += 1
            else:

                if rendimientos is None:
                    raise RuntimeError('PRENDAS.cost_rinde_prov NULL; el VB no dispone de valor.')

                rendimiento = redondear_vba(float(rendimientos) * (float(porcentaje) / 100.0))
                valores = (','.join(esc(x) for x in clave) +
                           ",'098',{},'000',{},1,0,Now(),0,0,0,' ',0,0,0,0,{}".format(
                               esc(codigo), literal_numero(cantidad),
                               literal_numero(rendimiento)))
 
                if rs_escritura is None:
                    db.Execute('INSERT INTO [materiales_necesarios] ({}) VALUES ({})'.format(
                               campos, valores), DB_FAIL_ON_ERROR)
                else:
                    rs_escritura.AddNew()
 
                    for campo, dato in zip(
                        ('cod_producto','cod_modelo','cod_tela','cod_talle','cod_color','letra'), clave):
                        rs_escritura.Fields(campo).Value = dato
 
                    for campo, dato in (
                        ('cod_material', '098'), 
                        ('cod_sub_material', codigo),
                        ('color', '000'), 
                        ('cantidad', float(cantidad)),
                        ('ultimo_precio', 1), 
                        ('cod_usuario', 0),
                        ('fecha_carga', datetime.now()), 
                        ('total_muestra', 0),
                        ('total_cargado', 0), 
                        ('completo', False),
                        ('observaciones', ' '), 
                        ('desperdicio', 0), 
                        ('m2', 0),
                        ('cantmoldes', 0), 
                        ('metrolineal', 0),
                        ('cant_rinde_prov', float(rendimiento))):
                        rs_escritura.Fields(campo).Value = dato
 
                    rs_escritura.Update()
 
                vistos.add(key)
                num_insert += 1
 
            num_prendas += 1
 
            if num_prendas % cada == 0:
                logging.info('PROGRESO INDIRECTOS RAPIDO | prendas=%d | INSERT=%d | UPDATE=%d | %.1f s',
                             num_prendas, num_insert, num_update, time.perf_counter()-inicio)
            rs_prendas.MoveNext()

        total_s = time.perf_counter()-inicio
        logging.info('COSTOS INDIRECTOS RAPIDO | %.2f s | prendas=%d | INSERT=%d | UPDATE=%d | '
                     'anomalas=%d | claves ambiguas=%d | clasificadores=%d',
                     total_s, num_prendas, num_insert, num_update, anomalas, ambiguas,
                     len(clasificaciones))
        tiempos.append(('BUCLE', 452, 'Bucle indirectos DAO precarga', round(total_s, 3),
                        num_prendas, num_insert + num_update, 'OK'))
    except Exception:
        tiempos.append(('BUCLE', 452, 'Bucle indirectos DAO precarga',
                        round(time.perf_counter()-inicio, 3), num_prendas,
                        num_insert+num_update, 'ERROR'))
        logging.exception('ERROR | indirectos precarga | prendas procesadas=%d', num_prendas)
        raise
    finally:
        if rs_prendas is not None:
            rs_prendas.Close()
        if rs_escritura is not None:
            rs_escritura.Close()


def calcular_indirectos_masivo(db, cada, tiempos):
    """Ensayo SQL por conjuntos, sin COM AddNew por registro.

    Se usan exactamente los dos materiales clasificadores del VB. Cuando
    existen 091 con colores contradictorios, esas prendas se resuelven con
    el SELECT original por clave para preservar su orden de lectura.

    Requiere checkpoint con etapas 1-4 completadas. Los temporales se crean
    en la COPIA de prueba y se eliminan al terminar la etapa 5.
    """
    inicio = time.perf_counter()
    nombre = '_TMP_B4_IND_CLAS_' + uuid.uuid4().hex[:8]
    indice = '_idx_b4_ind_' + uuid.uuid4().hex[:8]
    claves = ('cod_producto','cod_modelo','cod_tela','cod_talle','cod_color','letra')
    cuenta = 0
 
    try:
 
        if escalar(db, "SELECT Count(*) FROM [materiales_necesarios] WHERE [cod_material]='098'"):
            raise RuntimeError('Se encontraron materiales 098 previos: no es seguro INSERT masivo.')
        # El VB actualiza en lugar de insertar si la clave de PRENDAS se repite.
        # No se puede usar INSERT masivo sin comprobar esta precondicion.
        agrup = ','.join('[' + c + ']' for c in claves)
        rs_dup = db.OpenRecordset(
            'SELECT TOP 1 [cod_producto] FROM [PRENDAS] WHERE [cost_sin_ind]>0 '
            'GROUP BY {} HAVING Count(*)>1'.format(agrup))
 
        try:
            hay_duplicados = not rs_dup.EOF
        finally:
            rs_dup.Close()

        if hay_duplicados:
            logging.warning('SQL MASIVO NO EQUIVALENTE CON CLAVES REPETIDAS; '
                            'usando precarga+SQL original')
            return calcular_indirectos_rapido(db, cada, tiempos, 'sql')

        rs_null = db.OpenRecordset(
            'SELECT TOP 1 [cod_producto] FROM [PRENDAS] WHERE [cost_sin_ind]>0 AND ('+
            ' OR '.join('['+c+'] IS NULL' for c in claves)+')')

        try:
            hay_null = not rs_null.EOF
        finally:
            rs_null.Close()

        if hay_null:
            raise RuntimeError('Claves NULL en PRENDAS: no se admite la insercion masiva.')

        rs_costo_null = db.OpenRecordset(
            'SELECT TOP 1 [cod_producto] FROM [PRENDAS] WHERE [cost_sin_ind]>0 '
            'AND [cost_rinde_prov] IS NULL')

        try:
            hay_costo_null = not rs_costo_null.EOF
        finally:
            rs_costo_null.Close()

        if hay_costo_null:
            raise RuntimeError('cost_rinde_prov NULL en PRENDAS: no es seguro calcular masivamente.')

        t = time.perf_counter()
        db.Execute(
            'SELECT ' + agrup + ', Count(*) AS [n_reg], '
            "Sum(IIf([cod_material]='022',1,0)) AS [n_022], "
            "Sum(IIf([cod_material]='091' AND [color]='000',1,0)) AS [n_091_000], "
            "Sum(IIf([cod_material]='091' AND [color]='001',1,0)) AS [n_091_001], "
            "Sum(IIf([cod_material]='091' AND [color]<>'000',1,0)) AS [n_091_otros] "
            'INTO [{}] FROM [materiales_necesarios] '.format(nombre) +
            "WHERE ([cod_material]='022' AND [cod_sub_material]='001') OR "
            "([cod_material]='091' AND [cod_sub_material]='000') "
            'GROUP BY ' + agrup, DB_FAIL_ON_ERROR)

        logging.info('MASIVO | tabla de clasificadores creada | %.2f s',
                     time.perf_counter()-t)
        t = time.perf_counter()
        db.Execute('CREATE INDEX [{}] ON [{}] ({})'.format(indice,nombre,agrup))
        logging.info('MASIVO | indice de 6 claves creado | %.2f s',time.perf_counter()-t)
        join = ' AND '.join('P.[{0}]=C.[{0}]'.format(c) for c in claves)

        codigo = (
            "IIf(C.[n_reg] Is Null,'001',"
            "IIf(C.[n_reg]=1,"
            "IIf(C.[n_022]>0,'001',IIf(C.[n_091_001]>0,'002','003')) ,"
            "IIf(C.[n_091_000]>0,'004','005')))"
        )

        porcentaje = (
            'IIf(C.[n_reg] Is Null,43,'
            'IIf(C.[n_reg]=1,'
            'IIf(C.[n_022]>0,43,IIf(C.[n_091_001]>0,13.5,27)),'
            'IIf(C.[n_091_000]>0,33,20)))'
        )
        # Con dos 091 de colores distintos, el VB usa el ultimo leido.
        # Se excluyen del lote y se procesan exactamente con su SELECT original.
        no_ambigua = '(C.[n_reg] Is Null OR C.[n_091_000]=0 OR C.[n_091_otros]=0)'
        anomaly = ('C.[n_reg]>=2 AND C.[n_091_000]=0 AND C.[n_091_otros]=0')
        sql_anomaly = (
            'SELECT TOP 1 P.[cod_producto] FROM [PRENDAS] AS P '
            'INNER JOIN [{}] AS C ON {} WHERE P.[cost_sin_ind]>0 AND {}'.format(
                nombre,join,anomaly))
        rs_a = db.OpenRecordset(sql_anomaly)

        try:
            hay_anomalia = not rs_a.EOF
        finally:
            rs_a.Close()

        if hay_anomalia:
            # VB conserva el porcentaje de la prenda anterior en estos casos.
            # Para mantener equivalencia, ejecutar todo el algoritmo secuencial.
            logging.warning('MASIVO | casos con >=2 materiales 022/001 sin 091; '
                            'se vuelve al algoritmo secuencial de referencia')
            db.Execute('DROP TABLE [{}]'.format(nombre))
            nombre = None
            return calcular_indirectos_rapido(db,cada,tiempos,'sql')

        t = time.perf_counter()

        campos = ("""
                  [cod_producto],
                  [cod_modelo],
                  [cod_tela],
                  [cod_talle],
                  [cod_color],
                  [letra],
                  [cod_material],
                  [cod_sub_material],
                  [color],
                  [cantidad],
                  [ultimo_precio],
                  [cod_usuario],
                  [fecha_carga],
                  [total_muestra],
                  [total_cargado],
                  [completo],
                  [observaciones],
                  [desperdicio],
                  [m2],
                  [cantmoldes],
                  [metrolineal],
                  [cant_rinde_prov]
                  """)
        
        seleccionar = ','.join('P.[{}]'.format(c) for c in claves)
        # IMPORTANTE (comparacion con VB 28/10/2026): respetar el orden de
        # operaciones de VB: Round(cost_rinde_prov * (porc / 100), 3).
        # NO cambiar a cost_rinde_prov * porc / 100: los floats de Access
        # difieren en casos .xxxx5 (9 prendas comprobadas).
        # 'cantidad' SI usa la expresion VB cost_sin_ind * porc / 100.

        sql_insert = (
            f"""
            INSERT INTO [materiales_necesarios] ({campos}) 
            SELECT 
                {seleccionar}, 
                '098',
                {codigo},
                '000',
                Round(P.[cost_sin_ind] * ({porcentaje})/100, 3),
                1,
                0,
                Now(),
                0,
                0,
                0,
                ' ',
                0,
                0,
                0,
                0,
                Round(P.[cost_rinde_prov] * (({porcentaje})/100), 3) 
            FROM [PRENDAS] AS P 
            LEFT JOIN [{nombre}] AS C ON {join} 
            WHERE 
                P.[cost_sin_ind]>0 AND 
                {no_ambigua}
            """
        )        
    
        db.Execute(sql_insert,DB_FAIL_ON_ERROR)
        insertados = int(db.RecordsAffected)
        logging.info('MASIVO | INSERT SELECT | afectados=%d | %.2f s',
                     insertados,time.perf_counter()-t)
        cuenta += insertados

        # Consultas ambiguas: el orden del RegInd original puede definir 004 o 005.
    
        sql_exc = (
            f"""
            SELECT 
                {seleccionar},
                P.[cost_sin_ind],
                P.[cost_rinde_prov] 
            FROM [PRENDAS] AS P 
            INNER JOIN [{nombre}] AS C ON {join} 
            WHERE 
                P.[cost_sin_ind] > 0 AND 
                C.[n_091_000] > 0 AND 
                C.[n_091_otros] > 0
            """
        )
       
        rs_exc = db.OpenRecordset(sql_exc)
        excepciones = 0
 
        try:
 
            while not rs_exc.EOF:
                clave = tuple(rs_exc.Fields(i).Value for i in range(6))
                directos = rs_exc.Fields(6).Value
                rendimientos = rs_exc.Fields(7).Value
                # El mismo SELECT y recorrido de RegInd que usa el VB.
                indicadores = cargar_indicadores(db,filtros_clave(clave))
                codigo_especial, porcent_especial = '001', Decimal('43')
 
                for mat,color in indicadores:
 
                    if mat in ('091','092'):
 
                        if color == '000':
                            codigo_especial, porcent_especial='004',Decimal('33')
                        else:
                            codigo_especial, porcent_especial='005',Decimal('20')
 
                cant = redondear_vba(float(directos)*float(porcent_especial)/100)
                rend = redondear_vba(float(rendimientos)*(float(porcent_especial)/100.0))
                valores = (','.join(esc(x) for x in clave) +
                           ",'098',{},'000',{},1,0,Now(),0,0,0,' ',0,0,0,0,{}".format(
                               esc(codigo_especial),
                               literal_numero(cant),
                               literal_numero(rend))
                               )
 
                db.Execute('INSERT INTO [materiales_necesarios] ({}) VALUES ({})'.format(
                           campos,valores),DB_FAIL_ON_ERROR)
                excepciones += 1
                cuenta += 1
                rs_exc.MoveNext()
 
        finally:
            rs_exc.Close()
        esperado = int(escalar(db,'SELECT Count(*) FROM [PRENDAS] WHERE [cost_sin_ind]>0'))
 
        if cuenta != esperado:
            raise RuntimeError('Diferencia en filas de indirectos: esperadas={} insertadas={}'.format(
                esperado,cuenta))
 
        logging.info('MASIVO | normal=%d | casos ambiguos=%d | total=%d',
                     insertados,excepciones,cuenta)
 
        db.Execute('DROP TABLE [{}]'.format(nombre))
        nombre = None
        total = time.perf_counter()-inicio
        logging.info('COSTOS INDIRECTOS MASIVO | %.2f s | prendas=%d',total,cuenta)
        tiempos.append(('BUCLE',452,'Indirectos INSERT SELECT masivo',round(total,3),
                        cuenta,cuenta,'OK'))
    except Exception:
        logging.exception('MASIVO | ERROR | registros insertados=%d | %.2f s',
                          cuenta,time.perf_counter()-inicio)
        tiempos.append(('BUCLE',452,'Indirectos INSERT SELECT masivo',
                        round(time.perf_counter()-inicio,3),cuenta,cuenta,'ERROR'))
        raise
    finally:
 
        if nombre: 
            try:
                db.Execute('DROP TABLE [{}]'.format(nombre))
            except Exception:
                logging.warning('No se pudo limpiar temporal %s de copia de prueba',nombre)

def inicio_auditoria(db, usuario):
    comienzo = time.perf_counter()
    db.Execute("""
               INSERT INTO [VerificacionRecalculo] 
                ([Tipo],
                [Fecha],
                [Hora_Ini],
                [Cod_Usuario]) 
               VALUES 
                (4,
                Date(),
                Time(),
                {})
               """.format(literal_numero(usuario)), DB_FAIL_ON_ERROR)
 
    numero = escalar(db, 'SELECT MAX([nro_operacion]) FROM '
                         '[VerificacionRecalculo] WHERE [Tipo]=4')
 
    if numero is None:
        raise RuntimeError('No se pudo abrir auditoria del boton 4.')
 
    logging.info('AUDITORIA | INICIO nro_operacion=%s | %.2f s',
                 numero, time.perf_counter()-comienzo)
    return int(numero)


def fin_auditoria(db, operacion):
    db.Execute("""
               UPDATE [VerificacionRecalculo] 
               SET 
                [Hora_Fin]=Time(), 
                [Notificado]=False 
               WHERE [nro_operacion] = {}
               """.format(int(operacion)),
               DB_FAIL_ON_ERROR)


def procesar(db, usuario, tiempos, hasta_etapa, hasta_sql, cada, modo_indirectos, escritura, desde_etapa, opciones, mdb_temporal, horno_diferencial, max_cambios_horno):
    if desde_etapa == 5:
        # Reutilizar auditoria creada en etapas 1-4 sin duplicar un evento.
        op = escalar(db, 'SELECT MAX([nro_operacion]) FROM [VerificacionRecalculo] WHERE [Tipo]=4')
 
        if op is None:
            raise RuntimeError('El checkpoint no contiene auditoria del boton 4')
 
        logging.info('REANUDACION | se conserva auditoria %s del checkpoint', op)
    else:
        op = inicio_auditoria(db, usuario)
 
    for numero_etapa, (etapa, pasos) in enumerate(ETAPAS.items(), 1):
 
        if numero_etapa > hasta_etapa:
            break
 
        if numero_etapa < desde_etapa:
            logging.info('ETAPA %02d OMITIDA | incluida en checkpoint validado', numero_etapa)
            continue
 
        inicio = time.perf_counter()
        logging.info('  Etapa %d/6 | INICIO | %s', numero_etapa, etapa[3:])
 
        if VIGILANTE_ACTIVO is not None:
            VIGILANTE_ACTIVO.iniciar_etapa(numero_etapa)
 
        for num in pasos:
 
            if horno_diferencial and num == 4:
                logging.info('    INICIO | SQL 04-05 - Horno diferencial 022/022')
                # Las SQL04 y SQL05 deben sustituirse juntas: SQL05 lee
                # materiales_necesarios, que incluye los registros que SQL04 borraria.
 
                from Horno_Diferencial_Integrado import ejecutar_horno
                resultado = ejecutar_horno(
                    db, PASOS_SQL, VIGILANTE_ACTIVO, esc, directorio_logs(),
                    max_cambios=max_cambios_horno, verificar=True)
 
                tiempos.append(('04+05', '54/58', 'Horno 022/022 diferencial, validado localmente',
                                round(resultado['segundos'],3), 2,
                                'DEL:{0} INS:{1} FECHA:{2}'.format(
                                    resultado['borrados'],resultado['insertados'],resultado['fechas']),
                                'OK DIFERENCIAL'))
 
                logging.info('    FIN | SQL 04-05 - Horno diferencial 022/022 | %.2f s',
                             resultado['segundos'])
                continue
 
            if horno_diferencial and num == 5:
                # SQL05 ya esta incorporada en la operacion diferencial SQL04+05.
                continue
 
            if num == 'BUCLE' and VIGILANTE_ACTIVO is not None:
                VIGILANTE_ACTIVO.comprobar('antes de indirectos')
 
            if num == 'BUCLE':
                logging.info('    INICIO | Calcular costos indirectos (%s)', escritura)
                t_indirectos = time.perf_counter()
 
                if modo_indirectos == 'precarga':
 
                    if escritura == 'masiva':
                        calcular_indirectos_masivo(db, cada, tiempos)
                    else:
                        calcular_indirectos_rapido(db, cada, tiempos, escritura)
 
                else:
                    calcular_indirectos(db, cada, tiempos)
                logging.info('    FIN | Calcular costos indirectos (%s) | %.2f s',
                             escritura, time.perf_counter()-t_indirectos)
 
                if VIGILANTE_ACTIVO is not None:
                    VIGILANTE_ACTIVO.comprobar('despues de indirectos')
            else:
                ejecutar_sql(db, num, tiempos, opciones)
 
                if hasta_sql is not None and num >= hasta_sql:
                    logging.info('CORTE DIAGNOSTICO | SQL %d | no equivale a boton completo', num)
                    fin_auditoria(db, op)
                    return
 
        if VIGILANTE_ACTIVO is not None:
            VIGILANTE_ACTIVO.comprobar('fin de etapa {}'.format(numero_etapa))
 
        logging.info('FIN ETAPA | %s | %.2f s | MDB=%.2f MB | PICO_ETAPA=%.2f MB',
                     etapa, time.perf_counter()-inicio, mdb_temporal.stat().st_size/BYTES_MB,
                     VIGILANTE_ACTIVO.pico_etapa/BYTES_MB if VIGILANTE_ACTIVO else mdb_temporal.stat().st_size/BYTES_MB)
 
    fin_auditoria(db, op)
 
    if hasta_etapa < len(ETAPAS):
        logging.info('PRUEBA PARCIAL | %d de %d etapas', hasta_etapa, len(ETAPAS))
    else:
        logging.info('FIN DE CALCULOS | todas las etapas completas')


def publicar(base, temporal, motor, conservar_respaldo):
    respaldo = base.with_name(
        base.stem + time.strftime('%d%m%Y.%H%M')
        + '_' + uuid.uuid4().hex[:3] + '.mdb'
    )
    os.rename(str(base), str(respaldo))
 
    try:
        os.rename(str(temporal), str(base))
        verificar_lectura(motor, base)
    except Exception:
        logging.exception('Fallo publicacion. Intentando restaurar la base anterior.')
 
        try:
            os.replace(str(respaldo), str(base))
        except Exception:
            logging.exception('Restauracion automatica fallida: respaldo=%s', respaldo)
            raise RuntimeError('Restaurar manualmente desde {}'.format(respaldo))
        raise
 
    if conservar_respaldo:
        logging.info('RESPALDO RETENIDO | %s', respaldo)
    else:
 
        try:
            respaldo.unlink()
        except OSError:
            logging.warning('No se pudo borrar respaldo anterior: %s', respaldo)


def guardar_tiempos(carpeta, filas):
    ruta = carpeta / ('Recalculo_Boton4_tiempos_' +
                     time.strftime('%Y%m%d_%H%M%S') + '.csv')
 
    with ruta.open('w', newline='', encoding='utf-8-sig') as salida:
        csvw = csv.writer(salida, delimiter=';')
        csvw.writerow(('paso','linea_vb','operacion','segundos','consultas','afectados','estado'))
        csvw.writerows(filas)
 
    logging.info('CSV TIEMPOS | %s', ruta)


def ruta_marcador_checkpoint(mdb):
    return Path(str(mdb) + '.checkpoint.json')


def huella_archivo(mdb):
    inicio = time.perf_counter()
    sha = hashlib.sha256()
 
    with mdb.open('rb') as f:
 
        for segmento in iter(lambda: f.read(8 * 1024 * 1024), b''):
            sha.update(segmento)
 
    logging.info('CHECKPOINT | verificacion SHA256 | %.2f s', time.perf_counter()-inicio)
    return sha.hexdigest()


def crear_checkpoint(mdb):
    """Permite reanudar desde etapa 5 solamente sobre una MDB que completo etapa 4."""
    marcador = ruta_marcador_checkpoint(mdb)
    datos = {
        'programa': 'Recalculo_Boton4_DAO_checkpoint',
        'etapa_completada': 4,
        'tamano_bytes': mdb.stat().st_size,
        'sha256': huella_archivo(mdb),
        'mdb': mdb.name,
    }
 
    with marcador.open('w', encoding='utf-8') as f:
        json.dump(datos, f, indent=2, ensure_ascii=False)

    logging.info('CHECKPOINT ETAPA 4 CONSERVADO | MDB=%s | marcador=%s', mdb, marcador)


def validar_checkpoint(mdb):
    marcador = ruta_marcador_checkpoint(mdb)

    if not marcador.is_file():
        raise RuntimeError('No se encontro el marcador del checkpoint: {}. '
                           'Primero ejecutar --hasta-etapa 4 --conservar-temporal'.format(marcador))

    with marcador.open('r', encoding='utf-8') as f:
        datos = json.load(f)

    if (datos.get('programa') != 'Recalculo_Boton4_DAO_checkpoint'
            or datos.get('etapa_completada') != 4
            or datos.get('mdb') != mdb.name
            or datos.get('tamano_bytes') != mdb.stat().st_size
            or datos.get('sha256') != huella_archivo(mdb)):
        raise RuntimeError('CHECKPOINT NO VALIDO: cambio la MDB o no corresponde a la etapa 4')

    logging.info('CHECKPOINT VALIDADO | etapas 1-4 finalizadas | %s', mdb)


def ejecutar(base, aplicar, usuario, hasta_etapa, hasta_sql, cada,
             conservar_temporal, conservar_respaldo, carpeta, modo_indirectos, escritura,
             desde_etapa, opciones, limite_mdb_mib, horno_diferencial, max_cambios_horno):
    global VIGILANTE_ACTIVO
    original = validar_base(base)
    logging.info('TAMANO ENTRADA | %s bytes | %.2f MB', original.stat().st_size, original.stat().st_size/BYTES_MB)

    if original.stat().st_size >= int(limite_mdb_mib * BYTES_MIB):
        raise RuntimeError('La base inicial alcanza o supera el umbral de {:.2f} MB; '
                           'no se inicia el Boton 4.'.format(limite_mdb_mib * BYTES_MIB / BYTES_MB))

    if desde_etapa == 5:
        validar_checkpoint(original)

    motor = iniciar_dao()
    temporal = original.with_name(original.stem+('_boton4_DIF_' if horno_diferencial else '_boton4_REF_')+uuid.uuid4().hex[:8]+'.mdb')
    db = None
    tiempos = []
    trabajo_terminado = False

    try:
        t = time.perf_counter()
        shutil.copy2(str(original), str(temporal))
        logging.info('TIEMPO | copia inicial | %.2f s | %s',
                     time.perf_counter()-t, temporal)
        VIGILANTE_ACTIVO = VigilanteMDB(temporal, limite_mdb_mib)
        VIGILANTE_ACTIVO.iniciar()
        db = motor.OpenDatabase(str(temporal), False, False)
        procesar(db, usuario, tiempos, hasta_etapa, hasta_sql, cada,
                 modo_indirectos, escritura, desde_etapa, opciones, temporal,
                 horno_diferencial, max_cambios_horno)
        db.Close()
        db = None
        verificar_lectura(motor, temporal)
        logging.info('TAMANO SALIDA | %s bytes | %.2f MB | delta %+.2f MB',
                     temporal.stat().st_size, temporal.stat().st_size/BYTES_MB,
                     (temporal.stat().st_size-original.stat().st_size)/BYTES_MB)
        trabajo_terminado = True

        if hasta_etapa == 4 and desde_etapa == 1 and hasta_sql is None and conservar_temporal:
            crear_checkpoint(temporal)

        if aplicar:
            publicar(original, temporal, motor, conservar_respaldo)
        elif conservar_temporal:
            logging.info('COPIA PROCESADA CONSERVADA PARA COMPARAR | %s', temporal)
        else:
            logging.info('MODO PRUEBA | MDB original intacta; se descartara la copia temporal')
 
    finally:
 
        if VIGILANTE_ACTIVO is not None:
            VIGILANTE_ACTIVO.detener()
            VIGILANTE_ACTIVO = None
        guardar_tiempos(carpeta, tiempos)
 
        if db is not None:
 
            try:
                db.Close()
            except Exception:
                logging.exception('Error al cerrar MDB DAO')
 
        if temporal.exists() and not (trabajo_terminado and not aplicar and conservar_temporal):
 
            try:
                temporal.unlink()
            except OSError:
                logging.warning('No se pudo borrar archivo temporal: %s', temporal)


def main():
    parser = argparse.ArgumentParser(description='Recalculo Boton 4 - solo DAO x86 - Visual Basic actualizado')
 
    parser.add_argument('--base', 
                        type=Path, 
                        required=True,
                        help='MDB local de entrada (no se modifica salvo --aplicar)')
 
    parser.add_argument('--desde-etapa', 
                        type=int, 
                        choices=(1,5), 
                        default=1,
                        help='Usar 5 solo con una MDB checkpoint de etapa 4 validada')
    
    parser.add_argument('--hasta-etapa', 
                        type=int,
                        choices=(1,2,3,4,5,6), 
                        default=6,
                        help='Ejecutar solo las primeras N etapas. Predeterminado: 6')
    
    parser.add_argument('--hasta-sql', 
                        type=int, 
                        choices=tuple(sorted(PASOS_SQL)),
                        help='Cortar al completar una SQL determinada (diagnostico)')
    
    parser.add_argument('--progreso-cada', 
                        type=int, 
                        default=2500,
                        help='Mostrar progreso del bucle de indirectos cada N prendas')
    
    parser.add_argument('--indirectos', 
                        choices=('precarga', 'original'),
                        default='precarga',
                        help='precarga evita SELECT por prenda; original replica codigo anterior')
    
    parser.add_argument('--escritura', 
                        choices=('sql', 'dynaset', 'masiva'), 
                        default='sql',
                        help='sql=INSERT por fila, dynaset=experimental lento, masiva=INSERT SELECT por conjuntos')
    
    parser.add_argument('--limite-mdb-mib', 
                        type=float, 
                        default=LIMITE_PREVENTIVO_BYTES / BYTES_MIB,
                        help='Tope SOLO para iniciar el Boton 4. '
                             'Predeterminado: 1800.00 MB (1.800 GB) exactos. '
                             'Durante el proceso se monitorea el pico sin detenerse por este tope.')
    
    parser.add_argument('--optimizar', action='append', default=[],
                        choices=('precios','costos','desperdicio','estampados','tiempos','collareta','todo'),
                        help='Ensayo opcional, repetible: precios, costos, desperdicio, estampados o todo. '
                             'todo=precios+costos+desperdicio; tiempos, collareta y estampados se ensayan aparte.')
    
    parser.add_argument('--horno-diferencial', 
                        action='store_true',
                        help='Reemplazar SOLO SQL04+05 por el diferencial V3, con verificaciones')
    
    parser.add_argument('--max-cambios-horno', 
                        type=int, 
                        default=100,
                        help='Maximo de eliminaciones+inserciones en horno; si lo excede ABORTA (default 100)')
    
    parser.add_argument('--usuario', 
                        type=int, 
                        default=0)
    
    parser.add_argument('--conservar-temporal', 
                        action='store_true',
                        help='Guardar copia de trabajo procesada sin publicar')
    
    parser.add_argument('--aplicar', 
                        action='store_true',
                        help='Reemplazar la MDB LOCAL al completar TODAS las etapas (con precaucion)')
    
    parser.add_argument('--guardar-respaldo', 
                        action='store_true',
                        help='Al publicar, conservar la MDB anterior')
    
    parser.add_argument('--aplicar-optimizado', 
                        action='store_true',
                        help='Habilita publicacion con MASIVA + HORNO DIFERENCIAL (uso desde el panel)')
    
    args = parser.parse_args()

    if args.desde_etapa == 5 and args.hasta_etapa < 5:
        parser.error('Con --desde-etapa 5 debe usarse --hasta-etapa 5 o 6')

    if args.escritura == 'masiva' and args.indirectos != 'precarga':
        parser.error('--escritura masiva requiere --indirectos precarga')

    if args.horno_diferencial:

        if args.desde_etapa != 1 or args.hasta_etapa != 6 or args.hasta_sql is not None:
            parser.error('Horno diferencial se ensaya SOLO con las seis etapas completas')

        if args.escritura != 'masiva' or args.indirectos != 'precarga':
            parser.error('Horno diferencial: usar --indirectos precarga --escritura masiva')

        if args.optimizar:
            parser.error('Horno diferencial: no combinar con optimizaciones SQL ya descartadas')

    if not 1 <= args.max_cambios_horno <= 1000:
        parser.error('--max-cambios-horno debe estar entre 1 y 1000')
    # Modo optimizado adoptado para la operacion normal del panel.
    # Requiere confirmacion explicita para PUBLICAR: --aplicar y
    # --aplicar-optimizado. La invocacion sin --aplicar sigue siendo PRUEBA.

    if args.aplicar and (args.escritura == 'masiva' or args.horno_diferencial):

        if not (args.aplicar_optimizado and args.escritura == 'masiva'
                and args.horno_diferencial and args.indirectos == 'precarga'):
            parser.error('Para publicar el modo rapido usar --aplicar '
                         '--escritura masiva --horno-diferencial --aplicar-optimizado.')

    if args.aplicar_optimizado and not (args.aplicar and args.escritura == 'masiva'
                                       and args.horno_diferencial):
        parser.error('--aplicar-optimizado exige --aplicar --escritura masiva --horno-diferencial')

    if args.desde_etapa == 5 and args.aplicar:
        parser.error('La reanudacion desde checkpoint es solo de prueba; no admite --aplicar')

    if args.desde_etapa == 5 and args.hasta_sql is not None and args.hasta_sql < 64:
        parser.error('--hasta-sql anterior a 64 no es valido al reanudar desde etapa 5')

    # Este control es solo inicial; el valor por CLI no puede superar 1.800 GB.
    if not (1200 <= args.limite_mdb_mib <= LIMITE_PREVENTIVO_BYTES / BYTES_MIB):
        parser.error('--limite-mdb-mib debe estar entre 1200 y {:.6f} MiB '
                     '(maximo 1800.00 MB / 1.800 GB decimales).'.format(
                         LIMITE_PREVENTIVO_BYTES / BYTES_MIB))

    if args.progreso_cada < 1:
        parser.error('--progreso-cada debe ser mayor a cero')

    if args.hasta_sql and args.hasta_sql not in sum(
            (v for i, v in enumerate(ETAPAS.values(), 1) if i <= args.hasta_etapa), []):
        parser.error('--hasta-sql esta fuera de las etapas solicitadas')

    if args.aplicar and (args.hasta_etapa != 6 or args.hasta_sql is not None):
        parser.error('--aplicar NO admite ejecuciones parciales')

    if args.aplicar and args.conservar_temporal:
        parser.error('Elegir solo una opcion: --aplicar o --conservar-temporal')
    opciones = set(args.optimizar)

    if 'todo' in opciones:
        opciones = {'precios','costos','desperdicio'}

    if opciones and args.aplicar:
        parser.error('OPTIMIZACIONES EXPERIMENTALES: prohibido --aplicar.')

    carpeta = configurar_log()
    start = time.perf_counter()
    modo = 'APLICAR' if args.aplicar else 'PRUEBA'

    if args.aplicar_optimizado:
        logging.info('MODO OPTIMIZADO | Escritura masiva + horno diferencial')
    logging.info('==================== BOTON 4 | INICIO ====================')
    logging.info('BASE | %s | modo=%s', args.base, modo)
    logging.info('CONTROL INICIAL MDB | limite Jet=%.2f MB (%.3f GB) | umbral de entrada=%.2f MB | '
                 'durante el proceso solo se informa el tamaño; sin indices permanentes nuevos',
                 LIMITE_JET_BYTES/BYTES_MB, LIMITE_JET_BYTES/BYTES_GB,
                 args.limite_mdb_mib * BYTES_MIB / BYTES_MB)

    logging.info('Config | DAO exclusivo | desde_etapa=%s | hasta_etapa=%s | hasta_sql=%s | indirectos=%s | escritura=%s | optimizaciones=%s',
                 args.desde_etapa, args.hasta_etapa, args.hasta_sql, args.indirectos, args.escritura,
                 (', '.join(sorted(opciones)) if opciones else 'NINGUNA') + (' | HORNO_DIFERENCIAL' if args.horno_diferencial else ' | HORNO_ORIGINAL'))

    estado = 'ERROR'

    try:
        ejecutar(args.base,args.aplicar,args.usuario,args.hasta_etapa,
                 args.hasta_sql,args.progreso_cada,args.conservar_temporal,
                 args.guardar_respaldo,carpeta,args.indirectos,args.escritura,
                 args.desde_etapa,opciones,args.limite_mdb_mib,
                 args.horno_diferencial,args.max_cambios_horno)
        estado = 'EXITOSO'
        return 0
    except Exception:
        logging.exception('ERROR GENERAL | MDB de entrada no fue publicada')
        return 1
    finally:
        logging.info('==================== BOTON 4 | %s | %.2f s ====================',
                     estado,time.perf_counter()-start)


if __name__ == '__main__':
    sys.exit(main())
