"""Scaled Tk artwork and themed controls for the recovery workspace."""
from pathlib import Path
import tkinter as tk
from tkinter import ttk

from PIL import Image, ImageDraw, ImageTk


PAPER = '#ffffff'
PANEL = '#f6f8fa'
MINT = '#e6f6f3'
INK = '#142e43'
TEXT = '#30475a'
MUTED = '#596f80'
EDGE = '#dfe7ec'
BORDER = '#cdd9e1'
TEAL = '#087d72'
FOCUS = '#119d92'
WARN = '#a55512'
ERROR = '#b4333f'
DISABLED = '#899aa7'
ASSETS = Path(__file__).parent


def glyph(name, color, size):
    """Single-stroke icons on a 24 unit grid, rendered at the display scale."""
    im = Image.new('RGBA', (144, 144))
    pen = ImageDraw.Draw(im)

    def stroke(*points):
        pen.line([int(i * 6) for i in points], color, 11, joint='curve')
        for x, y in (points[:2], points[-2:]):
            pen.ellipse((x*6-5, y*6-5, x*6+5, y*6+5), color)

    def rect(x, y, w, h):
        pen.rounded_rectangle((6*x, 6*y, 6*(x+w), 6*(y+h)), 14, outline=color, width=11)

    if name == 'folder':
        stroke(3, 19, 2, 6, 3, 5, 9, 5, 11, 7, 20, 7, 21, 8, 21, 10)
        stroke(3, 19, 6, 10, 22, 10, 19, 19, 3, 19)
    elif name == 'file':
        stroke(5, 3, 14, 3, 19, 8, 19, 21, 5, 21, 5, 3)
        stroke(13, 3, 13, 9, 19, 9)
        stroke(9, 13, 15, 13)
        stroke(9, 17, 13, 17)
    elif name == 'sliders':
        for x, y in [(15, 7), (9, 17)]:
            stroke(3, y, x-3, y)
            stroke(x+3, y, 21, y)
            pen.ellipse(((x-3)*6, (y-3)*6, (x+3)*6, (y+3)*6), outline=color, width=11)
    elif name == 'book':
        stroke(12, 6, 8, 4.5, 2, 4.5, 2, 18, 8, 18, 12, 19.5, 16, 18, 22, 18, 22, 4.5, 16, 4.5, 12, 6, 12, 19)
    elif name == 'copy':
        rect(8, 8, 13, 14)
        stroke(5, 16, 3, 16, 3, 3, 15, 3, 15, 5)
    elif name == 'reset':
        pen.arc((22, 22, 122, 122), -135, 156, color, 11)
        stroke(3, 3, 3, 8, 8, 8)
    elif name == 'play':
        stroke(7, 4, 20, 12, 7, 20, 7, 4)
    elif name == 'search':
        pen.ellipse((15, 15, 109, 109), outline=color, width=12)
        stroke(15.5, 15.5, 21, 21)
    elif name == 'close':
        stroke(6, 6, 18, 18)
        stroke(6, 18, 18, 6)
    elif name == 'console':
        rect(1, 3, 22, 18)
        stroke(6, 9, 9, 12, 6, 15)
        stroke(12, 15, 17, 15)
    elif name == 'dot':
        pen.ellipse((6, 6, 138, 138), fill=color)
    else:
        raise ValueError(name)
    return im.resize((size, size), Image.Resampling.LANCZOS)


