"""Interactive ES-style calculator face. Uses Tk only, with a live 96 × 32 LCD."""
from math import cos, gcd, radians
import tkinter as tk
from tkinter import font, ttk


# The physical layout is independent of the electrical rows/columns in keypad.py.
# Each entry contains the matrix name, cap, Shift, Alpha and base-mode legends.
FUNCTIONS = (
    (('CALC', 'CALC', 'SOLVE', '='), ('INTEGRAL', '∫', 'd/dx', ':'),
     None, None, ('RECIP', 'x⁻¹', 'x!'), ('LOGBASE', 'log', 'Σ')),
    (('FRAC', 'fraction', '▭ ▭/▭'), ('SQRT', '√', '³√□'),
     ('SQUARE', 'x²', 'x³', '', 'DEC'), ('POWER', 'x', 'ˣ√□', '', 'HEX'),
     ('LOG', 'log', '10ˣ', '', 'BIN'), ('LN', 'ln', 'eˣ', '', 'OCT')),
    (('NEG', '(−)', '∠', 'A'), ('DMS', '° ′ ″', '←', 'B'),
     ('HYP', 'hyp', 'Abs', 'C'), ('SIN', 'sin', 'sin⁻¹', 'D'),
     ('COS', 'cos', 'cos⁻¹', 'E'), ('TAN', 'tan', 'tan⁻¹', 'F')),
    (('RCL', 'RCL', 'STO'), ('ENG', 'ENG', '←', 'i'), ('LPAREN', '(', '%'),
     ('RPAREN', ')', ',', 'X'), ('SD', 'S⇔D', 'a b/c', 'Y'), ('MPLUS', 'M+', 'M−', 'M')),
)
NUMBERS = (
    (('7', '7', 'CONST'), ('8', '8', 'CONV'), ('9', '9', 'CLR'),
     ('DEL', 'DEL', 'INS'), ('AC', 'AC', 'OFF')),
    (('4', '4', 'MATRIX'), ('5', '5', 'VECTOR'), ('6', '6'),
     ('MUL', '×', 'nPr'), ('DIV', '÷', 'nCr')),
    (('1', '1', 'STAT'), ('2', '2', 'CMPLX'), ('3', '3', 'BASE'),
     ('PLUS', '+', 'Pol'), ('MINUS', '−', 'Rec')),
    (('0', '0', 'Rnd'), ('DOT', '·', 'Ran#', 'RanInt'), ('EXP', '×10ˣ', 'π', 'e'),
     ('ANS', 'Ans', 'DRG▶'), ('EQ', '=')),
)

GOLD, PINK, BLUE, WHITE = '#f5d681', '#f48ca8', '#77c8ed', '#fafafa'
LCD_OFF, LCD_ON = '#c9dfdf', '#142326'
_RGB = [bytes.fromhex(c[1:]) for c in (LCD_OFF, LCD_ON)]
# One framebuffer byte expands into eight LCD pixels, most significant first.
_LCD = tuple(b''.join(_RGB[(byte >> bit) & 1] for bit in range(7, -1, -1))
             for byte in range(256))


