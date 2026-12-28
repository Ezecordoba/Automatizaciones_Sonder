from collections import Counter
from queue import Empty, Queue
from threading import Thread
import tkinter as tk
from tkinter import ttk, messagebox
import datos


def tabla(parent, titulos, ancho=110):
    marco = tk.Frame(parent, bg=PANEL)
    marco.pack(fill='both', expand=True, padx=6, pady=8)
    tree = ttk.Treeview(marco, columns=titulos, show='headings', selectmode='none')
    barra = ttk.Scrollbar(marco, command=tree.yview)
    barra.pack(side='right', fill='y')
    tree.configure(yscrollcommand=barra.set)
    tree.pack(fill='both', expand=True)
    for c in titulos:
        tree.heading(c, text=c)
        tree.column(c, anchor='center', width=ancho, minwidth=35)
    tree.tag_configure('si', background='#203e67')
    tree.tag_configure('previo', foreground=AMBAR)
    return tree

FONDO, PANEL, CAB, TEXTO = '#151923', '#202737', '#273143', '#e6ecf6'
AZUL, VERDE, AMBAR = '#347ef4', '#7dd4b0', '#f0b453'
BORDE, SUAVE, CAMPO = '#35445c', '#aab7cc', '#151c29'


def mostrar(v):
    return 'Sin pedido' if v is None or v == '' else str(v)


