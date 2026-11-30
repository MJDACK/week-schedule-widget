#!/usr/bin/env python3
# -*- coding: utf-8 -*-
"""
Week Schedule Widget —— 贴在桌面上的周课表/日程挂件。

特性
----
* 无边框圆角卡片，可拖动、可拖右下角改大小（内容随之自动缩放）
* 文字按格子大小自动适配字号，优先单行，放不下才折行
* 多周数据：滚轮或右键切换上一周 / 下一周
* 冲突检测：同一时间段的两件事并排显示并标红
* 右键「设置」可视化增删改事件、读取 .ics 导入日程
* 数据与代码分离：data.json，右键「重新加载」即时生效
* 分类配色可自定义；当前时间红线、今天高亮、位置与尺寸记忆

依赖：Python 3.8+ 自带的 tkinter，无需 pip 安装。

用法
----
    python schedule_widget.py                # 使用同目录 data.json
    python schedule_widget.py my.json        # 指定数据文件
"""

import copy
import datetime
import json
import os
import re
import struct
import sys
import time
import zlib

import tkinter as tk
from tkinter import filedialog, messagebox, ttk

HERE = os.path.dirname(os.path.abspath(__file__))
DEFAULT_DATA = os.path.join(HERE, "data.json")
EXAMPLE_DATA = os.path.join(HERE, "data.example.json")
CFG = os.path.join(os.environ.get("APPDATA") or os.path.expanduser("~"),
                   "WeekScheduleWidget", "state.json")

FONT = "Microsoft YaHei UI"
WEEKDAYS = ["周一", "周二", "周三", "周四", "周五", "周六", "周日"]
TZ_OFFSET = datetime.timezone(datetime.timedelta(hours=8))

DEFAULT_THEME = {
    "card": "#ffffff",
    "bg": "#f2f5fa",
    "ink": "#243247",
    "muted": "#8b97a8",
    "line": "#e7ecf5",
    "border": "#dfe6f1",
    "now": "#e0483b",
    "today": "#2f6fd0",
    "conflict": "#e0483b",
    "categories": {
        "course": {"label": "课程", "fill": "#dbe7fb", "ink": "#2b4570", "bar": "#7aa2dd"},
        "duty":   {"label": "值班", "fill": "#ffe6cc", "ink": "#8a4b00", "bar": "#e39a45"},
        "work":   {"label": "活动", "fill": "#f0ddff", "ink": "#5b2a86", "bar": "#a86fd6"},
    },
}

MIN_W, MIN_H = 420, 560
HANDLE = 22          # 右下角缩放手柄边长（保留给底部提示用）
EDGE = 7             # 四条边可拖拽的宽度
CORNER = 18          # 四角拖拽区
DEFAULT_SIZE = (780, 1230)
CAT_CHOICES = {"自动": None, "课程": "course", "值班": "duty", "活动": "work"}
CURSOR = {
    "nw": "size_nw_se", "se": "size_nw_se",
    "ne": "size_ne_sw", "sw": "size_ne_sw",
    "n": "sb_v_double_arrow", "s": "sb_v_double_arrow",
    "w": "sb_h_double_arrow", "e": "sb_h_double_arrow",
}

# ---------------------------------------------------------------- 工具
def parse_hm(s):
    h, m = s.strip().split(":")
    return int(h) * 60 + int(m)


def norm_hm(s):
    m = re.match(r"^(\d{1,2})\s*[:：]\s*(\d{1,2})$", s.strip())
    if not m:
        return None
    h, mi = int(m.group(1)), int(m.group(2))
    if not (0 <= h <= 23 and 0 <= mi <= 59):
        return None
    return f"{h:02d}:{mi:02d}"


def est_width(text, size):
    w = 0.0
    for ch in text:
        w += size * (1.0 if ord(ch) > 0x2E80 else 0.55)
    return w


def load_json(path, fallback=None):
    try:
        with open(path, encoding="utf-8-sig") as f:  # 兼容 BOM
            return json.load(f)
    except Exception:
        return fallback


def save_json(path, obj):
    with open(path, "w", encoding="utf-8") as f:
        json.dump(obj, f, ensure_ascii=False, indent=2)


def save_state(state):
    try:
        os.makedirs(os.path.dirname(CFG), exist_ok=True)
        with open(CFG, "w", encoding="utf-8") as f:
            json.dump(state, f)
    except Exception:
        pass


def load_state():
    return load_json(CFG, {}) or {}


# ---------------------------------------------------------------- 导出 / 自启

def ics_escape(text):
    return (str(text).replace("\\", "\\\\").replace(";", "\\;")
            .replace(",", "\\,").replace("\n", "\\n"))


def _fold(line):
    """按 75 octet 折行（UTF-8 安全）"""
    out, cur, cur_len, limit = [], [], 0, 75
    for ch in line:
        n = len(ch.encode("utf-8"))
        if cur_len + n > limit:
            out.append("".join(cur))
            cur, cur_len, limit = [ch], n, 74
        else:
            cur.append(ch)
            cur_len += n
    out.append("".join(cur))
    return "\r\n ".join(out)


def build_ics(doc):
    """把整个文档（所有周）写成 iCalendar 文本"""
    stamp = datetime.datetime.now(datetime.timezone.utc).strftime("%Y%m%dT%H%M%SZ")
    lines = [
        "BEGIN:VCALENDAR", "VERSION:2.0",
        "PRODID:-//WeekCard//week-widget//CN", "CALSCALE:GREGORIAN",
        "METHOD:PUBLISH",
        "X-WR-CALNAME:%s" % ics_escape(doc.get("owner") or "课表"),
        "X-WR-TIMEZONE:Asia/Shanghai",
        "BEGIN:VTIMEZONE", "TZID:Asia/Shanghai",
        "X-LIC-LOCATION:Asia/Shanghai",
        "BEGIN:STANDARD", "DTSTART:19700101T000000",
        "TZOFFSETFROM:+0800", "TZOFFSETTO:+0800", "TZNAME:CST",
        "END:STANDARD", "END:VTIMEZONE",
    ]
    alarm = {"course": 10, "duty": 15, "work": 30}
    n = 0
    for wk in doc.get("weeks", []):
        try:
            start = datetime.date.fromisoformat(wk["start"])
        except Exception:
            continue
        for e in wk.get("events", []):
            d = start + datetime.timedelta(days=int(e.get("day", 0)))
            s = e["start"].replace(":", "") + "00"
            t = e["end"].replace(":", "") + "00"
            n += 1
            desc = " ".join(x for x in [wk.get("label", ""),
                                        f"{e['start']}-{e['end']}"] if x)
            lines += [
                "BEGIN:VEVENT",
                "UID:weekcard-%s-%s-%d@local" % (d.strftime("%Y%m%d"), s[:4], n),
                "DTSTAMP:%s" % stamp,
                "DTSTART;TZID=Asia/Shanghai:%sT%s" % (d.strftime("%Y%m%d"), s),
                "DTEND;TZID=Asia/Shanghai:%sT%s" % (d.strftime("%Y%m%d"), t),
                "SUMMARY:%s" % ics_escape(e.get("title", "")),
                "LOCATION:%s" % ics_escape(e.get("place", "")),
                "DESCRIPTION:%s" % ics_escape(desc),
                "CATEGORIES:%s" % ics_escape(e.get("category", "")),
                "TRANSP:OPAQUE",
                "BEGIN:VALARM",
                "TRIGGER:-PT%dM" % alarm.get(e.get("category"), 15),
                "ACTION:DISPLAY",
                "DESCRIPTION:%s" % ics_escape(e.get("title", "")),
                "END:VALARM",
                "END:VEVENT",
            ]
    lines.append("END:VCALENDAR")
    return "\r\n".join(_fold(l) for l in lines) + "\r\n", n


def write_png(path, w, h, rgb):
    """把 RGB 字节（长度 w*h*3，逐行）写成 PNG，不依赖 Pillow"""
    def chunk(tag, data):
        return (struct.pack(">I", len(data)) + tag + data
                + struct.pack(">I", zlib.crc32(tag + data) & 0xFFFFFFFF))

    raw = bytearray()
    for y in range(h):
        raw.append(0)                                  # filter: none
        raw += rgb[y * w * 3:(y + 1) * w * 3]
    out = (b"\x89PNG\r\n\x1a\n"
           + chunk(b"IHDR", struct.pack(">IIBBBBB", w, h, 8, 2, 0, 0, 0))
           + chunk(b"IDAT", zlib.compress(bytes(raw), 6))
           + chunk(b"IEND", b""))
    with open(path, "wb") as f:
        f.write(out)


