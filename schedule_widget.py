#!/usr/bin/env python3
# -*- coding: utf-8 -*-
"""
Week Schedule Widget —— 一个贴在桌面上的周课表/日程挂件。

特性
----
* 无边框圆角卡片，可拖动、可拖右下角改大小（内容随之自动缩放）
* 文字按格子大小自动适配字号，不会溢出
* 数据与代码分离：改 data.json 即可，右键「重新加载」立即生效
* 分类配色可自定义，支持任意类别
* 当前时间红线、今天高亮、位置与尺寸记忆、开机自启（自行添加）

依赖：Python 3.8+ 自带的 tkinter，无需 pip 安装。

用法
----
    python schedule_widget.py                # 使用同目录 data.json
    python schedule_widget.py my.json        # 指定数据文件

右键菜单：重新加载 / 置顶 / 重置大小 / 关闭。
左键拖动移动，拖右下角缩放。
"""

import datetime
import json
import os
import sys

import tkinter as tk

HERE = os.path.dirname(os.path.abspath(__file__))
DEFAULT_DATA = os.path.join(HERE, "data.json")
EXAMPLE_DATA = os.path.join(HERE, "data.example.json")
CFG = os.path.join(os.environ.get("APPDATA") or os.path.expanduser("~"),
                   "WeekScheduleWidget", "state.json")

FONT = "Microsoft YaHei UI"
WEEKDAYS = ["周一", "周二", "周三", "周四", "周五", "周六", "周日"]

# 默认主题（可在 data.json 的 theme 里覆盖）
DEFAULT_THEME = {
    "card": "#ffffff",
    "bg": "#f2f5fa",
    "ink": "#243247",
    "muted": "#8b97a8",
    "line": "#e7ecf5",
    "border": "#dfe6f1",
    "now": "#e0483b",
    "today": "#2f6fd0",
    "categories": {
        "course": {"label": "课程", "fill": "#dbe7fb", "ink": "#2b4570", "bar": "#7aa2dd"},
        "duty":   {"label": "值班", "fill": "#ffe6cc", "ink": "#8a4b00", "bar": "#e39a45"},
        "work":   {"label": "活动", "fill": "#f0ddff", "ink": "#5b2a86", "bar": "#a86fd6"},
    },
}

MIN_W, MIN_H = 420, 560
HANDLE = 22          # 右下角缩放手柄边长
DEFAULT_SIZE = (780, 1230)


# ---------------------------------------------------------------- 工具函数
def parse_hm(s):
    h, m = s.split(":")
    return int(h) * 60 + int(m)


def est_width(text, size):
    """粗略估算文本宽度（中文按一个字号、西文按 0.55 个字号）"""
    w = 0.0
    for ch in text:
        w += size * (1.0 if ord(ch) > 0x2E80 else 0.55)
    return w


def load_json(path, fallback=None):
    try:
        # utf-8-sig：兼容记事本/部分编辑器写入的 BOM
        with open(path, encoding="utf-8-sig") as f:
            return json.load(f)
    except Exception:
        return fallback


def save_state(state):
    try:
        os.makedirs(os.path.dirname(CFG), exist_ok=True)
        with open(CFG, "w", encoding="utf-8") as f:
            json.dump(state, f)
    except Exception:
        pass


def load_state():
    return load_json(CFG, {}) or {}


