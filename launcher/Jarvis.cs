// Jarvis.exe: opens Jarvis like any Windows app. If it's already running, that copy shows itself.
// Lives in the jammyvoice folder, next to .venv. Build: launcher\build.ps1 (uses Windows' own C# compiler).
using System;
using System.Diagnostics;
using System.IO;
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
            Run(root, pyw, "jammyvoice");  // one app; if it's already running it shows itself
        }
        catch (Exception e)
        {
            MessageBox.Show("Jarvis couldn't start: " + e.Message, "Jarvis", MessageBoxButtons.OK, MessageBoxIcon.Error);
            return 1;
        }
        return 0;
    }
}
