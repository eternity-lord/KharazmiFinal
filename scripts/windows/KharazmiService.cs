// Local Windows service wrapper. Compiled with the Windows .NET Framework C#
// compiler; no third-party service wrapper or Python installation is needed.
using System;
using System.Diagnostics;
using System.IO;
using System.ServiceProcess;
using System.Text;
using System.Text.RegularExpressions;
using System.Threading;

internal sealed class KharazmiService : ServiceBase
{
    private readonly string dataDirectory;
    private readonly string logFile;
    private readonly object logLock = new object();
    private Process process;
    private volatile bool stopping;

    internal KharazmiService(string dataDirectory)
    {
        ServiceName = "KharazmiServer";
        CanStop = true;
        AutoLog = false;
        this.dataDirectory = Path.GetFullPath(dataDirectory);
        logFile = Path.Combine(this.dataDirectory, "logs", "service.log");
    }

    private void LogSafe(string line)
    {
        if (line == null) return;
        // Never copy arbitrary server output, URLs, credentials or tracebacks to
        // logs. The startup guard emits only sanitized, fixed diagnostic fields.
        bool allowed = Regex.IsMatch(line, @"^Startup migration version=\d+ count=\d+$") ||
                       line == "Startup migrations applied=0" ||
                       line == "Service stopped cleanly." ||
                       line == "Service stop timed out." ||
                       line == "Server launcher failed. Check configuration and startup diagnostics." ||
                       Regex.IsMatch(line, @"^Startup backup error: type=[A-Za-z0-9_]+; reason=[A-Za-z0-9 _-]+$") ||
                       line == "Startup upgrade failed; no prior database backup exists.";
        if (line.StartsWith("Startup upgrade failed. Backup: ", StringComparison.Ordinal))
        {
            string path = line.Substring("Startup upgrade failed. Backup: ".Length);
            string backupRoot = Path.GetFullPath(Path.Combine(dataDirectory, "backups")) + Path.DirectorySeparatorChar;
            try
            {
                allowed = Path.GetFullPath(path).StartsWith(backupRoot, StringComparison.OrdinalIgnoreCase);
            }
            catch (Exception) { allowed = false; }
        }
        if (!allowed) return;
        try
        {
            lock (logLock)
                File.AppendAllText(logFile, line + Environment.NewLine, Encoding.UTF8);
        }
        catch (IOException) { }
        catch (UnauthorizedAccessException) { }
    }

    protected override void OnStart(string[] args)
    {
        Directory.CreateDirectory(Path.GetDirectoryName(logFile));
        string executable = Path.Combine(AppDomain.CurrentDomain.BaseDirectory, "KharazmiServer", "KharazmiServer.exe");
        var start = new ProcessStartInfo(executable);
        start.Arguments = "--data-dir \"" + dataDirectory + "\" --service-stdio serve";
        start.WorkingDirectory = AppDomain.CurrentDomain.BaseDirectory;
        start.UseShellExecute = false;
        start.CreateNoWindow = true;
        start.RedirectStandardInput = true;
        start.RedirectStandardOutput = true;
        start.RedirectStandardError = true;
        start.StandardOutputEncoding = Encoding.UTF8;
        start.StandardErrorEncoding = Encoding.UTF8;
        start.EnvironmentVariables["PYTHONUTF8"] = "1";
        start.EnvironmentVariables["PYTHONUNBUFFERED"] = "1";
        process = new Process();
        process.StartInfo = start;
        process.EnableRaisingEvents = true;
        process.OutputDataReceived += delegate(object sender, DataReceivedEventArgs e) { LogSafe(e.Data); };
        process.ErrorDataReceived += delegate(object sender, DataReceivedEventArgs e) { LogSafe(e.Data); };
        process.Exited += delegate {
            if (!stopping)
            {
                ExitCode = 1;
                ThreadPool.QueueUserWorkItem(delegate { try { Stop(); } catch (InvalidOperationException) { } });
            }
        };
        if (!process.Start()) throw new InvalidOperationException("Server process did not start.");
        process.BeginOutputReadLine();
        process.BeginErrorReadLine();
    }

    protected override void OnStop()
    {
        stopping = true;
        if (process == null) return;
        try
        {
            if (!process.HasExited)
            {
                RequestAdditionalTime(45000);
                process.StandardInput.WriteLine("STOP");
                process.StandardInput.Flush();
                if (!process.WaitForExit(30000))
                {
                    LogSafe("Service stop timed out.");
                    process.Kill();
                    process.WaitForExit(10000);
                }
                else
                {
                    LogSafe("Service stopped cleanly.");
                }
            }
        }
        catch (InvalidOperationException) { }
        catch (IOException) { }
        finally { process.Dispose(); process = null; }
    }

    private static void Main(string[] args)
    {
        if (args.Length != 2 || args[0] != "--data-dir" || !Path.IsPathRooted(args[1]))
            throw new ArgumentException("An absolute service data directory is required.");
        ServiceBase.Run(new KharazmiService(args[1]));
    }
}
