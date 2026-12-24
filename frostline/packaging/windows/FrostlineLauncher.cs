using System;
using System.Diagnostics;
using System.IO;
using System.Windows.Forms;

// No-console launcher for the prepared Frostline runtime. In the packaged app
// pythonw.exe sits beside this executable; in a source checkout it can use the
// existing virtual environment. Arguments (for example --page data) are passed
// through without a shell. The launcher waits so the app remains one process tree.
internal static class FrostlineLauncher
{
    private static string Quote(string value)
    {
        if (value.Length == 0) return "\"\"";
        var result = "\"";
        int slashes = 0;
        foreach (char c in value)
        {
            if (c == '\\')
            {
                slashes++;
            }
            else if (c == '"')
            {
                result += new string('\\', slashes * 2 + 1) + "\"";
                slashes = 0;
            }
            else
            {
                result += new string('\\', slashes) + c;
                slashes = 0;
            }
        }
        result += new string('\\', slashes * 2) + "\"";
        return result;
    }

    [STAThread]
    private static int Main(string[] args)
    {
        string baseDir = AppDomain.CurrentDomain.BaseDirectory.TrimEnd(Path.DirectorySeparatorChar);
        string python = Path.Combine(baseDir, "pythonw.exe");
        if (!File.Exists(python)) python = Path.Combine(baseDir, @".venv\Scripts\pythonw.exe");
        string main = Path.Combine(baseDir, "main.py");
        if (!File.Exists(python) || !File.Exists(main))
        {
            MessageBox.Show(
                "Frostline cannot find its runtime (pythonw.exe) or main.py.\r\n" +
                "Reinstall the application or recreate the development environment.",
                "Frostline", MessageBoxButtons.OK, MessageBoxIcon.Error);
            return 1;
        }
        try
        {
            var info = new ProcessStartInfo
            {
                FileName = python,
                Arguments = Quote(main) + (args.Length > 0 ? " " + string.Join(" ", Array.ConvertAll(args, Quote)) : ""),
                WorkingDirectory = baseDir,
                UseShellExecute = false,
                CreateNoWindow = true
            };
            using (Process child = Process.Start(info))
            {
                if (child == null)
                {
                    MessageBox.Show("Frostline could not create its Python process.", "Frostline", MessageBoxButtons.OK, MessageBoxIcon.Error);
                    return 1;
                }
                child.WaitForExit();
                if (child.ExitCode != 0)
                {
                    MessageBox.Show("Frostline exited unexpectedly (code " + child.ExitCode + ").\r\nSee frostline.log in the installation directory.", "Frostline", MessageBoxButtons.OK, MessageBoxIcon.Error);
                }
                return child.ExitCode;
            }
        }
        catch (Exception error)
        {
            MessageBox.Show("Frostline could not start: " + error.Message, "Frostline", MessageBoxButtons.OK, MessageBoxIcon.Error);
            return 1;
        }
    }
}