def capture_window(root):
    """用 GDI 把窗口画到内存位图，返回 (w, h, rgb_bytes)；非 Windows 返回 None"""
    if sys.platform != "win32":
        return None
    import ctypes
    from ctypes import wintypes

    user32, gdi32 = ctypes.windll.user32, ctypes.windll.gdi32

    class RECT(ctypes.Structure):
        _fields_ = [("left", ctypes.c_long), ("top", ctypes.c_long),
                    ("right", ctypes.c_long), ("bottom", ctypes.c_long)]

    class BITMAPINFOHEADER(ctypes.Structure):
        _fields_ = [("biSize", wintypes.DWORD), ("biWidth", ctypes.c_long),
                    ("biHeight", ctypes.c_long), ("biPlanes", wintypes.WORD),
                    ("biBitCount", wintypes.WORD), ("biCompression", wintypes.DWORD),
                    ("biSizeImage", wintypes.DWORD),
                    ("biXPelsPerMeter", ctypes.c_long),
                    ("biYPelsPerMeter", ctypes.c_long),
                    ("biClrUsed", wintypes.DWORD), ("biClrImportant", wintypes.DWORD)]

    hwnd = wintypes.HWND(int(root.wm_frame(), 16))
    rect = RECT()
    user32.GetWindowRect(hwnd, ctypes.byref(rect))
    w, h = rect.right - rect.left, rect.bottom - rect.top
    if w <= 0 or h <= 0:
        return None

    # 客户区（去掉窗口边框和标题栏的黑边）
    client = RECT()
    user32.GetClientRect(hwnd, ctypes.byref(client))
    org = wintypes.POINT(0, 0)
    user32.ClientToScreen(hwnd, ctypes.byref(org))
    ox, oy = org.x - rect.left, org.y - rect.top
    cw, ch = client.right - client.left, client.bottom - client.top
    if cw <= 0 or ch <= 0:
        return None

    hdc = user32.GetWindowDC(hwnd)
    mem = gdi32.CreateCompatibleDC(hdc)
    hdr = BITMAPINFOHEADER()
    hdr.biSize = ctypes.sizeof(BITMAPINFOHEADER)
    hdr.biWidth, hdr.biHeight = w, -h          # 负数 = 自上而下
    hdr.biPlanes, hdr.biBitCount = 1, 32
    bits = ctypes.c_void_p()
    bmp = gdi32.CreateDIBSection(mem, ctypes.byref(hdr), 0,
                                 ctypes.byref(bits), None, 0)
    old = gdi32.SelectObject(mem, bmp)
    user32.PrintWindow(hwnd, mem, 2)            # PW_RENDERFULLCONTENT
    buf = ctypes.string_at(bits, w * h * 4)

    gdi32.SelectObject(mem, old)
    gdi32.DeleteObject(bmp)
    gdi32.DeleteDC(mem)
    user32.ReleaseDC(hwnd, hdc)

    rows = []
    for y in range(ch):
        src = ((y + oy) * w + ox) * 4
        row = buf[src:src + cw * 4]
        rgb_row = bytearray(cw * 3)
        rgb_row[0::3] = row[2::4]        # R
        rgb_row[1::3] = row[1::4]        # G
        rgb_row[2::3] = row[0::4]        # B
        rows.append(bytes(rgb_row))
    return cw, ch, b"".join(rows)


RUN_KEY = r"Software\Microsoft\Windows\CurrentVersion\Run"
RUN_NAME = "WeekScheduleWidget"


def autostart_command():
    exe = sys.executable
    pw = os.path.join(os.path.dirname(exe), "pythonw.exe")
    if os.path.exists(pw):
        exe = pw
    return f'"{exe}" "{os.path.abspath(sys.argv[0])}" "{os.path.abspath(sys.argv[1] if len(sys.argv) > 1 else DEFAULT_DATA)}"'


def autostart_enabled():
    if sys.platform != "win32":
        return False
    import winreg
    try:
        with winreg.OpenKey(winreg.HKEY_CURRENT_USER, RUN_KEY) as k:
            winreg.QueryValueEx(k, RUN_NAME)
            return True
    except OSError:
        return False


def set_autostart(on):
    if sys.platform != "win32":
        return False
    import winreg
    try:
        with winreg.OpenKey(winreg.HKEY_CURRENT_USER, RUN_KEY, 0,
                            winreg.KEY_SET_VALUE) as k:
            if on:
                winreg.SetValueEx(k, RUN_NAME, 0, winreg.REG_SZ, autostart_command())
            else:
                try:
                    winreg.DeleteValue(k, RUN_NAME)
                except OSError:
                    pass
        return True
    except OSError:
        return False


def normalize_doc(doc):
    """把老的单周格式统一成 weeks 列表"""
    if doc is None:
        return None
    doc = copy.deepcopy(doc)
    if "weeks" not in doc:
        week = {
            "label": doc.pop("label", ""),
            "start": doc.pop("start", datetime.date.today().isoformat()),
            "day_start": doc.pop("day_start", 8),
            "day_end": doc.pop("day_end", 22),
            "events": doc.pop("events", []),
        }
        doc["weeks"] = [week]
    for w in doc["weeks"]:
        w.setdefault("events", [])
        w.setdefault("day_start", 8)
        w.setdefault("day_end", 22)
    doc["weeks"].sort(key=lambda w: w.get("start", ""))
    return doc


def week_of(doc, day):
    """返回包含某天的周序号；找不到就取最近的一周"""
    best, best_d = 0, None
    for i, w in enumerate(doc["weeks"]):
        try:
            s = datetime.date.fromisoformat(w["start"])
        except Exception:
            continue
        e = s + datetime.timedelta(days=6)
        if s <= day <= e:
            return i
        d = min(abs((day - s).days), abs((day - e).days))
        if best_d is None or d < best_d:
            best, best_d = i, d
    return best


def find_conflicts(events):
    """返回 {index: True}（参与冲突的事件）以及每天的并排车道分配"""
    conflicts, lanes = set(), {}
    for d in range(7):
        idxs = sorted([i for i, e in enumerate(events) if e["day"] == d],
                      key=lambda i: parse_hm(events[i]["start"]))
        if not idxs:
            continue
        # 重叠簇
        cluster, end = [], -1
        clusters = []
        for i in idxs:
            a, b = parse_hm(events[i]["start"]), parse_hm(events[i]["end"])
            if cluster and a >= end:
                clusters.append(cluster)
                cluster, end = [], -1
            cluster.append(i)
            end = max(end, b) if end >= 0 else b
        if cluster:
            clusters.append(cluster)
        for cl in clusters:
            if len(cl) > 1:
                conflicts.update(cl)
            lane_ends = []
            for i in cl:
                a, b = parse_hm(events[i]["start"]), parse_hm(events[i]["end"])
                lane = next((k for k, e2 in enumerate(lane_ends) if e2 <= a), None)
                if lane is None:
                    lane = len(lane_ends)
                    lane_ends.append(b)
                else:
                    lane_ends[lane] = b
                lanes[i] = (lane, len(cl))
    return conflicts, lanes


# ---------------------------------------------------------------- iCalendar
def read_text(path):
    raw = open(path, "rb").read()
    for enc in ("utf-8-sig", "utf-16", "gb18030", "gbk"):
        try:
            return raw.decode(enc)
        except Exception:
            continue
    return raw.decode("utf-8", "replace")


def parse_dt(props, key):
    if key not in props:
        return None, False
    params, value = props[key]
    value = value.strip()
    if params.get("VALUE", "").upper() == "DATE" or len(value) == 8:
        try:
            return datetime.datetime.strptime(value[:8], "%Y%m%d"), True
        except ValueError:
            return None, False
    try:
        if value.endswith("Z"):
            dt = datetime.datetime.strptime(value, "%Y%m%dT%H%M%SZ")
            return dt.replace(tzinfo=datetime.timezone.utc).astimezone(TZ_OFFSET), False
        return datetime.datetime.strptime(value[:15], "%Y%m%dT%H%M%S"), False
    except ValueError:
        return None, False


def parse_rrule(value):
    out = {}
    for part in value.split(";"):
        if "=" in part:
            k, v = part.split("=", 1)
            out[k.upper()] = v
    return out


def guest_category(title):
    t = title or ""
    if any(k in t for k in ("值班", "执勤", "站岗", "轮值", "坐班")):
        return "duty"
    if any(k in t for k in ("会", "活动", "演出", "比赛", "志愿", "讲座",
                            "培训", "晚会", "节目", "排练", "搬运")):
        return "work"
    return "course"


def parse_ics(path, week_start, default_category=None):
    text = read_text(path).replace("\r\n", "\n").replace("\r", "\n")
    text = re.sub(r"\n[ \t]", "", text)
    week_end = week_start + datetime.timedelta(days=6)
    events, cur, skipped_allday = [], None, 0

    for ln in text.split("\n"):
        s = ln.strip()
        if s.upper() == "BEGIN:VEVENT":
            cur = {}
            continue
        if s.upper() == "END:VEVENT":
            if cur is not None:
                events.append(cur)
            cur = None
            continue
        if cur is None or ":" not in ln:
            continue
        key, value = ln.split(":", 1)
        parts = key.split(";")
        params = {}
        for p in parts[1:]:
            if "=" in p:
                k, v = p.split("=", 1)
                params[k.upper()] = v
        cur[parts[0].upper()] = (params, value)

    out = []
    for ev in events:
        if str(ev.get("STATUS", (None, ""))[1]).upper() == "CANCELLED":
            continue
        start, all_day = parse_dt(ev, "DTSTART")
        if not start:
            continue
        end, _ = parse_dt(ev, "DTEND")
        if all_day:
            skipped_allday += 1
            continue
        if not end or end <= start:
            end = start + datetime.timedelta(hours=1)

        title = str(ev.get("SUMMARY", ("", "未命名"))[1]).strip() or "未命名"
        place = str(ev.get("LOCATION", ("", ""))[1]).strip()
        cat = default_category or guest_category(title)

        occurrences = [start]
        rrule = ev.get("RRULE")
        if rrule:
            rule = parse_rrule(str(rrule[1]))
            if rule.get("FREQ", "").upper() == "WEEKLY":
                interval = max(1, int(rule.get("INTERVAL", "1") or 1))
                count = int(rule["COUNT"]) if rule.get("COUNT", "").isdigit() else None
                until = None
                if rule.get("UNTIL"):
                    u = rule["UNTIL"].strip()
                    try:
                        if u.endswith("Z"):
                            until = datetime.datetime.strptime(u, "%Y%m%dT%H%M%SZ").replace(
                                tzinfo=datetime.timezone.utc).astimezone(TZ_OFFSET)
                        else:
                            until = datetime.datetime.strptime(u[:15], "%Y%m%dT%H%M%S")
                    except ValueError:
                        until = None
                byday = [d for d in rule.get("BYDAY", "").split(",") if d]
                occurrences = []
                total = int(((week_end - week_start).days + 1) / (7 * interval)) + 2
                total = min(total, count or 999)
                for k in range(total):
                    base = start + datetime.timedelta(weeks=k * interval)
                    if count and k >= count:
                        break
                    if until and base > until:
                        break
                    if byday:
                        for token in byday:
                            delta = {"MO": 0, "TU": 1, "WE": 2, "TH": 3,
                                     "FR": 4, "SA": 5, "SU": 6}.get(token[-2:])
                            if delta is None:
                                continue
                            occurrences.append(base + datetime.timedelta(
                                days=(delta - base.weekday() + 7) % 7))
                    else:
                        occurrences.append(base)

        for occ in occurrences:
            d = occ.date()
            if not (week_start <= d <= week_end):
                continue
            e = occ + (end - start)
            out.append({
                "day": (d - week_start).days,
                "title": title,
                "start": occ.strftime("%H:%M"),
                "end": e.strftime("%H:%M") if e.date() == d else "23:59",
                "place": place,
                "category": cat,
            })

    out.sort(key=lambda x: (x["day"], parse_hm(x["start"])))
    return out, skipped_allday


