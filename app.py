"""画像に日時 (Windows 版)  画面の構成と流れは Android 版と同じ。画像の選択だけ Windows 標準のダイアログ。"""
import os
import queue
import threading
import tkinter as tk
from tkinter import filedialog, messagebox, ttk

from PIL import Image, ImageDraw, ImageTk

import core

FILETYPES = [("画像", "*.jpg *.jpeg *.png *.webp *.bmp *.tif *.tiff *.heic *.heif"), ("すべて", "*.*")]
PRESETS = ["#FFFFFF", "#000000", "#FF9500", "#FFE000", "#FF3B30", "#34C759", "#1E90FF"]
PAD = 16


def center(win, parent, w=None, h=None):
    win.update_idletasks()
    w = w or win.winfo_reqwidth()
    h = h or win.winfo_reqheight()
    x = parent.winfo_rootx() + (parent.winfo_width() - w) // 2
    y = parent.winfo_rooty() + (parent.winfo_height() - h) // 3
    win.geometry("%dx%d+%d+%d" % (w, h, max(0, x), max(0, y)))


class SettingsWindow(tk.Toplevel):
    """設定画面: 上にプレビューを固定し、下を項目のフォームにする"""
    HINT = "プレビュー: 4000×3000 の写真の場合"

    def __init__(self, app):
        super().__init__(app)
        self.app = app
        self.s = app.s
        self.title("設定")
        self.geometry("520x800")
        self.minsize(420, 480)
        self.transient(app)
        self.syncing = False

        self.preview = tk.Canvas(self, height=250, highlightthickness=0, bg="#d9d9d9")
        self.preview.pack(fill="x")
        self.preview.bind("<Configure>", lambda e: self.draw_preview())
        ttk.Label(self, text=self.HINT, anchor="center").pack(fill="x")

        body = ttk.Frame(self)
        body.pack(fill="both", expand=True)
        self.scroll = tk.Canvas(body, highlightthickness=0)
        bar = ttk.Scrollbar(body, orient="vertical", command=self.scroll.yview)
        self.scroll.configure(yscrollcommand=bar.set)
        bar.pack(side="right", fill="y")
        self.scroll.pack(side="left", fill="both", expand=True)
        self.form = ttk.Frame(self.scroll, padding=(PAD, 0, PAD, PAD))
        win = self.scroll.create_window(0, 0, window=self.form, anchor="nw")
        self.form.bind("<Configure>", lambda e: self.scroll.configure(scrollregion=self.scroll.bbox("all")))
        self.scroll.bind("<Configure>", lambda e: self.scroll.itemconfigure(win, width=e.width))
        self.bind("<MouseWheel>", lambda e: self.scroll.yview_scroll(-1 if e.delta > 0 else 1, "units"))
        self.bind("<Escape>", lambda e: self.destroy())
        self.build()

    # --- 描画 ---
    def draw_preview(self):
        W = max(50, self.preview.winfo_width())
        H = max(50, self.preview.winfo_height())
        k = min(W / 4000, H / 3000)
        w, h = max(1, int(4000 * k)), max(1, int(3000 * k))
        img = Image.new("RGBA", (w, h), (111, 147, 176, 255))
        d = ImageDraw.Draw(img)
        d.ellipse([w * .3 - w * .5, h * 1.35 - w * .5, w * .3 + w * .5, h * 1.35 + w * .5], fill=(76, 107, 74, 255))
        d.ellipse([w * .85 - w * .55, h * 1.5 - w * .55, w * .85 + w * .55, h * 1.5 + w * .55], fill=(52, 80, 58, 255))
        core.draw_stamp(img, "2026/01/23 12:34:56", self.s, k)
        self.photo = ImageTk.PhotoImage(img)
        self.preview.delete("all")
        self.preview.create_image(W // 2, 0, image=self.photo, anchor="n")

    def changed(self):
        core.save_settings(self.s)
        self.draw_preview()
        self.app.s_changed()

    # --- フォーム ---
    def heading(self, text):
        ttk.Label(self.form, text=text, font=("", 12)).pack(anchor="w", pady=(PAD, 6))

    def build(self):
        for c in self.form.winfo_children():
            c.destroy()
        self.heading("文字色")
        sw = ttk.Frame(self.form)
        sw.pack(fill="x")
        for i, col in enumerate(PRESETS):
            sw.columnconfigure(i, weight=1, uniform="sw")
            t = tk.Frame(sw, bg="#888888", height=44, cursor="hand2")
            t.grid(row=0, column=i, sticky="ew", padx=3)
            inner = tk.Frame(t, bg=col)
            inner.place(x=2, y=2, relwidth=1, relheight=1, width=-4, height=-4)
            for w in (t, inner):
                w.bind("<Button-1>", lambda e, c=col: self.set_color(c, None))
        self.rgb = []
        for i, name in enumerate(("赤", "緑", "青")):
            row = ttk.Frame(self.form)
            row.pack(fill="x", pady=2)
            ttk.Label(row, text=name, width=3).pack(side="left")
            sc = ttk.Scale(row, from_=0, to=255, orient="horizontal",
                           command=lambda v, i=i: self.rgb_moved())
            sc.pack(side="left", fill="x", expand=True, padx=8)
            self.rgb.append(sc)
        row = ttk.Frame(self.form)
        row.pack(fill="x", pady=2)
        ttk.Label(row, text="カラーコード #").pack(side="left")
        self.hex = tk.StringVar()
        ent = ttk.Entry(row, textvariable=self.hex, width=10)
        ent.pack(side="left", fill="x", expand=True, padx=(6, 0))
        self.hex.trace_add("write", lambda *a: self.hex_typed())
        self.set_color(self.s["color"], None)

        self.heading("サイズと距離の単位")
        self.unit = tk.BooleanVar(value=self.s["percent"])
        u = ttk.Frame(self.form)
        u.pack(fill="x")
        ttk.Radiobutton(u, text="ピクセル (px)", variable=self.unit, value=False,
                        command=self.unit_changed).pack(side="left")
        ttk.Radiobutton(u, text="パーセント (%)", variable=self.unit, value=True,
                        command=self.unit_changed).pack(side="left", padx=16)
        if self.s["percent"]:
            ttk.Label(self.form, text="文字サイズは画像の短辺、距離は横が幅・縦が高さに対する割合です",
                      foreground="#666").pack(anchor="w", pady=(4, 0))

        if self.s["percent"]:
            self.number("文字サイズ (%)", "size_pct", 20, 0.1)
        else:
            self.number("文字サイズ (px)", "size", 600, 1)

        self.heading("位置")
        self.pos = tk.StringVar(value=self.s["position"])
        for val, name in core.POSITIONS:
            ttk.Radiobutton(self.form, text=name, variable=self.pos, value=val,
                            command=self.pos_changed).pack(anchor="w")

        if self.s["percent"]:
            self.number("角からの横方向の距離 (%)", "margin_x_pct", 20, 0.1)
            self.number("角からの縦方向の距離 (%)", "margin_y_pct", 20, 0.1)
        else:
            self.number("角からの横方向の距離 (px)", "margin_x", 1000, 1)
            self.number("角からの縦方向の距離 (px)", "margin_y", 1000, 1)

        ttk.Button(self.form, text="初期設定に戻す", command=self.reset).pack(fill="x", pady=(PAD * 1.5, 0))
        self.draw_preview()

    def number(self, title, key, slider_max, step):
        """スライダーと数値入力。入力欄ではスライダーより大きい値も指定できる"""
        self.heading(title)
        lo, hi = core.LIMITS[key]
        whole = step >= 1
        row = ttk.Frame(self.form)
        row.pack(fill="x")
        var = tk.StringVar()

        def fmt(v):
            return str(int(round(v))) if whole else "%.1f" % v

        sc = ttk.Scale(row, from_=lo, to=slider_max, orient="horizontal")
        sc.pack(side="left", fill="x", expand=True, padx=(0, 8))
        ent = ttk.Entry(row, textvariable=var, width=8, justify="right")
        ent.pack(side="left")
        guard = [False]

        def store(v):
            self.s[key] = int(round(v)) if whole else round(v, 1)

        def moved(_):
            if guard[0]:
                return
            v = float(sc.get())
            v = round(v) if whole else round(v, 1)
            guard[0] = True
            var.set(fmt(v))
            guard[0] = False
            store(v)
            self.changed()

        def typed(*a):
            if guard[0]:
                return
            try:
                v = float(var.get())
            except ValueError:
                return
            if v < lo:
                return
            v = min(v, hi)
            guard[0] = True
            sc.set(min(v, slider_max))
            guard[0] = False
            store(v)
            self.changed()

        guard[0] = True
        sc.set(min(self.s[key], slider_max))
        var.set(fmt(self.s[key]))
        guard[0] = False
        sc.config(command=moved)
        var.trace_add("write", typed)

    # --- 項目ごとの処理 ---
    def set_color(self, color, source):
        self.s["color"] = color.upper()
        r, g, b = core.parse_color(color)
        self.syncing = True
        for sc, v in zip(self.rgb, (r, g, b)):
            sc.set(v)
        if source != "hex":
            self.hex.set(color.lstrip("#").upper())
        self.syncing = False
        self.changed()

    def rgb_moved(self):
        if self.syncing:
            return
        r, g, b = (int(round(float(sc.get()))) for sc in self.rgb)
        self.set_color("#%02X%02X%02X" % (r, g, b), None)

    def hex_typed(self):
        if self.syncing or len(self.hex.get()) != 6:
            return
        try:
            core.parse_color(self.hex.get())
        except ValueError:
            return
        self.set_color("#" + self.hex.get(), "hex")

    def unit_changed(self):
        self.s["percent"] = bool(self.unit.get())
        core.save_settings(self.s)
        self.app.s_changed()
        self.build()

    def pos_changed(self):
        self.s["position"] = self.pos.get()
        self.changed()

    def reset(self):
        self.s.clear()
        self.s.update(core.DEFAULTS)
        core.save_settings(self.s)
        self.app.s_changed()
        self.build()


class ModeDialog(tk.Toplevel):
    """保存方法の選択(コピー / 上書き / 戻る)"""

    def __init__(self, app, count):
        super().__init__(app)
        self.result = None
        self.title("%d枚の保存方法" % count)
        self.transient(app)
        self.resizable(False, False)
        ttk.Label(self, wraplength=420, justify="left", padding=PAD, text=(
            "コピーして保存: 元画像を残し、元の画像と同じフォルダに「名前_date」で保存します。\n\n"
            "上書き保存: 元画像を置き換えます。元に戻せません。")).pack()
        row = ttk.Frame(self, padding=(PAD, 0, PAD, PAD))
        row.pack(fill="x")
        self.buttons = {}
        for key, text in (("copy", "コピーして保存"), ("overwrite", "上書き保存"), ("back", "戻る")):
            b = ttk.Button(row, text=text, command=lambda k=key: self.done(k))
            b.pack(side="left", expand=True, fill="x", padx=3)
            self.buttons[key] = b
        self.bind("<Escape>", lambda e: self.done("back"))
        self.protocol("WM_DELETE_WINDOW", lambda: self.done("back"))
        center(self, app)
        self.grab_set()
        self.buttons["copy"].focus_set()

    def done(self, key):
        self.result = key
        self.destroy()


class ProgressDialog(tk.Toplevel):
    def __init__(self, app, total, on_cancel):
        super().__init__(app)
        self.title("保存しています")
        self.transient(app)
        self.resizable(False, False)
        self.protocol("WM_DELETE_WINDOW", lambda: None)
        self.bar = ttk.Progressbar(self, length=360, maximum=total)
        self.bar.pack(padx=PAD, pady=(PAD, 8))
        self.cancel = ttk.Button(self, text="中止", command=on_cancel)
        self.cancel.pack(pady=(0, PAD))
        center(self, app)
        self.grab_set()


class App(tk.Tk):
    def __init__(self):
        super().__init__()
        self.title(core.APP_NAME)
        self.geometry("560x780")
        self.minsize(420, 560)
        self.s = core.load_settings()
        self.paths = []
        self.checked = set()
        self.index = 0
        self.pil = None
        self.token = 0
        self.settings_win = None
        self.jobs = queue.Queue()  # ワーカースレッドから画面操作を頼むための窓口
        self.after(40, self.poll)

        self.build_main()
        self.build_preview()
        self.main.pack(fill="both", expand=True)
        self.bind("<Left>", lambda e: self.move(-1))
        self.bind("<Right>", lambda e: self.move(1))
        self.bind("<Escape>", lambda e: self.back())

    def post(self, fn):
        self.jobs.put(fn)

    def poll(self):
        try:
            while True:
                self.jobs.get_nowait()()
        except queue.Empty:
            pass
        self.after(40, self.poll)

    # ---------- メイン画面 ----------
    def build_main(self):
        self.main = ttk.Frame(self)
        inner = ttk.Frame(self.main)
        inner.place(relx=0.5, rely=0.5, anchor="center", relwidth=1.0)
        style = ttk.Style()
        style.configure("Big.TButton", font=("", 15), padding=(10, 22))
        ttk.Button(inner, text="画像を選択", style="Big.TButton", command=self.open_picker).pack(
            fill="x", padx=PAD * 2)
        ttk.Button(inner, text="設定", command=self.open_settings).pack(fill="x", padx=PAD * 2, pady=(6, 0))
        ttk.Label(inner, justify="center", anchor="center", wraplength=420, text=(
            "選んだ画像に撮影日時を入れて保存します。\n撮影日時がない画像は、ファイルの更新日時を使います。")
                  ).pack(fill="x", padx=PAD * 2, pady=(PAD, 0))

    def open_settings(self):
        if self.settings_win is not None and self.settings_win.winfo_exists():
            self.settings_win.lift()
            return
        self.settings_win = SettingsWindow(self)

    def s_changed(self):
        # 設定を変えたら、表示中のプレビューも作り直す
        if self.paths and self.preview.winfo_ismapped():
            self.load_current()

    def open_picker(self):
        paths = filedialog.askopenfilenames(parent=self, title="画像を選択", filetypes=FILETYPES)
        if paths:
            self.show_preview(list(paths))
        else:
            self.show_main()

    def show_main(self):
        self.preview.pack_forget()
        self.main.pack(fill="both", expand=True)
        self.title(core.APP_NAME)
        self.token += 1

    # ---------- プレビュー画面 ----------
    def build_preview(self):
        self.preview = ttk.Frame(self)
        self.info = ttk.Label(self.preview, anchor="center", justify="center", wraplength=520)
        self.info.pack(fill="x", pady=(8, 4))
        self.canvas = tk.Canvas(self.preview, bg="#222222", highlightthickness=0)
        self.canvas.pack(fill="both", expand=True)
        self.canvas.bind("<Configure>", lambda e: self.show_image())
        self.canvas.bind("<ButtonPress-1>", self.press)
        self.canvas.bind("<ButtonRelease-1>", self.release)
        self.check_var = tk.BooleanVar()
        self.check = ttk.Checkbutton(self.preview, text="この画像を保存する", variable=self.check_var,
                                     command=self.toggle)
        self.check.pack(pady=6)
        row = ttk.Frame(self.preview)
        row.pack(fill="x")
        for i in range(3):
            row.columnconfigure(i, weight=1, uniform="nav")
        self.prev_btn = ttk.Button(row, text="◀ 前へ", command=lambda: self.move(-1))
        self.prev_btn.grid(row=0, column=0, sticky="ew")
        self.all_btn = ttk.Button(row, command=self.toggle_all)
        self.all_btn.grid(row=0, column=1, sticky="ew")
        self.next_btn = ttk.Button(row, text="次へ ▶", command=lambda: self.move(1))
        self.next_btn.grid(row=0, column=2, sticky="ew")
        self.save_btn = ttk.Button(self.preview, command=self.save)
        self.save_btn.pack(fill="x", pady=(2, 0), ipady=6)

    def show_preview(self, paths):
        self.paths = paths
        self.checked = set(range(len(paths)))  # 最初は全部チェック
        self.index = 0
        self.main.pack_forget()
        self.preview.pack(fill="both", expand=True)
        self.load_current()

    def back(self):
        """戻る(Esc): 画像の選び直し。選ばなければメイン画面へ"""
        if self.preview.winfo_ismapped() and not self.busy():
            self.open_picker()

    def busy(self):
        return any(isinstance(w, (ModeDialog, ProgressDialog)) for w in self.winfo_children())

    def press(self, e):
        self.press_at = (e.x, e.y)

    def release(self, e):
        # 左右にドラッグして前後の画像へ
        dx, dy = e.x - self.press_at[0], e.y - self.press_at[1]
        if abs(dx) > 48 and abs(dx) > abs(dy):
            self.move(1 if dx < 0 else -1)

    def move(self, step):
        i = self.index + step
        if self.preview.winfo_ismapped() and 0 <= i < len(self.paths) and not self.busy():
            self.index = i
            self.load_current()

    def load_current(self):
        self.refresh_controls()
        self.token += 1
        token, path, s = self.token, self.paths[self.index], dict(self.s)
        self.info.config(text="読み込み中…")
        self.pil = None
        self.show_image()

        def work():
            try:
                r, err = core.make_preview(path, s), None
            except Exception as e:
                r, err = None, str(e) or e.__class__.__name__
            self.post(lambda: self.loaded(token, path, r, err))

        threading.Thread(target=work, daemon=True).start()

    def loaded(self, token, path, result, err):
        if token != self.token:
            return
        if err:
            self.info.config(text="プレビューできません: " + err)
            return
        self.pil, text, from_exif = result
        self.info.config(text="%s\n%s%s" % (os.path.basename(path), text,
                                            "(撮影日時)" if from_exif else "(撮影日時なし・ファイルの更新日時)"))
        self.show_image()

    def show_image(self):
        self.canvas.delete("all")
        if self.pil is None:
            return
        cw, ch = max(1, self.canvas.winfo_width()), max(1, self.canvas.winfo_height())
        r = min(cw / self.pil.width, ch / self.pil.height)
        size = (max(1, int(self.pil.width * r)), max(1, int(self.pil.height * r)))
        self.photo = ImageTk.PhotoImage(self.pil.resize(size, Image.Resampling.LANCZOS))
        self.canvas.create_image(cw // 2, ch // 2, image=self.photo)

    def toggle(self):
        (self.checked.add if self.check_var.get() else self.checked.discard)(self.index)
        self.refresh_controls()

    def toggle_all(self):
        if len(self.checked) == len(self.paths):
            self.checked.clear()
        else:
            self.checked = set(range(len(self.paths)))
        self.refresh_controls()

    def refresh_controls(self):
        n = len(self.paths)
        if n:
            self.title("プレビュー  %d / %d" % (self.index + 1, n))
        self.prev_btn.state(["!disabled"] if self.index > 0 else ["disabled"])
        self.next_btn.state(["!disabled"] if self.index < n - 1 else ["disabled"])
        self.check_var.set(self.index in self.checked)
        self.all_btn.config(text="全解除" if len(self.checked) == n else "全選択")
        self.save_btn.config(text="チェックした画像を保存(%d枚)" % len(self.checked))
        self.save_btn.state(["!disabled"] if self.checked else ["disabled"])

    # ---------- 保存 ----------
    def save(self):
        if not self.checked or self.busy():
            return
        order = sorted(self.checked)  # 一覧の並び順
        dlg = ModeDialog(self, len(order))
        self.wait_window(dlg)
        if dlg.result in ("copy", "overwrite"):
            self.run_save([self.paths[i] for i in order], dlg.result == "overwrite")

    def run_save(self, paths, overwrite):
        s = dict(self.s)
        state = {"index": 0, "saved": 0, "failed": 0, "errors": [], "cancelled": False}

        def cancel():
            state["cancelled"] = True
            dlg.cancel.state(["disabled"])

        dlg = ProgressDialog(self, len(paths), cancel)
        self.progress = dlg

        def work():
            while state["index"] < len(paths) and not state["cancelled"]:
                try:
                    core.save_one(paths[state["index"]], s, overwrite)
                    state["saved"] += 1
                except Exception as e:
                    state["failed"] += 1
                    if state["failed"] <= 5:
                        state["errors"].append("\n・%d枚目: %s" % (state["index"] + 1, str(e) or e.__class__.__name__))
                state["index"] += 1
                self.post(lambda: dlg.bar.config(value=state["index"]))
            self.post(finish)

        def finish():
            dlg.destroy()
            self.show_main()
            m = "%d枚を%s" % (state["saved"], "上書き保存しました。" if overwrite else "保存しました。")
            if not overwrite and state["saved"] > 0:
                m += "\n保存先: 元の画像と同じフォルダ"
            if state["cancelled"]:
                m += "\n途中で中止しました。"
            if state["failed"]:
                m += "\n\n失敗: %d枚%s" % (state["failed"], "".join(state["errors"]))
            (messagebox.showwarning if state["failed"] else messagebox.showinfo)("完了", m, parent=self)

        threading.Thread(target=work, daemon=True).start()


if __name__ == "__main__":
    App().mainloop()
