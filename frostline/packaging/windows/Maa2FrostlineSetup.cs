using System;
using System.Collections.Generic;
using System.ComponentModel;
using System.Diagnostics;
using System.Drawing;
using System.IO;
using System.IO.Compression;
using System.Reflection;
using System.Runtime.InteropServices;
using System.Security.Cryptography;
using System.Text;
using System.Windows.Forms;
using Microsoft.Win32;

[assembly: AssemblyTitle("Maa2 Frostline Setup")]
[assembly: AssemblyDescription("Offline installer for the Frostline desktop progress viewer")]
[assembly: AssemblyProduct("Maa2 Frostline")]
[assembly: AssemblyCompany("Maa2 contributors")]
[assembly: AssemblyVersion("0.1.0.0")]
[assembly: AssemblyFileVersion("0.1.0.0")]

namespace Maa2.Frostline.Setup
{
    internal sealed class InstallOptions
    {
        public string InstallDir;
        public bool Silent;
        public bool NoShortcuts;
        public bool NoRegistry;
        public bool NoLaunch;
        public bool DesktopShortcut;
        public bool PreferPortable;
        public string LogPath;

        public static InstallOptions Parse(string[] args)
        {
            var result = new InstallOptions();
            bool explicitDir = false;
            bool forcePortable = false;
            // Beside the launched setup executable: independent of target
            // profile permissions. WriteLog is best-effort.
            result.LogPath = Path.Combine(AppDomain.CurrentDomain.BaseDirectory, "Maa2Frostline-installer.log");
            foreach (string raw in args)
            {
                string arg = raw.Trim();
                if (arg == "--silent" || arg == "/S") result.Silent = true;
                else if (arg == "--no-shortcuts") result.NoShortcuts = true;
                else if (arg == "--no-registry") result.NoRegistry = true;
                else if (arg == "--no-launch") result.NoLaunch = true;
                else if (arg == "--desktop-shortcut") result.DesktopShortcut = true;
                else if (arg == "--portable") forcePortable = true;
                else if (arg.StartsWith("--install-dir=")) { result.InstallDir = arg.Substring("--install-dir=".Length); explicitDir = true; }
                else if (arg.StartsWith("--log=")) result.LogPath = arg.Substring("--log=".Length);
            }
            if (!explicitDir) InstallerCore.ChooseDefaultTarget(result);
            if (forcePortable)
            {
                result.PreferPortable = true;
                result.NoShortcuts = true;
                result.NoRegistry = true;
            }
            return result;
        }
    }

    internal sealed class InstallSummary
    {
        public string InstallDir;
        public string PayloadSha256;
        public int Files;
        public long Bytes;
    }

    internal static class InstallerCore
    {
        public const string Product = "Maa2 Frostline";
        public const string Version = "0.2.0-preview.12";
        private const string UninstallKey = @"Software\Microsoft\Windows\CurrentVersion\Uninstall\Maa2Frostline";

        [DllImport("kernel32.dll", CharSet = CharSet.Unicode, SetLastError = true)]
        private static extern bool CreateDirectoryW(string path, IntPtr securityAttributes);

        [DllImport("kernel32.dll", CharSet = CharSet.Unicode, SetLastError = true)]
        private static extern bool RemoveDirectoryW(string path);

        internal static bool CanCreateUnder(string parent)
        {
            string probe = Path.Combine(parent, ".maa2-write-probe-" + Guid.NewGuid().ToString("N"));
            bool created = false;
            try
            {
                CreateDirectoryNative(probe);
                created = true;
                return true;
            }
            catch { return false; }
            finally
            {
                if (created || Directory.Exists(probe))
                {
                    try { RemoveDirectoryW(probe); } catch { }
                    try { if (Directory.Exists(probe)) Directory.Delete(probe, false); } catch { }
                }
            }
        }