# ---------------------------------------------------------------- 挂件
class WeekWidget:
    def __init__(self, data_path):
        self.data_path = data_path
        self.state = load_state()
        self.doc = None
        self.week_i = 0
        self.settings = None

        self.root = tk.Tk()
        self.root.title("Week Schedule Widget")
        self.root.overrideredirect(True)
        self.root.configure(bg=DEFAULT_THEME["bg"])

        w = int(self.state.get("w", DEFAULT_SIZE[0]))
        h = int(self.state.get("h", DEFAULT_SIZE[1]))
        if not (MIN_W <= w <= 4000) or not (MIN_H <= h <= 4000):
            w, h = DEFAULT_SIZE       # 状态被写坏时回退默认尺寸
        x = int(self.state.get("x", 200))
        y = int(self.state.get("y", 60))
        self.root.geometry(f"{w}x{h}+{x}+{y}")
        self._clamp_to_screen()

        self.canvas = tk.Canvas(self.root, highlightthickness=0,
                                bg=DEFAULT_THEME["bg"], bd=0)
        self.canvas.pack(fill="both", expand=True)

        # 菜单和对话框跟着屏幕 DPI 走，否则在高缩放屏上会很小
        try:
            scale = self.root.winfo_fpixels("1i") / 96.0
        except Exception:
            scale = 1.0
        user_scale = float(self.state.get("ui_scale", 1.0) or 1.0)
        self.ui_scale = max(1.0, scale) * max(0.8, min(3.0, user_scale))
        self.ui_user_scale = user_scale
        px = int(round(13 * self.ui_scale))
        self.ui_font = (FONT, -px)
        # 统一把 Tk 的命名字体改成像素大小，菜单 / 下拉框 / 列表都跟着变
        try:
            from tkinter import font as tkfont
            for name in ("TkDefaultFont", "TkMenuFont", "TkTextFont",
                         "TkHeadingFont", "TkCaptionFont", "TkTooltipFont"):
                try:
                    tkfont.nametofont(name).configure(size=-px)
                except Exception:
                    pass
        except Exception:
            pass
        self.menu = tk.Menu(self.root, tearoff=0, font=self.ui_font)
        self.menu.add_command(label="设置…", command=self.open_settings)
        self.menu.add_command(label="导出图片…", command=self.export_image)
        self.menu.add_command(label="导出图片（选比例）…", command=self.export_image_with_ratio)
        self.menu.add_command(label="导出 .ics…", command=self.export_ics)
        self.menu.add_command(label="快速导出 .ics（存到文档）", command=self.quick_export_ics)
        self.menu.add_separator()
        self.menu.add_command(label="上一周", command=lambda: self.shift_week(-1))
        self.menu.add_command(label="下一周", command=lambda: self.shift_week(1))
        self.menu.add_command(label="回到本周", command=self.goto_today)
        self.menu.add_separator()
        self.menu.add_command(label="重新加载数据", command=self.draw)
        self.menu.add_command(label="置顶 / 取消置顶", command=self.toggle_top)
        self.menu.add_command(label="重置大小", command=self.reset_size)
        self.menu.add_separator()
        self.menu.add_command(label="界面放大 +10%", command=lambda: self.bump_ui(0.1))
        self.menu.add_command(label="界面缩小 -10%", command=lambda: self.bump_ui(-0.1))
        self.menu.add_separator()
        self.menu.add_command(label="关闭", command=self.root.destroy)

        self.canvas.bind("<ButtonPress-1>", self.on_press)
        self.canvas.bind("<B1-Motion>", self.on_motion)
        self.canvas.bind("<ButtonRelease-1>", self.on_release)
        self.canvas.bind("<Button-3>", lambda e: self.menu.tk_popup(e.x_root, e.y_root))
        self.canvas.bind("<Motion>", self.on_hover)
        self.canvas.bind("<Leave>", lambda e: self.hide_tip())
        self.canvas.bind("<MouseWheel>", self.on_wheel)
        self.canvas.bind("<Button-4>", lambda e: self.wheel and self.shift_week(-1))
        self.canvas.bind("<Button-5>", lambda e: self.wheel and self.shift_week(1))
        self.canvas.bind("<Configure>", self.on_configure)

        self.mode = None
        self.origin = None
        self.theme = DEFAULT_THEME
        self.wheel = bool(self.state.get("wheel_switch", True))
        self._conf = 0
        self._hit = []
        self.tip = None
        self.tip_title = None
        self.tip_body = None
        self._cursor = ""
        self._last_size = None
        self._resize_job = None
        self._resizing = False
        self._now_ids = []
        self._grid = None
        self._drawn_date = None

        self.load()
        self.tick()

    # ------------------------------------------------------------ 数据
    def load(self):
        doc = normalize_doc(load_json(self.data_path))
        self.doc = doc
        if doc:
            self.theme = dict(DEFAULT_THEME)
            self.theme.update(doc.get("theme", {}) or {})
            cats = dict(DEFAULT_THEME["categories"])
            cats.update(self.theme.get("categories", {}) or {})
            self.theme["categories"] = cats
            self.week_i = week_of(doc, datetime.date.today())
        self.data = doc

    @property
    def week(self):
        if not self.doc or not self.doc["weeks"]:
            return None
        self.week_i = max(0, min(self.week_i, len(self.doc["weeks"]) - 1))
        return self.doc["weeks"][self.week_i]

    def shift_week(self, delta):
        if not self.doc:
            return
        n = len(self.doc["weeks"])
        self.week_i = (self.week_i + delta) % n
        self.draw()

    def goto_today(self):
        if self.doc:
            self.week_i = week_of(self.doc, datetime.date.today())
            self.draw()

    # ------------------------------------------------------------ 绘制
    def size(self):
        return self.canvas.winfo_width(), self.canvas.winfo_height()

    def draw(self):
        c = self.canvas
        c.delete("all")
        wk = self.week
        if wk is not None and self.doc is None:
            self.load()
        W, H = self.size()
        if W <= 1 or H <= 1:
            return
        t = self.theme
        c.configure(bg=t["bg"])
        c.create_rectangle(0, 0, W, H, fill=t["bg"], outline="")

        if wk is None:
            c.create_text(W / 2, H / 2, text="找不到数据文件\n" + self.data_path,
                          fill="#c0392b", font=(FONT, -13), justify="center")
            return

        try:
            start = datetime.date.fromisoformat(wk["start"])
        except Exception:
            start = datetime.date.today()
        h0 = int(wk.get("day_start", 8))
        h1 = int(wk.get("day_end", 22))

        pad = max(8, round(W * 0.018))
        gutter = max(30, round(W * 0.060))
        col_w = (W - 2 * pad - gutter) / 7
        title_h = max(22, round(H * 0.026))
        head_h = max(28, round(H * 0.034))
        grid_top = pad + title_h + head_h
        tip_h = max(18, round(H * 0.024))       # 底部留给"冲突统计 / 第几周"
        grid_h = H - grid_top - tip_h - pad * 0.6
        px = grid_h / ((h1 - h0) * 60)

        self.rrect(c, pad - 6, pad - 6, W - pad + 6, H - pad + 6, 14,
                   fill=t["card"], outline=t["border"]) if not self._resizing else \
            c.create_rectangle(pad - 6, pad - 6, W - pad + 6, H - pad + 6,
                               fill=t["card"], outline=t["border"])

        span = (start + datetime.timedelta(days=6)).strftime("%m.%d")
        head_txt = f"{wk.get('label', '')} · {start.strftime('%m.%d')} – {span}"
        c.create_text(pad + 2, pad + 2, anchor="nw", text=head_txt, fill=t["ink"],
                      font=(FONT, -self.fit_size(head_txt, W * 0.60, title_h,
                                                 max(11, round(W * 0.023))), "bold"))

        if self.doc.get("owner"):
            c.create_text(W - pad - 2, pad + 5, anchor="ne", text=self.doc["owner"],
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
            if self._resizing:
                continue
            c.create_text(cx, pad + title_h + head_h * 0.30, text=WEEKDAYS[i],
                          fill=t["today"] if i == today_idx else t["ink"],
                          font=(FONT, -day_size, "bold"))
            c.create_text(cx, pad + title_h + head_h * 0.72, text=d.strftime("%m-%d"),
                          fill=t["muted"], font=(FONT, -date_size))
            if i == today_idx:
                c.create_line(cx - col_w * 0.18, pad + title_h + head_h * 0.92,
                              cx + col_w * 0.18, pad + title_h + head_h * 0.92,
                              fill=t["today"], width=2)

        hour_size = max(6, min(round(gutter * 0.28), 14))
        for hh in range(h0, h1 + 1):
            y = grid_top + (hh - h0) * 60 * px
            c.create_line(pad + 2, y, W - pad - 2, y, fill=t["line"], dash=(2, 4))
            if not self._resizing:
                c.create_text(pad + gutter - 6, y - 2, anchor="e", text=f"{hh:02d}",
                              fill=t["muted"], font=(FONT, -hour_size))
        for i in range(8):
            x = pad + gutter + i * col_w
            c.create_line(x, grid_top, x, grid_top + grid_h, fill=t["line"])

        events = wk["events"]
        conflicts, lanes = find_conflicts(events)
        self._conf = len(conflicts)
        self._hit = []

        for i, e in enumerate(events):
            cat = t["categories"].get(e.get("category", "course"),
                                      t["categories"]["course"])
            lane, total = lanes.get(i, (0, 1))
            cell_w = (col_w - 6) / total
            x1 = pad + gutter + e["day"] * col_w + 3 + lane * cell_w
            x2 = x1 + cell_w - 3
            y1 = grid_top + (parse_hm(e["start"]) - h0 * 60) * px
            y2 = grid_top + (parse_hm(e["end"]) - h0 * 60) * px - 2
            if y2 - y1 < 8:
                y2 = y1 + 8
            self.block(c, x1, y1, x2, y2, e, cat, i in conflicts)
            self._hit.append((x1, y1, x2, y2, e))

        self._grid = (grid_top, pad, gutter, col_w, px, h0, h1, today_idx, W, H)
        self._drawn_date = datetime.date.today()
        self._now_ids = []
        self._draw_now()

        # 底部提示：冲突数量 / 周序号
        tip = ""
        if self._conf:
            tip = f"⚠ {self._conf} 个事件时间冲突"
        if len(self.doc["weeks"]) > 1:
            tip = (tip + "    " if tip else "") + f"{self.week_i + 1}/{len(self.doc['weeks'])} 周"
        if tip:
            c.create_text(W - pad - 2, grid_top + grid_h + 3, anchor="ne", text=tip,
                          fill=t["conflict"] if self._conf else t["muted"],
                          font=(FONT, -max(8, round(W * 0.013))))

        # 四角缩放手柄提示
        k = 10
        for cx, cy, sx, sy in ((5, 5, 1, 1), (W - 5, 5, -1, 1),
                               (5, H - 5, 1, -1), (W - 5, H - 5, -1, -1)):
            c.create_line(cx, cy + sy * k, cx + sx * k, cy + sy * k,
                          fill=t["line"], width=2)
            c.create_line(cx + sx * k, cy, cx + sx * k, cy + sy * k,
                          fill=t["line"], width=2)

    def block(self, c, x1, y1, x2, y2, e, cat, conflict=False):
        if self._resizing:
            c.create_rectangle(x1, y1, x2, y2, fill=cat["fill"], outline="")
            c.create_rectangle(x1, y1 + 4, x1 + 4, y2 - 4, fill=cat["bar"], outline="")
            if conflict:
                c.create_rectangle(x1, y1, x2, y2,
                                   outline=self.theme["conflict"], width=2)
            return
        self.rrect(c, x1, y1, x2, y2, max(4, (x2 - x1) * 0.06),
                   fill=cat["fill"], outline="")
        bar_w = max(3, min(5, (x2 - x1) * 0.045))
        c.create_rectangle(x1, y1 + 4, x1 + bar_w, y2 - 4, fill=cat["bar"], outline="")

        # 拖动缩放时只画色块，不排文字，省掉 80% 的绘制开销
        if self._resizing:
            if conflict:
                c.create_rectangle(x1, y1, x2, y2,
                                   outline=self.theme["conflict"], width=2)
            return

        inner_x = x1 + bar_w + 3
        avail_w = x2 - inner_x - 3
        avail_h = y2 - y1 - 8

        name_size = max(8, round((x2 - x1) * 0.155))
        name_size = min(name_size, max(8, round(avail_h * 0.45)))
        s = name_size
        while s > 7 and est_width(e["title"], s) > avail_w:
            s -= 1
        name_size = s

        item = None
        for sz in range(name_size, 6, -1):
            item = c.create_text(inner_x, y1 + 4, anchor="nw", text=e["title"],
                                 fill=cat["ink"], width=avail_w, justify="left",
                                 font=(FONT, -sz, "bold"))
            bb = c.bbox(item)
            if bb[3] - bb[1] <= avail_h * 0.62:
                break
            c.delete(item)
        bb = c.bbox(item)

        # 窄格子只显示时间，更窄就什么都不加
        if avail_w >= 78:
            meta = " ".join(x for x in [f"{e['start']}–{e['end']}",
                                        e.get("place", "")] if x)
        elif avail_w >= 50:
            meta = f"{e['start']}–{e['end']}"
        else:
            meta = ""
        room = avail_h - (bb[3] - y1) - 4
        if meta and room > 6:
            for sz in range(max(6, round(name_size * 0.8)), 5, -1):
                mi = c.create_text(inner_x, bb[3] + 2, anchor="nw", text=meta,
                                   fill=cat["ink"], width=avail_w, justify="left",
                                   font=(FONT, -sz))
                mb = c.bbox(mi)
                if mb[3] - bb[3] <= room:
                    break
                c.delete(mi)

        if conflict:
            c.create_rectangle(x1, y1, x2, y2, outline=self.theme["conflict"], width=2)
            if (x2 - x1) > 26 and (y2 - y1) > 22:
                c.create_text(x2 - 3, y1 + 3, anchor="ne", text="!",
                              fill=self.theme["conflict"],
                              font=(FONT, -max(8, round((x2 - x1) * 0.14)), "bold"))

    def rrect(self, c, x1, y1, x2, y2, r, **kw):
        r = max(2, min(r, (x2 - x1) / 2, (y2 - y1) / 2))
        pts = [x1 + r, y1, x2 - r, y1, x2, y1, x2, y1 + r,
               x2, y2 - r, x2, y2, x2 - r, y2, x1 + r, y2,
               x1, y2, x1, y2 - r, x1, y1 + r, x1, y1]
        return c.create_polygon(pts, smooth=True, **kw)

    def fit_size(self, text, max_w, max_h, max_size, min_size=8):
        size = max_size
        while size > min_size:
            if est_width(text, size) <= max_w and size * 1.4 <= max_h:
                break
            size -= 1
        return size

    # ------------------------------------------------------------ 交互
    def _clamp_to_screen(self):
        """上次退出时如果位置/尺寸落在屏幕外，拉回来，免得看不见"""
        try:
            self.root.update_idletasks()
            w, h = self.root.winfo_width(), self.root.winfo_height()
            if sys.platform == "win32":
                import ctypes
                user32 = ctypes.windll.user32
                vx, vy = user32.GetSystemMetrics(76), user32.GetSystemMetrics(77)
                vw, vh = user32.GetSystemMetrics(78), user32.GetSystemMetrics(79)
            else:
                vx, vy, vw, vh = 0, 0, self.root.winfo_screenwidth(), self.root.winfo_screenheight()
            x, y = self.root.winfo_x(), self.root.winfo_y()
            if w > vw:
                w = vw
            if h > vh:
                h = vh
            nx = min(max(x, vx), vx + vw - w)
            ny = min(max(y, vy), vy + vh - h)
            if (nx, ny, w, h) != (x, y, self.root.winfo_width(), self.root.winfo_height()):
                self.root.geometry(f"{w}x{h}+{nx}+{ny}")
                self.state.update(x=nx, y=ny, w=w, h=h)
                save_state(self.state)
        except Exception:
            pass

    def on_configure(self, e):
        """拖动窗口时会连发 Configure，合并成一次重绘"""
        size = (e.width, e.height)
        if size == self._last_size:
            return
        self._last_size = size
        if self._resize_job is not None:
            try:
                self.root.after_cancel(self._resize_job)
            except Exception:
                pass
        self._resize_job = self.root.after(30, self._flush_resize)

    def _flush_resize(self):
        self._resize_job = None
        self.draw()

    def zone_at(self, e):
        """判断鼠标落在哪个边框/角落，四边四角都能拉"""
        W, H = self.size()
        x, y = e.x, e.y
        l, r = x <= EDGE, x >= W - EDGE
        t, b = y <= EDGE, y >= H - EDGE
        cl = x <= CORNER
        cr = x >= W - CORNER
        ct = y <= CORNER
        cb = y >= H - CORNER
        if ct and cl:
            return "nw"
        if ct and cr:
            return "ne"
        if cb and cl:
            return "sw"
        if cb and cr:
            return "se"
        if t:
            return "n"
        if b:
            return "s"
        if l:
            return "w"
        if r:
            return "e"
        return ""

    def on_hover(self, e):
        zone = self.zone_at(e)
        cur = CURSOR.get(zone, "")
        if cur != self._cursor:
            self.canvas.configure(cursor=cur)
            self._cursor = cur
        if self.mode:
            return
        ev = None
        for x1, y1, x2, y2, item in reversed(self._hit):
            if x1 <= e.x <= x2 and y1 <= e.y <= y2:
                ev = item
                break
        if ev is None:
            self.hide_tip()
        else:
            self.show_tip(e, ev)

    def show_tip(self, e, ev):
        wk = self.week
        day = WEEKDAYS[ev["day"]]
        try:
            d = (datetime.date.fromisoformat(wk["start"])
                 + datetime.timedelta(days=ev["day"])).strftime("%m-%d")
        except Exception:
            d = ""
        cats = self.theme["categories"]
        cat = cats.get(ev.get("category", ""), {}).get("label", "")

        title = ev["title"]
        body = [f"{d} {day}  {ev['start']} – {ev['end']}"]
        if ev.get("place"):
            body.append(ev["place"])
        meta = " · ".join(x for x in [cat, wk.get("label", "")] if x)
        if meta:
            body.append(meta)

        if self.tip is not None:
            try:
                self.tip_title.configure(text=title)
                self.tip_body.configure(text="\n".join(body))
                self.tip.geometry(f"+{e.x_root + 18}+{e.y_root + 16}")
                return
            except Exception:
                self.tip = None

        tw = tk.Toplevel(self.root)
        tw.overrideredirect(True)
        tw.attributes("-topmost", True)
        try:
            tw.attributes("-alpha", 0.98)
        except Exception:
            pass
        outer = tk.Frame(tw, bg=self.theme["border"], padx=2, pady=2)
        outer.pack()
        W = self.size()[0]
        t_size = max(15, round(W * 0.024))
        b_size = max(12, round(W * 0.018))
        pad = max(8, round(W * 0.018))
        inner = tk.Frame(outer, bg="#ffffff", padx=pad, pady=max(6, pad - 2))
        inner.pack()
        tw.tip_title = tk.Label(inner, text=title, justify="left", anchor="w",
                                bg="#ffffff", fg=self.theme["ink"],
                                font=(FONT, -t_size, "bold"))
        tw.tip_title.pack(anchor="w")
        tw.tip_body = tk.Label(inner, text="\n".join(body), justify="left", anchor="w",
                               bg="#ffffff", fg="#4b5a72",
                               font=(FONT, -b_size), pady=max(2, round(W * 0.005)))
        tw.tip_body.pack(anchor="w")
        tw.geometry(f"+{e.x_root + 18}+{e.y_root + 16}")
        self.tip, self.tip_title, self.tip_body = tw, tw.tip_title, tw.tip_body

    def hide_tip(self):
        if self.tip is not None:
            try:
                self.tip.destroy()
            except Exception:
                pass
            self.tip = None
            self.tip_title = None
            self.tip_body = None

    def on_press(self, e):
        zone = self.zone_at(e)
        if zone:
            self.mode = "resize"
            self.origin = (e.x_root, e.y_root,
                           self.root.winfo_x(), self.root.winfo_y(),
                           self.root.winfo_width(), self.root.winfo_height(), zone)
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
            x0, y0, wx, wy, w0, h0, zone = self.origin
            self._resizing = True
            dx, dy = e.x_root - x0, e.y_root - y0
            w, h, x, y = w0, h0, wx, wy
            if "e" in zone:
                w = max(MIN_W, w0 + dx)
            if "s" in zone:
                h = max(MIN_H, h0 + dy)
            if "w" in zone:
                w = max(MIN_W, w0 - dx)
                x = wx + (w0 - w)
            if "n" in zone:
                h = max(MIN_H, h0 - dy)
                y = wy + (h0 - h)
            self.root.geometry(f"{int(w)}x{int(h)}+{int(x)}+{int(y)}")

    def on_release(self, _e):
        if not self.mode:
            return
        # 只有真的拖过右下角才改尺寸，避免启动时的杂散事件把尺寸写坏
        if self.mode == "resize":
            self.state.update(w=self.root.winfo_width(), h=self.root.winfo_height())
            self._resizing = False
        self.state.update(x=self.root.winfo_x(), y=self.root.winfo_y())
        save_state(self.state)
        self.mode = None
        self.draw()

    def on_wheel(self, e):
        if not self.wheel:
            return
        self.shift_week(-1 if e.delta > 0 else 1)

    def toggle_top(self):
        self.root.attributes("-topmost", not self.root.attributes("-topmost"))

    def bump_ui(self, delta):
        """菜单 / 设置窗口的字号放大或缩小一档，记在状态里"""
        cur = float(self.state.get("ui_scale", 1.0) or 1.0)
        cur = max(0.8, min(2.5, cur + delta))
        self.state["ui_scale"] = cur
        save_state(self.state)
        self.ui_scale = max(1.0, self.ui_scale / max(0.8, self.ui_user_scale) * cur)
        self.ui_user_scale = cur
        px = int(round(13 * self.ui_scale))
        self.ui_font = (FONT, -px)
        try:
            from tkinter import font as tkfont
            for name in ("TkDefaultFont", "TkMenuFont", "TkTextFont",
                         "TkHeadingFont", "TkCaptionFont", "TkTooltipFont"):
                try:
                    tkfont.nametofont(name).configure(size=-px)
                except Exception:
                    pass
        except Exception:
            pass
        self.menu.configure(font=self.ui_font)
        if self.settings is not None and self.settings.winfo_exists():
            self.settings.destroy()
        messagebox.showinfo("界面字号", f"现在是 {int(cur * 100)}%", parent=self.root)

    def reset_size(self):
        self.root.geometry(f"{DEFAULT_SIZE[0]}x{DEFAULT_SIZE[1]}")
        self.state.update(w=DEFAULT_SIZE[0], h=DEFAULT_SIZE[1])
        save_state(self.state)
        self.root.after(120, self.draw)

    def open_settings(self):
        if self.settings is not None and self.settings.winfo_exists():
            self.settings.lift()
            self.settings.focus_force()
            return
        self.settings = SettingsWindow(self)


    def _docs_dir(self):
        home = os.path.expanduser("~")
        docs = os.path.join(home, "Documents")
        return docs if os.path.isdir(docs) else home

    def _in_profile(self, d):
        """只认当前用户目录下的位置，别往 Program Files、网盘目录里写"""
        try:
            home = os.path.realpath(os.path.expanduser("~")).lower()
            return os.path.realpath(d).lower().startswith(home)
        except Exception:
            return False

    def _writable(self, d):
        """真去写一个临时文件判断，别信 os.access（Windows 上不准）"""
        probe = os.path.join(d, ".weekcard_write_test")
        try:
            with open(probe, "w", encoding="utf-8") as f:
                f.write("x")
            os.remove(probe)
            return True
        except Exception:
            return False

    def default_ics_path(self):
        st = load_state()
        path = st.get("ics_path")
        # 上次的目录要满足：存在、在当前用户目录下、真能写；否则退回「文档」
        if path:
            d = os.path.dirname(path)
            if (not d or not os.path.isdir(d) or not self._in_profile(d)
                    or not self._writable(d)):
                path = None
        if not path:
            path = os.path.join(self._docs_dir(), "课表.ics")
        return path

    def _log_export(self, msg):
        try:
            path = os.path.join(os.path.dirname(CFG), "export.log")
            os.makedirs(os.path.dirname(path), exist_ok=True)
            with open(path, "a", encoding="utf-8") as f:
                f.write(f"{datetime.datetime.now():%Y-%m-%d %H:%M:%S}  {msg}\n")
        except Exception:
            pass

    def _candidate_dirs(self):
        """按顺序试：文档 → 桌面 → 临时目录 → 数据文件所在目录"""
        home = os.path.expanduser("~")
        out = [self._docs_dir(),
               os.path.join(home, "Desktop"),
               os.environ.get("TEMP") or os.environ.get("TMP") or "",
               os.path.dirname(os.path.abspath(self.data_path))]
        seen, uniq = set(), []
        for d in out:
            if d and os.path.isdir(d) and d.lower() not in seen:
                seen.add(d.lower())
                uniq.append(d)
        return uniq

    def quick_export_ics(self):
        """不弹保存框：依次试几个目录，第一个能写的就用"""
        doc = self.data or load_json(self.data_path)
        if not doc:
            return None
        text, count = build_ics(doc)
        name = datetime.datetime.now().strftime("课表_%Y%m%d-%H%M.ics")
        tried = []
        for d in self._candidate_dirs():
            path = os.path.join(d, name)
            try:
                with open(path, "w", encoding="utf-8", newline="") as f:
                    f.write(text)
            except Exception as exc:  # noqa: BLE001
                tried.append(f"{path} -> {exc.__class__.__name__}: {exc}")
                continue
            self._log_export(f"quick ok {path} ({count} 个)")
            if tried:
                self._log_export("quick 跳过的位置: " + " | ".join(tried))
            messagebox.showinfo("已导出", f"{count} 个事件：\n{path}", parent=self.root)
            return path
        self._log_export("quick 全部失败: " + " | ".join(tried))
        messagebox.showerror(
            "导出失败",
            "这些位置都写不进去：\n" + "\n".join(tried[:4]),
            parent=self.root)
        return None

    def export_ics(self, ask=True):
        doc = self.data or load_json(self.data_path)
        if not doc:
            messagebox.showerror("导出失败", "没有可导出的数据", parent=self.root)
            return None
        path = self.default_ics_path()
        if ask:
            path = filedialog.asksaveasfilename(
                parent=self.root, title="导出 .ics", defaultextension=".ics",
                initialfile=os.path.basename(path),
                initialdir=os.path.dirname(path) or self._docs_dir(),
                filetypes=[("iCalendar", "*.ics")])
            if not path:
                return None
        try:
            text, count = build_ics(doc)
            d = os.path.dirname(path)
            if d:
                os.makedirs(d, exist_ok=True)
            with open(path, "w", encoding="utf-8", newline="") as f:
                f.write(text)
            self._log_export(f"ics ok  {path}  ({count} 个)")
        except (PermissionError, OSError) as exc:
            self._log_export(f"ics 失败 {path}  {exc!r}")
            # 写不进去就按顺序换地方，别让人卡在权限弹窗上
            name = os.path.basename(path) or "课表.ics"
            fallback = None
            for d in self._candidate_dirs():
                cand = os.path.join(d, name)
                try:
                    with open(cand, "w", encoding="utf-8", newline="") as f:
                        f.write(text)
                    fallback = cand
                    break
                except Exception as exc2:  # noqa: BLE001
                    self._log_export(f"ics 回退失败 {cand}  {exc2!r}")
            if fallback is None:
                messagebox.showerror("导出失败", f"{path}\n{exc}", parent=self.root)
                return None
            st = load_state()
            st["ics_path"] = fallback
            save_state(st)
            messagebox.showinfo(
                "已改存到「文档」",
                f"原位置写不进去：\n{path}\n\n已改存到：\n{fallback}",
                parent=self.root)
            return fallback
        except Exception as exc:  # noqa: BLE001
            messagebox.showerror("导出失败", str(exc), parent=self.root)
            return None
        st = load_state()
        st["ics_path"] = path
        save_state(st)
        messagebox.showinfo("已导出", f"{count} 个事件：\n{path}", parent=self.root)
        return path

    # ------------------------------------------------------------ 导出图片
    def default_export_path(self):
        st = load_state()
        path = st.get("export_path")
        if path:
            d = os.path.dirname(path)
            if (not d or not os.path.isdir(d) or not self._in_profile(d)
                    or not self._writable(d)):
                path = None
        if not path:
            pics = os.path.join(os.path.expanduser("~"), "Pictures")
            path = os.path.join(pics if os.path.isdir(pics) else os.path.expanduser("~"),
                                "课表.png")
        return path

    # 导出用的尺寸预设（长边固定，比例跟手机常见的几种对上）
    EXPORT_PRESETS = [
        ("当前窗口", None),
        ("1:1 方图 1440×1440", (1440, 1440)),
        ("4:5 竖图 1200×1500", (1200, 1500)),
        ("9:16 竖图 1080×1920", (1080, 1920)),
        ("16:9 横图 1920×1080", (1920, 1080)),
    ]

    def export_image_with_ratio(self):
        """选一个比例再导出：临时把窗口调成目标尺寸，截完再还原"""
        win = tk.Toplevel(self.root)
        win.title("导出图片")
        win.configure(bg="#f7f9fc")
        win.resizable(False, False)
        win.transient(self.root)
        win.grab_set()
        frm = ttk.Frame(win, padding=16)
        frm.pack(fill="both", expand=True)
        ttk.Label(frm, text="导出尺寸").grid(row=0, column=0, sticky="w", pady=4)
        v = tk.StringVar(value=self.EXPORT_PRESETS[1][0])
        cb = ttk.Combobox(frm, textvariable=v, state="readonly", width=24,
                          values=[p[0] for p in self.EXPORT_PRESETS])
        cb.grid(row=0, column=1, pady=4, padx=(8, 0))
        ttk.Label(frm, text="导出后会恢复原来的窗口大小",
                  foreground="#8b97a8").grid(row=1, column=0, columnspan=2,
                                             sticky="w", pady=(6, 2))
        btns = ttk.Frame(frm)
        btns.grid(row=2, column=0, columnspan=2, pady=(10, 0))
        result = {"size": "cancel"}

        def ok():
            result["size"] = v.get()
            win.destroy()

        ttk.Button(btns, text="导出", command=ok).pack(side="left")
        ttk.Button(btns, text="取消", command=win.destroy).pack(side="left", padx=8)
        win.update_idletasks()
        x = self.root.winfo_x() + (self.root.winfo_width() - win.winfo_reqwidth()) // 2
        y = self.root.winfo_y() + 80
        win.geometry(f"+{max(0, x)}+{max(0, y)}")
        self.root.wait_window(win)
        if result["size"] == "cancel":
            return None
        size = dict(self.EXPORT_PRESETS)[result["size"]]
        return self.export_image(ask=True, size=size)

    def export_image(self, ask=True, size=None):
        self.hide_tip()
        self.root.update_idletasks()
        path = self.default_export_path()
        if size:
            base = os.path.join(os.path.dirname(path) or os.path.expanduser("~"),
                                f"课表_{size[0]}x{size[1]}.png")
            path = base
        if ask:
            path = filedialog.asksaveasfilename(
                parent=self.root, title="导出图片", defaultextension=".png",
                initialfile=os.path.basename(path),
                initialdir=os.path.dirname(path) or os.path.expanduser("~"),
                filetypes=[("PNG 图片", "*.png")])
            if not path:
                return None
        try:
            old_geo = None
            if size:
                old_geo = (self.root.winfo_x(), self.root.winfo_y(),
                           self.root.winfo_width(), self.root.winfo_height())
                self.root.geometry(f"{size[0]}x{size[1]}+{max(0, old_geo[0])}+"
                                   f"{max(0, old_geo[1])}")
                self.root.update_idletasks()
                self.root.after(120)
                self.root.update()
                time.sleep(0.12)
                self.draw()
                self.root.update()
            shot = capture_window(self.root)
            if shot is None:
                messagebox.showerror("导出失败", "当前系统不支持窗口截图导出", parent=self.root)
                return None
            w, h, rgb = shot
            os.makedirs(os.path.dirname(path) or ".", exist_ok=True)
            write_png(path, w, h, rgb)
        except Exception as exc:  # noqa: BLE001
            messagebox.showerror("导出失败", str(exc), parent=self.root)
            return None
        finally:
            if size and old_geo:
                self.root.geometry(f"{old_geo[2]}x{old_geo[3]}+{old_geo[0]}+{old_geo[1]}")
                self.root.update_idletasks()
                self.draw()
        st = load_state()
        st["export_path"] = path
        save_state(st)
        messagebox.showinfo("已导出", f"已保存到：\n{path}", parent=self.root)
        return path

    def _draw_now(self):
        """只重画当前时间那条线，避免每分钟整屏重绘"""
        if not self._grid:
            return
        c = self.canvas
        for i in self._now_ids:
            c.delete(i)
        self._now_ids = []
        grid_top, pad, gutter, col_w, px, h0, h1, today_idx, W, H = self._grid
        now = datetime.datetime.now()
        if not (h0 <= now.hour < h1):
            return
        ny = grid_top + ((now.hour - h0) * 60 + now.minute) * px
        self._now_ids.append(c.create_line(pad + gutter, ny, W - pad - 2, ny,
                                           fill=self.theme["now"], width=2))
        if today_idx >= 0:
            cx = pad + gutter + today_idx * col_w + 3
            self._now_ids.append(c.create_oval(cx - 3, ny - 3, cx + 3, ny + 3,
                                               fill=self.theme["now"], outline=""))

    def tick(self):
        """每分钟对齐刷新一次时间线；跨天才整屏重绘"""
        try:
            if self._drawn_date != datetime.date.today():
                self.draw()
            else:
                self._draw_now()
        finally:
            now = datetime.datetime.now()
            self.root.after(int((60 - now.second) * 1000) + 50, self.tick)

    def run(self):
        self.root.mainloop()


# ---------------------------------------------------------------- 设置窗口
class SettingsWindow(tk.Toplevel):
    def __init__(self, app):
        super().__init__(app.root)
        self.app = app
        self.title("设置 · Week Schedule Widget")
        self.configure(bg="#f7f9fc")
        self.minsize(640, 480)
        self.attributes("-topmost", True)
        self.transient(app.root)
        sw, sh = self.winfo_screenwidth(), self.winfo_screenheight()
        k = min(getattr(self.app, "ui_scale", 1.0), 1.5)
        win_w, win_h = int(830 * k), int(676 * k)
        self.geometry(f"{win_w}x{win_h}+{max(0, (sw - win_w) // 2)}+"
                      f"{max(24, (sh - win_h) // 4)}")

        self.doc = normalize_doc(load_json(app.data_path)) or {
            "owner": "", "weeks": [{"label": "", "start": str(datetime.date.today()),
                                    "events": []}]}
        self.doc.setdefault("owner", "")
        self.idx = max(0, min(app.week_i, len(self.doc["weeks"]) - 1))

        self.build()
        self.load_week()
        self.bind("<Escape>", lambda e: self.close())
        self.protocol("WM_DELETE_WINDOW", self.close)

    @property
    def week(self):
        return self.doc["weeks"][self.idx]

    # ---------------------------------------------------------- UI
    def build(self):
        style = ttk.Style(self)
        try:
            style.theme_use("clam")
        except Exception:
            pass
        fpx = getattr(self.app, "ui_font", (FONT, -13))[1]
        style.configure("Treeview", rowheight=max(24, int(-fpx * 1.9)),
                        font=(FONT, fpx))
        style.configure("TButton", font=(FONT, fpx))
        style.configure("TLabel", font=(FONT, fpx))
        style.configure("TEntry", font=(FONT, fpx))
        style.configure("TCombobox", font=(FONT, fpx))
        style.configure("TCheckbutton", font=(FONT, fpx))
        style.configure("TRadiobutton", font=(FONT, fpx))
        style.configure("Treeview.Heading", font=(FONT, 10, "bold"))

        top = ttk.Frame(self, padding=(12, 10, 12, 2))
        top.pack(fill="x")
        ttk.Label(top, text="周次").grid(row=0, column=0, sticky="w")
        self.v_pick = tk.StringVar()
        self.cb = ttk.Combobox(top, textvariable=self.v_pick, state="readonly", width=18)
        self.cb.grid(row=0, column=1, padx=(4, 12))
        self.cb.bind("<<ComboboxSelected>>", self.on_pick)

        ttk.Label(top, text="标题").grid(row=0, column=2, sticky="w")
        self.v_label = tk.StringVar()
        ttk.Entry(top, textvariable=self.v_label, width=12).grid(row=0, column=3, padx=(4, 12))
        ttk.Label(top, text="周一").grid(row=0, column=4, sticky="w")
        self.v_start = tk.StringVar()
        ttk.Entry(top, textvariable=self.v_start, width=11).grid(row=0, column=5, padx=(4, 12))
        ttk.Label(top, text="署名").grid(row=0, column=6, sticky="w")
        self.v_owner = tk.StringVar()
        ttk.Entry(top, textvariable=self.v_owner, width=10).grid(row=0, column=7, padx=4)

        mid = ttk.Frame(self, padding=(12, 6, 12, 4))
        mid.pack(fill="both", expand=True)
        cols = ("day", "start", "end", "title", "place", "cat")
        self.tree = ttk.Treeview(mid, columns=cols, show="headings", selectmode="browse")
        heads = {"day": ("星期", 56), "start": ("开始", 66), "end": ("结束", 66),
                 "title": ("标题", 230), "place": ("地点", 150), "cat": ("分类", 66)}
        for k, (txt, w) in heads.items():
            self.tree.heading(k, text=txt)
            self.tree.column(k, width=w, anchor="w")
        sb = ttk.Scrollbar(mid, orient="vertical", command=self.tree.yview)
        self.tree.configure(yscrollcommand=sb.set)
        self.tree.pack(side="left", fill="both", expand=True)
        sb.pack(side="right", fill="y")
        self.tree.bind("<Double-1>", lambda e: self.edit_selected())

        bar = ttk.Frame(self, padding=(12, 4, 12, 4))
        bar.pack(fill="x")
        ttk.Button(bar, text="添加事件", command=self.add_event).pack(side="left")
        ttk.Button(bar, text="编辑", command=self.edit_selected).pack(side="left", padx=6)
        ttk.Button(bar, text="删除", command=self.delete_selected).pack(side="left")
        ttk.Separator(bar, orient="vertical").pack(side="left", fill="y", padx=10)
        ttk.Button(bar, text="导入 .ics", command=self.import_ics).pack(side="left")
        self.v_merge = tk.StringVar(value="append")
        ttk.Radiobutton(bar, text="追加", value="append", variable=self.v_merge).pack(side="left", padx=(8, 0))
        ttk.Radiobutton(bar, text="替换", value="replace", variable=self.v_merge).pack(side="left")
        ttk.Label(bar, text="归为").pack(side="left", padx=(12, 2))
        self.v_cat = tk.StringVar(value="自动")
        ttk.Combobox(bar, textvariable=self.v_cat, width=6, state="readonly",
                     values=["自动", "课程", "值班", "活动"]).pack(side="left")

        extra = ttk.Frame(self, padding=(12, 2, 12, 0))
        extra.pack(fill="x")
        self.v_auto = tk.BooleanVar(value=autostart_enabled())
        ttk.Checkbutton(extra, text="开机自启动", variable=self.v_auto,
                        state=("normal" if sys.platform == "win32" else "disabled")
                        ).pack(side="left")
        self.v_wheel = tk.BooleanVar(value=self.app.wheel)
        ttk.Checkbutton(extra, text="滚轮切换周", variable=self.v_wheel).pack(
            side="left", padx=(12, 0))
        ttk.Separator(extra, orient="vertical").pack(side="left", fill="y", padx=10)
        ttk.Label(extra, text="导出路径").pack(side="left")
        self.v_export = tk.StringVar(value=self.app.default_export_path())
        ttk.Entry(extra, textvariable=self.v_export, width=30).pack(side="left", padx=4)
        ttk.Button(extra, text="浏览…", command=self.pick_export_path).pack(side="left")
        ttk.Button(extra, text="导出图片", command=self.export_now).pack(side="left", padx=(6, 0))
        ttk.Button(extra, text="导出 .ics",
                   command=lambda: self.app.export_ics(True)).pack(side="left", padx=(4, 0))

        bottom = ttk.Frame(self, padding=(12, 2, 12, 10))
        bottom.pack(fill="x")
        ttk.Button(bottom, text="取消", command=self.close).pack(side="right")
        ttk.Button(bottom, text="保存", command=self.save).pack(side="right", padx=6)
        ttk.Label(bottom, text="双击一行也能编辑；滚轮切换周；保存后挂件立即刷新",
                  foreground="#8b97a8").pack(side="left")

    def week_name(self, i):
        w = self.doc["weeks"][i]
        return f"{w.get('label') or '未命名'}（{w.get('start', '')}）"

    def load_week(self):
        self.cb["values"] = [self.week_name(i) for i in range(len(self.doc["weeks"]))]
        self.cb.current(self.idx)
        w = self.week
        self.v_label.set(w.get("label", ""))
        self.v_start.set(w.get("start", ""))
        self.v_owner.set(self.doc.get("owner", ""))
        self.refresh()

    def on_pick(self, _e=None):
        new = self.cb.current()
        if new == self.idx:
            return
        self.store_fields()          # 先把当前这周的表单写进内存
        self.idx = new
        self.load_week()

    def store_fields(self):
        self.week["label"] = self.v_label.get().strip()
        self.week["start"] = self.v_start.get().strip()
        self.doc["owner"] = self.v_owner.get().strip()

    # ---------------------------------------------------------- 列表
    def refresh(self):
        self.tree.delete(*self.tree.get_children())
        cats = dict(DEFAULT_THEME["categories"])
        cats.update(self.doc.get("theme", {}).get("categories", {}) or {})
        for i, e in enumerate(self.sorted_events()):
            label = cats.get(e.get("category", ""), {}).get("label", e.get("category", ""))
            self.tree.insert("", "end", iid=str(i), values=(
                WEEKDAYS[e["day"]], e["start"], e["end"],
                e["title"], e.get("place", ""), label))

    def sorted_events(self):
        self.week["events"].sort(key=lambda x: (x["day"], parse_hm(x["start"])))
        return self.week["events"]

    def selected(self):
        sel = self.tree.selection()
        return int(sel[0]) if sel else None

    # ---------------------------------------------------------- 增删改
    def add_event(self):
        EventEditor(self, None, self.on_edit_done)

    def edit_selected(self):
        i = self.selected()
        if i is None:
            messagebox.showinfo("提示", "先选中一行", parent=self)
            return
        EventEditor(self, self.week["events"][i], self.on_edit_done)

    def on_edit_done(self, result, index):
        if result is None:
            return
        if index is None:
            self.week["events"].append(result)
        else:
            self.week["events"][index] = result
        self.refresh()

    def delete_selected(self):
        i = self.selected()
        if i is None:
            messagebox.showinfo("提示", "先选中一行", parent=self)
            return
        e = self.week["events"][i]
        if messagebox.askyesno("删除", f"删除「{e['title']}」？", parent=self):
            del self.week["events"][i]
            self.refresh()

    # ---------------------------------------------------------- 导入
    def import_ics(self):
        path = filedialog.askopenfilename(
            parent=self, title="选择 .ics 文件",
            filetypes=[("iCalendar", "*.ics"), ("所有文件", "*.*")])
        if not path:
            return
        try:
            start = datetime.date.fromisoformat(self.v_start.get().strip())
        except ValueError:
            messagebox.showerror("日期格式错误", "周一日期应形如 2026-11-30", parent=self)
            return
        try:
            events, skipped = parse_ics(path, start, CAT_CHOICES.get(self.v_cat.get()))
        except Exception as exc:  # noqa: BLE001
            messagebox.showerror("解析失败", str(exc), parent=self)
            return
        if not events:
            messagebox.showinfo("没有导入", "这一周里没有找到可导入的事件"
                                + (f"（跳过 {skipped} 个全天事件）" if skipped else ""),
                                parent=self)
            return

        if self.v_merge.get() == "replace":
            self.week["events"] = events
        else:
            seen = {(e["day"], e["start"], e["title"]) for e in self.week["events"]}
            events = [e for e in events if (e["day"], e["start"], e["title"]) not in seen]
            self.week["events"].extend(events)
        self.refresh()
        messagebox.showinfo("导入完成",
                            f"导入 {len(events)} 个事件"
                            + (f"，跳过 {skipped} 个全天事件" if skipped else "")
                            + "\n点「保存」写入文件。", parent=self)

    # ---------------------------------------------------------- 保存
    def pick_export_path(self):
        cur = self.v_export.get().strip() or self.app.default_export_path()
        p = filedialog.asksaveasfilename(
            parent=self, title="选择导出位置", defaultextension=".png",
            initialfile=os.path.basename(cur),
            initialdir=os.path.dirname(cur) or os.path.expanduser("~"),
            filetypes=[("PNG 图片", "*.png")])
        if p:
            self.v_export.set(p)

    def export_now(self):
        path = self.v_export.get().strip()
        if not path:
            messagebox.showinfo("提示", "先设一个导出路径", parent=self)
            return
        st = load_state()
        st["export_path"] = path
        save_state(st)
        self.app.export_image(ask=False)

    def save(self):
        try:
            datetime.date.fromisoformat(self.v_start.get().strip())
        except ValueError:
            messagebox.showerror("日期格式错误", "周一日期应形如 2026-11-30", parent=self)
            return
        self.store_fields()

        # 开机自启
        if sys.platform == "win32" and bool(self.v_auto.get()) != autostart_enabled():
            if not set_autostart(bool(self.v_auto.get())):
                messagebox.showwarning("开机自启", "写注册表失败，可能需要权限", parent=self)
        # 导出路径 / 滚轮开关
        st = load_state()
        p = self.v_export.get().strip()
        if p:
            st["export_path"] = p
        st["wheel_switch"] = bool(self.v_wheel.get())
        save_state(st)
        self.app.wheel = bool(self.v_wheel.get())

        for w in self.doc["weeks"]:
            try:
                datetime.date.fromisoformat(w["start"])
            except Exception:
                messagebox.showerror("日期格式错误",
                                     f"周「{w.get('label','')}」的日期不对：{w.get('start')}",
                                     parent=self)
                return
        self.doc["weeks"].sort(key=lambda w: w["start"])
        try:
            save_json(self.app.data_path, self.doc)
        except Exception as exc:  # noqa: BLE001
            messagebox.showerror("保存失败", f"写入 {self.app.data_path} 出错：\n{exc}",
                                 parent=self)
            return
        self.app.load()
        self.app.week_i = self.app.week_i if self.app.week_i < len(self.app.doc["weeks"]) else 0
        self.app.draw()
        self.close()

    def close(self):
        self.destroy()


class EventEditor(tk.Toplevel):
    def __init__(self, parent, event, callback):
        super().__init__(parent)
        self.callback = callback
        self.original = event
        self.index = (parent.week["events"].index(event)
                      if event is not None and event in parent.week["events"] else None)
        self.title("编辑事件" if event else "添加事件")
        self.configure(bg="#f7f9fc")
        self.resizable(False, False)
        self.attributes("-topmost", True)
        self.transient(parent)
        self.grab_set()

        e = event or {"day": 0, "title": "", "start": "08:00",
                      "end": "09:00", "place": "", "category": "course"}
        pad = {"padx": 8, "pady": 6}
        frm = ttk.Frame(self, padding=14)
        frm.pack(fill="both", expand=True)

        self.v_day = tk.StringVar(value=WEEKDAYS[e["day"]])
        self.v_title = tk.StringVar(value=e["title"])
        self.v_start = tk.StringVar(value=e["start"])
        self.v_end = tk.StringVar(value=e["end"])
        self.v_place = tk.StringVar(value=e.get("place", ""))
        cats = dict(DEFAULT_THEME["categories"])
        cats.update(parent.doc.get("theme", {}).get("categories", {}) or {})
        labels = {v.get("label", k): k for k, v in cats.items()} or {"课程": "course"}
        self.cat_map = labels
        cur = next((k for k, v in labels.items() if v == e.get("category")), list(labels)[0])
        self.v_cat = tk.StringVar(value=cur)

        rows = [("星期", ttk.Combobox(frm, textvariable=self.v_day, values=WEEKDAYS,
                                    state="readonly", width=10)),
                ("标题", ttk.Entry(frm, textvariable=self.v_title, width=30)),
                ("开始", ttk.Entry(frm, textvariable=self.v_start, width=10)),
                ("结束", ttk.Entry(frm, textvariable=self.v_end, width=10)),
                ("地点", ttk.Entry(frm, textvariable=self.v_place, width=30)),
                ("分类", ttk.Combobox(frm, textvariable=self.v_cat,
                                    values=list(labels), state="readonly", width=10))]
        for r, (label, widget) in enumerate(rows):
            ttk.Label(frm, text=label).grid(row=r, column=0, sticky="w", **pad)
            widget.grid(row=r, column=1, sticky="w", **pad)

        btns = ttk.Frame(frm)
        btns.grid(row=len(rows), column=0, columnspan=2, pady=(12, 0))
        ttk.Button(btns, text="确定", command=self.ok).pack(side="left")
        ttk.Button(btns, text="取消", command=self.destroy).pack(side="left", padx=8)

        self.bind("<Return>", lambda ev: self.ok())
        self.bind("<Escape>", lambda ev: self.destroy())
        self.after(50, lambda: self.focus_force())
        self.title_entry = rows[1][1]

    def ok(self):
        s = norm_hm(self.v_start.get())
        t = norm_hm(self.v_end.get())
        title = self.v_title.get().strip()
        if not title:
            messagebox.showerror("缺少标题", "标题不能为空", parent=self)
            return
        if not s or not t:
            messagebox.showerror("时间格式错误", "时间应形如 08:30", parent=self)
            return
        if parse_hm(t) <= parse_hm(s):
            messagebox.showerror("时间错误", "结束时间要晚于开始时间", parent=self)
            return
        result = {
            "day": WEEKDAYS.index(self.v_day.get()),
            "title": title,
            "start": s,
            "end": t,
            "place": self.v_place.get().strip(),
            "category": self.cat_map.get(self.v_cat.get(), "course"),
        }
        self.callback(result, self.index)
        self.destroy()


def _startup_probe():
    """自检：设了 WC_PROBE=1 才跑，把各目录可写性写进日志"""
    if os.environ.get("WC_PROBE") != "1":
        return
    try:
        home = os.path.expanduser("~")
        targets = {
            "Documents": os.path.join(home, "Documents"),
            "Desktop": os.path.join(home, "Desktop"),
            "Pictures": os.path.join(home, "Pictures"),
            "TEMP": os.environ.get("TEMP", ""),
            "APPDATA": os.environ.get("APPDATA", ""),
        }
        lines = [f"==== {datetime.datetime.now():%Y-%m-%d %H:%M:%S} pid={os.getpid()} "
                 f"exe={sys.executable} py={sys.version.split()[0]}",
                 f"cwd={os.getcwd()}",
                 f"env TEMP={os.environ.get('TEMP')!r} APPDATA={os.environ.get('APPDATA')!r} "
                 f"USERPROFILE={os.environ.get('USERPROFILE')!r} HOMEDRIVE={os.environ.get('HOMEDRIVE')!r}"]
        for name, d in targets.items():
            if not d or not os.path.isdir(d):
                lines.append(f"{name}: (no dir)")
                continue
            probe = os.path.join(d, ".weekcard_probe")
            try:
                with open(probe, "w", encoding="utf-8") as f:
                    f.write("x")
                os.remove(probe)
                lines.append(f"{name}: OK")
            except Exception as exc:  # noqa: BLE001
                lines.append(f"{name}: FAIL {exc.__class__.__name__}: {exc}")
        text = "\n".join(lines) + "\n"
        here = os.path.dirname(os.path.abspath(__file__))
        for dest in (os.path.join(os.environ.get("TEMP", "."), "weekcard_startup.log"),
                     os.path.join(here, "weekcard_startup.log"),
                     os.path.join(os.path.dirname(CFG), "startup.log")):
            try:
                os.makedirs(os.path.dirname(dest), exist_ok=True)
                with open(dest, "a", encoding="utf-8") as f:
                    f.write(text)
            except Exception:
                pass
    except Exception:
        pass


def setup_dpi():
    """每显示器 DPI 感知：1 个 tk 单位 = 1 个物理像素，避免被系统再放大"""
    if sys.platform != "win32":
        return
    import ctypes
    try:
        ctypes.windll.user32.SetProcessDpiAwarenessContext(ctypes.c_void_p(-4))
        return
    except Exception:
        pass
    try:
        ctypes.windll.shcore.SetProcessDpiAwareness(2)
    except Exception:
        pass


_MUTEX = None


def single_instance(data_path):
    """同一个数据文件只允许一个挂件进程；换数据文件则互不影响"""
    global _MUTEX
    if sys.platform != "win32":
        return True
    import ctypes
    import hashlib
    key = hashlib.md5(os.path.abspath(data_path).encode("utf-8")).hexdigest()[:10]
    kernel32 = ctypes.windll.kernel32
    _MUTEX = kernel32.CreateMutexW(None, False, "Local\\WeekCard_" + key)
    return kernel32.GetLastError() != 183      # ERROR_ALREADY_EXISTS


def main():
    path = sys.argv[1] if len(sys.argv) > 1 else DEFAULT_DATA
    if not os.path.exists(path) and os.path.exists(EXAMPLE_DATA):
        path = EXAMPLE_DATA
    if not single_instance(path):
        return
    _startup_probe()
    WeekWidget(path).run()


# 导入即设置 DPI 感知（被别的脚本 import 时也能正确缩放）
setup_dpi()

if __name__ == "__main__":
    main()
