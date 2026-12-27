"""ConstructRecover desktop workspace. All Tk updates stay on the main thread."""
from __future__ import annotations

import os
from pathlib import Path
from queue import Empty, Queue
import threading
import tkinter as tk
from tkinter import filedialog, messagebox, ttk

from recover_app import VERSION, Options, process
from ui_theme import (ASSETS, EDGE, ERROR, INK, MINT, MUTED, PANEL,
                      PAPER, TEAL, TEXT, WARN, Theme)


FILTERS = {
    'input': '*.js *.json *.zip *.nw *.html *.caproj *.capx *.c3p *.c3proj',
    'reference': '*.caproj *.capx *.zip *.c3p *.c3proj',
    'refs': '*.js *.json', 'mapping': '*.json',
    'addon': '*.c2addon *.c3addon *.js *.xml *.zip',
}
ADVANCED = (
    ('reference', '同源参考工程', 'CAPROJ、CAPX 或 C3P', [('选择文件', 'reference')]),
    ('addons', '扩展目录或文件', '插件、行为或效果', [('文件夹', 'folder'), ('文件', 'addon')]),
    ('sdk', 'C2 运行库', '安装目录或 exporters/html5', [('选择目录', 'folder')]),
    ('refs', '指定引用表', 'JS 文件或 JSON 数组', [('选择文件', 'refs')]),
    ('mapping', '扩展映射 JSON', '组件与条件、动作、表达式映射', [('选择文件', 'mapping')]),
)
DEFAULTS = dict(archive=False, capx=True, addon_pack=True, guards=True, local_preview=False)


def path_value(value):
    value = value.strip().strip('"')
    return Path(value).expanduser() if value else None


def pick(parent, var, mode):
    if mode == 'folder':
        path = filedialog.askdirectory(parent=parent, title='选择文件夹')
    else:
        path = filedialog.askopenfilename(parent=parent, title='选择文件',
                                          filetypes=[('可用文件', FILTERS[mode]), ('全部文件', '*.*')])
    if path:
        var.set(os.path.normpath(path))


