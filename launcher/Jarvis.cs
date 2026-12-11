// Jarvis.exe: opens Jarvis like any Windows app. Starts the assistant if it isn't running,
// then opens the desktop app (which shows itself if it's already open). Lives in the
// jammyvoice folder, next to .venv. Build: launcher\build.ps1 (uses Windows' own C# compiler).
using System;
using System.Diagnostics;
using System.IO;
using System.Net.Sockets;
using System.Text.RegularExpressions;
using System.Windows.Forms;

static class Jarvis
{
    static string Root()
    {
        // the folder this exe is in; a copy elsewhere finds the repo through JarvisRoot.txt
        string here = AppDomain.CurrentDomain.BaseDirectory;
        if (File.Exists(Path.Combine(here, ".venv", "Scripts", "pythonw.exe"))) return here;
        string note = Path.Combine(here, "JarvisRoot.txt");
        if (File.Exists(note)) return File.ReadAllText(note).Trim();
        return here;
    }

    static int ApiPort(string root)
    {
        try
        {
            bool inApi = false;
            foreach (string line in File.ReadAllLines(Path.Combine(root, "config.yaml")))
            {
                if (Regex.IsMatch(line, @"^\S")) inApi = Regex.IsMatch(line, @"^api:");
                Match m = Regex.Match(line, @"^\s+port:\s*(\d+)");
                if (inApi && m.Success) return int.Parse(m.Groups[1].Value);
            }
        }
        catch (Exception) { }
        return 8767;
    }

    static bool Listening(int port)
    {
        try
        {
            using (var c = new TcpClient())
            {
                var ar = c.BeginConnect("127.0.0.1", port, null, null);
                return ar.AsyncWaitHandle.WaitOne(400) && c.Connected;
            }
        }
        catch (Exception) { return false; }
    }

    static void Run(string root, string pyw, string module)
    {
        var psi = new ProcessStartInfo(pyw, "-m " + module);
        psi.WorkingDirectory = root;
        psi.UseShellExecute = false;
        Process.Start(psi);
    }

    [STAThread]
    static int Main()
    {
        string root = Root();
        string pyw = Path.Combine(root, ".venv", "Scripts", "pythonw.exe");
        if (!File.Exists(pyw))
        {
            MessageBox.Show("Jarvis can't find its files.\n\nKeep Jarvis.exe in the jammyvoice folder, or use the Desktop shortcut.",
                            "Jarvis", MessageBoxButtons.OK, MessageBoxIcon.Warning);
            return 1;
        }
        try
        {
            if (!Listening(ApiPort(root))) Run(root, pyw, "jammyvoice");  // the assistant itself
            Run(root, pyw, "jammyvoice.hub");  // the app; it connects as soon as Jarvis is up
        }
        catch (Exception e)
        {
            MessageBox.Show("Jarvis couldn't start: " + e.Message, "Jarvis", MessageBoxButtons.OK, MessageBoxIcon.Error);
            return 1;
        }
        return 0;
    }
}
