# Week Schedule Widget · 桌面周课表挂件

贴在桌面上的周课表 / 日程表：无边框圆角卡片，行是时间、列是星期，课程、值班、活动用不同颜色区分。可以拖动、拖四周任意一边或四个角缩放，文字随格子大小自动调整，不会挤成一片。

![截图](docs/screenshot.png)

## 特性

- **时间轴布局**：纵轴时间，横轴一周七天，一眼看清整周
- **多周数据**：一份文件放多周，滚轮或右键切上一周 / 下一周
- **冲突检测**：同一时间段的两件事自动并排显示并画红框，右下角统计冲突条数
- **悬停看详情**：鼠标停在色块上弹出标题、时间、地点、分类
- **导出图片**：右键一键存 PNG（纯标准库编码，不需要 Pillow），导出路径可在设置里改
- **导出 .ics**：右键或设置里导出 iCalendar，手机日历 / Outlook / Rainlendar 都能直接导入
- **开机自启开关**：设置里勾选，写 `HKCU\...\Run`，可随时关掉
- **右键「设置」**：可视化增删改事件，或者直接读 `.ics` 导入日程，不用手写 JSON
- **任意分类**：课程 / 值班 / 活动 …… 颜色自己在 JSON 里配，数量不限
- **可拖动、可缩放**：拖四条边或四个角改大小，位置和尺寸自动记住，下次启动还原
- **文字自适应**：按格子尺寸算字号，缩放时自动放大缩小，优先单行，放不下才折行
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
- 拖四条边 / 四个角 → 缩放
- **鼠标悬停** → 显示该事件的详情
- **滚轮** → 上一周 / 下一周
- 右键 → 设置 / 导出图片 / 导出 .ics / 上一周 / 下一周 / 回到本周 / 重新加载 / 置顶 / 重置大小 / 关闭

### 冲突怎么显示

同一格里两件事时间重叠时，它们会左右并排，各自加一圈红框和一个 `!`，右下角写「⚠ N 个事件时间冲突」。只统计时间上真的重叠的（不是一个上午就算），重叠多少看格子高度就明白。

## 设置窗口

右键 → **设置…**，不用碰 JSON 就能改：

![设置窗口](docs/settings.png)

- **改周次 / 标题 / 周一日期 / 署名**：顶部「周次」下拉切换要编辑哪一周
- **添加、编辑（双击一行也行）、删除事件**：星期用下拉选，时间填 `08:30` 这种格式，分类也是下拉
- **导入 .ics**：选文件后按当前「周一日期」把这一周的事件铺进来
  - 追加 / 替换：导入的是新增，还是整体覆盖
  - 归为：自动 / 课程 / 值班 / 活动。选「自动」时按标题猜（含「值班」→ 值班，含「会/活动/演出/志愿」→ 活动，其余课程）
- 点**保存**写回 `data.json` 并立即刷新挂件

### 其他设置

- **开机自启动**：勾上就写进注册表 `HKCU\Software\Microsoft\Windows\CurrentVersion\Run`，取消勾选会删掉该项；非 Windows 平台该勾选框不可用
- **滚轮切换周**：不想要滚轮翻周就取消勾选，之后只能用右键菜单切换
- **导出路径**：默认 `图片\课表.png`，可改；点「立即导出」按这个路径存一张 PNG，右键菜单的「导出图片…」也会以它为默认位置

导出是用 GDI 把窗口画到内存位图，再手写 PNG（zlib + struct），所以**不需要 Pillow**；图片是窗口本身的分辨率，拉伸窗口越大图越大。

导出 .ics 会把**所有周**的事件写成一份 iCalendar（带时区、提前提醒），手机上打开就能导入自带日历。

`.ics` 解析说明（纯 Python 手写，无第三方库）：

- 支持 `VEVENT`、`SUMMARY`、`LOCATION`、`DTSTART` / `DTEND`
- 支持 `FREQ=WEEKLY`（含 `INTERVAL` / `COUNT` / `UNTIL` / `BYDAY`）按周展开
- UTC（`...Z`）时间自动转成本机时区；全天事件（`VALUE=DATE`）跳过并在提示里报数量
- 编码依次尝试 UTF-8、UTF-16、GB18030/GBK（教务系统导出的常见坑）

## 数据格式

```jsonc
{
  "owner": "",                 // 右上角署名，留空不显示
  "theme": {                   // 可选：改配色 / 加分类
    "categories": {
      "course": { "label": "课程", "fill": "#dbe7fb", "ink": "#2b4570", "bar": "#7aa2dd" }
    }
  },
  "weeks": [
    {
      "label": "第13周",       // 左上角标题
      "start": "2026-11-30",   // 这周周一
      "day_start": 8,          // 纵轴起止小时（默认 8–22）
      "day_end": 22,
      "events": [
        {
          "day": 0,            // 0=周一 … 6=周日
          "title": "高等数学",
          "start": "08:30",
          "end": "10:05",
          "place": "教1-101",
          "category": "course" // 对应 theme.categories 的键
        }
      ]
    }
  ]
}
```

老的单周写法（顶层直接放 `label` / `start` / `events`）仍然能读，会自动当成一周。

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

## 性能

实测（Windows 11 / Python 3.13 / 780×1230 窗口）：

| 项 | 数值 |
| --- | --- |
| 空闲 CPU | 0%（20 秒采样内未消耗可测 CPU 时间） |
| 内存 | 工作集约 38 MB，私有约 19 MB（Python + Tk 基线占大头，数据本身 < 20 KB） |
| 每分钟刷新 | 只重画时间线，约 0.5 ms（以前是 15 ms 整屏重绘） |
| 整屏重绘 | 约 15 ms（切周、改数据、跨天时） |
| 拖动缩放 | 只画色块不排文字，约 9 ms/帧，并合并成 30 ms 一次 |
| 鼠标移动 | 只在光标形态变化时才调 Tk；悬停卡片只在切换到另一块时重建 |

要点：空闲时不重绘、拖动时降级绘制、事件合并，所以长期挂着基本不占 CPU，也不会有周期性卡顿。

## Windows 可执行文件

仓库里不带二进制，自己编一下就行（Windows 自带 C# 编译器，不用装别的东西）：

```powershell
powershell -ExecutionPolicy Bypass -File packaging\build.ps1
```

生成两个 7 KB 的小 exe：

| 文件 | 作用 |
| --- | --- |
| WeekCard.exe | 启动器。找到 Python → 拉起 schedule_widget.py；同一个数据文件只跑一个实例，重复点不会开两个窗口 |
| Uninstall.exe | 卸载器。关掉正在跑的挂件、删开机自启、可选删课表数据和窗口设置；带 /S 参数静默执行 |

### 启动器怎么找 Python

依次尝试：

1. 同目录 untime\pythonw.exe（便携版把 Python 放这里就行）
2. 同目录 python_path.txt 第一行写的路径（最省事的指定方式）
3. 注册表 Software\Python\PythonCore\*\InstallPath
4. 常见安装位置：%LOCALAPPDATA%\Programs\Python\Python*、%APPDATA%\uv\python\*、C:\Python3*

找不到会弹窗提示。WeekCard.exe "D:\some\data.json" 可以指定数据文件。

### 卸载器做了什么

1. 结束正在运行的挂件进程
2. 删注册表里的开机自启
3. 问你要不要删 data.json 和窗口设置（/S 时都保留）
4. 删程序目录——**但如果目录里有 .git，会保留不动**，免得把源码仓库一起删了
