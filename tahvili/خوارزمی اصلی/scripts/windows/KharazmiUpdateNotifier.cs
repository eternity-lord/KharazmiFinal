using System;
using System.Diagnostics;
using System.IO;
using System.Security.Principal;
using System.Windows.Forms;

// Windows-subsystem launcher: suppress only the console, never the WinForms
// window's initial show state. Only the explicit repair shortcut requests elevation.
internal static class KharazmiUpdateNotifier
{
    [STAThread]
    private static int Main(string[] args)
    {
        bool once = args.Length == 1 && args[0] == "--check";
        bool rounding = args.Length == 1 && args[0] == "--round-old";
        if (args.Length != 0 && !once && !rounding)
            return 2;
        try
        {
            string directory = AppDomain.CurrentDomain.BaseDirectory;
            if (rounding)
            {
                using (var identity = WindowsIdentity.GetCurrent())
                {
                    if (!new WindowsPrincipal(identity).IsInRole(WindowsBuiltInRole.Administrator))
                    {
                        using (Process.Start(new ProcessStartInfo(Application.ExecutablePath)
                        {
                            Arguments = "--round-old", WorkingDirectory = directory,
                            UseShellExecute = true, Verb = "runas"
                        })) { }
                        return 0;
                    }
                }
            }
            string script = Path.Combine(directory, rounding ? "RoundOldSessions.ps1" : "UpdateNotifier.ps1");
            if (!File.Exists(script))
                throw new FileNotFoundException();
            string shell = Path.Combine(Environment.SystemDirectory, @"WindowsPowerShell\v1.0\powershell.exe");
            var start = new ProcessStartInfo(shell)
            {
                Arguments = "-NoProfile -ExecutionPolicy Bypass -File \"" + script + "\"" + (once ? " -Once" : ""),
                WorkingDirectory = directory,
                UseShellExecute = false,
                CreateNoWindow = true
            };
            using (var child = Process.Start(start))
            {
                if (child == null)
                    throw new InvalidOperationException();
            }
            // Do not keep the launcher executable locked during a future upgrade.
            return 0;
        }
        catch (Exception)
        {
            if (once || rounding)
                MessageBox.Show("پنجره باز نشد. دسترسی مدیر و نصب سرور خوارزمی را بررسی کنید.", "خوارزمی");
            return 1;
        }
    }
}
