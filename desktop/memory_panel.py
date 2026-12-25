"""A small, on-demand editor. Opening it ends Live, so editing cannot issue commands."""
import tkinter as tk
from tkinter import messagebox, ttk

from hud import exclude_from_capture, rounded_corners
from routines import DAY

BG, SURFACE, LINE = '#17171c', '#23242b', '#383941'
INK, MUTED, GOLD = '#faf8f6', '#bcbcc8', '#ffbf87'


def label(parent, text, size=10, color=INK, bold=False):
    return tk.Label(parent, text=text, font=('Segoe UI Semibold' if bold else 'Segoe UI', size),
                    anchor='w', justify='left', bg=parent['bg'], fg=color, bd=0)


def button(parent, text, command, primary=False):
    normal, hover = (GOLD, '#ffd4af') if primary else (SURFACE, '#343640')
    ink = BG if primary else INK
    widget = tk.Button(parent, text=text, command=command, font=('Segoe UI Semibold', 10), bd=0,
                       relief='flat', bg=normal, activebackground=hover, fg=ink, activeforeground=ink,
                       padx=14, pady=7, cursor='hand2', highlightthickness=1, highlightcolor=GOLD)
    widget.bind('<Enter>', lambda _: widget.configure(bg=hover))
    widget.bind('<Leave>', lambda _: widget.configure(bg=normal))
    widget.bind('<Return>', lambda _: widget.invoke())
    return widget