        internal static void ChooseDefaultTarget(InstallOptions options)
        {
            string standard = Path.Combine(Environment.GetFolderPath(Environment.SpecialFolder.LocalApplicationData), "Programs", "Maa2Frostline");
            options.InstallDir = standard;
            options.PreferPortable = false;
            string standardParent = Path.GetDirectoryName(standard);
            if (CanCreateUnder(standardParent)) return;
            string baseDir = AppDomain.CurrentDomain.BaseDirectory.TrimEnd(Path.DirectorySeparatorChar, Path.AltDirectorySeparatorChar);
            string baseRoot = Path.GetPathRoot(baseDir).TrimEnd(Path.DirectorySeparatorChar, Path.AltDirectorySeparatorChar);
            if (String.Equals(baseDir, baseRoot, StringComparison.OrdinalIgnoreCase)) return;
            if (!CanCreateUnder(baseDir)) return;
            options.InstallDir = Path.Combine(baseDir, "Maa2FrostlineInstalled");
            options.PreferPortable = true;
        }

        // .NET Framework 4.8's managed wrapper rejected the real per-user
        // Chinese profile path here even though native creation is permitted.
        // Create each component through the Win32 API instead.
        internal static void CreateDirectoryNative(string path)
        {
            string full = Path.GetFullPath(path).TrimEnd(Path.DirectorySeparatorChar, Path.AltDirectorySeparatorChar);
            string root = Path.GetPathRoot(full);
            if (String.Equals(full, root.TrimEnd(Path.DirectorySeparatorChar), StringComparison.OrdinalIgnoreCase)) return;
            string current = root.TrimEnd(Path.DirectorySeparatorChar);
            foreach (string part in full.Substring(root.Length).Split(new char[] { Path.DirectorySeparatorChar }, StringSplitOptions.RemoveEmptyEntries))
            {
                current = current + Path.DirectorySeparatorChar + part;
                if (Directory.Exists(current)) continue;
                if (!CreateDirectoryW(current, IntPtr.Zero))
                {
                    int code = Marshal.GetLastWin32Error();
                    if (code == 183 && Directory.Exists(current)) continue; // ERROR_ALREADY_EXISTS
                    throw new IOException("Cannot create directory '" + current + "' (Win32 error " + code.ToString() + ": " + new Win32Exception(code).Message + ").", new Win32Exception(code));
                }
            }
        }

        public static string SafeTarget(string requested)
        {
            if (String.IsNullOrWhiteSpace(requested)) throw new ArgumentException("Install directory is empty.");
            string target = Path.GetFullPath(requested.Trim().Trim('"'));
            string root = Path.GetPathRoot(target);
            if (String.Equals(target.TrimEnd('\\'), root.TrimEnd('\\'), StringComparison.OrdinalIgnoreCase)) throw new ArgumentException("Refusing to install into a drive root.");
            return target.TrimEnd('\\');
        }

        public static InstallSummary Install(InstallOptions options, Action<int, string> progress)
        {
            string target = SafeTarget(options.InstallDir);
            bool existed = Directory.Exists(target);
            bool hadEntries = existed && Directory.GetFileSystemEntries(target).Length > 0;
            WriteLog(options.LogPath, "BEGIN product=" + Product + " version=" + Version + " target=" + target + " existedBefore=" + existed.ToString() + " hadEntriesBefore=" + hadEntries.ToString());
            try
            {
                InstallSummary summary = InstallCore(options, target, progress);
                WriteLog(options.LogPath, "OK files=" + summary.Files + " bytes=" + summary.Bytes + " payloadSha256=" + summary.PayloadSha256);
                return summary;
            }
            catch (Exception error)
            {
                bool rolledBack = false;
                bool targetExistsNow = Directory.Exists(target);
                if (!hadEntries && targetExistsNow)
                {
                    try
                    {
                        Directory.Delete(target, true);
                        rolledBack = !Directory.Exists(target);
                        targetExistsNow = Directory.Exists(target);
                    }
                    catch { targetExistsNow = Directory.Exists(target); }
                }
                Exception cause = error is TargetInvocationException && error.InnerException != null ? error.InnerException : error;
                string prefix;
                if (rolledBack) prefix = "Installation failed; the newly created partial installation was rolled back. ";
                else if (hadEntries) prefix = "Installation failed; no automatic rollback was attempted for a pre-existing non-empty directory. ";
                else if (!targetExistsNow) prefix = "Installation failed before any partial installation remained at the target. ";
                else prefix = "Installation failed and the newly created partial directory could not be removed automatically. ";
                WriteLog(options.LogPath, "ERROR " + prefix + error.ToString());
                throw new InvalidOperationException(prefix + cause.Message + " Log: " + options.LogPath, error);
            }
        }