class Theme:
    def __init__(self, root):
        self.root = root
        dpi = max(1, root.winfo_fpixels('1i') / 96)
        self.scale = min(dpi, root.winfo_screenwidth()/816, root.winfo_screenheight()/694)
        self.images = []
        self.icons = {}
        self.style = style = ttk.Style(root)
        style.theme_use('clam')
        style.configure('.', font=self.font(14), foreground=TEXT, background=PAPER, focuscolor=TEAL)
        style.configure('TCheckbutton', padding=(0, self.px(4)), background=PANEL, focuscolor=TEAL)
        style.map('TCheckbutton', background=[('active', PANEL)],
                  foreground=[('disabled', DISABLED), ('active', TEAL)])
        self.checks()
        self.surface('Log', PANEL, PANEL, 11)
        self.surface('Banner', MINT, MINT, 14)
        self.surface('Path', PAPER, BORDER, 8, active=FOCUS)
        self.button_style('Primary', TEAL, '#06695f', PAPER, TEAL, 16, 12, True)
        self.button_style('Dark', INK, '#224960', PAPER, INK, 14, 9, True)
        self.button_style('Outline', PAPER, '#edf6f5', INK, BORDER, 14, 9)
        self.button_style('Plain', PAPER, '#edf3f6', TEXT, PAPER, 14, 7)
        self.button_style('Link', PANEL, '#e4eeef', MUTED, PANEL, 13, 5)
        self.button_style('Inline', PAPER, '#edf6f5', TEAL, PAPER, 13, 4)
        style.configure('Horizontal.TProgressbar', troughcolor=EDGE, background=TEAL,
                        borderwidth=0, lightcolor=TEAL, darkcolor=TEAL, thickness=self.px(3))
        style.layout('Vertical.TScrollbar', [('Vertical.Scrollbar.trough', {'sticky': 'ns', 'children': [
            ('Vertical.Scrollbar.thumb', {'expand': True, 'sticky': 'nswe'})]})])
        style.configure('Vertical.TScrollbar', troughcolor=PANEL, bordercolor=PANEL, background=BORDER,
                        lightcolor=BORDER, darkcolor=BORDER, arrowsize=self.px(7), gripcount=0)
        style.map('Vertical.TScrollbar', background=[('active', DISABLED)],
                  lightcolor=[('active', DISABLED)], darkcolor=[('active', DISABLED)])

    def px(self, value):
        return round(value * self.scale)

    def font(self, size, bold=False, face='Microsoft YaHei UI'):
        return face, -self.px(size), 'bold' if bold else 'normal'

    def photo(self, im):
        img = ImageTk.PhotoImage(im, master=self.root)
        self.images.append(img)
        return img

    def asset(self, filename, w, h):
        with Image.open(ASSETS / filename) as im:
            return self.photo(im.convert('RGBA').resize((self.px(w), self.px(h)), Image.Resampling.LANCZOS))

    def narrow_art(self):
        # Keep the layer stack clear of the text and buttons on small windows.
        with Image.open(ASSETS / 'layers.png') as source:
            w, h = self.px(179), self.px(108)
            art = source.resize((w, h), Image.Resampling.LANCZOS)
            # Feather the upper and lower edges into the banner.
            mask = Image.new('L', (1, h))
            mask.putdata([min(255, round(2100*min(y, h-1-y)/h)) for y in range(h)])
            bg = Image.new('RGB', art.size, MINT)
            bg.paste(art, (0, 0), mask.resize(art.size))
            return self.photo(bg)

    def icon(self, name, color, size=18, gap=0):
        key = name, color, size, gap
        if key not in self.icons:
            icon = glyph(name, color, self.px(size))
            padded = Image.new('RGBA', (icon.width+self.px(gap), icon.height))
            padded.paste(icon, (0, 0))
            self.icons[key] = self.photo(padded)
        return self.icons[key]

    def tile(self, fill, edge, radius, weight=1, size=None, checked=False):
        # Only the corners have a fixed size. Tk stretches the center and edges.
        # Tk tiles the middle region. Tiny tiles are expensive on large panels.
        width = self.px(size or (2*radius+6))
        n = width*4
        img = Image.new('RGBA', (n, n))
        pen = ImageDraw.Draw(img)
        pen.rounded_rectangle((0, 0, n-1, n-1), self.px(radius)*4, fill, edge, round(4*weight*self.scale))
        if checked:
            pen.line([(round(x*n), round(y*n)) for x, y in ((.23, .5), (.42, .69), (.78, .3))],
                     PAPER, round(n*.12), joint='curve')
        return self.photo(img.resize((width, width), Image.Resampling.LANCZOS))

    def checks(self):
        def check(fill, edge, selected=False):
            return self.tile(fill, edge, 4, 1.3, 17, selected)
        self.style.element_create('Box.indicator', 'image', check(PAPER, '#a8bac6'),
                                  ('disabled', 'selected', check(DISABLED, DISABLED, True)),
                                  ('disabled', check(PANEL, BORDER)),
                                  ('active', 'selected', check('#08685e', '#08685e', True)),
                                  ('selected', check(TEAL, TEAL, True)), ('active', check(MINT, TEAL)))
        self.style.layout('TCheckbutton', [('Checkbutton.padding', {'sticky': 'nswe', 'children': [
            ('Box.indicator', {'side': 'left', 'sticky': ''}),
            ('Checkbutton.focus', {'side': 'left', 'children': [('Checkbutton.label', {'sticky': 'w'})]})]})])

    def surface(self, name, fill, edge, radius, active=None):
        size = 2*radius + (20 if active else 90)
        states = [('focus', self.tile(fill, active, radius, 1.7, size))] if active else []
        self.style.element_create(name+'.surface', 'image', self.tile(fill, edge, radius, size=size), *states,
                                  border=self.px(radius+1), padding=self.px(radius+1), sticky='nsew')
        self.style.layout(name+'.TFrame', [(name+'.surface', {'sticky': 'nsew'})])

    def button_style(self, name, fill, hover, ink, edge, size, pady, bold=False):
        border = fill != edge
        flat = name in ('Link', 'Plain', 'Inline')
        def bg(color, outline=None, weight=1):
            return self.tile(color, outline or (edge if border else color), 8, weight)
        self.style.element_create(name+'.shape', 'image', bg(fill),
                                  ('disabled', bg('#dfe8ed' if ink == PAPER else fill)),
                                  ('pressed', bg(TEAL if ink == PAPER else '#dceceb')),
                                  ('focus', bg(hover, '#60bfaf' if ink == PAPER else FOCUS, 2)),
                                  ('active', bg(hover)), border=self.px(9), padding=0, sticky='nsew')
        key = name+'.TButton'
        self.style.layout(key, [(name+'.shape', {'sticky': 'nsew', 'children': [
            ('Button.padding', {'sticky': 'nsew', 'children': [('Button.label', {'sticky': 'nsew'})]})]})])
        self.style.configure(key, font=self.font(size, bold), foreground=ink, anchor='center', width=0,
                             padding=(self.px(6 if flat else 16), self.px(pady)))
        self.style.map(key, foreground=[('disabled', DISABLED), ('pressed', PAPER if ink == PAPER else TEAL)])

    def button(self, parent, text, command, kind='Outline', icon=None):
        style = kind+'.TButton'
        images = ()
        if icon:
            size = 16 if kind in ('Link', 'Inline') else 18
            gap = 7 if text else 0
            images = (self.icon(icon, self.style.lookup(style, 'foreground'), size, gap),
                      'disabled', self.icon(icon, DISABLED, size, gap))
        if isinstance(parent, tk.Frame):
            # Tk paints a button's transparent corners in the style's background.
            variant = 'On'+parent['background'][1:]+'.'+style
            self.style.configure(variant, background=parent['background'])
            self.style.map(variant, background=[('!disabled', parent['background']),
                                                ('disabled', parent['background'])])
            style = variant
        button = ttk.Button(parent, text=text, style=style, image=images, compound='left',
                            command=command, cursor='hand2')

        def activate(event):
            button.invoke()
            return 'break'

        button.bind('<Return>', activate)
        return button

    def label(self, parent, text='', size=14, color=INK, bold=False, bg=PAPER, **kwargs):
        return tk.Label(parent, text=text, bg=bg, fg=color, font=self.font(size, bold),
                        padx=0, pady=0, borderwidth=0, anchor='w', justify='left', **kwargs)
