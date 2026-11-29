using System;
using System.Collections.Generic;
using System.Diagnostics;
using System.IO;
using System.Threading;
using System.Windows.Forms;
using Microsoft.Win32;

// WeekCard.exe —— 周表挂件启动器
// 找到 pythonw，把 schedule_widget.py 拉起来；已有一个实例就不再开第二个。
static class Program
{
    const string MutexName = "WeekCard_SingleInstance_Mutex";
    const string Title = "周表";

    [STAThread]
    static void Main(string[] args)
    {
        string dir = AppDomain.CurrentDomain.BaseDirectory.TrimEnd('\\');
        string script = Path.Combine(dir, "schedule_widget.py");
        if (!File.Exists(script))
        {
            Fail("找不到 schedule_widget.py：\n" + script);
            return;
        }

        string data = args.Length > 0 && File.Exists(args[0]) ? args[0] : null;
        if (data == null)
        {
            data = Path.Combine(dir, "data.json");
            if (!File.Exists(data))
            {
                // 第一次跑：把示例复制成 data.json，之后所有修改都写这份
                string example = Path.Combine(dir, "data.example.json");
                if (File.Exists(example))
                {
                    try { File.Copy(example, data); } catch { data = example; }
                }
                else
                {
                    data = null;
                }
            }
        }

        string python = FindPythonW(dir);
        if (python == null)
        {
            Fail("没有找到 Python（需要 3.8 以上）。\n\n"
                 + "从 python.org 装一个，安装时勾选 \"Add python.exe to PATH\"，再运行本程序。");
            return;
        }

        try
        {
            var psi = new ProcessStartInfo(python);
            psi.Arguments = data != null
                ? "\"" + script + "\" \"" + data + "\""
                : "\"" + script + "\"";
            psi.WorkingDirectory = dir;
            psi.UseShellExecute = false;
            psi.CreateNoWindow = true;
            Process.Start(psi);
        }
        catch (Exception ex)
        {
            Fail("启动失败：\n" + ex.Message);
        }
    }

    static void Fail(string msg)
    {
        MessageBox.Show(msg, Title, MessageBoxButtons.OK, MessageBoxIcon.Warning);
    }

    static string FindPythonW(string dir)
    {
        // 1) 便携版：跟程序放一起的 runtime\pythonw.exe
        string portable = Path.Combine(dir, "runtime", "pythonw.exe");
        if (File.Exists(portable))
        {
            return portable;
        }

        // 2) 手动指定：同目录的 python_path.txt，第一行写 pythonw.exe 的完整路径
        try
        {
            string cfg = Path.Combine(dir, "python_path.txt");
            if (File.Exists(cfg))
            {
                string line = File.ReadAllLines(cfg)[0].Trim().Trim('"');
                if (line.Length > 0 && File.Exists(line))
                {
                    return line;
                }
            }
        }
        catch { }

        // 3) 注册表里的 Python 安装路径
        foreach (string root in new[] { @"SOFTWARE\Python\PythonCore",
                                        @"SOFTWARE\WOW6432Node\Python\PythonCore" })
        {
            foreach (RegistryKey hive in new[] { Registry.LocalMachine, Registry.CurrentUser })
            {
                try
                {
                    using (RegistryKey key = hive.OpenSubKey(root))
                    {
                        if (key == null) continue;
                        foreach (string ver in key.GetSubKeyNames())
                        {
                            using (RegistryKey ip = key.OpenSubKey(ver + @"\InstallPath"))
                            {
                                if (ip == null) continue;
                                object v = ip.GetValue("");
                                if (v == null) continue;
                                string exe = Path.Combine(v.ToString(), "pythonw.exe");
                                if (File.Exists(exe)) return exe;
                            }
                        }
                    }
                }
                catch { }
            }
        }

        // 4) 常见安装目录（含 uv 管理的 Python）
        string local = Environment.GetFolderPath(Environment.SpecialFolder.LocalApplicationData);
        string roaming = Environment.GetFolderPath(Environment.SpecialFolder.ApplicationData);
        var bases = new List<string>
        {
            Path.Combine(local, "Programs", "Python"),
            Path.Combine(roaming, "uv", "python"),
            @"C:\Python313", @"C:\Python312", @"C:\Python311",
        };
        foreach (string baseDir in bases)
        {
            if (!Directory.Exists(baseDir)) continue;
            string direct = Path.Combine(baseDir, "pythonw.exe");
            if (File.Exists(direct)) return direct;
            string[] subs;
            try { subs = Directory.GetDirectories(baseDir); }
            catch { continue; }
            Array.Sort(subs);
            Array.Reverse(subs);
            foreach (string d in subs)
            {
                string exe = Path.Combine(d, "pythonw.exe");
                if (File.Exists(exe)) return exe;
            }
        }
        return null;
    }
}