        private static InstallSummary InstallCore(InstallOptions options, string target, Action<int, string> progress)
        {
            if (progress != null) progress(0, "Preparing " + target);
            WriteLog(options.LogPath, "STAGE create-directory-native " + target);
            CreateDirectoryNative(target);
            WriteLog(options.LogPath, "STAGE directory-ready");
            Assembly assembly = Assembly.GetExecutingAssembly();
            using (Stream resource = assembly.GetManifestResourceStream("payload.zip"))
            {
                if (resource == null) throw new InvalidOperationException("Installer payload is missing.");
                string hash;
                using (SHA256 sha = SHA256.Create())
                {
                    hash = BitConverter.ToString(sha.ComputeHash(resource)).Replace("-", "").ToLowerInvariant();
                    resource.Position = 0;
                }
                int files = 0;
                long bytes = 0;
                using (var archive = new ZipArchive(resource, ZipArchiveMode.Read, false))
                {
                    int total = archive.Entries.Count;
                    for (int index = 0; index < total; index++)
                    {
                        ZipArchiveEntry entry = archive.Entries[index];
                        string relative = entry.FullName.Replace('/', Path.DirectorySeparatorChar);
                        if (String.IsNullOrEmpty(relative)) continue;
                        if (Path.IsPathRooted(relative) || relative.Contains("..")) throw new InvalidDataException("Unsafe archive member: " + entry.FullName);
                        string destination = Path.GetFullPath(Path.Combine(target, relative));
                        if (!destination.StartsWith(target + Path.DirectorySeparatorChar, StringComparison.OrdinalIgnoreCase)) throw new InvalidDataException("Archive member escapes install directory: " + entry.FullName);
                        if (entry.FullName.EndsWith("/", StringComparison.Ordinal))
                        {
                            CreateDirectoryNative(destination);
                        }
                        else
                        {
                            CreateDirectoryNative(Path.GetDirectoryName(destination));
                            using (Stream input = entry.Open())
                            using (var output = new FileStream(destination, FileMode.Create, FileAccess.Write, FileShare.None))
                            {
                                input.CopyTo(output);
                            }
                            bytes += entry.Length;
                            files++;
                        }
                        if (progress != null && (index % 20 == 0 || index == total - 1)) progress((index + 1) * 90 / Math.Max(1, total), "Installing " + entry.FullName);
                    }
                }
                string manifest = "{\n" +
                    "  \"product\": \"Maa2 Frostline\",\n" +
                    "  \"version\": \"" + Version + "\",\n" +
                    "  \"payloadSha256\": \"" + hash + "\",\n" +
                    "  \"files\": " + files.ToString() + ",\n" +
                    "  \"bytes\": " + bytes.ToString() + ",\n" +
                    "  \"installedAtUtc\": \"" + DateTime.UtcNow.ToString("o") + "\",\n" +
                    "  \"installDir\": \"" + target.Replace("\\", "\\\\").Replace("\"", "\\\"") + "\"\n" +
                    "}\n";
                WriteLog(options.LogPath, "STAGE extracted files=" + files.ToString() + " bytes=" + bytes.ToString());
                File.WriteAllText(Path.Combine(target, "installed-manifest.json"), manifest, new UTF8Encoding(false));
                string self = Assembly.GetExecutingAssembly().Location;
                string uninstaller = Path.Combine(target, "Uninstall.exe");
                if (!String.Equals(Path.GetFullPath(self), Path.GetFullPath(uninstaller), StringComparison.OrdinalIgnoreCase)) File.Copy(self, uninstaller, true);
                WriteLog(options.LogPath, "STAGE uninstaller-copied self=" + self);
                if (!options.NoShortcuts)
                {
                    WriteLog(options.LogPath, "STAGE create-shortcuts desktop=" + options.DesktopShortcut.ToString() + " programs=" + Environment.GetFolderPath(Environment.SpecialFolder.Programs));
                    CreateShortcuts(target, options.DesktopShortcut);
                    WriteLog(options.LogPath, "STAGE shortcuts-ready");
                }
                if (!options.NoRegistry)
                {
                    WriteLog(options.LogPath, "STAGE register-uninstall hash=" + hash);
                    RegisterUninstall(target, hash);
                    WriteLog(options.LogPath, "STAGE registry-ready");
                }
                if (progress != null) progress(100, "Installation complete");
                return new InstallSummary { InstallDir = target, PayloadSha256 = hash, Files = files, Bytes = bytes };
            }
        }