class CalculatorFace(tk.Canvas):
    WIDTH, HEIGHT = 428, 750

    def __init__(self, parent, command, hint):
        background = ttk.Style(parent).lookup('TFrame', 'background') or '#efefef'
        super().__init__(parent, width=self.WIDTH, height=self.HEIGHT,
                         background=background, borderwidth=0, highlightthickness=0,
                         takefocus=True)
        self.command = command
        self.hint = hint
        self.key_bounds = {}
        self.lights = {}
        self.held = set()
        self.hover = self.down = None
        self.data = bytes(512)
        self.face = 'Segoe UI' if self.tk.call('tk', 'windowingsystem') == 'win32' else 'DejaVu Sans'
        self._source = tk.PhotoImage(master=self, width=96, height=32)
        self.image = tk.PhotoImage(master=self)
        self._scaled = tk.PhotoImage(master=self)
        self._fonts = {}
        self._layout = None
        self.bind('<Configure>', self._resize)
        self.bind('<Motion>', self._motion)
        self.bind('<Leave>', lambda event: self._highlight(None))
        self.bind('<ButtonPress-1>', self._press)
        self.bind('<ButtonRelease-1>', self._release)

    def _resize(self, event):
        scale = min(event.width / self.WIDTH, event.height / self.HEIGHT, 1.4)
        if scale < .25 or (event.width, event.height) == self._layout:
            return
        self._layout = (event.width, event.height)
        self.scale = scale
        self.dx = (event.width - self.WIDTH * scale) / 2
        self.dy = (event.height - self.HEIGHT * scale) / 2
        self.delete('all')
        self.key_bounds.clear()
        self.lights.clear()
        self._fonts.clear()
        self._draw()
        self._paint_lcd()
        for key in self.held:
            self._light(key)

    def _xy(self, x, y):
        return round(self.dx + self.scale * x), round(self.dy + self.scale * y)

    def _box(self, x, y, w, h, radius, fill, outline='', **options):
        x1, y1 = self._xy(x - w/2, y - h/2)
        x2, y2 = self._xy(x + w/2, y + h/2)
        r = round(radius * self.scale)
        return self.create_polygon(x1+r,y1, x2-r,y1, x2,y1, x2,y1+r, x2,y2-r, x2,y2,
                                   x2-r,y2, x1+r,y2, x1,y2, x1,y2-r, x1,y1+r, x1,y1,
                                   smooth=True, splinesteps=12, fill=fill, outline=outline,
                                   **options)

    def _text(self, x, y, text, size, color=WHITE, style='normal', fit=100):
        px = max(7, round(size * self.scale))
        while True:
            spec = (self.face, -px, style)
            if spec not in self._fonts:
                self._fonts[spec] = font.Font(self, font=spec)
            face = self._fonts[spec]
            if px <= 7 or face.measure(text) <= fit * self.scale:
                return self.create_text(*self._xy(x, y), text=text, font=face, fill=color)
            px -= 1

    def _legend(self, x, y, shift='', alpha='', base='', width=54):
        second = alpha or base
        if second:
            # Keep both secondary functions centred together above the key.
            split = len(shift) / (len(shift) + len(second))
            span = min(width, (len(shift) + len(second)) * 7.5 + 5)
            self._text(x-span*(1-split)/2, y, shift, 12, GOLD, fit=span*split-1)
            self._text(x+span*split/2+1, y, second, 12, PINK if alpha else BLUE,
                       fit=span*(1-split)-1)
        elif shift:
            self._text(x, y, shift, 12, GOLD, fit=width)

    def _add_key(self, name, x, y, w, h, radius):
        self.key_bounds[name] = (*self._xy(x-w/2, y-h/2), *self._xy(x+w/2, y+h/2))
        self.lights[name] = self._box(x, y, w, h, radius, '', state='hidden', width=2)

    def _scientific(self, name, cap, x, y):
        def slot(dx, dy, w, h, filled=False):
            self.create_rectangle(*self._xy(x+dx-w/2,y+dy-h/2),
                                  *self._xy(x+dx+w/2,y+dy+h/2),
                                  fill=WHITE if filled else '', outline=WHITE)
        if name == 'FRAC':
            slot(0, -6, 12, 5, True)
            slot(0, 6, 12, 5)
            self.create_line(*self._xy(x-11,y), *self._xy(x+11,y), fill=WHITE)
        elif name == 'INTEGRAL':
            self._text(x-6, y, '∫', 23)
            slot(3, -7, 5, 4)
            slot(-13, 7, 5, 4)
            slot(11, 1, 10, 6, True)
        elif name == 'LOGBASE':
            self._text(x-8, y-1, 'log', 16)
            slot(9, 7, 5, 5)
            slot(16, -2, 7, 8)
        elif name == 'SQRT':
            self.create_line(*self._xy(x-15,y), *self._xy(x-12,y),
                             *self._xy(x-8,y+8), *self._xy(x-4,y-9),
                             *self._xy(x+14,y-9), width=1.5, fill=WHITE)
            slot(5, 1, 10, 10, True)
        elif name == 'POWER':
            self._text(x-4, y+1, 'x', 21, style='italic')
            slot(8, -6, 7, 6, True)
        else:
            power = name in ('SQUARE', 'RECIP')
            self._text(x, y, cap, 21 if power else 17, style='italic' if power else 'normal', fit=46)

    def _key(self, x, y, key, numeric=False):
        name, cap, *legends = key
        green = name in ('AC', 'DEL')
        w, h, r = (64, 43, 13) if numeric else (54, 32, 9)
        self._legend(x, y-h/2-9, *legends, width=w)
        if green:
            edge, lip, body, shade = '#d7ed88', '#b9d355', '#9dbd39', '#63811c'
        elif numeric:
            edge, lip, body, shade = '#aeadaf', '#818184', '#68686b', '#39393c'
        else:
            edge, lip, body, shade = '#727275', '#4b4b4e', '#38383b', '#161618'
        self._box(x, y+1, w+3, h+4, r+2, '#111113', '#414144')
        self._box(x, y+1, w, h, r, shade)
        self._box(x, y-1, w-1, h-2, r, lip, edge)
        self._box(x+.5, y, w-3, h-4, r-1, body)
        # A small highlight on the top edge and a shadow at the foot of the cap.
        self.create_line(*self._xy(x-w/2+r, y-h/2+1), *self._xy(x+w/2-r, y-h/2+1),
                         fill=edge)
        self.create_line(*self._xy(x-w/2+r, y+h/2-2), *self._xy(x+w/2-r, y+h/2-2),
                         fill=shade)
        if numeric:
            size = 23 if green or name == 'ANS' else 20 if name == 'EXP' else 31
            self._text(x, y-1, cap, size, fit=w-6)
        else:
            self._scientific(name, cap, x, y)
        self._add_key(name, x, y, w, h, r)

    def _metal(self, name, x, y, direction=None):
        if direction:
            dx, dy = direction
            w, h = (44, 30) if dx else (30, 42)
            self._box(x, y+1, w+3, h+3, 13, '#0c0c0d')
            self._box(x, y-1, w, h, 17, '#666669', '#acacae')
            self._box(x, y+1, w-3, h-4, 16, '#848486')
            self.create_polygon(*self._xy(x+dx*6,y+dy*6),
                                *self._xy(x-dx*3+dy*6,y-dy*3+dx*6),
                                *self._xy(x-dx*3-dy*6,y-dy*3-dx*6), fill='#323234')
            self._add_key(name,x,y,w,h,12)
        else:
            self.create_oval(*self._xy(x-19,y-18), *self._xy(x+19,y+20),
                             fill='#101011', outline='#49494c')
            # A conical highlight gives the four small buttons a brushed finish.
            bounds = (*self._xy(x-16,y-16), *self._xy(x+16,y+16))
            self.create_oval(*bounds, fill='#777779', outline='#b8b8bc')
            for angle in range(0, 360, 8):
                shade = int(125 + 39*cos(radians(4*angle+22)) + 13*cos(radians(angle-118)))
                self.create_arc(*bounds, start=angle, extent=9, style='pieslice',
                                fill=f'#{shade:02x}{shade:02x}{shade+3:02x}', outline='')
            self.create_oval(*bounds, outline='#585859')
            self._add_key(name, x, y, 36, 36, 18)

    def _draw(self):
        for inset, color in enumerate(('#111113','#09090a','#545457','#424246','#353538','#2c2c2e')):
            self._box(214,375,426-3*inset,748-3*inset,36-2*inset,color)
        self._text(68, 23, 'fxES LAB', 17, '#e2e2e3', 'bold italic')
        self._text(361, 23, 'nX-U8/100', 13, '#d7d7d8')
        self._box(214,109,404,150,12,'#171719','#424244')
        self._box(214,108,396,141,9,'#09090a')
        self._box(214,109,390,134,6,LCD_OFF,'#8fa5a5')
        self.create_image(*self._xy(214,109), image=self.image)
        for x in (83,345):
            self._box(x,232,94,36,17,'#1c1c1e','#565659')
        for x, name, color in [(53,'SHIFT',GOLD),(113,'ALPHA',PINK),(315,'MODE',WHITE),(375,'ON',WHITE)]:
            if name=='MODE':
                self._text(x-17,203,'MODE',10,fit=31)
                self._text(x+16,203,'SETUP',10,GOLD,fit=33)
            else:
                self._text(x,203,name,12,color)
            self._metal(name,x,232)
        self._box(214,258,109,83,30,'#1b1b1d','#48484a')
        for dx in (-1,1):
            for dy in (-1,1):
                self.create_line(*self._xy(214+dx*11,258+dy*11),
                                 *self._xy(214+dx*41,258+dy*38),width=6,fill='#323235')
        self._box(214,258,52,52,25,'#28282b','#131315')
        self._box(214,258,19,19,9,'#19191b','#454549')
        for name,dx,dy in [('UP',0,-1),('DOWN',0,1),('LEFT',-1,0),('RIGHT',1,0)]:
            self._metal(name,214+45*dx,258+29*dy,(dx,dy))
        for row, keys in enumerate(FUNCTIONS):
            for col,key in enumerate(keys):
                if key:self._key(54+64*col,299+54*row,key)
        for row,keys in enumerate(NUMBERS):
            for col,key in enumerate(keys):
                self._key(60+77*col,527+62*row,key,True)

    def display(self, data):
        if data != self.data:
            self.data = data
            if self._layout:self._paint_lcd()

    def _paint_lcd(self):
        raw = b'P6\n96 32\n255\n' + b''.join(_LCD[b] for i,b in enumerate(self.data) if i%16<12)
        # Reuse the same Tcl images. Replacing the image on each frame makes
        # Tk invalidate the canvas and redraw all the calculator controls.
        self.tk.call(self._source, 'put', raw, '-format', 'PPM')
        factor = max(1, int(16*self.scale))
        common = gcd(factor, 4)
        zoom, shrink = factor//common, 4//common
        dest = self.image if shrink==1 else self._scaled
        self.tk.call(dest, 'copy', self._source, '-zoom', zoom, zoom, '-shrink')
        if shrink != 1:
            self.tk.call(self.image, 'copy', dest, '-subsample', shrink, shrink, '-shrink')

    def _hit(self,event):
        for name,(x1,y1,x2,y2) in self.key_bounds.items():
            if x1<=event.x<=x2 and y1<=event.y<=y2:return name

    def _light(self,name):
        if name not in self.lights:return
        color = '#c7ed64' if name in self.held else GOLD if name==self.down else '#eef5ff'
        visible = name in self.held or name in (self.hover,self.down)
        self.itemconfigure(self.lights[name], state='normal' if visible else 'hidden', outline=color)

    def pressed(self,keys):
        changed = self.held ^ keys
        self.held = keys
        for name in changed:self._light(name)

    def _highlight(self,name):
        if name == self.hover:return
        old,self.hover = self.hover,name
        self._light(old)
        self._light(name)
        self.config(cursor='hand2' if name else '')
        self.hint(name)

    def _motion(self,event):
        self._highlight(self._hit(event))

    def _press(self,event):
        self.focus_set()
        self.down = self._hit(event)
        self._light(self.down)

    def _release(self,event):
        key,self.down = self.down,None
        self._light(key)
        if key and key == self._hit(event):self.command(key)
