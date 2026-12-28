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
            return [(filtros[0], '01', '020', 1, None, 150, 'B1', 12.5)], 4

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
        filas = [('001', '330', '020', i, None, 150, 'B1', 12.5) for i in range(117290)]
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
            guardar.assert_called_once_with([filas[-panel.capacidad][:5]], 48216, 'demo')

    def test_acumular_partidas(self):
        a = ('001', '01', '07', 15, None, 150, 'B1', 12.5)
        b = ('013', '02', '08', 15, 18, 156, 'B2', 4.567)
        try:
            panel = Panel('demo')
        except tk.TclError as exc:
            if 'display' in str(exc):
                self.skipTest(str(exc))
            raise
        self.addCleanup(panel.destroy)
        panel.update()

        def buscar(codigo, filas):
            panel.entradas[0].delete(0, 'end')
            panel.entradas[0].insert(0, codigo)
            with patch('datos.buscar_en_hilo', return_value=(filas, 4)):
                panel.buscar()
                self.esperar(panel)

        buscar('001', [a])
        panel.alternar(0)
        buscar('013', [b])
        self.assertEqual(panel.filas, [a, b])
        textos = [panel.cv.itemcget(i, 'text') for i in panel.cv.find_all() if panel.cv.type(i) == 'text']
        self.assertIn('12.50', textos)
        self.assertIn('4.57', textos)
        self.assertEqual(panel.fuera, 1)
        panel.todas()
        panel.todas()
        self.assertEqual(panel.orden, [0])
        panel.alternar(1)
        buscar('001,013', [b, a])
        self.assertEqual(panel.filas, [b, a])
        self.assertEqual(panel.orden, [0, 1])
        panel.limpiar()
        self.assertEqual(panel.fuera, 2)
        panel.alternar(0)
        self.assertEqual(panel.filas, [a])
        buscar('013', [b])
        panel.alternar(1)
        panel.numero.set('422')
        with patch('tkinter.messagebox.askyesno', return_value=True), patch('tkinter.messagebox.showinfo'), \
                patch('tkinter.messagebox.showerror'), patch('datos.buscar_en_hilo', return_value=([b], 4)), \
                patch('datos.guardar', side_effect=[ValueError('conflicto'), None]) as guardar:
            panel.asignar()
            self.assertEqual(panel.orden, [0, 1])
            panel.asignar()
            guardar.assert_called_with([a[:5], b[:5]], 422, 'demo')
            self.esperar(panel)
            self.assertFalse(panel.orden)
            self.assertEqual(panel.filas, [b])