class WeekWidget:
    def __init__(self, data_path):
        self.data_path = data_path
        self.state = load_state()

        self.root = tk.Tk()
        self.root.title("Week Schedule Widget")
        self.root.overrideredirect(True)
        self.root.configure(bg=DEFAULT_THEME["bg"])

        w = int(self.state.get("w", DEFAULT_SIZE[0]))
        h = int(self.state.get("h", DEFAULT_SIZE[1]))
        x = int(self.state.get("x", 200))
        y = int(self.state.get("y", 60))
        self.root.geometry(f"{w}x{h}+{x}+{y}")

        self.canvas = tk.Canvas(self.root, highlightthickness=0,
                                bg=DEFAULT_THEME["bg"], bd=0)
        self.canvas.pack(fill="both", expand=True)

        self.menu = tk.Menu(self.root, tearoff=0)
        self.menu.add_command(label="重新加载数据", command=self.draw)
        self.menu.add_command(label="置顶 / 取消置顶", command=self.toggle_top)
        self.menu.add_command(label="重置大小", command=self.reset_size)
        self.menu.add_separator()
        self.menu.add_command(label="关闭", command=self.root.destroy)

        self.canvas.bind("<ButtonPress-1>", self.on_press)
        self.canvas.bind("<B1-Motion>", self.on_motion)
        self.canvas.bind("<ButtonRelease-1>", self.on_release)
        self.canvas.bind("<Button-3>", lambda e: self.menu.tk_popup(e.x_root, e.y_root))
        self.canvas.bind("<Motion>", self.on_hover)
        self.canvas.bind("<Configure>", self.on_configure)

        self.mode = None      # "move" | "resize"
        self.origin = None
        self.data = None
        self.theme = DEFAULT_THEME

        self.draw()
        self.tick()

    # ------------------------------------------------------------ 数据
    def load_data(self):
        data = load_json(self.data_path)
        if data is None:
            return None
        self.theme = dict(DEFAULT_THEME)
        self.theme.update(data.get("theme", {}) or {})
        cats = dict(DEFAULT_THEME["categories"])
        cats.update(self.theme.get("categories", {}) or {})
        self.theme["categories"] = cats
        return data

    # ------------------------------------------------------------ 绘制
    def size(self):
        return self.canvas.winfo_width(), self.canvas.winfo_height()

    def draw(self):
        c = self.canvas
        c.delete("all")
        data = self.load_data()
        W, H = self.size()
        if W <= 1 or H <= 1:
            return
        t = self.theme
        c.configure(bg=t["bg"])
        c.create_rectangle(0, 0, W, H, fill=t["bg"], outline="")

        if data is None:
            c.create_text(W / 2, H / 2, text="找不到数据文件\n" + self.data_path,
                          fill="#c0392b", font=(FONT, -13), justify="center")
            return

        start = datetime.date.fromisoformat(data["start"])
        h0 = int(data.get("day_start", 8))
        h1 = int(data.get("day_end", 22))

        # 自适应几何
        pad = max(8, round(W * 0.018))
        gutter = max(30, round(W * 0.060))
        col_w = (W - 2 * pad - gutter) / 7
        title_h = max(22, round(H * 0.026))
        head_h = max(28, round(H * 0.034))
        grid_top = pad + title_h + head_h
        grid_h = H - grid_top - pad * 0.8
        px = grid_h / ((h1 - h0) * 60)

        self.rrect(c, pad - 6, pad - 6, W - pad + 6, H - pad + 6, 14,
                   fill=t["card"], outline=t["border"])

        # 标题
        span = (start + datetime.timedelta(days=6)).strftime("%m.%d")
        c.create_text(pad + 2, pad + 2, anchor="nw",
                      text=f"{data.get('label', '')} · {start.strftime('%m.%d')} – {span}",
                      fill=t["ink"], font=(FONT, -self.fit_size(
                          f"{data.get('label','')} · 00.00 – 00.00", W * 0.6, title_h,
                          max_size=max(11, round(W * 0.023))), "bold"))
        if data.get("owner"):
            c.create_text(W - pad - 2, pad + 5, anchor="ne", text=data["owner"],
                          fill=t["muted"], font=(FONT, -max(8, round(W * 0.015))))

        today = datetime.date.today()
        today_idx = (today - start).days
        if not 0 <= today_idx <= 6:
            today_idx = -1

        day_size = max(9, min(round(col_w * 0.17), 22))
        date_size = max(7, min(round(col_w * 0.12), 16))
        for i in range(7):
            d = start + datetime.timedelta(days=i)
            cx = pad + gutter + i * col_w + col_w / 2
            c.create_text(cx, pad + title_h + head_h * 0.30, text=WEEKDAYS[i],
                          fill=t["today"] if i == today_idx else t["ink"],
                          font=(FONT, -day_size, "bold"))
            c.create_text(cx, pad + title_h + head_h * 0.72,
                          text=d.strftime("%m-%d"), fill=t["muted"],
                          font=(FONT, -date_size))
            if i == today_idx:
                c.create_line(cx - col_w * 0.18, pad + title_h + head_h * 0.92,
                              cx + col_w * 0.18, pad + title_h + head_h * 0.92,
                              fill=t["today"], width=2)

        # 网格
        hour_size = max(6, min(round(gutter * 0.28), 14))
        for hh in range(h0, h1 + 1):
            y = grid_top + (hh - h0) * 60 * px
            c.create_line(pad + 2, y, W - pad - 2, y, fill=t["line"], dash=(2, 4))
            c.create_text(pad + gutter - 6, y - 2, anchor="e", text=f"{hh:02d}",
                          fill=t["muted"], font=(FONT, -hour_size))
        for i in range(8):
            x = pad + gutter + i * col_w
            c.create_line(x, grid_top, x, grid_top + grid_h, fill=t["line"])

        # 事件块
        events = sorted(data["events"], key=lambda e: (e["day"], parse_hm(e["start"])))
        for e in events:
            cat = t["categories"].get(e.get("category", "course"),
                                      t["categories"]["course"])
            x1 = pad + gutter + e["day"] * col_w + 3
            x2 = pad + gutter + (e["day"] + 1) * col_w - 4
            y1 = grid_top + (parse_hm(e["start"]) - h0 * 60) * px
            y2 = grid_top + (parse_hm(e["end"]) - h0 * 60) * px - 2
            if y2 - y1 < 8:
                y2 = y1 + 8
            self.block(c, x1, y1, x2, y2, e, cat)

        # 当前时间
        now = datetime.datetime.now()
        if h0 <= now.hour < h1:
            ny = grid_top + ((now.hour - h0) * 60 + now.minute) * px
            c.create_line(pad + gutter, ny, W - pad - 2, ny, fill=t["now"], width=2)
            if today_idx >= 0:
                cx = pad + gutter + today_idx * col_w + 3
                c.create_oval(cx - 3, ny - 3, cx + 3, ny + 3,
                              fill=t["now"], outline="")

        # 缩放手柄
        c.create_line(W - 5, H - HANDLE + 6, W - HANDLE + 6, H - 5,
                      fill=t["muted"], dash=(2, 2))

    def block(self, c, x1, y1, x2, y2, e, cat):
        self.rrect(c, x1, y1, x2, y2, max(4, (x2 - x1) * 0.06),
                   fill=cat["fill"], outline="")
        c.create_rectangle(x1, y1 + 4, x1 + max(3, (x2 - x1) * 0.045), y2 - 4,
                           fill=cat["bar"], outline="")

        inner_x = x1 + max(6, (x2 - x1) * 0.09)
        avail_w = x2 - x1 - max(10, (x2 - x1) * 0.15)
        avail_h = y2 - y1 - 8

        name_size = max(8, round((x2 - x1) * 0.155))
        name_size = min(name_size, max(8, round(avail_h * 0.45)))
        # 优先单行：缩到基线的 70% 仍放不下才允许折行
        s = name_size
        while s > max(8, name_size * 0.7) and est_width(e["title"], s) > avail_w:
            s -= 1
        name_size = s
        item = None
        for s in range(name_size, 7, -1):
            item = c.create_text(inner_x, y1 + 4, anchor="nw", text=e["title"],
                                 fill=cat["ink"], width=avail_w, justify="left",
                                 font=(FONT, -s, "bold"))
            bb = c.bbox(item)
            if bb[3] - bb[1] <= avail_h * 0.60:
                break
            c.delete(item)
        bb = c.bbox(item)

        meta = " ".join(x for x in [f"{e['start']}–{e['end']}",
                                    e.get("place", "")] if x)
        room = avail_h - (bb[3] - y1) - 4
        if room > 8:
            for s in range(max(7, round(name_size * 0.82)), 5, -1):
                mi = c.create_text(inner_x, bb[3] + 2, anchor="nw", text=meta,
                                   fill=cat["ink"], width=avail_w, justify="left",
                                   font=(FONT, -s))
                mb = c.bbox(mi)
                if mb[3] - bb[3] <= room:
                    break
                c.delete(mi)

    def rrect(self, c, x1, y1, x2, y2, r, **kw):
        r = max(2, min(r, (x2 - x1) / 2, (y2 - y1) / 2))
        pts = [x1 + r, y1, x2 - r, y1, x2, y1, x2, y1 + r,
               x2, y2 - r, x2, y2, x2 - r, y2, x1 + r, y2,
               x1, y2, x1, y2 - r, x1, y1 + r, x1, y1]
        return c.create_polygon(pts, smooth=True, **kw)

    def fit_size(self, text, max_w, max_h, max_size, min_size=8):
        """给出一个能塞进 max_w × max_h 的字号（估算，用于标题）"""
        size = max_size
        while size > min_size:
            if len(text) * size * 0.62 <= max_w and size * 1.4 <= max_h:
                break
            size -= 1
        return size

    # ------------------------------------------------------------ 交互
    def on_configure(self, _e):
        self.draw()

    def on_hover(self, e):
        W, H = self.size()
        if e.x > W - HANDLE and e.y > H - HANDLE:
            self.canvas.configure(cursor="bottom_right_corner")
        else:
            self.canvas.configure(cursor="")

    def on_press(self, e):
        W, H = self.size()
        if e.x > W - HANDLE and e.y > H - HANDLE:
            self.mode = "resize"
            self.origin = (e.x_root, e.y_root, W, H)
        else:
            self.mode = "move"
            self.origin = (e.x_root, e.y_root,
                           self.root.winfo_x(), self.root.winfo_y())

    def on_motion(self, e):
        if not self.mode:
            return
        if self.mode == "move":
            x0, y0, wx, wy = self.origin
            self.root.geometry(f"+{wx + e.x_root - x0}+{wy + e.y_root - y0}")
        else:
            x0, y0, w0, h0 = self.origin
            w = max(MIN_W, w0 + e.x_root - x0)
            h = max(MIN_H, h0 + e.y_root - y0)
            self.root.geometry(f"{w}x{h}")

    def on_release(self, _e):
        if self.mode:
            self.state.update(x=self.root.winfo_x(), y=self.root.winfo_y(),
                              w=self.root.winfo_width(), h=self.root.winfo_height())
            save_state(self.state)
            self.mode = None
            self.draw()

    def toggle_top(self):
        self.root.attributes("-topmost", not self.root.attributes("-topmost"))

    def reset_size(self):
        self.root.geometry(f"{DEFAULT_SIZE[0]}x{DEFAULT_SIZE[1]}")
        self.state.update(w=DEFAULT_SIZE[0], h=DEFAULT_SIZE[1])
        save_state(self.state)
        self.root.after(120, self.draw)

    def tick(self):
        self.draw()
        self.root.after(60000, self.tick)

    def run(self):
        self.root.mainloop()


def main():
    if sys.platform == "win32":
        # 每显示器 DPI 感知：1 个 tk 单位 = 1 个物理像素，避免被系统再放大
        import ctypes
        try:
            ctypes.windll.user32.SetProcessDpiAwarenessContext(ctypes.c_void_p(-4))
        except Exception:
            try:
                ctypes.windll.shcore.SetProcessDpiAwareness(2)
            except Exception:
                pass

    path = sys.argv[1] if len(sys.argv) > 1 else DEFAULT_DATA
    if not os.path.exists(path) and os.path.exists(EXAMPLE_DATA):
        path = EXAMPLE_DATA
    WeekWidget(path).run()


if __name__ == "__main__":
    main()