class Workspace:
    def __init__(self, win, args):
        self.win, self.args = win, args
        self.ui = t = Theme(win)
        u = t.px
        win.title('ConstructRecover  ·  Construct 2 / 3 工程恢复')
        win.configure(bg=PAPER)
        if os.name == 'nt':
            win.iconbitmap(default=str(ASSETS / 'icon.ico'))
        self.queue = Queue()
        self.jobs, self.outputs, self.controls = [], [], []
        self.missing = set()
        self.busy = False
        self.source = tk.StringVar(win, str(args.inputs[0]) if args.inputs else '')
        self.dest = tk.StringVar(win, str(args.output or ''))
        self.extra = {key: str(getattr(args, key) or '') for key, *_ in ADVANCED}
        self.flags = {key: tk.BooleanVar(win, value) for key, value in dict(
            archive=args.zip, capx=not args.no_capx, addon_pack=not args.no_addon_pack,
            guards=not args.no_guards, local_preview=args.local_preview).items()}
        screen_w, screen_h = win.winfo_screenwidth(), win.winfo_screenheight()
        width, height = min(u(994), screen_w-u(24)), min(u(664), screen_h-u(88))
        self.compact = height < u(632)
        self.margin = u(20 if self.compact else 28)
        self.header()
        win.columnconfigure(0, weight=1)
        win.rowconfigure(2, weight=1)
        work = tk.Frame(win, bg=PAPER)
        work.grid(row=2, column=0, sticky='nsew', padx=self.margin, pady=self.margin)
        work.columnconfigure(0, weight=1)
        work.rowconfigure(4, weight=1)
        self.project(work)
        self.activity(work)
        tk.Frame(win, width=1, bg=EDGE).grid(row=2, column=1, sticky='ns')
        self.inspector()
        win.protocol('WM_DELETE_WINDOW', self.close)
        win.bind('<Return>', self.enter)
        win.bind('<F1>', lambda e: self.help())
        win.update_idletasks()
        win.minsize(min(width, u(790)), min(height, u(600 if self.compact else 626)))
        win.geometry(f'{width}x{height}+{(screen_w-width)//2}+{max(0, (screen_h-height-u(60))//2)}')

    def header(self):
        t, u = self.ui, self.ui.px
        bar = tk.Frame(self.win, bg=PAPER, padx=self.margin, pady=u(9 if self.compact else 16))
        bar.grid(row=0, column=0, columnspan=3, sticky='ew')
        t.label(bar, image=t.asset('icon.ico', 36, 36)).pack(side='left')
        brand = t.label(bar, 'ConstructRecover')
        brand.configure(font=t.font(22, face='Segoe UI Semibold'))
        brand.pack(side='left', padx=(u(10), u(11)))
        version = t.label(bar, 'v'+VERSION, 13, MUTED)
        version.configure(font=t.font(14, face='Segoe UI'))
        version.pack(side='left', pady=(u(5), 0))
        t.button(bar, '使用说明', self.help, 'Plain', 'book').pack(side='right')
        tk.Frame(bar, bg=EDGE, width=1, height=u(18)).pack(side='right', padx=u(12))
        self.advanced_button = t.button(bar, '高级选项', self.advanced, 'Plain', 'sliders')
        self.advanced_button.pack(side='right')
        self.controls.append(self.advanced_button)
        self.update_advanced()
        tk.Frame(self.win, bg=EDGE, height=1).grid(row=1, column=0, columnspan=3, sticky='ew')

    def project(self, work):
        t, u = self.ui, self.ui.px
        height = 144 if self.compact else 180
        hero = ttk.Frame(work, style='Banner.TFrame', height=u(height))
        hero.grid(row=0, column=0, sticky='ew', pady=(0, u(14 if self.compact else 22)))
        art = t.asset('layers.png', round(height*5/3), height)
        narrow = t.narrow_art()
        picture = t.label(hero, image=art)
        picture.place(relx=1, rely=.5, anchor='e')

        def fit(event):
            picture.configure(image=narrow if event.width < u(568) else art,
                              bg=MINT if event.width < u(568) else PAPER)

        hero.bind('<Configure>', fit)
        area = tk.Frame(hero, bg=MINT)
        area.place(x=u(24), rely=.5, anchor='w')
        t.label(area, '选择导出项目', 25, INK, True, MINT).pack(anchor='w')
        t.label(area, '自动识别 Construct 2 / 3 导出格式', 13, '#426563', bg=MINT).pack(
            anchor='w', pady=(u(4), u(12 if self.compact else 19)))
        actions = tk.Frame(area, bg=MINT)
        actions.pack(anchor='w')
        for title, mode, icon, kind in [('选择文件夹', 'folder', 'folder', 'Dark'), ('选择文件', 'input', 'file', 'Outline')]:
            button = t.button(actions, title, lambda m=mode: pick(self.win, self.source, m), kind, icon)
            button.pack(side='left', padx=(0, u(10)))
            self.controls.append(button)
        self.input = self.field(work, 1, '输入路径', self.source, '粘贴导出目录、ZIP、CAPROJ、CAPX 或 C3P 路径')
        self.field(work, 2, '保存位置', self.dest, '默认在输入旁新建结果目录', [('浏览', 'folder')])
        self.source.trace_add('write', self.source_changed)

    def field(self, parent, row, title, var, hint, picks=()):
        t, u = self.ui, self.ui.px
        main = parent.winfo_toplevel() == self.win
        line = tk.Frame(parent, bg=PAPER)
        line.grid(row=row, column=0, sticky='ew', pady=(0, u(10 if self.compact else 14)))
        line.columnconfigure(1, weight=1)
        label = t.label(line, title, 14, TEXT, main)
        label.grid(row=0, column=0, sticky='w', padx=(0, u(15)))
        if not main:
            line.columnconfigure(0, minsize=u(124))
        box = ttk.Frame(line, style='Path.TFrame', height=u(40))
        box.grid(row=0, column=1, sticky='ew')
        box.grid_propagate(False)
        box.columnconfigure(0, weight=1)
        box.rowconfigure(0, weight=1)
        entry = tk.Entry(box, width=1, textvariable=var, fg=INK, bg=PAPER, borderwidth=0,
                         font=t.font(14), highlightthickness=0, selectbackground=TEAL,
                         disabledbackground=PAPER, disabledforeground=MUTED, insertbackground=TEAL)
        entry.grid(row=0, column=0, sticky='ew', padx=(u(13), u(6)))
        label.bind('<Button-1>', lambda e: entry.focus_set())
        placeholder = t.label(entry, hint, 13, '#6c7f90')
        placeholder.configure(cursor='xterm')
        placeholder.bind('<Button-1>', lambda e: entry.focus_set())
        clear = t.button(box, '', lambda: (var.set(''), entry.focus_set()), 'Inline', 'close')
        clear.grid(row=0, column=1, padx=(0, u(5)))
        controls = [entry, clear]
        for i, (caption, mode) in enumerate(picks, 2):
            btn = t.button(box, caption, lambda m=mode: pick(parent.winfo_toplevel(), var, m),
                           'Inline', 'folder' if main else None)
            btn.grid(row=0, column=i, padx=(0, u(6)))
            controls.append(btn)
        if main:
            self.controls.extend(controls)

        def refresh(*_):
            focused = entry.focus_get() == entry
            box.state(['focus' if focused else '!focus'])
            if var.get():
                clear.grid()
                placeholder.place_forget()
                if not focused:
                    entry.xview_moveto(1)
            else:
                clear.grid_remove()
                if focused:
                    placeholder.place_forget()
                else:
                    placeholder.place(relwidth=1, rely=.5, anchor='w')

        entry.bind('<FocusIn>', refresh)
        entry.bind('<FocusOut>', refresh)
        entry.bind('<Configure>', lambda e: entry.xview_moveto(1) if var.get() and entry.focus_get() != entry else None)
        token = var.trace_add('write', refresh)
        entry.bind('<Destroy>', lambda e: var.trace_remove('write', token))
        refresh()
        return entry

    def inspector(self):
        t, u = self.ui, self.ui.px
        compact = self.compact
        rail = tk.Frame(self.win, bg=PANEL, width=u(290))
        rail.grid(row=2, column=2, sticky='nsew')
        rail.pack_propagate(False)
        stack = tk.Frame(rail, bg=PANEL)
        stack.pack(fill='both', expand=True, padx=u(24), pady=self.margin)
        row = tk.Frame(stack, bg=PANEL)
        row.pack(fill='x', pady=(0, u(6 if compact else 10)))
        t.label(row, '恢复选项', 18, INK, True, PANEL).pack(side='left')
        reset = t.button(row, '恢复默认', self.reset_flags, 'Link', 'reset')
        reset.pack(side='right')
        self.controls.append(reset)

        def check(key, title):
            box = ttk.Checkbutton(stack, text='  '+title, variable=self.flags[key], cursor='hand2')
            box.pack(anchor='w', pady=u(1 if compact else 2))
            self.controls.append(box)

        def section(text, note=''):
            gap = u(9 if compact else 14)
            tk.Frame(stack, bg=EDGE, height=1).pack(fill='x', pady=(gap, gap))
            group = tk.Frame(stack, bg=PANEL)
            group.pack(fill='x', pady=(0, u(3 if compact else 6)))
            title = t.label(group, text, bg=PANEL)
            title.configure(font=t.font(16, face='Segoe UI Semibold'))
            title.pack(side='left')
            if note:
                t.label(group, note, 12, MUTED, bg=PANEL).pack(side='left', padx=u(9), pady=(u(2), 0))

        check('archive', '生成工程 ZIP')
        t.label(stack, '将工程和报告打包到一起', 13, MUTED, bg=PANEL).pack(anchor='w', padx=u(27))
        section('Construct 2')
        check('capx', '生成 CAPX 单文件')
        check('addon_pack', '打包兼容扩展')
        check('guards', '启用缺参保护')
        section('Construct 3', '试验功能')
        check('local_preview', '另存本地预览副本')
        t.label(stack, '禁用已识别的网页跳转和\nAJAX 网址请求。', 13, MUTED,
                bg=PANEL, wraplength=u(208)).pack(anchor='w', padx=(u(27), 0))
        self.start = t.button(stack, '开始恢复', self.run, 'Primary', 'play')
        self.inspect = t.button(stack, '仅分析', lambda: self.run(True), 'Outline', 'search')
        self.inspect.pack(side='bottom', fill='x', before=row)
        self.start.pack(side='bottom', fill='x', pady=(0, u(10)), before=row)
        self.controls.extend((self.start, self.inspect))

    def activity(self, work):
        t, u = self.ui, self.ui.px
        row = tk.Frame(work, bg=PAPER)
        row.grid(row=3, column=0, sticky='ew', pady=(u(2 if self.compact else 9), u(10)))
        t.label(row, '运行记录', 17, INK, True).pack(side='left')
        self.status = t.label(row, size=13, compound='left')
        self.status.pack(side='left', padx=u(14))
        self.set_status('等待输入')
        self.open_button = t.button(row, '打开结果目录', self.open_output, 'Inline', 'folder')
        self.copy_button = t.button(row, '复制', self.copy_log, 'Inline', 'copy')
        self.copy_timer = None
        self.copy_button.bind('<Destroy>', self.reset_copy)
        panel = ttk.Frame(work, style='Log.TFrame')
        panel.grid(row=4, column=0, sticky='nsew')
        self.empty = tk.Frame(panel, bg=PANEL)
        self.empty.place(relx=.5, rely=.5, anchor='center')
        t.label(self.empty, image=t.icon('console', '#8ca5b5', 33), bg=PANEL).pack(pady=(0, u(9)))
        t.label(self.empty, '选择项目后，可先点「仅分析」检查依赖', 14, MUTED, bg=PANEL).pack()
        self.progress = ttk.Progressbar(panel, mode='indeterminate')
        self.logs = tk.Frame(panel, bg=PANEL)
        self.log = tk.Text(self.logs, bg=PANEL, fg=TEXT, font=t.font(13), state='disabled',
                           relief='flat', borderwidth=0, highlightthickness=0, wrap='char',
                           width=1, height=1, spacing3=u(5), selectbackground=TEAL, undo=False)
        scroll = ttk.Scrollbar(self.logs, command=self.log.yview)
        self.log.configure(yscrollcommand=scroll.set)
        scroll.pack(side='right', fill='y', padx=(u(6), 0))
        self.log.pack(expand=True, fill='both')
        for name, color in [('result', TEAL), ('error', ERROR), ('warn', WARN), ('heading', INK)]:
            self.log.tag_configure(name, foreground=color, font=t.font(13, name == 'heading'))
        self.log.bind('<Tab>', lambda e: self.move_focus(e, True))
        self.log.bind('<Shift-Tab>', lambda e: self.move_focus(e, False))

    def move_focus(self, event, forward):
        (event.widget.tk_focusNext() if forward else event.widget.tk_focusPrev()).focus_set()
        return 'break'

    def reset_flags(self):
        for key, value in DEFAULTS.items():
            self.flags[key].set(value)

    def update_advanced(self):
        count = sum(bool(s.strip()) for s in self.extra.values())
        self.advanced_button.configure(text='高级选项' + (f' ({count})' if count else ''))

    def dialog(self, title, width):
        t, u = self.ui, self.ui.px
        win = tk.Toplevel(self.win, bg=PAPER)
        win.withdraw()
        win.title(title)
        win.transient(self.win)
        win.resizable(False, False)
        content = tk.Frame(win, bg=PAPER, width=u(width))
        content.grid(sticky='ew', padx=u(24), pady=u(21))
        content.columnconfigure(0, weight=1, minsize=u(width))
        t.label(content, title, 20, INK, True).grid(row=0, column=0, sticky='w', pady=(0, u(8)))
        return content

    def present(self, content, focus, apply):
        win = content.winfo_toplevel()
        previous = self.win.focus_get()

        def close(event=None):
            win.destroy()
            return 'break'

        def confirm(event):
            if not isinstance(event.widget, ttk.Button):
                apply()
            return 'break'

        win.bind('<Escape>', close)
        win.bind('<Return>', confirm)
        win.protocol('WM_DELETE_WINDOW', close)
        win.update_idletasks()
        width, height = win.winfo_reqwidth(), win.winfo_reqheight()
        x = self.win.winfo_rootx() + (self.win.winfo_width()-width)//2
        y = self.win.winfo_rooty() + (self.win.winfo_height()-height)//2
        win.geometry(f'+{max(0, x)}+{max(0, y)}')
        win.deiconify()
        win.grab_set()
        focus.focus_set()
        self.win.wait_window(win)
        if previous is not None and previous.winfo_exists():
            previous.focus_set()

    def advanced(self):
        if self.busy:
            return
        t, u = self.ui, self.ui.px
        content = self.dialog('高级选项', 614)
        win = content.winfo_toplevel()
        t.label(content, '所有路径均可留空。参考工程和扩展适用于 C2 与 C3，其余三项仅用于 C2。',
                13, MUTED).grid(row=1, column=0, sticky='w', pady=(0, u(20)))
        draft = {key: tk.StringVar(win, s) for key, s in self.extra.items()}
        fields = [self.field(content, i, label, draft[key], hint, picks)
                  for i, (key, label, hint, picks) in enumerate(ADVANCED, 2)]
        row = tk.Frame(content, bg=PAPER)
        row.grid(row=7, column=0, sticky='ew', pady=(u(10), 0))

        def save():
            self.extra = {key: var.get().strip() for key, var in draft.items()}
            self.update_advanced()
            win.destroy()

        def clear():
            for var in draft.values():
                var.set('')
            fields[0].focus_set()

        t.button(row, '清空路径', clear, 'Plain', 'reset').pack(side='left')
        t.button(row, '应用设置', save, 'Dark').pack(side='right')
        t.button(row, '取消', win.destroy, 'Plain').pack(side='right', padx=u(10))
        self.present(content, fields[0], save)

    def help(self):
        t, u = self.ui, self.ui.px
        content = self.dialog('使用说明', 464)
        close = content.winfo_toplevel().destroy
        notes = [
            ('选择完整导出', '选择含素材的目录、data.js、data.json、ZIP 或 NW 文件。也可以把多个导出拖到程序图标上，程序会依次恢复。'),
            ('先检查依赖', '「仅分析」会生成报告。若缺少组件，可在「高级选项」补充同源参考工程、扩展目录或扩展文件。'),
            ('恢复与预览', '每次恢复都会新建目录，保留原文件。C2 默认生成 CAPX，C3 生成 C3P。已有工程会被检查并重新打包。'),
            ('核对运行效果', '请先查看恢复报告，再用编辑器测试。C3 恢复仍在试验中，本地预览副本不能阻止脚本或第三方扩展联网。只打开可信工程。'),
        ]
        for i, (label, note) in enumerate(notes, 1):
            t.label(content, label, 14, TEAL, True).grid(row=i*2, column=0, sticky='w', pady=(u(12), u(4)))
            t.label(content, note, 14, TEXT, wraplength=u(460)).grid(row=i*2+1, column=0, sticky='w')
        done = t.button(content, '关闭', close, 'Dark')
        done.grid(row=10, column=0, sticky='e', pady=(u(20), 0))
        self.present(content, done, close)

    def set_status(self, message, color=MUTED):
        self.status.configure(text=message, fg=color, image=self.ui.icon('dot', color, 8, 6))

    def source_changed(self, *_):
        if not self.busy and not self.jobs:
            if self.source.get().strip():
                self.set_status('就绪', TEAL)
            else:
                self.set_status('等待输入')

    def write(self, line, tag=''):
        self.log.configure(state='normal')
        if self.log.index('end-1c') != '1.0':
            self.log.insert('end', '\n')
        self.log.insert('end', line.rstrip(), tag)
        self.log.see('end-1c')
        self.log.configure(state='disabled')

    def open_output(self):
        folder = self.outputs[-1]
        if len(self.outputs) > 1 and all(f.parent == folder.parent for f in self.outputs):
            folder = folder.parent
        try:
            os.startfile(str(folder))
        except OSError as exc:
            messagebox.showerror('无法打开目录', str(exc), parent=self.win)

    def reset_copy(self, event=None):
        if self.copy_timer is not None:
            self.win.after_cancel(self.copy_timer)
            self.copy_timer = None
        if event is None:
            self.copy_button.configure(text='复制')

    def copy_log(self):
        self.win.clipboard_clear()
        self.win.clipboard_append(self.log.get('1.0', 'end-1c'))
        self.reset_copy()
        self.copy_button.configure(text='已复制')
        self.copy_timer = self.win.after(1400, self.reset_copy)

    def run(self, inspect=False, paths=None):
        if self.busy:
            return
        try:
            paths = paths or [path_value(self.source.get())]
            if not paths[0]:
                self.set_status('请先选择项目', WARN)
                self.input.focus_set()
                return
            params = {key: path_value(value) for key, value in self.extra.items()}
            flags = {key: var.get() for key, var in self.flags.items()}
            tasks = [Options(path, path_value(self.dest.get()), inspect=inspect, name=self.args.name,
                             compare_source=getattr(self.args, 'compare_source', None),
                             **params, **flags) for path in paths]
        except (ValueError, RuntimeError, OSError) as exc:
            messagebox.showerror('请检查路径', str(exc), parent=self.win)
            return
        self.busy = True
        self.jobs.clear()
        self.outputs.clear()
        self.missing.clear()
        self.open_button.pack_forget()
        self.empty.place_forget()
        self.logs.pack(fill='both', expand=True, padx=self.ui.px(14), pady=self.ui.px(14))
        self.log.configure(state='normal')
        self.log.tag_delete('bottom')
        self.log.delete('1.0', 'end')
        self.log.configure(state='disabled')
        self.reset_copy()
        self.copy_button.pack(side='right')
        self.progress.place(relwidth=.92, relx=.04, y=0)
        self.progress.start(14)
        self.set_status('正在分析' if inspect else '正在恢复', TEAL)
        self.return_focus = self.win.focus_get()
        for control in self.controls:
            control.configure(state='disabled')
        self.logs.update_idletasks()
        self.log.focus_set()

        def work():
            for n, task in enumerate(tasks, 1):
                self.queue.put(('heading', f'[{n}/{len(tasks)}]  {task.source}'))
                try:
                    result = process(task, lambda s: self.queue.put(('log', s)))
                    self.queue.put(('result', result))
                except Exception as exc:
                    self.queue.put(('error', str(exc) or type(exc).__name__))
            self.queue.put(('done', inspect))

        threading.Thread(target=work, daemon=True).start()
        self.win.after(60, self.poll)

    def poll(self):
        try:
            while True:
                key, value = self.queue.get_nowait()
                if key == 'done':
                    self.finish(value)
                    return
                if key == 'error':
                    self.jobs.append('failed')
                    self.write('无法处理  '+value, 'error')
                elif key == 'result':
                    self.outputs.append(value.folder)
                    self.jobs.append(value.report['status'])
                    self.show_result(value)
                else:
                    self.write(value, key)
        except Empty:
            self.win.after(70, self.poll)

    def finish(self, inspect):
        self.busy = False
        self.progress.stop()
        self.progress.place_forget()
        # Pad the final paragraph by the visible fraction of any clipped first row.
        self.log.update_idletasks()
        self.log.yview_moveto(1)
        first = self.log.dlineinfo('@0,0')
        if first and first[1] < 0:
            self.log.tag_configure('bottom', spacing3=self.ui.px(5) + first[1] + first[3])
            self.log.tag_add('bottom', 'end-1c linestart', 'end')
            self.log.yview_moveto(1)
        for control in self.controls:
            control.configure(state='normal')
        if self.outputs:
            self.open_button.pack(side='right', padx=self.ui.px(4))
        if (self.return_focus is not None and self.return_focus.winfo_exists()
                and self.win.focus_get() == self.log):
            self.return_focus.focus_set()
        success = sum(job in ('ok', 'inspect') for job in self.jobs)
        label, color = ('分析完成' if inspect else '恢复完成'), TEAL
        if 'failed' in self.jobs:
            label, color = ('需核对' if success or 'partial' in self.jobs else '处理失败'), ERROR
        elif 'partial' in self.jobs:
            label, color = '部分恢复', WARN
        elif self.missing:
            label, color = f'缺 {len(self.missing)} 项扩展', WARN
        if len(self.jobs) > 1:
            label += f'  {success}/{len(self.jobs)}'
        self.set_status(label, color)

    def show_result(self, result):
        report = result.report
        if report.get('matches'):
            counts = report['matches'].values()
            self.write(f"压缩引用 {sum(c['resolved'] for c in counts)} / {sum(c['total'] for c in counts)}，详见 reference-map.json")
        if report.get('omitted_blocks'):
            self.write('部分恢复，隔离的原始事件见 unresolved-events.json', 'warn')
        if report['status'] == 'failed':
            for error in report['errors']:
                self.write('需核对  '+error, 'error')
        else:
            summary = report.get('summary', {})
            actions = report.get('source_events', {}).get('actions', 0)
            self.write(f"对象 {summary.get('objects', 0)} 个，实例 {summary.get('instances', 0)} 个，"
                       f"动作 {actions} 个，动画 {summary.get('frames', 0)} 帧。")
            for key, label in [('c3p', 'C3 单文件工程'), ('capx', 'C2 单文件工程'), ('project', '目录工程'), ('zip', '分享包')]:
                if report.get(key):
                    self.write(label+'  '+report[key], 'result')
            if report.get('compatibility'):
                self.write('缺少扩展时请打开  '+report['compatibility']['c3p'], 'warn')
            if report.get('preview'):
                self.write('本地预览副本  '+report['preview']['c3p'], 'result')
            pack = report.get('addon_pack', {})
            if pack.get('available'):
                types = [('plugins', '插件'), ('behaviors', '行为'), ('effects', '效果')]
                counts = '，'.join(f'{len(keys)} 个{title}' for cat, title in types if (keys := pack['available'].get(cat)))
                if pack.get('archive'):
                    self.write('扩展包  '+pack['archive']+'  ·  '+counts, 'result')
                    self.write('首次打开前请按扩展包内的安装说明配置 Construct 2。')
                else:
                    self.write('可生成兼容扩展  '+counts+'，本次未打包。')
            for group, missing in pack.get('missing', {}).items():
                for key, reason in missing.items():
                    self.missing.add((group, key))
                    self.write('需另装  '+key+'  '+reason, 'warn')
            if report.get('engine') == 'C3':
                self.missing.update(('C3', key) for key in report.get('missing_addons', []))
                if report.get('bundled_addons'):
                    self.write(f"已内嵌 {len(report['bundled_addons'])} 个 C3 扩展。")
                for msg in report.get('warnings', [])[:3]:
                    self.write(msg, 'warn')
            if report.get('warnings'):
                self.write(f"有 {len(report['warnings'])} 条提示，详见恢复报告。", 'warn')
        self.write('结果目录  '+str(result.folder), 'heading')

    def enter(self, event):
        if isinstance(event.widget, ttk.Checkbutton):
            event.widget.invoke()
        elif not isinstance(event.widget, (ttk.Button, tk.Text)):
            self.run()
        return 'break'

    def close(self):
        if self.busy:
            self.set_status('请等待处理结束', WARN)
        else:
            self.win.destroy()


def gui(args, smoke=False):
    if os.name == 'nt':
        import ctypes
        try:
            ctypes.windll.shcore.SetProcessDpiAwareness(1)
        except (AttributeError, OSError):
            pass
    win = tk.Tk()
    win.withdraw()
    app = Workspace(win, args)
    if smoke:
        if not args.inputs:
            win.destroy()
            return 0
        app.run(args.inspect, args.inputs)

        def finish():
            if app.busy:
                win.after(80, finish)
            else:
                win.destroy()

        win.after(100, finish)
        win.mainloop()
        return 0 if app.jobs and all(j in ('ok', 'inspect') for j in app.jobs) else 1
    win.deiconify()
    if args.inputs:
        win.after(150, lambda: app.run(args.inspect, args.inputs))
    win.mainloop()
    return 0