        private static void SetShortcutValue(object shortcut, string name, string value)
        {
            shortcut.GetType().InvokeMember(name, BindingFlags.SetProperty, null, shortcut, new object[] { value });
        }

        private static void CreateShortcuts(string target, bool desktop)
        {
            string launcher = Path.Combine(target, "Frostline.exe");
            string startMenu = Path.Combine(Environment.GetFolderPath(Environment.SpecialFolder.Programs), "Maa2 Frostline.lnk");
            WriteShortcut(startMenu, launcher, target);
            if (desktop)
            {
                string desktopDir = Environment.GetFolderPath(Environment.SpecialFolder.DesktopDirectory);
                WriteShortcut(Path.Combine(desktopDir, "Maa2 Frostline.lnk"), launcher, target);
            }
        }

        private static void WriteShortcut(string link, string launcher, string target)
        {
            Type shellType = Type.GetTypeFromProgID("WScript.Shell");
            if (shellType == null) throw new InvalidOperationException("Windows Script Host shortcut API is unavailable.");
            object shell = Activator.CreateInstance(shellType);
            object shortcut = shellType.InvokeMember("CreateShortcut", BindingFlags.InvokeMethod, null, shell, new object[] { link });
            SetShortcutValue(shortcut, "TargetPath", launcher);
            SetShortcutValue(shortcut, "WorkingDirectory", target);
            SetShortcutValue(shortcut, "IconLocation", Path.Combine(target, "assets", "app_icon.ico") + ",0");
            SetShortcutValue(shortcut, "Description", "Frostline - local Arknights progress viewer");
            shortcut.GetType().InvokeMember("Save", BindingFlags.InvokeMethod, null, shortcut, null);
        }

        private static void RegisterUninstall(string target, string hash)
        {
            using (RegistryKey key = Registry.CurrentUser.CreateSubKey(UninstallKey))
            {
                if (key == null) throw new InvalidOperationException("Cannot create the per-user uninstall registration.");
                string uninstaller = Path.Combine(target, "Uninstall.exe");
                key.SetValue("DisplayName", Product + " " + Version);
                key.SetValue("DisplayVersion", Version);
                key.SetValue("Publisher", "Maa2 contributors");
                key.SetValue("DisplayIcon", Path.Combine(target, "assets", "app_icon.ico"));
                key.SetValue("InstallLocation", target);
                key.SetValue("UninstallString", "\"" + uninstaller + "\"");
                key.SetValue("QuietUninstallString", "\"" + uninstaller + "\" --silent");
                key.SetValue("NoModify", 1, RegistryValueKind.DWord);
                key.SetValue("NoRepair", 1, RegistryValueKind.DWord);
                key.SetValue("EstimatedSize", 100000, RegistryValueKind.DWord);
                key.SetValue("PayloadSha256", hash);
            }
        }

