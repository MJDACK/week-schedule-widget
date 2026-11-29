using System;
using System.Diagnostics;
using System.IO;
using System.Management;
using System.Windows.Forms;
using Microsoft.Win32;

// Uninstall.exe —— 卸载周表挂件
//   /S     静默：不弹任何确认，删程序目录，保留课表数据
// 不带参数时会问两件事：要不要连课表数据一起删、要不要删窗口设置
static class Program
{
    const string Title = "卸载 周表";
    const string RunKeyPath = @"Software\Microsoft\Windows\CurrentVersion\Run";
    const string RunName = "WeekScheduleWidget";

    [STAThread]
    static void Main(string[] args)
    {
        bool silent = args.Length > 0 && args[0].Equals("/S", StringComparison.OrdinalIgnoreCase);
        string dir = AppDomain.CurrentDomain.BaseDirectory.TrimEnd('\\');

        bool dropData = false;
        bool dropState = false;

        if (!silent)
        {
            if (MessageBox.Show("要从这台电脑上卸载「周表」吗？\n\n程序目录：" + dir,
                                Title, MessageBoxButtons.OKCancel, MessageBoxIcon.Question)
                != DialogResult.OK)
            {
                return;
            }
            dropData = MessageBox.Show("顺便删除你的课表数据 data.json 吗？\n（选“否”则只删程序，数据留着）",
                                       Title, MessageBoxButtons.YesNo, MessageBoxIcon.Question)
                       == DialogResult.Yes;
            dropState = MessageBox.Show("顺便删除窗口位置、导出路径这些设置吗？",
                                        Title, MessageBoxButtons.YesNo, MessageBoxIcon.Question)
                        == DialogResult.Yes;
        }

        var notes = new System.Text.StringBuilder();

        // 1) 关掉正在跑的挂件
        int killed = KillWidget();
        if (killed > 0) notes.AppendLine("已关闭正在运行的挂件（" + killed + " 个进程）");

        // 2) 移除开机自启
        try
        {
            using (RegistryKey k = Registry.CurrentUser.OpenSubKey(RunKeyPath, true))
            {
                if (k != null && k.GetValue(RunName) != null)
                {
                    k.DeleteValue(RunName);
                    notes.AppendLine("已移除开机自启动");
                }
            }
            using (RegistryKey chk = Registry.CurrentUser.OpenSubKey(RunKeyPath))
            {
                if (chk != null && chk.GetValue(RunName) != null)
                {
                    // 兜底：直接调 reg.exe
                    Process.Start(new ProcessStartInfo("reg.exe",
                        "delete \"HKCU\\" + RunKeyPath + "\" /v " + RunName + " /f")
                    { CreateNoWindow = true, UseShellExecute = false }).WaitForExit(5000);
                    notes.AppendLine("已移除开机自启动（reg.exe）");
                }
            }
        }
        catch (Exception ex) { notes.AppendLine("移除自启动失败：" + ex.Message); }

        // 3) 设置目录
        if (dropState)
        {
            try
            {
                string state = Path.Combine(
                    Environment.GetFolderPath(Environment.SpecialFolder.ApplicationData),
                    "WeekScheduleWidget");
                if (Directory.Exists(state)) Directory.Delete(state, true);
                notes.AppendLine("已删除窗口设置");
            }
            catch (Exception ex) { notes.AppendLine("删除设置失败：" + ex.Message); }
        }

        // 4) 课表数据
        if (dropData)
        {
            try
            {
                string d = Path.Combine(dir, "data.json");
                if (File.Exists(d)) File.Delete(d);
                notes.AppendLine("已删除 data.json");
            }
            catch (Exception ex) { notes.AppendLine("删除数据失败：" + ex.Message); }
        }

        // 5) 整个目录（自己正在运行，交给 cmd 稍后删）
        if (Directory.Exists(Path.Combine(dir, ".git")))
        {
            notes.AppendLine("检测到这是 Git 仓库，保留程序目录不动");
        }
        else
        {
            try
            {
                Process.Start(new ProcessStartInfo("cmd.exe",
                    "/c ping 127.0.0.1 -n 3 >nul & rmdir /s /q \"" + dir + "\"")
                { CreateNoWindow = true, UseShellExecute = false, WindowStyle = ProcessWindowStyle.Hidden });
                notes.AppendLine("程序目录将在几秒后删除");
            }
            catch (Exception ex) { notes.AppendLine("删除目录失败：" + ex.Message); }
        }

        if (silent)
        {
            try
            {
                File.WriteAllText(Path.Combine(Path.GetTempPath(), "weekcard-uninstall.log"),
                                  notes.ToString());
            }
            catch { }
        }
        else
        {
            MessageBox.Show(notes.Length > 0 ? notes.ToString() : "已卸载。", Title,
                            MessageBoxButtons.OK, MessageBoxIcon.Information);
        }
    }

    static int KillWidget()
    {
        int n = 0;
        try
        {
            using (var searcher = new ManagementObjectSearcher(
                "SELECT ProcessId, CommandLine FROM Win32_Process WHERE Name LIKE 'python%'"))
            {
                foreach (ManagementObject mo in searcher.Get())
                {
                    string cmd = mo["CommandLine"] as string;
                    if (cmd == null || cmd.IndexOf("schedule_widget.py",
                            StringComparison.OrdinalIgnoreCase) < 0) continue;
                    try
                    {
                        Process.GetProcessById(Convert.ToInt32(mo["ProcessId"])).Kill();
                        n++;
                    }
                    catch { }
                }
            }
        }
        catch { }
        return n;
    }
}
