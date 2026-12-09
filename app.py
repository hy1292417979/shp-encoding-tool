import os
from pathlib import Path
import queue
import sys
import threading
import tkinter as tk
from tkinter import filedialog, messagebox, ttk
from tkinterdnd2 import DND_FILES, TkinterDnD
from converter import ConversionError, convert_shapefile, detect_shapefile_encoding
from mx_update import launch_update

APP_VERSION = "1.2.2"


def update(action):
    try:
        launch_update(action, "shp-encoding-tool", "portable" if getattr(sys, "frozen", False) else "source", APP_VERSION)
    except OSError as error:
        messagebox.showerror('更新组件', str(error))


class App:
    def __init__(self, root):
        self.root = root
        self.paths = []
        self.detections = {}
        self.busy = False
        self.last_output = None
        self.events = queue.Queue()
        root.title('SHP 编码转换 · GBK ⇄ UTF-8')
        root.geometry('740x600')
        root.minsize(650, 520)
        root.configure(bg='#f3f5f8')
        style = ttk.Style()
        style.theme_use('clam')
        style.configure('.', font=('Microsoft YaHei UI', 10))
        style.configure('TFrame', background='#f3f5f8')
        style.configure('TLabel', background='#f3f5f8')
        style.configure('TRadiobutton', background='#f3f5f8')
        outer = ttk.Frame(root, padding=24)
        outer.pack(fill='both', expand=True)
        ttk.Label(outer, text='SHP 编码转换', font=('Microsoft YaHei UI', 21, 'bold')).pack(anchor='w')
        ttk.Label(outer, text='只转换属性文字编码，保留图形和坐标。原件不覆盖，不打包。').pack(anchor='w', pady=(5, 18))
        drop = tk.Label(outer, text='把 .shp 文件拖到这里\n支持一次拖入多个文件，也可点击下方按钮选择', bg='#e5edf9', fg='#254a7c', font=('Microsoft YaHei UI', 12), pady=24, relief='groove', bd=1)
        drop.pack(fill='x')
        root.drop_target_register(DND_FILES)
        root.dnd_bind('<<Drop>>', lambda event: self.add(root.tk.splitlist(event.data)))
        drop.drop_target_register(DND_FILES)
        drop.dnd_bind('<<Drop>>', lambda event: self.add(root.tk.splitlist(event.data)))
        buttons = ttk.Frame(outer)
        buttons.pack(fill='x', pady=10)
        ttk.Button(buttons, text='更新设置', command=lambda: update('settings')).pack(side='right')
        ttk.Button(buttons, text='选择 SHP 文件', command=self.browse).pack(side='left')
        ttk.Button(buttons, text='清空列表', command=self.clear).pack(side='left', padx=8)
        self.listbox = tk.Listbox(outer, height=5, font=('Microsoft YaHei UI', 10), relief='flat')
        self.listbox.pack(fill='x')
        direction = ttk.Frame(outer)
        direction.pack(fill='x', pady=16)
        self.mode = tk.StringVar(value='auto')
        ttk.Radiobutton(direction, text='自动识别（推荐）', variable=self.mode, value='auto').pack(side='left')
        ttk.Radiobutton(direction, text='GBK → UTF-8（65001）', variable=self.mode, value='utf8').pack(side='left')
        ttk.Radiobutton(direction, text='UTF-8 → GBK（936）', variable=self.mode, value='gbk').pack(side='left', padx=24)
        action = ttk.Frame(outer)
        action.pack(fill='x')
        self.start = ttk.Button(action, text='开始转换', command=self.run)
        self.start.pack(side='left')
        ttk.Button(action, text='打开结果文件夹', command=self.open_result).pack(side='left', padx=8)
        self.status = tk.StringVar(value='等待添加文件。请先在 GIS 软件中保存并关闭待转换数据。')
        ttk.Label(outer, textvariable=self.status, wraplength=670).pack(anchor='w', pady=10)
        self.log = tk.Text(outer, height=7, font=('Microsoft YaHei UI', 9), wrap='word', relief='flat', state='disabled')
        self.log.pack(fill='both', expand=True)
        root.protocol('WM_DELETE_WINDOW', self.close)
        root.after(100, self.poll)
        self.add(sys.argv[1:])

    def add(self, paths):
        if self.busy:
            return
        rejected = []
        unresolved = []
        for value in paths:
            path = Path(value)
            if path.suffix.lower() != '.shp' or not path.is_file():
                rejected.append(str(path))
            elif str(path.resolve()) not in self.paths:
                resolved = str(path.resolve())
                self.paths.append(resolved)
                try:
                    self.detections[resolved] = detect_shapefile_encoding(resolved)
                except ConversionError as exc:
                    self.detections[resolved] = None
                    unresolved.append(f'{path}：{exc}')
        self.refresh_list()
        detected = [self.detections.get(path) for path in self.paths]
        labels = {item[1] for item in detected if item}
        if len(labels) == 1:
            label = next(iter(labels))
            self.status.set(f'已添加 {len(self.paths)} 个文件。自动识别结果：{label}。')
        elif len(labels) > 1:
            self.status.set(f'已添加 {len(self.paths)} 个文件，检测到多种编码；自动模式会逐个转换。')
        else:
            self.status.set(f'已添加 {len(self.paths)} 个文件。部分文件无法唯一识别，请选择手动方向。')
        if rejected:
            messagebox.showwarning('仅支持 SHP 文件', '未添加以下项目：\n' + '\n'.join(rejected))
        if unresolved:
            messagebox.showinfo('编码需要手动确认', '已添加文件，但自动识别未能给出唯一结果：\n' + '\n'.join(unresolved) +
                                '\n\n请选择 GBK → UTF-8 或 UTF-8 → GBK 后再转换。')

    def browse(self):
        if not self.busy:
            self.add(filedialog.askopenfilenames(title='选择 SHP 文件', filetypes=[('Shapefile', '*.shp')]))

    def clear(self):
        if not self.busy:
            self.paths.clear()
            self.detections.clear()
            self.listbox.delete(0, 'end')
            self.status.set('已清空文件列表。')

    def run(self):
        if self.busy:
            return
        if not self.paths:
            messagebox.showinfo('请先添加文件', '拖入 .shp 文件，或点击“选择 SHP 文件”。')
            return
        if self.mode.get() == 'auto':
            unknown = [path for path in self.paths if self.detections.get(path) is None]
            if unknown:
                messagebox.showinfo('无法自动识别', '以下文件无法唯一判断 GBK 或 UTF-8，请选择手动方向后再转换：\n' + '\n'.join(unknown))
                return
            source, target = 'auto', 'auto'
        else:
            source, target = ('gbk', 'utf-8') if self.mode.get() == 'utf8' else ('utf-8', 'gbk')
        self.busy = True
        self.start.configure(state='disabled')
        self.status.set('正在转换并逐字段校验，请稍候……')
        threading.Thread(target=self.worker, args=(list(self.paths), source, target), daemon=True).start()

    def worker(self, paths, source, target):
        success = 0
        for path in paths:
            try:
                detected = None
                actual_source, actual_target = source, target
                if source == 'auto':
                    actual_source, label, reason = detect_shapefile_encoding(path)
                    actual_target = 'utf-8' if actual_source == 'gbk' else 'gbk'
                    detected = f'自动识别为 {label}（{reason}），转换为 {"UTF-8" if actual_target == "utf-8" else "GBK"}'
                folder, count, expanded = convert_shapefile(path, actual_source, actual_target)
                success += 1
                prefix = (detected + '\n') if detected else ''
                self.events.put(('success', folder, prefix + f'完成：{Path(path).name}\n{folder}\n{count} 条记录已校验；{expanded} 个文本字段自动加宽。\n'))
            except Exception as exc:
                self.events.put(('error', None, f'未转换：{Path(path).name}\n原因：{exc}\n'))
        self.events.put(('done', None, f'处理完成：成功 {success} 个，失败 {len(paths)-success} 个。原件未覆盖，未生成压缩包。'))

    def poll(self):
        try:
            while True:
                kind, folder, text = self.events.get_nowait()
                self.log.configure(state='normal')
                self.log.insert('end', text + '\n')
                self.log.see('end')
                self.log.configure(state='disabled')
                if kind == 'success':
                    self.last_output = folder
                if kind == 'done':
                    self.busy = False
                    self.start.configure(state='normal')
                    self.status.set(text)
        except queue.Empty:
            pass
        self.root.after(100, self.poll)

    def refresh_list(self):
        self.listbox.delete(0, 'end')
        for path in self.paths:
            detected = self.detections.get(path)
            if detected:
                self.listbox.insert('end', f'[{detected[1]}] {path}')
            else:
                self.listbox.insert('end', f'[未能唯一识别] {path}')

    def open_result(self):
        if self.last_output:
            os.startfile(self.last_output)
        else:
            messagebox.showinfo('暂无结果', '完成转换后可打开结果文件夹。')

    def close(self):
        if self.busy:
            messagebox.showinfo('正在转换', '请等待转换完成后再关闭窗口。')
        else:
            self.root.destroy()


if __name__ == '__main__':
    try:
        import ctypes
        ctypes.windll.shcore.SetProcessDpiAwareness(1)
    except Exception:
        pass
    root = TkinterDnD.Tk()
    App(root)
    root.after_idle(lambda: update('auto'))
    root.mainloop()