class MemoryPanel(tk.Toplevel):
    def __init__(self, root, store):
        super().__init__(root, bg=BG)
        self.withdraw()
        self.title('Starfall   ·   Memory')
        self.store = store
        scale = self.winfo_fpixels('1i') / 96
        w = min(int(424 * scale), self.winfo_screenwidth() - 60)
        h = min(int(470 * scale), self.winfo_screenheight() - 128)
        self.geometry(f'{w}x{h}+{self.winfo_screenwidth()-w-36}+{max(35,self.winfo_screenheight()-h-112)}')
        self.minsize(min(w, int(395*scale)), min(h, int(402*scale)))
        self.body = tk.Frame(self, bg=BG)
        self.body.pack(fill='both', expand=True, padx=22, pady=18)
        self.browse()
        self.deiconify()
        rounded_corners(self, LINE)
        exclude_from_capture(self)
        self.lift()
        self.focus_force()

    def page(self, title, back):
        for child in self.body.winfo_children():child.destroy()
        self.bind('<Escape>', lambda _: back())
        self.protocol('WM_DELETE_WINDOW', self.destroy)
        self.unbind('<Control-s>')
        head = tk.Frame(self.body, bg=BG)
        head.pack(fill='x', pady=(0, 12))
        label(head, '✦', 18, GOLD).pack(side='left', padx=(0, 10))
        label(head, title, 17, bold=True).pack(side='left')
        self.footer = tk.Frame(self.body, bg=BG)
        self.footer.pack(side='bottom', fill='x', pady=(0, 2))
        return head

    def browse(self, selected=None):
        head = self.page('Memory', self.destroy)
        if self.store.error:
            label(self.body, self.store.error, color=GOLD).pack(fill='x')
            return
        button(head, '＋  New', self.edit, True).pack(side='right')
        stale = set(self.store.stale())
        self.keys = sorted(self.store.items, key=lambda k: (k not in stale, k))
        if not self.keys:
            label(self.body, 'Teach a shortcut', 14, bold=True).pack(anchor='w', pady=(26, 12))
            for i, line in enumerate(['Finish a task in Live.', 'Say “Starfall, remember that as morning”.',
                                      'Check the steps and click Allow.'], 1):
                row = tk.Frame(self.body, bg=BG)
                row.pack(fill='x', pady=6)
                label(row, str(i).zfill(2), 10, GOLD, True).pack(side='left', padx=(0, 14))
                label(row, line, 11).pack(side='left')
            label(self.body, 'Next time, say “Starfall, run routine morning”.', 10, MUTED).pack(anchor='w', pady=16)
            label(self.footer, 'Saved on this PC   ·   Live is off', 10, MUTED).pack(side='left')
            return
        hint = 'Keep or forget routines unused for 30 days?' if stale else 'Saved on this PC   ·   Live is off'
        label(self.body, hint, 10, GOLD if stale else MUTED).pack(fill='x', pady=(0, 10))
        self.details = label(self.body, '', 10, MUTED)
        self.details.pack(side='bottom', fill='x', pady=(12, 14))
        self.details.bind('<Configure>', lambda e: self.details.configure(wraplength=max(100, e.width-6)))
        area = tk.Frame(self.body, bg=SURFACE)
        area.pack(fill='both', expand=True)
        style = ttk.Style(self)
        style.configure('Memory.Treeview', rowheight=int(self.winfo_fpixels('31p')), font=('Segoe UI', 11),
                        fieldbackground=SURFACE, background=SURFACE, foreground=INK, borderwidth=0)
        style.map('Memory.Treeview', background=[('selected', '#40332e')], foreground=[('selected', GOLD)])
        tree = self.tree = ttk.Treeview(area, show='tree', selectmode='browse', style='Memory.Treeview', height=4)
        tree.column('#0', width=100, stretch=True)
        for i, key in enumerate(self.keys):
            row = self.store.items[key]
            tree.insert('', 'end', iid=str(i), text=('◷   ' if key in stale else '    ') + row['name'])
        if len(self.keys) > 4:
            bar = ttk.Scrollbar(area, command=tree.yview)
            tree.configure(yscrollcommand=bar.set)
            bar.pack(side='right', fill='y')
        tree.pack(fill='both', expand=True)
        self.keep = button(self.footer, 'Keep', lambda: self.change('keep'), True)
        button(self.footer, 'Edit', self.edit_selected).pack(side='right')
        button(self.footer, 'Forget', lambda: self.change('forget')).pack(side='left')
        tree.bind('<<TreeviewSelect>>', self.describe)
        tree.bind('<Return>', self.edit_selected)
        tree.bind('<Double-1>', self.edit_selected)
        item = str(self.keys.index(selected)) if selected in self.keys else '0'
        tree.focus(item); tree.selection_set(item); tree.see(item); tree.focus_set()

    def selected(self):
        return self.keys[int(self.tree.selection()[0])]

    def describe(self, event):
        if not self.tree.selection():return
        key = self.selected()
        row = self.store.items[key]
        n = len(row['steps'])
        days = int((self.store.clock() - (row['used'] or row['saved'])) // DAY)
        age = ('Last run' if row['used'] else 'Saved') + (f' {days}d ago' if days else ' today')
        prefix = '' if key in self.store.shortcuts() else 'run routine '
        self.details.configure(text=f'“Starfall, {prefix}{row["name"]}”\n{n} step{"s" if n != 1 else ""}   ·   {age}')
        if key in self.store.stale():self.keep.pack(side='right', padx=8)
        else:self.keep.pack_forget()

    def change(self, action):
        key = self.selected()
        if action == 'forget' and not messagebox.askyesno('Forget routine?',
                f'Delete “{self.store.items[key]["name"]}” and its steps from this PC?', parent=self, default='no'):
            return
        try:self.store.update(key, action)
        except OSError as exc:
            messagebox.showerror('Memory', str(exc), parent=self); return
        self.browse()

    def edit_selected(self, event=None):
        if self.tree.selection():self.edit(self.selected())

    def edit(self, key=None):
        row = self.store.items.get(key, {})
        self.page('Edit routine' if key else 'New routine', self.browse)
        label(self.body, 'Spoken name', color=MUTED).pack(fill='x', pady=(0, 6))
        opts = dict(bg=SURFACE, fg=INK, insertbackground=GOLD, relief='flat', font=('Segoe UI', 11),
                    highlightthickness=1, highlightbackground=LINE, highlightcolor=GOLD)
        self.name = tk.Entry(self.body, **opts)
        self.name.insert(0, row.get('name', ''))
        self.name.pack(fill='x', ipady=7)
        self.shortcut = tk.BooleanVar(self, value=row.get('shortcut', False))
        tk.Checkbutton(self.body, text='Say “Starfall” + name for Chrome tabs', variable=self.shortcut,
                       bg=BG, fg=INK, selectcolor=SURFACE, activebackground=BG, activeforeground=GOLD,
                       cursor='hand2', font=('Segoe UI', 10)).pack(anchor='w', pady=(8, 0))
        label(self.body, 'One command per line', color=MUTED).pack(fill='x', pady=(12, 6))
        label(self.body, 'For tabs, try “Open Gmail in Chrome”.', 10, MUTED).pack(side='bottom', fill='x', pady=10)
        self.steps = tk.Text(self.body, height=4, wrap='word', padx=10, pady=8, undo=True, **opts)
        self.steps.insert('1.0', '\n'.join(row.get('steps', [])))
        self.steps.pack(fill='both', expand=True)
        def save(event=None):
            name = self.name.get()
            try:self.store.save(name, self.steps.get('1.0', 'end-1c').strip().splitlines(), key,
                                shortcut=self.shortcut.get())
            except (OSError, ValueError) as exc:
                messagebox.showerror('Could not save routine', str(exc), parent=self); return
            self.browse(name.strip().casefold())
        self.bind('<Control-s>', save)
        button(self.footer, 'Cancel', self.browse).pack(side='left')
        button(self.footer, 'Save routine', save, True).pack(side='right')
        self.name.focus_set()