        internal static void WriteLog(string path, string text)
        {
            if (String.IsNullOrWhiteSpace(path)) return;
            try
            {
                string parent = Path.GetDirectoryName(Path.GetFullPath(path));
                if (!String.IsNullOrEmpty(parent)) CreateDirectoryNative(parent);
                File.AppendAllText(path, DateTime.Now.ToString("yyyy-MM-dd HH:mm:ss") + " " + text + Environment.NewLine, new UTF8Encoding(false));
            }
            catch { }
        }

        internal static int Uninstall(string[] args)
        {
            bool silent = Array.IndexOf(args, "--silent") >= 0;
            string dir = AppDomain.CurrentDomain.BaseDirectory.TrimEnd(Path.DirectorySeparatorChar);
            if (!silent)
            {
                DialogResult answer = MessageBox.Show(
                    "Remove Maa2 Frostline from:\n" + dir + "\n\nYour local settings and game data outside this folder are not deleted.",
                    "Uninstall Maa2 Frostline", MessageBoxButtons.YesNo, MessageBoxIcon.Question);
                if (answer != DialogResult.Yes) return 0;
            }
            try
            {
                Registry.CurrentUser.DeleteSubKeyTree(UninstallKey, false);
                string startMenu = Path.Combine(Environment.GetFolderPath(Environment.SpecialFolder.Programs), "Maa2 Frostline.lnk");
                string desktop = Path.Combine(Environment.GetFolderPath(Environment.SpecialFolder.DesktopDirectory), "Maa2 Frostline.lnk");
                if (File.Exists(startMenu)) File.Delete(startMenu);
                if (File.Exists(desktop)) File.Delete(desktop);
                var info = new ProcessStartInfo("cmd.exe", "/d /c ping 127.0.0.1 -n 3 >nul & rmdir /s /q \"" + dir + "\"");
                info.UseShellExecute = false;
                info.CreateNoWindow = true;
                info.WindowStyle = ProcessWindowStyle.Hidden;
                info.WorkingDirectory = Path.GetTempPath();
                Process.Start(info);
                return 0;
            }
            catch (Exception error)
            {
                if (!silent) MessageBox.Show("Uninstall could not be scheduled: " + error.Message, "Uninstall Maa2 Frostline", MessageBoxButtons.OK, MessageBoxIcon.Error);
                return 1;
            }
        }
    }

    internal sealed class InstallerForm : Form
    {
        private readonly TextBox pathBox = new TextBox();
        private readonly CheckBox launchBox = new CheckBox();
        private readonly CheckBox desktopBox = new CheckBox();
        private readonly CheckBox portableBox = new CheckBox();
        private readonly Button installButton = new Button();
        private readonly Button cancelButton = new Button();
        private readonly Button browseButton = new Button();
        private readonly Label status = new Label();
        private readonly Color accent = Color.FromArgb(36, 126, 170);

