"""ConstructRecover for Windows. Double-click for GUI or pass one or more exports."""
from __future__ import annotations
import argparse
import os
from pathlib import Path
from queue import Queue,Empty
import sys
import threading
from recover_app import VERSION, Options, process


def parser():
    cli = argparse.ArgumentParser(description='从 Construct 2 / 3 导出恢复 CAPX 或 C3P 工程。')
    cli.add_argument('inputs',type=Path,nargs='*',help='导出目录、data.js、data.json、ZIP 或 C3P，可输入多项')
    cli.add_argument('-o','--output',type=Path,help='输出父目录，每次都新建时间目录')
    cli.add_argument('--sdk',type=Path,help='压缩引用识别所用的 C2 安装目录或 exporters/html5，builtin 仅使用内置特征')
    cli.add_argument('--reference',type=Path,help='可选同源参考工程 CAPROJ、CAPX 或 C3P，用于补全组件和编辑器信息')
    cli.add_argument('--refs',type=Path,help='可选引用表 JS 或按下标排列的 JSON 字符串数组')
    cli.add_argument('--mapping',type=Path,help='可选额外组件和 ACE 映射 JSON')
    cli.add_argument('--addons',type=Path,help='可选扩展目录、C2 安装目录、.c2addon、.c3addon、edittime.js 或效果 XML')
    cli.add_argument('--local-preview',action='store_true',help='另存 C3 导出恢复副本，禁用已知 AJAX URL 请求与浏览器跳转')
    cli.add_argument('--no-guards',action='store_true',help='保留原有的 Function.Param 表达式')
    cli.add_argument('--zip',action='store_true',help='另生成包含 C2 目录工程或 C3P 和报告的分享包')
    cli.add_argument('--no-capx',action='store_true',help='跳过 CAPX 压缩')
    cli.add_argument('--no-addon-pack',action='store_true',help='不生成独立的兼容扩展包')
    cli.add_argument('--inspect',action='store_true',help='分析输入和组件依赖，不写工程')
    cli.add_argument('--name',help='手动指定工程名')
    cli.add_argument('--quiet',action='store_true',help='命令行处理，无窗口弹出')
    cli.add_argument('--version',action='version',version='ConstructRecover '+VERSION)
    return cli


def options(args,source):
    return Options(source,args.output,args.reference,args.refs,args.mapping,not args.no_guards,
                   args.zip,args.inspect,not args.no_capx,args.name,args.addons,not args.no_addon_pack,args.sdk,args.local_preview)


def cli(args):
    if not args.inputs:
        return 2
    ok=True
    log = print if sys.stdout else lambda *a:None
    for path in args.inputs:
        try:
            r = process(options(args,path),log)
            log(r.text)
            ok = ok and r.ok
        except Exception as exc:
            log(f'{path}  {exc}')
            ok=False
    return 0 if ok else 1


def path_value(s):
    return Path(s.strip().strip('"')).expanduser() if s.strip() else None


