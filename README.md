# Week Schedule Widget · 桌面周课表挂件

贴在桌面上的周课表 / 日程表：无边框圆角卡片，行是时间、列是星期，课程、值班、活动用不同颜色区分。可以拖动、可以拖右下角缩放，文字随格子大小自动调整，不会挤成一片。

![截图](docs/screenshot.png)

## 特性

- **时间轴布局**：纵轴时间，横轴一周七天，一眼看清整周
- **任意分类**：课程 / 值班 / 活动 …… 颜色自己在 JSON 里配，数量不限
- **可拖动、可缩放**：拖右下角改大小，位置和尺寸自动记住，下次启动还原
- **文字自适应**：按格子尺寸算字号，缩放时自动放大缩小，超长标题自动换行
- **数据与代码分离**：只改 `data.json`，右键「重新加载」立即生效，不用重启
- **当前时间红线**、今天表头高亮
- **零依赖**：只用 Python 自带的 tkinter，不需要 pip 安装任何东西

## 环境要求

- Python 3.8 或更新
- Windows / macOS / Linux（Linux 需要额外装 `python3-tk`）

Windows 从官网下载的 Python 安装包默认自带 tkinter，直接能用。

## 快速开始

```bash
git clone <this repo>
cd week-schedule-widget

# 1. 用示例数据复制一份自己的
cp data.example.json data.json      # Windows: copy data.example.json data.json

# 2. 编辑 data.json，填自己的课表

# 3. 运行
python schedule_widget.py
```

也可以指定任意数据文件：

```bash
python schedule_widget.py my-week.json
```

启动后窗口是**无边框**的：

- 左键拖动 → 移动
- 拖右下角 → 缩放
- 右键 → 重新加载数据 / 置顶 / 重置大小 / 关闭

## 数据格式

```jsonc
{
  "label": "第13周",          // 左上角标题
  "start": "2026-11-30",      // 这周周一，用来算日期
  "owner": "",                // 右上角署名，留空不显示
  "day_start": 8,             // 纵轴起止小时（默认 8–22）
  "day_end": 22,
  "theme": {                  // 可选：改配色 / 加分类
    "categories": {
      "course": { "label": "课程", "fill": "#dbe7fb", "ink": "#2b4570", "bar": "#7aa2dd" }
    }
  },
  "events": [
    {
      "day": 0,               // 0=周一 … 6=周日
      "title": "高等数学",
      "start": "08:30",
      "end": "10:05",
      "place": "教1-101",
      "category": "course"    // 对应 theme.categories 的键
    }
  ]
}
```

分类字段说明：

| 字段 | 含义 |
| --- | --- |
| `fill` | 色块背景色 |
| `ink` | 文字颜色 |
| `bar` | 左侧竖条颜色 |

默认内置 `course`（蓝）、`duty`（橙）、`work`（紫），其余分类在 `theme.categories` 里加即可。

## 开机自启

**Windows**：`Win + R` 输入 `shell:startup`，把快捷方式放进去，目标的「目标」写成：

```
"C:\Path\To\pythonw.exe" "D:\path\to\schedule_widget.py"
```

用 `pythonw.exe` 不会弹黑色控制台窗口。

**macOS / Linux**：把命令写进登录项，或 systemd user unit / crontab `@reboot`。

## 状态文件

位置和尺寸存在：

- Windows：`%APPDATA%\WeekScheduleWidget\state.json`
- 其他系统：`~/WeekScheduleWidget/state.json`

删掉它就会回到默认位置和大小。

## 常见问题

**副屏上窗口突然大了一倍？**
代码里已经做了每显示器 DPI 感知（`SetProcessDpiAwarenessContext`），Windows 10 1703+ 正常。老系统会退回 `SetProcessDpiAwareness`，可能仍被系统缩放。

**改了 JSON 没反应？**
先看右键「重新加载」；仍有问题多半是 JSON 语法错误（多余逗号最常见）。文件编码 UTF-8 即可，带 BOM 也支持。

**标题被截断？**
标题字号是按宽度估算的。格子太窄时事件标题会自动换行/缩小，但整块空间不够时会省略，建议把窗口拉宽一点。

## 许可

MIT，见 [LICENSE](LICENSE)。