        public InstallerForm()
        {
            Text = "Maa2 Frostline " + InstallerCore.Version + " Setup";
            ClientSize = new Size(660, 470);
            FormBorderStyle = FormBorderStyle.FixedDialog;
            MaximizeBox = false;
            MinimizeBox = false;
            StartPosition = FormStartPosition.CenterScreen;
            Font = new Font("Segoe UI", 10f);
            BackColor = Color.FromArgb(246, 249, 252);
            Icon = Icon.ExtractAssociatedIcon(Application.ExecutablePath);

            var title = new Label { Text = "Frostline", Font = new Font("Segoe UI", 24f, FontStyle.Bold), ForeColor = Color.FromArgb(18, 45, 68), AutoSize = true, Location = new Point(28, 22) };
            var version = new Label { Text = "Arknights local progress viewer  |  " + InstallerCore.Version, ForeColor = accent, AutoSize = true, Location = new Point(33, 74) };
            var intro = new Label { Text = "Installs a self-contained Frostline viewer into a folder you choose.\r\nNo administrator rights, game, emulator, or network download are required.", AutoSize = true, Location = new Point(33, 111) };
            InstallOptions startup = InstallOptions.Parse(new string[0]);
            var licenseTitle = new Label { Text = "Open source / third-party notice", Font = new Font("Segoe UI", 10f, FontStyle.Bold), AutoSize = true, Location = new Point(33, 166) };
            var licenseBody = new Label
            {
                Text = "Maa2 project code and original assets: AGPL-3.0-only. Python and imgui-bundle\r\nretain their own licenses included in LICENSES/. This community tool ships no\r\nofficial game artwork or game stage data. It is not affiliated with or endorsed by\r\nHypergryph, Yostar, MaaFramework, DeepSeek, or any game wiki.",
                AutoSize = true, Location = new Point(33, 193), ForeColor = Color.FromArgb(55, 70, 84)
            };
            var pathLabel = new Label { Text = "Install folder", AutoSize = true, Location = new Point(33, 282) };
            pathBox.Location = new Point(33, 305);
            pathBox.Width = 485;
            pathBox.Text = startup.InstallDir;
            browseButton.Text = "Browse...";
            browseButton.Location = new Point(528, 303);
            browseButton.Size = new Size(98, 29);
            browseButton.Click += BrowseClicked;
            launchBox.Text = "Launch Frostline when setup finishes";
            launchBox.Checked = true;
            launchBox.AutoSize = true;
            launchBox.Location = new Point(33, 343);
            desktopBox.Text = "Also create a desktop shortcut";
            desktopBox.AutoSize = true;
            desktopBox.Location = new Point(33, 365);
            portableBox.Text = "Portable install: skip Start Menu shortcut and uninstall registration";
            portableBox.AutoSize = true;
            portableBox.Location = new Point(33, 385);
            portableBox.CheckedChanged += delegate { desktopBox.Enabled = !portableBox.Checked && installButton.Enabled; };
            portableBox.Checked = startup.PreferPortable;
            desktopBox.Enabled = !portableBox.Checked;
            status.Text = startup.PreferPortable ? "Default profile folder is not writable; using portable install beside setup." : "Ready to install.";
            status.AutoSize = false;
            status.Location = new Point(33, 407);
            status.Size = new Size(590, 20);
            status.ForeColor = Color.FromArgb(55, 70, 84);
            installButton.Text = "Install";
            installButton.BackColor = accent;
            installButton.ForeColor = Color.White;
            installButton.FlatStyle = FlatStyle.Flat;
            installButton.Location = new Point(446, 430);
            installButton.Size = new Size(86, 32);
            installButton.Click += InstallClicked;
            cancelButton.Text = "Cancel";
            cancelButton.Location = new Point(540, 430);
            cancelButton.Size = new Size(86, 32);
            cancelButton.Click += delegate { Close(); };

            Controls.AddRange(new Control[] { title, version, intro, licenseTitle, licenseBody, pathLabel, pathBox, browseButton, launchBox, desktopBox, portableBox, status, installButton, cancelButton });
            AcceptButton = installButton;
            CancelButton = cancelButton;
        }

        private void BrowseClicked(object sender, EventArgs e)
        {
            using (var dialog = new FolderBrowserDialog())
            {
                dialog.Description = "Choose an empty or new folder for Maa2 Frostline";
                dialog.SelectedPath = pathBox.Text;
                if (dialog.ShowDialog(this) == DialogResult.OK) pathBox.Text = dialog.SelectedPath;
            }
        }

