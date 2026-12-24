"""Pruebas con pantalla y datos simulados, sin conexión a Access."""
import tkinter as tk
import unittest
import time
from threading import Event
from unittest.mock import patch

from Asignacion_Pedidos_Telas import Panel


class Pantalla(unittest.TestCase):
    def esperar(self, panel):
        limite = time.monotonic() + 3
        while panel.consulta is not None and time.monotonic() < limite:
            panel.update()
            time.sleep(.005)
        self.assertIsNone(panel.consulta)

    def test_arranque_y_busqueda_lenta(self):
        try:
            panel = Panel('demo')
        except tk.TclError as exc:
            if 'display' in str(exc):
                self.skipTest(str(exc))
            raise
        self.addCleanup(panel.destroy)
        liberar = Event()

        def lenta(filtros):
            liberar.wait(2)
            return [(filtros[0], '01', '020', 1, None)], 4

        with patch('datos.buscar_en_hilo', side_effect=lenta) as consulta:
            panel.after(250, panel.quit)
            panel.mainloop()
            consulta.assert_not_called()
            panel.buscar()
            panel.entradas[0].insert(0, '001')
            panel.buscar()
            panel.update()
            self.assertFalse(panel.filas)
            liberar.set()
            self.esperar(panel)
            self.assertEqual(panel.filas[0][0], '001')
            panel.buscar()
            panel.limpiar()
            self.esperar(panel)
            self.assertFalse(panel.filas)
            self.assertEqual(consulta.call_count, 3)

    def test_seleccion_y_redimension(self):
        filas = [('001', '330', '020', i, None) for i in range(117290)]
        with patch('datos.buscar_en_hilo', return_value=(filas, 4)), patch('datos.guardar') as guardar:
            try:
                panel = Panel('demo')
            except tk.TclError as exc:
                if 'display' in str(exc):
                    self.skipTest(str(exc))
                raise
            self.addCleanup(panel.destroy)
            panel.geometry('1147x697')
            panel.update()
            panel.buscar()
            self.esperar(panel)
            panel.todas()
            self.assertEqual(len(panel.orden), len(filas))
            panel.desplazar(0, len(filas))
            panel.desplazar(1, len(filas))
            self.assertEqual(panel.inicio, panel.topes)
            self.assertLess(len(panel.cv.find_all()), 500)
            self.assertLess(panel.fin + 55*panel.s, panel.cv.winfo_height())
            panel.todas()
            panel.cv.event_generate('<Button-1>', x=int(140*panel.s), y=int(290*panel.s))
            panel.numero.set('48216')
            with patch('tkinter.messagebox.askyesno', return_value=True), patch('tkinter.messagebox.showinfo'):
                panel.asignar()
            guardar.assert_called_once_with([filas[-panel.capacidad]], 48216, 'demo')
