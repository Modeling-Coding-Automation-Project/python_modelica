using System;
using System.Collections.Generic;
using System.ComponentModel;
using System.Diagnostics;
using System.Diagnostics.Eventing.Reader;
using System.Globalization;
using System.IO;
using System.IO.Compression;
using System.Reflection;
using System.Runtime.Serialization.Json;
using System.Security.Cryptography;
using System.Text;
using System.Text.RegularExpressions;
using System.Windows.Forms;
using System.Xml;
using Microsoft.Win32;
using Messages = System.Collections.Generic.Dictionary<string, System.Collections.Generic.Dictionary<string, string>>;

[assembly: System.Runtime.Versioning.TargetFramework(".NETFramework,Version=v4.8")]

internal static class Launcher
{
    // The runtime may not have been extracted yet. Read the same preference
    // as desktop.py (QSettings in Windows native format) and the embedded catalog.
    private static string Text(string key)
    {
        const string settings = @"HKEY_CURRENT_USER\Software\Python Modelica\Python Modelica";
        string language = "ja";
        try
        {
            if (Registry.GetValue(settings, "language", null) as string == "en") language = "en";
        }
        catch (System.Security.SecurityException) { }
        catch (UnauthorizedAccessException) { }
        var options = new DataContractJsonSerializerSettings { UseSimpleDictionaryFormat = true };
        var serializer = new DataContractJsonSerializer(typeof(Messages), options);
        using (Stream stream = Assembly.GetExecutingAssembly().GetManifestResourceStream("launcher.json"))
            return ((Messages)serializer.ReadObject(stream))["launcher." + key][language];
    }

    private static void CheckDirectory(string path)
    {
        if ((File.GetAttributes(path) & FileAttributes.ReparsePoint) != 0)
            throw new IOException(Text("link") + " " + path);
    }

    private static void Extract(string cache, string runtime, string hash)
    {
        string stage = Path.Combine(cache, Guid.NewGuid().ToString("N"));
        try
        {
            using (Stream stream = Assembly.GetExecutingAssembly().GetManifestResourceStream(hash))
            using (SHA256 sha = SHA256.Create())
            {
                string actual = BitConverter.ToString(sha.ComputeHash(stream)).Replace("-", "");
                if (!String.Equals(actual, hash, StringComparison.OrdinalIgnoreCase))
                    throw new InvalidDataException(Text("checksum"));
                stream.Position = 0;
                using (var archive = new ZipArchive(stream, ZipArchiveMode.Read))
                    archive.ExtractToDirectory(stage);
            }
            try
            {
                Directory.Move(stage, runtime);
            }
            catch (IOException)
            {
                // A second instance may have finished installing the same version.
                if (!Directory.Exists(runtime)) throw;
            }
        }
        finally
        {
            if (Directory.Exists(stage)) Directory.Delete(stage, true);
        }
    }

    private static void ShowProgress(Action extract)
    {
        Application.EnableVisualStyles();
        using (var window = new Form())
        using (var worker = new BackgroundWorker())
        {
            window.Text = Text("install");
            window.StartPosition = FormStartPosition.CenterScreen;
            window.FormBorderStyle = FormBorderStyle.FixedDialog;
            window.ControlBox = false;
            window.Width = 440;
            window.Height = 94;
            window.Padding = new Padding(16);
            window.Controls.Add(new ProgressBar { Dock = DockStyle.Fill, Style = ProgressBarStyle.Marquee });
            Exception failure = null;
            worker.DoWork += delegate { extract(); };
            worker.RunWorkerCompleted += delegate(object sender, RunWorkerCompletedEventArgs e)
            {
                failure = e.Error;
                window.Close();
            };
            window.Shown += delegate { worker.RunWorkerAsync(); };
            Application.Run(window);
            if (failure != null) throw failure;
        }
    }

    private static string PrepareRuntime(string home, bool smoke)
    {
        Assembly assembly = Assembly.GetExecutingAssembly();
        string hash = Array.Find(assembly.GetManifestResourceNames(),
                                 name => Regex.IsMatch(name, "^[a-f0-9]{64}$"));
        if (hash == null)
            throw new InvalidDataException(Text("id"));

        string cache = Path.Combine(home, "_runtime");
        Directory.CreateDirectory(cache);
        CheckDirectory(cache);
        string runtime = Path.Combine(cache, hash.Substring(0, 24));
        if (!Directory.Exists(runtime))
        {
            if (smoke) Extract(cache, runtime, hash);
            else ShowProgress(delegate { Extract(cache, runtime, hash); });
        }
        CheckDirectory(runtime);
        return runtime;
    }

