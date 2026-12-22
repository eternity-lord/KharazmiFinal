using System;
using System.Diagnostics;
using System.IO;
using System.Windows.Forms;

// Windows-subsystem launcher: suppress only the console, never the WinForms
// window's initial show state. This launcher never requests elevation.
internal static class KharazmiUpdateNotifier
{
    [STAThread]
    private static int Main(string[] args)
    {
        bool once = args.Length == 1 && args[0] == "--check";
        if (args.Length != 0 && !once)
            return 2;
        try
        {
            string directory = AppDomain.CurrentDomain.BaseDirectory;
            string script = Path.Combine(directory, "UpdateNotifier.ps1");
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
            if (once)
                MessageBox.Show("امکان اجرای بررسی نسخه وجود ندارد. نصب سرور خوارزمی را بررسی کنید.", "خوارزمی");
            return 1;
        }
    }
}