        private void InstallClicked(object sender, EventArgs e)
        {
            string target;
            try { target = InstallerCore.SafeTarget(pathBox.Text); }
            catch (Exception error) { MessageBox.Show(this, error.Message, "Invalid install folder", MessageBoxButtons.OK, MessageBoxIcon.Warning); return; }
            if (Directory.Exists(target) && Directory.EnumerateFileSystemEntries(target).GetEnumerator().MoveNext())
            {
                if (MessageBox.Show(this, "The folder already has files:\n" + target + "\n\nContinue and replace files with the same names?", "Confirm install folder", MessageBoxButtons.YesNo, MessageBoxIcon.Question) != DialogResult.Yes) return;
            }
            SetBusy(true);
            var options = new InstallOptions { InstallDir = target, DesktopShortcut = desktopBox.Checked, NoLaunch = !launchBox.Checked, NoShortcuts = portableBox.Checked, NoRegistry = portableBox.Checked, LogPath = InstallOptions.Parse(new string[0]).LogPath };
            try
            {
                InstallSummary summary = InstallerCore.Install(options, delegate(int percent, string message) { status.Text = percent + "%  " + message; status.Refresh(); });
                status.Text = "Installed " + summary.Files + " files.";
                string messageText = "Maa2 Frostline " + InstallerCore.Version + " was installed successfully.\n\n" + summary.InstallDir + "\n\n" + (portableBox.Checked ? "Portable install: no Start Menu shortcut or uninstall registration was created. Start Frostline.exe from the install folder." : "Start it from the Start Menu shortcut or Frostline.exe.");
                if (!options.NoLaunch)
                {
                    Process.Start(new ProcessStartInfo(Path.Combine(summary.InstallDir, "Frostline.exe")) { WorkingDirectory = summary.InstallDir, UseShellExecute = true });
                    messageText += "\nFrostline is starting now. First launch uses the original Nightfall theme; configure your data folder in the app or with MAA2_HOME.";
                }
                MessageBox.Show(this, messageText, "Maa2 Frostline Setup", MessageBoxButtons.OK, MessageBoxIcon.Information);
                DialogResult = DialogResult.OK;
                Close();
            }
            catch (Exception error)
            {
                status.Text = "Installation failed.";
                MessageBox.Show(this, "Installation failed:\n" + error.Message + "\n\nDiagnostic log:\n" + options.LogPath, "Maa2 Frostline Setup", MessageBoxButtons.OK, MessageBoxIcon.Error);
                SetBusy(false);
            }
        }

        private void SetBusy(bool busy)
        {
            pathBox.Enabled = !busy;
            launchBox.Enabled = !busy;
            desktopBox.Enabled = !busy && !portableBox.Checked;
            portableBox.Enabled = !busy;
            browseButton.Enabled = !busy;
            installButton.Enabled = !busy;
            cancelButton.Enabled = !busy;
            Cursor = busy ? Cursors.WaitCursor : Cursors.Default;
            Refresh();
        }
    }

    internal static class SetupProgram
    {
        [STAThread]
        private static int Main(string[] args)
        {
            Application.EnableVisualStyles();
            Application.SetCompatibleTextRenderingDefault(false);
            string selfName = Path.GetFileName(Assembly.GetExecutingAssembly().Location);
            if (String.Equals(selfName, "Uninstall.exe", StringComparison.OrdinalIgnoreCase) || Array.IndexOf(args, "--uninstall") >= 0) return InstallerCore.Uninstall(args);
            InstallOptions options = InstallOptions.Parse(args);
            if (!options.Silent)
            {
                Application.Run(new InstallerForm());
                return 0;
            }
            try
            {
                InstallerCore.WriteLog(options.LogPath, "Silent install started for " + options.InstallDir);
                InstallSummary summary = InstallerCore.Install(options, null);
                InstallerCore.WriteLog(options.LogPath, "OK files=" + summary.Files + " bytes=" + summary.Bytes + " payloadSha256=" + summary.PayloadSha256);
                return 0;
            }
            catch (Exception error)
            {
                InstallerCore.WriteLog(options.LogPath, "ERROR " + error.ToString());
                return 1;
            }
        }
    }
}
