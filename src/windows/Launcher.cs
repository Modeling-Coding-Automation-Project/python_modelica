using System;
using System.ComponentModel;
using System.Diagnostics;
using System.IO;
using System.IO.Compression;
using System.Reflection;
using System.Runtime.Serialization.Json;
using System.Security.Cryptography;
using System.Text;
using System.Text.RegularExpressions;
using System.Windows.Forms;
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

    private static int Run(string home, string runtime, bool smoke, StringBuilder log)
    {
        var start = new ProcessStartInfo
        {
            FileName = Path.Combine(runtime, "python.exe"),
            WorkingDirectory = home,
            Arguments = "-I -B -X utf8 -m src.python_modelica.desktop" + (smoke ? " --smoke-test" : ""),
            UseShellExecute = false,
            CreateNoWindow = true,
            RedirectStandardOutput = true,
            RedirectStandardError = true,
            StandardOutputEncoding = Encoding.UTF8,
            StandardErrorEncoding = Encoding.UTF8
        };
        start.EnvironmentVariables["PATH"] = runtime + ";" + start.EnvironmentVariables["PATH"];
        using (var child = new Process())
        {
            DataReceivedEventHandler record = delegate(object sender, DataReceivedEventArgs e)
            {
                if (e.Data == null) return;
                lock (log)
                {
                    log.AppendLine(e.Data);
                    if (log.Length > 65536) log.Remove(0, log.Length - 65536);
                }
            };
            child.StartInfo = start;
            child.OutputDataReceived += record;
            child.ErrorDataReceived += record;
            child.Start();
            child.BeginOutputReadLine();
            child.BeginErrorReadLine();
            child.WaitForExit();
            return child.ExitCode;
        }
    }

    [STAThread]
    private static int Main(string[] args)
    {
        bool smoke = args.Length == 1 && args[0] == "--smoke-test";
        string home = AppDomain.CurrentDomain.BaseDirectory;
        var log = new StringBuilder();
        int code = 1;
        try
        {
            code = Run(home, PrepareRuntime(home, smoke), smoke, log);
            if (code == 0) return 0;
        }
        catch (Exception error)
        {
            log.AppendLine(error.ToString());
        }

        string message = String.Format(Text("error"), code);
        string path = Path.Combine(home, "python_modelica.log");
        try
        {
            File.WriteAllText(path, DateTime.Now + " " + message + Environment.NewLine + log, Encoding.UTF8);
            message += Environment.NewLine + Text("log") + Environment.NewLine + path;
        }
        catch (Exception error)
        {
            message += Environment.NewLine + error.Message + Environment.NewLine + log;
        }
        if (!smoke)
            MessageBox.Show(message, "Python Modelica", MessageBoxButtons.OK, MessageBoxIcon.Error);
        return code;
    }
}