def gui(args,smoke=False):
    import tkinter as tk
    from tkinter import ttk,filedialog,messagebox
    if os.name=='nt':
        try:
            import ctypes
            ctypes.windll.shcore.SetProcessDpiAwareness(1)
        except Exception:
            pass
    win=tk.Tk(); win.withdraw()
    win.title('ConstructRecover   ·   Construct 2 / 3 工程恢复')
    icon=Path(__file__).with_name('icon.ico')
    if icon.is_file():
        try:win.iconbitmap(str(icon))
        except tk.TclError:pass
    bg,ink,muted,teal = '#f4f7fb','#142d46','#53677c','#096b67'
    family='Microsoft YaHei UI' if os.name=='nt' else 'TkDefaultFont'
    scale=max(1,win.winfo_fpixels('1i')/96)
    def unit(n):return int(round(n*scale))
    win.configure(bg=bg);win.columnconfigure(0,weight=1);win.rowconfigure(1,weight=1)
    sty=ttk.Style(win);sty.theme_use('clam')
    sty.configure('TEntry',padding=unit(7),bordercolor='#ccd6df',lightcolor='white',darkcolor='white',fieldbackground='white')
    sty.map('TEntry',bordercolor=[('focus',teal)])
    sty.configure('TCheckbutton',background=bg,font=(family,10),foreground=ink,padding=2)
    sty.map('TCheckbutton',background=[('active',bg)])
    sty.configure('Horizontal.TProgressbar',troughcolor='#dce5ec',background=teal,borderwidth=0,thickness=unit(4))
    def label(parent,txt,size=10,color=ink,weight='normal',back=bg,**kwargs):
        return tk.Label(parent,text=txt,bg=back,fg=color,font=(family,size,weight),anchor='w',**kwargs)
    def button(parent,txt,cmd,primary=False,flat=False):
        back = teal if primary else (bg if flat else '#e4eaf1')
        btn=tk.Button(parent,text=txt,command=cmd,bg=back,fg='white' if primary else (teal if flat else ink),
                      activebackground='#065956' if primary else '#d6e5e9',activeforeground='white' if primary else ink,
                      relief='flat',borderwidth=0,highlightthickness=0,padx=unit(13),pady=unit(7),cursor='hand2',
                      font=(family,10,'bold' if primary else 'normal'))
        return btn
    header=tk.Frame(win,bg='#142f4c',padx=unit(24),pady=unit(15));header.grid(row=0,column=0,sticky='ew')
    label(header,'ConstructRecover',17,'white','bold','#142f4c').pack(side='left')
    label(header,'  /  还原 Construct 2 / 3 工程',11,'#c9ddeb',back='#142f4c').pack(side='left',padx=unit(8))
    label(header,'v'+VERSION,10,'#8de7d8',back='#142f4c').pack(side='right')
    body=tk.Frame(win,bg=bg,padx=unit(24),pady=unit(15));body.grid(row=1,column=0,sticky='nsew')
    body.columnconfigure(0,weight=1);body.rowconfigure(9,weight=1)
    queue=Queue();jobs=[];outputs=[];widgets=[];busy=False
    source=tk.StringVar(value=str(args.inputs[0]) if args.inputs else '')
    dest=tk.StringVar(value=str(args.output or ''))
    vars_={key:tk.StringVar(value=str(getattr(args,key) or '')) for key in ('reference','refs','mapping','addons','sdk')}
    g=tk.BooleanVar(value=not args.no_guards);z=tk.BooleanVar(value=args.zip);c=tk.BooleanVar(value=not args.no_capx)
    pack_addons=tk.BooleanVar(value=not args.no_addon_pack)
    local_preview=tk.BooleanVar(value=args.local_preview)
    status=tk.StringVar(value='就绪'); location=tk.StringVar(value='默认保存在输入旁的 C2-Recovered 或 C3-Recovered 目录。')
    missing_addons=set()
    def pick(var,mode):
        if mode=='folder':
            path=filedialog.askdirectory(parent=win,title='选择文件夹')
        else:
            ext={'input':'*.js *.json *.zip *.nw *.html *.c3p *.c3proj','reference':'*.caproj *.capx *.zip *.c3p *.c3proj',
                 'refs':'*.js *.json','mapping':'*.json','addon':'*.c2addon *.c3addon *.js *.xml *.zip'}[mode]
            path=filedialog.askopenfilename(parent=win,title='选择文件',filetypes=[('可用文件',ext),('全部文件','*.*')])
        if path:var.set(path)
    def add_row(parent,row,var,buttons):
        line=tk.Frame(parent,bg=bg);line.grid(row=row,column=0,sticky='ew',pady=(unit(4),unit(6)))
        line.columnconfigure(0,weight=1)
        field=ttk.Entry(line,textvariable=var,font=(family,10),width=25)
        field.grid(row=0,column=0,sticky='ew');widgets.append(field)
        for i,(text,mode) in enumerate(buttons,1):
            btn=button(line,text,lambda m=mode:pick(var,m));btn.grid(row=0,column=i,padx=(unit(7),0));widgets.append(btn)
    label(body,'导出目录或文件',10,weight='bold').grid(row=0,column=0,sticky='w')
    add_row(body,1,source,[('选文件夹','folder'),('选文件','input')])
    label(body,'自动识别 C2 / C3 导出目录、data.js、data.json、ZIP 和 C3 工程。',9,muted).grid(row=2,column=0,sticky='w')
    line=tk.Frame(body,bg=bg);line.grid(row=3,column=0,sticky='ew',pady=(unit(11),0))
    label(line,'保存到',10,weight='bold').pack(side='left');label(line,'',9,muted,textvariable=location).pack(side='left',padx=unit(12))
    add_row(body,4,dest,[('选择位置','folder')])
    prefs=tk.Frame(body,bg=bg);prefs.grid(row=5,column=0,sticky='ew',pady=unit(3))
    for text,var in [('C2 单文件',c),('工程 ZIP',z),('C2 扩展包',pack_addons),('C2 缺参保护',g)]:
        box=ttk.Checkbutton(prefs,text=text,variable=var);box.pack(side='left',padx=(0,unit(8)));widgets.append(box)
    extra=tk.Frame(body,bg=bg);extra.columnconfigure(0,weight=1)
    def toggle():
        if extra.grid_info():
            extra.grid_remove();advanced.configure(text='高级选项  +')
            for view in (progress,heading,frame):view.grid()
            body.rowconfigure(6,weight=0);body.rowconfigure(9,weight=1)
        else:
            for view in (progress,heading,frame):view.grid_remove()
            body.rowconfigure(9,weight=0);body.rowconfigure(6,weight=1)
            extra.grid(row=6,column=0,sticky='new');advanced.configure(text='返回记录  –')
    advanced=button(prefs,'高级选项  +',toggle,flat=True);advanced.pack(side='right')
    label(extra,'C3 可指定同源工程或 .c3addon。引用表、扩展映射和运行库用于 C2。',9,muted).grid(row=0,column=0,sticky='w')
    for row,(key,title) in enumerate([('reference','同源参考工程'),('refs','指定引用表'),('mapping','扩展映射 JSON')],1):
        add_row(extra,row,vars_[key],[(title,key)])
    add_row(extra,4,vars_['addons'],[('扩展目录','folder'),('扩展文件','addon')])
    add_row(extra,5,vars_['sdk'],[('C2 运行库','folder')])
    preview_box=ttk.Checkbutton(extra,text='另存 C3 本地预览副本，禁用已识别的 AJAX 网址请求与网页跳转',variable=local_preview)
    preview_box.grid(row=6,column=0,sticky='w');widgets.append(preview_box)
    widgets.append(advanced)
    progress=ttk.Progressbar(body,mode='indeterminate');progress.grid(row=7,column=0,sticky='ew',pady=(unit(9),unit(9)))
    heading=tk.Frame(body,bg=bg);heading.grid(row=8,column=0,sticky='ew',pady=(0,unit(6)))
    label(heading,'运行记录',10,weight='bold').pack(side='left');state=label(heading,'',10,teal,'bold',textvariable=status)
    state.pack(side='right')
    frame=tk.Frame(body,bg='white',highlightbackground='#d9e1e8',highlightthickness=1)
    frame.grid(row=9,column=0,sticky='nsew');scroll=ttk.Scrollbar(frame);scroll.pack(side='right',fill='y')
    logarea=tk.Text(frame,bg='white',wrap='word',height=8,width=50,fg=ink,relief='flat',cursor='arrow',
                    font=(family,10),padx=unit(12),pady=unit(8),spacing3=unit(3),yscrollcommand=scroll.set)
    logarea.pack(side='left',expand=True,fill='both');scroll.configure(command=logarea.yview)
    def write(line,clear=False):
        logarea.configure(state='normal')
        if clear:logarea.delete('1.0','end')
        logarea.insert('end',line.rstrip()+'\n');logarea.see('end');logarea.configure(state='disabled')
    write('选择一份本地导出，然后点击「开始恢复」。也可以将多个导出拖到 EXE 图标上。\n'
          'C2 输出 CAPX，C3 输出 C3P。C3 导出恢复仍在试验中，请查看恢复报告。\n每次创建新目录，保留原始文件。')
    foot=tk.Frame(body,bg=bg);foot.grid(row=10,column=0,sticky='ew',pady=(unit(13),0))
    def open_output():
        if outputs:
            folder=outputs[-1]
            if len(outputs)>1 and all(f.parent==folder.parent for f in outputs):folder=folder.parent
            try:os.startfile(str(folder))
            except OSError as exc:messagebox.showerror('无法打开目录',str(exc),parent=win)
    folderbtn=button(foot,'打开结果目录',open_output);folderbtn.pack(side='left');folderbtn.configure(state='disabled')
    def run(inspect=False,paths=None):
        nonlocal busy
        if busy:return
        if extra.grid_info():toggle()
        paths = paths or [path_value(source.get())]
        if not paths[0]:
            status.set('请先选择导出目录或文件');state.configure(fg='#965319');return
        opts=[Options(p,path_value(dest.get()),*(path_value(vars_[k].get()) for k in ('reference','refs','mapping')),
                      g.get(),z.get(),inspect,c.get(),args.name,path_value(vars_['addons'].get()),pack_addons.get(),path_value(vars_['sdk'].get()),local_preview.get()) for p in paths]
        outputs.clear();missing_addons.clear();busy=True;progress.start(12);jobs.clear();folderbtn.configure(state='disabled')
        status.set('正在分析…' if inspect else '正在恢复…');state.configure(fg=teal)
        for item in widgets:item.configure(state='disabled')
        write(f'准备处理 {len(opts)} 个导出。',True)
        def work():
            for n,task in enumerate(opts,1):
                queue.put(('log',f'[{n}/{len(opts)}]  {task.source}'))
                try:
                    result=process(task,lambda s:queue.put(('log',s)))
                    queue.put(('result',result))
                except Exception as exc:
                    queue.put(('error',str(exc) or type(exc).__name__))
            queue.put(('done',inspect))
        threading.Thread(target=work,daemon=True).start()
        win.after(60,poll)
    def poll():
        nonlocal busy
        try:
            while True:
                key,val=queue.get_nowait()
                if key=='log':write(val)
                elif key=='error':jobs.append(False);write('无法处理  '+val)
                elif key=='result':
                    outputs.append(val.folder);jobs.append(val.ok)
                    if val.report.get('matches'):
                        counts=list(val.report['matches'].values())
                        write(f"压缩引用 {sum(c['resolved'] for c in counts)} / {sum(c['total'] for c in counts)}，详见 reference-map.json")
                    if val.report.get('omitted_blocks'):write('部分恢复，隔离的原始事件见 unresolved-events.json')
                    if val.ok or val.report.get('status')=='partial':
                        summary=val.report.get('summary',{});event_stats=val.report.get('source_events',{})
                        write(f"对象 {summary.get('objects',0)} 个，实例 {summary.get('instances',0)} 个，动作 {event_stats.get('actions',0)} 个，动画 {summary.get('frames',0)} 帧。")
                        if val.report.get('c3p'):write('C3 单文件工程  '+val.report['c3p'])
                        if val.report.get('compatibility'):write('缺少扩展时请打开  '+val.report['compatibility']['c3p'])
                        if val.report.get('preview'):write('本地预览副本  '+val.report['preview']['c3p'])
                        if val.report.get('capx'):write('单文件工程  '+val.report['capx'])
                        if val.report.get('project'):write('目录工程  '+val.report['project'])
                        if val.report.get('zip'):write('分享包  '+val.report['zip'])
                        pack=val.report.get('addon_pack',{})
                        if pack.get('available'):
                            counts='，'.join(f'{len(keys)} 个{title}' for cat,title in [('plugins','插件'),('behaviors','行为'),('effects','效果')]
                                           if (keys:=pack['available'].get(cat)))
                            if pack.get('archive'):
                                write('扩展包  '+pack['archive']+'  ·  '+counts)
                                write('首次打开前请按扩展包内的安装说明配置 Construct 2。')
                            else:write('可生成兼容扩展  '+counts+'，本次未打包。')
                        for group,missing in pack.get('missing',{}).items():
                            for key,reason in missing.items():
                                missing_addons.add((group,key))
                                write('需另装  '+key+'  '+reason)
                        if val.report.get('engine')=='C3':
                            missing_addons.update(('C3', key) for key in val.report.get('missing_addons', []))
                            if val.report.get('bundled_addons'):write(f"已内嵌 {len(val.report['bundled_addons'])} 个 C3 扩展。")
                            for msg in val.report.get('warnings',[])[:3]:write(msg)
                        if val.report.get('warnings'):write(f"有 {len(val.report['warnings'])} 条提示，详见恢复报告。")
                    else:
                        errors=val.report['errors']
                        for err in errors:write('需核对  '+err)
                        if errors:write(f'共 {len(errors)} 项，详情请查看恢复报告。')
                    write('结果目录  '+str(val.folder))
                elif key=='done':
                    busy=False;progress.stop()
                    for item in widgets:item.configure(state='normal')
                    if outputs:folderbtn.configure(state='normal')
                    summary='分析完成' if val else '恢复完成'
                    if not all(jobs):summary='需核对报告';state.configure(fg='#965319')
                    elif missing_addons:
                        summary+=f'，需另装 {len(missing_addons)} 项扩展'
                        state.configure(fg='#965319')
                    status.set(f'{summary}   {sum(jobs)} / {len(jobs)}')
                    return
        except Empty:win.after(70,poll)
    start=button(foot,'  开始恢复  ',lambda:run(False),True);start.pack(side='right');widgets.append(start)
    inspect=button(foot,'仅分析',lambda:run(True),flat=True);inspect.pack(side='right',padx=unit(6));widgets.append(inspect)
    def close():
        if busy:
            status.set('请等待本次处理结束');return
        win.destroy()
    win.protocol('WM_DELETE_WINDOW',close)
    win.bind('<Return>',lambda evt:run(False))
    win.update_idletasks()
    width=min(unit(820),win.winfo_screenwidth()-unit(30));height=min(unit(640),win.winfo_screenheight()-unit(65))
    win.geometry(f'{width}x{height}');win.minsize(min(width,unit(720)),min(height,unit(600)))
    if smoke:
        toggle();win.update_idletasks();toggle();win.update_idletasks()
        if args.inputs:
            run(args.inspect,args.inputs)
            def finish():
                if busy:win.after(80,finish)
                else:win.destroy()
            win.after(100,finish);win.mainloop()
            return 0 if jobs and all(jobs) else 1
        win.destroy();return 0
    win.deiconify()
    if args.inputs:win.after(150,lambda:run(args.inspect,args.inputs))
    win.mainloop()
    return 0


def main():
    if sys.stdout and hasattr(sys.stdout,'reconfigure'):sys.stdout.reconfigure(encoding='utf-8')
    cmd=parser()
    cmd.add_argument('--smoke-gui',action='store_true',help=argparse.SUPPRESS)
    args=cmd.parse_args()
    if args.smoke_gui:return gui(args,True)
    if args.quiet or (args.inputs and not getattr(sys,'frozen',False)):return cli(args)
    return gui(args)


if __name__=='__main__':
    raise SystemExit(main())