    // Keep a short tail for the usual error dialog. In debug mode the launcher
    // also persists both pipes as lines arrive, even if Python never shuts down.
    private sealed class SessionLog
    {
        public readonly StringBuilder Tail = new StringBuilder();
        public string DebugPath { get; private set; }
        private StreamWriter writer;

        public void Open(string home)
        {
            int pid = Process.GetCurrentProcess().Id;
            string name = String.Format(CultureInfo.InvariantCulture,
                                        "python_modelica-debug-{0:yyyyMMdd-HHmmss-fff}-{1}.log", DateTime.Now, pid);
            var file = new FileStream(Path.Combine(home, name), FileMode.CreateNew, FileAccess.Write, FileShare.Read);
            writer = new StreamWriter(file, Encoding.UTF8) { AutoFlush = true };
            DebugPath = file.Name;
            Write("launcher", "pid=" + pid + " OS=" + Environment.OSVersion + " CLR=" + Environment.Version);
        }

        public void Write(string source, string line)
        {
            if (line == null) return;
            lock (Tail)
            {
                Tail.AppendLine(line);
                if (Tail.Length > 65536) Tail.Remove(0, Tail.Length - 65536);
                if (writer == null) return;
                try
                {
                    writer.WriteLine("{0:yyyy-MM-dd HH:mm:ss.fff zzz} [{1}] {2}", DateTime.Now, source, line);
                }
                catch (IOException error)
                {
                    // An asynchronous pipe callback must never bring down the launcher.
                    Tail.AppendLine(error.Message);
                    Close();
                }
            }
        }

        public void Close()
        {
            if (writer == null) return;
            try { writer.Dispose(); }
            catch (IOException error) { Tail.AppendLine(error.Message); }
            writer = null;
        }
    }

    private static readonly string[] CrashFields = {
        "AppName", "AppVersion", "AppTimeStamp", "ModuleName", "ModuleVersion", "ModuleTimeStamp",
        "ExceptionCode", "FaultingOffset", "ProcessId", "ProcessCreationTime", "AppPath", "ModulePath"
    };

    private static Dictionary<string, string> CrashDetails(string xml, string executable, int pid)
    {
        // The faulting PID is in EventData. System/Execution may identify the reporter.
        var document = new XmlDocument { XmlResolver = null };
        document.LoadXml(xml);
        var values = new Dictionary<string, string>(StringComparer.OrdinalIgnoreCase);
        int index = 0;
        foreach (XmlElement item in document.GetElementsByTagName("Data"))
        {
            // Older versions of Windows use unnamed fields in a fixed order.
            string key = item.GetAttribute("Name");
            if (key == "" && index < CrashFields.Length) key = CrashFields[index];
            values[key] = item.InnerText;
            index++;
        }
        string path, id;
        if (!values.TryGetValue("AppPath", out path) ||
            !String.Equals(path, executable, StringComparison.OrdinalIgnoreCase) ||
            !values.TryGetValue("ProcessId", out id)) return null;
        bool hex = id.StartsWith("0x", StringComparison.OrdinalIgnoreCase);
        int found;
        if (!Int32.TryParse(hex ? id.Substring(2) : id, hex ? NumberStyles.HexNumber : NumberStyles.Integer,
                           CultureInfo.InvariantCulture, out found) || found != pid) return null;
        return values;
    }

    private static bool ReadCrashEvent(string executable, int pid, DateTime started, SessionLog log)
    {
        const string filter = "*[System[Provider[@Name='Application Error'] and EventID=1000 " +
                              "and TimeCreated[timediff(@SystemTime) <= 120000]]]";
        var query = new EventLogQuery("Application", PathType.LogName, filter) { ReverseDirection = true };
        using (var reader = new EventLogReader(query))
        {
            while (true)
            {
                using (var entry = reader.ReadEvent())
                {
                    if (entry == null) return false;
                    if (entry.TimeCreated.HasValue && entry.TimeCreated.Value.ToUniversalTime() < started) continue;
                    var values = CrashDetails(entry.ToXml(), executable, pid);
                    if (values == null) continue;
                    log.Write("windows", "Application Error 1000 at " + entry.TimeCreated);
                    foreach (string key in CrashFields)
                        if (values.ContainsKey(key)) log.Write("windows", key + "=" + values[key]);
                    return true;
                }
            }
        }
    }

