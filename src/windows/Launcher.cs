using System;
using System.Collections.Generic;
using System.ComponentModel;
using System.Diagnostics;
using System.Diagnostics.Eventing.Reader;
using System.Globalization;
using System.IO;
using System.IO.Compression;
using System.Net;
using System.Reflection;
using System.Runtime.Serialization;
using System.Runtime.Serialization.Json;
using System.Security.Cryptography;
using System.Text;
using System.Text.RegularExpressions;
using System.Threading.Tasks;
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

    [DataContract]
    private sealed class Package
    {
        [DataMember(Name = "name")] public string Name { get; set; }
        [DataMember(Name = "url")] public string Url { get; set; }
        [DataMember(Name = "file")] public string FileName { get; set; }
        [DataMember(Name = "sha256")] public string Hash { get; set; }
        [DataMember(Name = "prefix")] public string Prefix { get; set; }
        [DataMember(Name = "files")] public Dictionary<string, string> Files { get; set; }
    }

    private static void Verify(Stream stream, string expected, string name)
    {
        using (SHA256 sha = SHA256.Create())
        {
            string actual = BitConverter.ToString(sha.ComputeHash(stream)).Replace("-", "");
            if (!String.Equals(actual, expected, StringComparison.OrdinalIgnoreCase))
                throw new InvalidDataException(Text("checksum") + " " + name);
        }
    }

    private static void Download(Package package, string path, Action<long, long> progress)
    {
        progress(0, 0);
        Directory.CreateDirectory(Path.GetDirectoryName(path));
        using (var client = new WebClient())
        {
            client.Headers[HttpRequestHeader.UserAgent] = "Python-Modelica-Setup";
            using (Stream input = client.OpenRead(package.Url))
            using (var output = new FileStream(path, FileMode.CreateNew, FileAccess.Write))
            {
                long size;
                long.TryParse(client.ResponseHeaders[HttpResponseHeader.ContentLength], out size);
                byte[] buffer = new byte[65536];
                var clock = Stopwatch.StartNew();
                int read;
                while ((read = input.Read(buffer, 0, buffer.Length)) != 0)
                {
                    output.Write(buffer, 0, read);
                    if (clock.ElapsedMilliseconds < 100) continue;
                    progress(output.Position, size);
                    clock.Restart();
                }
                progress(output.Position, size);
            }
        }
    }

    private static void VerifyPackage(Package package, string path, string tools)
    {
        if (package.Files == null)
        {
            using (var file = File.OpenRead(path)) Verify(file, package.Hash, package.Name);
            return;
        }
        // GitHub can recompress archives. Verify and extract only the files
        // named by the embedded Git manifest, ignoring all other entries.
        using (var archive = ZipFile.OpenRead(path))
        {
            foreach (var pair in package.Files)
            {
                var entry = archive.GetEntry(package.Prefix + pair.Key);
                if (entry == null) throw new InvalidDataException(package.Name + "/" + pair.Key);
                using (var input = entry.Open()) Verify(input, pair.Value, entry.FullName);
                string target = Path.Combine(tools, "external_libraries", package.Name, pair.Key);
                Directory.CreateDirectory(Path.GetDirectoryName(target));
                entry.ExtractToFile(target);
            }
        }
    }

    private sealed class Transfer
    {
        public string Name;
        public int Total;
        public long Received, Size;
        public bool Verified;
    }

    private static void DownloadAll(ZipArchive archive, string stage, string tools, SessionLog log, BackgroundWorker worker)
    {
        var options = new DataContractJsonSerializerSettings { UseSimpleDictionaryFormat = true };
        var serializer = new DataContractJsonSerializer(typeof(Package[]), options);
        Package[] packages;
        using (Stream metadata = archive.GetEntry("downloads.json").Open())
            packages = (Package[])serializer.ReadObject(metadata);

        int verified = 0;
        foreach (Package package in packages)
        {
            string path = Path.Combine(stage, package.FileName);
            log.Write("launcher", "Downloading " + package.Url);
            Download(package, path, delegate(long received, long size)
            {
                if (worker != null) worker.ReportProgress(verified, new Transfer {
                    Name = package.Name, Total = packages.Length, Received = received, Size = size
                });
            });
            VerifyPackage(package, path, tools);
            verified++;
            log.Write("launcher", "Verified " + verified + "/" + packages.Length + " " + package.Name);
            if (worker != null) worker.ReportProgress(verified, new Transfer {
                Name = package.Name, Total = packages.Length, Verified = true
            });
        }
    }

    private static void Install(string cache, string runtime, string hash, SessionLog log, BackgroundWorker worker)
    {
        string stage = Path.Combine(cache, Guid.NewGuid().ToString("N"));
        string tools = Path.Combine(stage, "tools");
        Directory.CreateDirectory(stage);
        try
        {
            using (Stream stream = Assembly.GetExecutingAssembly().GetManifestResourceStream(hash))
            {
                Verify(stream, hash, "application.zip");
                stream.Position = 0;
                using (var archive = new ZipArchive(stream, ZipArchiveMode.Read))
                {
                    DownloadAll(archive, stage, tools, log, worker);
                    ZipFile.ExtractToDirectory(Path.Combine(stage, "python.nupkg"), stage);
                    File.Move(Path.Combine(tools, "LICENSE.txt"), Path.Combine(tools, "LICENSE-CPython.txt"));
                    archive.ExtractToDirectory(tools);
                }
            }
            int code = RunPython(tools, tools, "-I -B -X utf8 -u bootstrap.py", log);
            if (code != 0)
                throw new InvalidOperationException(Text("installFailed") + " (" + code + ")");
            try
            {
                // Publish only a complete runtime. A failed first start can be retried.
                Directory.Move(tools, runtime);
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

    private static Form ProgressWindow(string title, int width, int height)
    {
        return new Form {
            Text = title,
            StartPosition = FormStartPosition.CenterScreen,
            FormBorderStyle = FormBorderStyle.FixedDialog,
            ControlBox = false,
            Width = width,
            Height = height,
            Padding = new Padding(18)
        };
    }

    private static void ShowProgress(Action<BackgroundWorker> install)
    {
        using (var window = ProgressWindow(Text("install"), 540, 410))
        using (var worker = new BackgroundWorker { WorkerReportsProgress = true })
        {
            var current = new Label { Dock = DockStyle.Top, Height = 26, AutoEllipsis = true };
            var meter = new ProgressBar { Dock = DockStyle.Top, Height = 16, Style = ProgressBarStyle.Marquee };
            var count = new Label { Dock = DockStyle.Top, Height = 42, Padding = new Padding(0, 14, 0, 0) };
            var completed = new ListBox { Dock = DockStyle.Fill, IntegralHeight = false };
            window.Controls.Add(completed);
            window.Controls.Add(count);
            window.Controls.Add(meter);
            window.Controls.Add(current);
            window.Controls.Add(new Label { Dock = DockStyle.Top, Height = 48, Text = Text("downloading") });

            string downloading = Text("current"), checkedCount = Text("verified");
            Exception failure = null;
            worker.DoWork += delegate { install(worker); };
            worker.ProgressChanged += delegate(object sender, ProgressChangedEventArgs e)
            {
                var item = (Transfer)e.UserState;
                int done = e.ProgressPercentage;
                count.Text = String.Format(checkedCount, done, item.Total);
                if (item.Verified)
                {
                    completed.SelectedIndex = completed.Items.Add(item.Name);
                    if (done == item.Total)
                    {
                        current.Text = Text("configuring");
                        meter.Style = ProgressBarStyle.Marquee;
                    }
                    return;
                }
                string volume = String.Format("{0:N1}", item.Received / 1e6);
                if (item.Size > 0)
                {
                    volume += String.Format(" / {0:N1}", item.Size / 1e6);
                    meter.Style = ProgressBarStyle.Continuous;
                    meter.Value = (int)Math.Min(100, item.Received * 100 / item.Size);
                }
                else meter.Style = ProgressBarStyle.Marquee;
                current.Text = String.Format(downloading, item.Name, volume);
            };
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

    private static string PrepareRuntime(string home, bool smoke, SessionLog log)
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
            if (smoke) Install(cache, runtime, hash, log, null);
            else ShowProgress(worker => Install(cache, runtime, hash, log, worker));
        }
        else log.Write("launcher", "Reusing runtime " + runtime);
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

    private static int RunPython(string home, string runtime, string arguments, SessionLog log,
                                 Action editorShown = null)
    {
        bool debug = log.DebugPath != null;
        var start = new ProcessStartInfo
        {
            FileName = Path.Combine(runtime, "python.exe"),
            WorkingDirectory = home,
            Arguments = arguments,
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
            child.OutputDataReceived += (sender, e) =>
            {
                log.Write("stdout", e.Data);
                if (editorShown != null && e.Data == "Python Modelica editor shown") editorShown();
            };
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

    private static int StartEditor(string home, string runtime, string arguments, SessionLog log)
    {
        // Keep the launcher responsive during Python imports and WebEngine initialization.
        // A failed launch must also dismiss this window so Main can report the error.
        using (var window = ProgressWindow("Python Modelica", 380, 126))
        {
            window.Controls.Add(new ProgressBar { Dock = DockStyle.Top, Height = 16, Style = ProgressBarStyle.Marquee });
            window.Controls.Add(new Label { Dock = DockStyle.Top, Height = 32, Text = Text("starting") });

            var shown = new TaskCompletionSource<bool>();
            var exit = Task.Run(() => RunPython(home, runtime, arguments, log, () => shown.TrySetResult(true)));
            window.Shown += async delegate
            {
                var first = await Task.WhenAny(shown.Task, exit);
                window.Close();
                if (first == shown.Task) log.Write("launcher", "Startup window closed after editor shown");
            };
            Application.Run(window);
            return exit.GetAwaiter().GetResult();
        }
    }

    [STAThread]
    private static int Main(string[] args)
    {
        bool smoke = Array.IndexOf(args, "--smoke-test") >= 0;
        bool debug = Array.IndexOf(args, "--debug") >= 0;
        string home = AppDomain.CurrentDomain.BaseDirectory;
        var log = new SessionLog();
        bool ready = false;
        int code = 1;
        try
        {
            Application.EnableVisualStyles();
            if (debug)
            {
                log.Open(home);
                log.Write("launcher", "Preparing runtime");
            }
            string runtime = PrepareRuntime(home, smoke, log);
            ready = true;
            string arguments = "-I -B -X utf8" + (debug ? " -u -X faulthandler" : "") +
                               " -m src.python_modelica.desktop" + (smoke ? " --smoke-test" : "") + (debug ? " --debug" : "");
            code = StartEditor(home, runtime, arguments, log);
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

        string message = ready ? String.Format(Text("error"), code) : Text("installFailed");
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