class Panel(tk.Tk):
    def __init__(self, usuario=None):
        super().__init__()
        if usuario is None:
            import pythoncom  # Inicializa COM en el hilo principal antes de crear trabajadores.
            import win32api
            usuario = win32api.GetUserName()
        self.usuario = usuario
        self.title('Asignación de pedidos a telas')
        self.geometry('{}x{}'.format(min(1160, self.winfo_screenwidth()-30),
                                     min(810, self.winfo_screenheight()-90)))
        self.minsize(900, 545)
        self.configure(bg=FONDO)
        self.cv = tk.Canvas(self, bg=FONDO, highlightthickness=0)
        self.cv.pack(fill='both', expand=True)
        self.filas, self.marcadas, self.tipo = [], set(), 10
        self.orden = []
        self.fuera = 0
        self.filtro_activo = None
        self.pedidos, self.con_pedido = {}, 0
        self.inicio = [0, 0]
        self.topes = [0, 0]
        self.arrastre = None
        self.guardadas = 0
        self.entradas = []
        self.numero = tk.StringVar()
        for i in range(5):
            e = tk.Entry(self.cv, bd=0, highlightthickness=0, bg=CAMPO, fg=TEXTO,
                         insertbackground=TEXTO, selectbackground=AZUL,
                         textvariable=self.numero if i == 4 else None)
            e.bind('<Return>', self.asignar if i == 4 else self.buscar)
            e.bind('<FocusIn>', self.dibujar)
            e.bind('<FocusOut>', self.dibujar)
            e.bind('<KeyRelease>', self.dibujar)
            self.entradas.append(e)
        self.numero.trace_add('write', self.dibujar)
        self.cv.bind('<Configure>', self.dibujar)
        self.cv.bind('<Button-1>', self.click)
        self.cv.bind('<B1-Motion>', self.mover)
        self.cv.bind('<ButtonRelease-1>', self.soltar)
        self.cv.bind('<Motion>', self.cursor)
        self.bind('<MouseWheel>', self.rueda)
        self.bind('<Button-4>', self.rueda)
        self.bind('<Button-5>', self.rueda)
        for tecla, paso in [('Prior', -1), ('Next', 1), ('Home', -999999), ('End', 999999)]:
            self.cv.bind('<'+tecla+'>', lambda e, p=paso: self.desplazar(0, p*self.capacidad))
        self.estado = 'Ingresá filtros o pulsá Buscar para ver el stock disponible.'
        self.consulta = None
        self.pendiente = None
        self.sondeo = None
        self.entradas[0].focus_set()

    def caja(self, x, y, w, h, color, radio=0, borde=None):
        if not radio:
            self.cv.create_rectangle(x, y, x+w, y+h, fill=color, outline='')
            return
        r = radio * 1.4
        self.cv.create_polygon(x+r,y, x+r,y, x+w-r,y, x+w-r,y, x+w,y,
                               x+w,y+r, x+w,y+r, x+w,y+h-r, x+w,y+h-r,
                               x+w,y+h, x+w-r,y+h, x+w-r,y+h, x+r,y+h,
                               x+r,y+h, x,y+h, x,y+h-r, x,y+h-r, x,y+r,
                               x,y+r, x,y, smooth=True, fill=color, outline=borde or color)

    def texto(self, x, y, valor, tam=14, color=TEXTO, negrita=False, ancla='w'):
        self.cv.create_text(x, y, text=valor, anchor=ancla, fill=color,
                            font=('Arial', -round(tam*self.s), 'bold' if negrita else 'normal'))

    def zona(self, x, y, w, h, accion):
        self.zonas.append((x, y, x+w, y+h, accion))

    def boton(self, x, y, w, titulo, accion, azul=False, tam=15):
        h = 39*self.s
        color = AZUL if azul else CAB
        self.caja(x, y, w, h, color, 7*self.s, AZUL if azul else BORDE)
        self.texto(x+w/2, y+h/2, titulo, tam, 'white' if azul else TEXTO, True, 'center')
        self.zona(x, y, w, h, accion)

    def campo(self, idx, x, y, w, titulo):
        e, s = self.entradas[idx], self.s
        self.texto(x, y-15*s, titulo, 14, SUAVE)
        foco = self.focus_get() == e
        self.caja(x, y, w, 38*s, CAMPO, 7*s, AZUL if foco else BORDE)
        self.zona(x, y, w, 38*s, e.focus_set)
        if idx < 4 and not e.get() and not foco:
            self.texto(x+16*s, y+19*s, 'Todos', 14, '#858b94')
            # Mantener el campo accesible con el tabulador.
            e.place(x=x+w-9*s, y=y+10*s, width=1, height=16*s)
        else:
            e.configure(font=('Arial', -round(14*s)))
            e.place(x=x+16*s, y=y+6*s, width=w-30*s, height=26*s)

    def casilla(self, x, y, estado):
        r = 8*self.s
        self.caja(x-r, y-r, 2*r, 2*r, AZUL if estado else 'white', 2)
        if estado:
            puntos = (x-r*.6,y, x+r*.6,y) if estado == 2 else (
                x-r*.6,y, x-r*.15,y+r*.45, x+r*.65,y-r*.5)
            self.cv.create_line(*puntos, fill='white', width=2.6*self.s)

    def dibujar(self, *_):
        w, h = self.cv.winfo_width(), self.cv.winfo_height()
        if w < 100:
            return
        self.cv.delete('all')
        self.zonas = []
        s = self.s = min(1, w/1160, max(.78, h/810))
        x, der = 38*s, w-32*s
        self.lado = lado = der-285*s
        self.fin = fin = h-87*s
        self.caja(x, 25*s, 50*s, 52*s, '#254778', 12*s)
        self.texto(x+25*s, 51*s, 'S', 26, TEXTO, True, 'center')
        self.texto(x+65*s, 51*s, self.title(), 26, TEXTO, True)
        self.texto(der, 51*s, 'Usuario · '+self.usuario, 14, VERDE, ancla='e')
        self.caja(x, 92*s, der-x, 87*s, PANEL, 12*s, BORDE)
        ancho = (der-x-268*s)/4
        for i, titulo in enumerate(datos.CAMPOS[:4]):
            self.campo(i, x+13*s+i*(ancho+14*s), 128*s, ancho, titulo)
        self.boton(der-198*s, 127*s, 86*s, 'Limpiar', self.limpiar)
        self.boton(der-98*s, 127*s, 85*s, 'Buscar', self.buscar, True)
        self.tabla(x, lado-14*s)
        self.resumen(lado, der)
        self.boton(der-140*s, fin+15*s, 140*s, f'Ver auditoría ({self.guardadas})',
                   self.historial, tam=14)

    def tabla(self, x, der):
        s, n, k = self.s, len(self.filas), len(self.marcadas)
        ancho = der-x
        self.caja(x, 193*s, ancho, self.fin-193*s, PANEL, 12*s, BORDE)
        self.texto(x+20*s, 218*s, 'Partidas en stock', 15, TEXTO, True)
        activos = n - self.fuera
        k -= self.fuera
        cuenta = f'{activos} resultados' if activos else self.estado
        if self.fuera:
            if len(cuenta) > 32:
                cuenta = 'Sin filtro activo'
            cuenta += f'  ·  {self.fuera} fuera del filtro'
        self.texto(der-20*s, 218*s, cuenta, 13, VERDE, ancla='e')
        self.caja(x+1, 243*s, ancho-2, 32*s, CAB)
        titulos = datos.CAMPOS[:3] + ('Partida', 'ancho_util', 'baño', 'peso_st (kg)', 'Nº pedido')
        celda = ancho / (len(titulos) + 1)
        centros = [x+celda*(j+.5) for j in range(len(titulos)+1)]
        for cx, titulo in zip(centros, titulos):
            self.texto(cx, 259*s, titulo, 13, '#bbcbe2', True, 'center')
        self.casilla(centros[-1], 259*s, 0 if not k else 1 if k == activos else 2)
        self.zona(der-celda, 243*s, celda, 32*s, self.todas)
        alto = 32*s
        self.capacidad = max(1, int((self.fin-275*s)/alto))
        self.topes[0] = max(0, n-self.capacidad)
        inicio = self.inicio[0] = min(self.inicio[0], self.topes[0])
        for j, fila in enumerate(self.filas[inicio:inicio+self.capacidad]):
            i = inicio+j
            y = 275*s+j*alto
            activo = i in self.marcadas
            if activo:
                self.caja(x+1, y, ancho-2, alto, '#203e67')
            if i < self.fuera:
                self.caja(x+1, y, 3*s, alto, VERDE)
            self.caja(x+1, y+alto-1, ancho-2, 1, '#344155')
            for col, indice in enumerate((0, 1, 2, 3, 5, 6, 7, 4)):
                valor = fila[indice]
                vacio = valor in (None, '')
                if indice == 7:
                    texto = f'{valor:.2f}'
                elif indice == 4:
                    texto = mostrar(valor)
                else:
                    texto = '' if vacio else str(valor)
                self.texto(centros[col], y+alto/2, texto, 15,
                           SUAVE if vacio else TEXTO, ancla='center')
            self.casilla(centros[-1], y+alto/2, activo)
            self.zona(x, y, ancho, alto, lambda idx=i: self.alternar(idx))
        self.barra(0, der, 275*s, self.fin-8*s, n, self.capacidad)

    def resumen(self, x, der):
        s, k = self.s, len(self.orden)
        self.caja(x, 193*s, der-x, self.fin-193*s, PANEL, 12*s, BORDE)
        izq, d = x+18*s, der-18*s
        titulo = '1 partida seleccionada' if k == 1 else f'{k} partidas seleccionadas'
        self.texto(izq, 220*s, titulo, 18 if k < 1000 else 15, TEXTO, True)
        try:
            nuevo = datos.pedido(self.numero.get().strip(), self.tipo)
        except ValueError:
            nuevo = None
        r = self.con_pedido - self.pedidos.get(nuevo, 0)
        aviso = 'Marcá las partidas que querés asignar.'
        if k:
            aviso = 'Sin pedidos para reemplazar.'
        if r:
            aviso = f'Se reemplazará el pedido en {r} partida' + ('s.' if r != 1 else '.')
        self.texto(izq, 245*s, aviso, 14 if r < 100 else 12, AMBAR if r else SUAVE)
        self.texto(izq, 283*s, 'Partida', 13, SUAVE)
        self.texto(d, 283*s, 'Pedido actual', 13, SUAVE, True, 'e')
        self.caja(izq, 298*s, d-izq, 1, BORDE)
        cap = max(0, int((self.fin-145*s-298*s)/(35*s)))
        self.topes[1] = max(0, k-cap)
        inicio = self.inicio[1] = min(self.inicio[1], self.topes[1])
        for j, i in enumerate(self.orden[inicio:inicio+cap]):
            partida, valor = self.filas[i][3:5]
            y = (316+j*35)*s
            self.texto(izq, y, partida, 14, '#c7daf6')
            self.texto(d, y, mostrar(valor), 14, SUAVE if valor in ('', None) else AMBAR, True, 'e')
            self.caja(izq, y+17*s, d-izq, 1, BORDE)
        self.barra(1, der, 298*s, self.fin-145*s, k, cap)
        self.campo(4, izq, self.fin-106*s, d-izq, 'Nuevo nº de pedido')
        self.boton(izq, self.fin-57*s, d-izq, 'Asignar pedido', self.asignar, True)

    def barra(self, idx, der, y, fin, total, visibles):
        if total <= visibles or fin <= y:
            return
        alto = max(18, (fin-y)*visibles/total)
        recorrido = fin-y-alto
        if recorrido <= 0:
            return
        pos = y+recorrido*self.inicio[idx]/self.topes[idx]
        self.caja(der-6, pos, 4, alto, '#41516b', 2)
        self.zona(der-10, pos, 10, alto, lambda: self.arrastrar(idx, recorrido))

    def arrastrar(self, idx, recorrido):
        self.arrastre = (idx, self.inicio[idx], self.topes[idx]/recorrido)

    def mover(self, e):
        if self.arrastre:
            idx, inicio, factor = self.arrastre
            self.desplazar(idx, inicio+round((e.y-self.y_click)*factor)-self.inicio[idx])

    def soltar(self, e):
        self.arrastre = None

    def accion(self, e):
        for x, y, d, fin, funcion in reversed(self.zonas):
            if x <= e.x < d and y <= e.y < fin:
                return funcion

    def cursor(self, e):
        self.cv.configure(cursor='hand2' if self.accion(e) else '')

    def click(self, e):
        funcion = self.accion(e)
        self.y_click = e.y
        self.cv.focus_set()
        if funcion:
            funcion()

    def rueda(self, e):
        lado = int(e.x_root-self.winfo_rootx() >= self.lado)
        self.desplazar(lado, -3 if e.num == 4 or e.delta > 0 else 3)

    def desplazar(self, idx, paso):
        self.inicio[idx] = min(self.topes[idx], max(0, self.inicio[idx]+paso))
        self.dibujar()

    def limpiar(self):
        for e in self.entradas[:4]:
            e.delete(0, 'end')
        self.pendiente = None
        self.vaciar('Ingresá filtros o pulsá Buscar para ver el stock disponible.')

    def vaciar(self, estado):
        self.estado = estado
        self.filtro_activo = None
        self.filas = [self.filas[i] for i in self.orden]
        self.fuera = len(self.filas)
        self.marcadas = set(range(self.fuera))
        self.inicio = [0, 0]
        self.actualizar()

    def buscar(self, *_):
        filtros = tuple(e.get().strip() for e in self.entradas[:4])
        self.pendiente = filtros
        self.vaciar('Consultando stock…')
        if self.consulta is None:
            self.iniciar(filtros)

    def iniciar(self, filtros):
        # Solo se pasan datos simples entre hilos. Tk queda en el principal.
        salida = Queue()
        self.consulta = (filtros, salida)

        def consultar():
            try:
                salida.put((datos.buscar_en_hilo(filtros), None))
            except Exception as exc:
                salida.put((None, str(exc)))

        Thread(target=consultar, daemon=True).start()
        self.sondeo = self.after(40, self.recibir)

    def recibir(self):
        filtros, salida = self.consulta
        try:
            resultado, error = salida.get_nowait()
        except Empty:
            self.sondeo = self.after(40, self.recibir)
            return
        self.consulta = self.sondeo = None
        # Una búsqueda nueva sustituye a la anterior sin abrir dos sesiones DAO.
        if self.pendiente is None:
            return
        if filtros != self.pendiente:
            self.iniciar(self.pendiente)
            return
        self.pendiente = None
        if filtros != tuple(e.get().strip() for e in self.entradas[:4]):
            self.vaciar('Los filtros cambiaron. Pulsá Buscar para actualizar.')
            return
        if error is not None:
            self.vaciar('No se pudo consultar el stock.')
            messagebox.showerror('No se pudo consultar el stock', error)
            return
        self.filtro_activo = filtros
        resultados, self.tipo = resultado
        # Emparejar por los datos originales, nunca por posición en la consulta.
        # Si cambió el pedido, conservar la versión marcada para el control DAO.
        elegidas = [self.filas[i] for i in self.orden]
        faltan = Counter(f[:5] for f in elegidas)
        coinciden = []
        if faltan:
            for i, fila in enumerate(resultados):
                clave = fila[:5]
                if faltan[clave]:
                    coinciden.append(i)
                    faltan[clave] -= 1
        externas = []
        for fila in elegidas:
            if faltan[fila[:5]]:
                externas.append(fila)
                faltan[fila[:5]] -= 1
        self.fuera = len(externas)
        self.filas = externas + resultados
        self.marcadas = set(range(self.fuera))
        self.marcadas.update(self.fuera+i for i in coinciden)
        self.estado = 'Sin resultados'
        self.actualizar()

    def destroy(self):
        if self.sondeo is not None:
            self.after_cancel(self.sondeo)
        super().destroy()

    def alternar(self, i):
        if i < self.fuera:
            self.filas.pop(i)
            self.fuera -= 1
            self.marcadas = {j - (j > i) for j in self.marcadas if j != i}
        else:
            self.marcadas.symmetric_difference_update([i])
        self.actualizar()

    def todas(self):
        n = len(self.filas)
        if self.fuera == n:
            return
        self.marcadas = set(range(self.fuera if len(self.marcadas) == n else n))
        self.actualizar()

    def actualizar(self):
        self.orden = sorted(self.marcadas)
        self.pedidos = Counter(self.filas[i][4] for i in self.orden if self.filas[i][4] not in (None, ''))
        self.con_pedido = sum(self.pedidos.values())
        self.dibujar()

    def asignar(self, *_):
        if self.consulta is not None:
            messagebox.showinfo('Pedido', 'Esperá a que termine la búsqueda.')
            return
        try:
            nuevo = datos.pedido(self.numero.get().strip(), self.tipo)
        except ValueError as exc:
            messagebox.showwarning('Pedido', str(exc))
            return
        cambios = [self.filas[i][:5] for i in self.orden if self.filas[i][4] != nuevo]
        if not cambios:
            messagebox.showinfo('Pedido', 'No hay partidas seleccionadas con cambios.')
            return
        texto = (f'¿Asignar el pedido {nuevo} a {len(cambios)} partida(s)?\n'
                 f'Pedidos existentes a reemplazar: {self.con_pedido-self.pedidos.get(nuevo, 0)}')
        if not messagebox.askyesno('Confirmar asignación', texto, default='no'):
            return
        try:
            datos.guardar(cambios, nuevo, self.usuario)
        except Exception as exc:
            messagebox.showerror('No se pudo confirmar la asignación', str(exc))
        else:
            self.guardadas += len(cambios)
            messagebox.showinfo('Asignación', 'Cambios y auditoría guardados.')
            self.orden.clear()
            self.marcadas.clear()
            self.numero.set('')
            if self.filtro_activo == tuple(e.get().strip() for e in self.entradas[:4]):
                self.buscar()
            else:
                self.vaciar('Pulsá Buscar para consultar el stock.')

    def historial(self):
        try:
            filas = datos.historial()
        except Exception as exc:
            messagebox.showerror('Auditoría', str(exc))
            return
        ventana = tk.Toplevel(self, bg=PANEL)
        estilo = ttk.Style(ventana)
        estilo.theme_use("clam")
        estilo.configure("Treeview", background=PANEL, fieldbackground=PANEL, foreground=TEXTO, rowheight=29)
        estilo.configure("Treeview.Heading", background=CAB, foreground=TEXTO)
        ventana.title('Auditoría de pedidos · Últimos 500 cambios')
        ventana.geometry('1120x520')
        ventana.transient(self)
        vista = tabla(ventana, datos.CAMPOS[:4] + ('Anterior', 'Nuevo', 'Fecha y hora', 'Usuario'))
        vista.column('Fecha y hora', width=175)
        for fila in filas:
            vista.insert('', 'end', values=tuple('' if v is None else str(v) for v in fila))


if __name__ == '__main__':
    Panel().mainloop()