    private static void RecordCrash(string executable, int pid, DateTime started, SessionLog log)
    {
        // Windows Error Reporting can publish the event shortly after process exit.
        try
        {
            for (int i = 0; i < 5; i++)
            {
                if (i > 0) System.Threading.Thread.Sleep(400);
                if (ReadCrashEvent(executable, pid, started, log)) return;
            }
            log.Write("windows", "No matching Application Error 1000 for pid=" + pid);
        }
        catch (Exception error)
        {
            log.Write("windows", "Cannot read Application Error 1000: " + error.Message);
        }
    }

    private static int Run(string home, string runtime, bool smoke, SessionLog log)
    {
        bool debug = log.DebugPath != null;
        var start = new ProcessStartInfo
        {
            FileName = Path.Combine(runtime, "python.exe"),
            WorkingDirectory = home,
            Arguments = "-I -B -X utf8" + (debug ? " -u -X faulthandler" : "") +
                        " -m src.python_modelica.desktop" + (smoke ? " --smoke-test" : "") + (debug ? " --debug" : ""),
            UseShellExecute = false,
            CreateNoWindow = true,
            RedirectStandardOutput = true,
            RedirectStandardError = true,
            StandardOutputEncoding = Encoding.UTF8,
            StandardErrorEncoding = Encoding.UTF8
        };
        start.EnvironmentVariables["PATH"] = runtime + ";" + start.EnvironmentVariables["PATH"];
        if (debug)
        {
            log.Write("launcher", "Starting " + start.FileName + " " + start.Arguments);
            start.EnvironmentVariables["QT_FORCE_STDERR_LOGGING"] = "1";
            start.EnvironmentVariables["QT_LOGGING_RULES"] = "qt.webenginecontext.debug=true;js.info=true;js.debug=true;" +
                start.EnvironmentVariables["QT_LOGGING_RULES"];
        }
        using (var child = new Process())
        {
            child.StartInfo = start;
            child.OutputDataReceived += (sender, e) => log.Write("stdout", e.Data);
            child.ErrorDataReceived += (sender, e) => log.Write("stderr", e.Data);
            DateTime started = DateTime.UtcNow;
            child.Start();
            if (debug) log.Write("launcher", "Python pid=" + child.Id);
            child.BeginOutputReadLine();
            child.BeginErrorReadLine();
            child.WaitForExit();
            int code = child.ExitCode;
            if (debug)
            {
                log.Write("launcher", String.Format("Python exit={0} (0x{0:X8}) elapsed={1}", code, DateTime.UtcNow - started));
                if (code != 0) RecordCrash(start.FileName, child.Id, started, log);
            }
            return code;
        }
    }

    [STAThread]
    private static int Main(string[] args)
    {
        bool smoke = Array.IndexOf(args, "--smoke-test") >= 0;
        bool debug = Array.IndexOf(args, "--debug") >= 0;
        string home = AppDomain.CurrentDomain.BaseDirectory;
        var log = new SessionLog();
        int code = 1;
        try
        {
            if (debug)
            {
                log.Open(home);
                log.Write("launcher", "Preparing runtime");
            }
            code = Run(home, PrepareRuntime(home, smoke), smoke, log);
            if (code == 0) return 0;
        }
        catch (Exception error)
        {
            log.Write("launcher", error.ToString());
        }
        finally
        {
            log.Close();
        }

        string message = String.Format(Text("error"), code);
        string path = Path.Combine(home, "python_modelica.log");
        try
        {
            string header = DateTime.Now + " " + message + Environment.NewLine;
            if (log.DebugPath != null) header += log.DebugPath + Environment.NewLine;
            File.WriteAllText(path, header + log.Tail, Encoding.UTF8);
            message += Environment.NewLine + Text("log") + Environment.NewLine + (log.DebugPath ?? path);
        }
        catch (Exception error)
        {
            message += Environment.NewLine + error.Message + Environment.NewLine + log.Tail;
            if (log.DebugPath != null) message += Environment.NewLine + log.DebugPath;
        }
        if (!smoke)
            MessageBox.Show(message, "Python Modelica", MessageBoxButtons.OK, MessageBoxIcon.Error);
        return code;
    }
}
