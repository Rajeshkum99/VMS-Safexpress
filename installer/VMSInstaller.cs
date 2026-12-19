using System;
using System.Diagnostics;
using System.IO;
using System.Windows.Forms;

namespace VMSInstaller
{
    static class Program
    {
        [STAThread]
        static void Main(string[] args)
        {
            bool silent = args.Length > 0 && args[0].Equals("--silent", StringComparison.OrdinalIgnoreCase);

            string baseDir = AppDomain.CurrentDomain.BaseDirectory;
            if (!File.Exists(Path.Combine(baseDir, "VMS.exe")))
            {
                baseDir = @"D:\Backup\VMS";
            }

            string targetExe = Path.Combine(baseDir, "VMS.exe");
            string iconPath = Path.Combine(baseDir, "static", "favicon.ico");
            string desktopDir = Environment.GetFolderPath(Environment.SpecialFolder.DesktopDirectory);
            string startMenuDir = Path.Combine(
                Environment.GetFolderPath(Environment.SpecialFolder.Programs),
                "VENDOR MANAGEMENT SYSTEM (VMS)"
            );

            try
            {
                Directory.CreateDirectory(startMenuDir);
                CreateShortcut(
                    Path.Combine(desktopDir, "VENDOR MANAGEMENT SYSTEM (VMS).lnk"),
                    targetExe,
                    baseDir,
                    iconPath,
                    "VMS | AI-Powered Vendor Intelligence"
                );
                CreateShortcut(
                    Path.Combine(startMenuDir, "VENDOR MANAGEMENT SYSTEM (VMS).lnk"),
                    targetExe,
                    baseDir,
                    iconPath,
                    "VMS | AI-Powered Vendor Intelligence"
                );

                if (!silent)
                {
                    var res = MessageBox.Show(
                        "VENDOR MANAGEMENT SYSTEM (VMS) has been installed!\n\n" +
                        "Desktop shortcut created:\n" +
                        Path.Combine(desktopDir, "VENDOR MANAGEMENT SYSTEM (VMS).lnk") + "\n\n" +
                        "Do you want to launch VMS now?",
                        "VMS Installer",
                        MessageBoxButtons.YesNo,
                        MessageBoxIcon.Information
                    );
                    if (res == DialogResult.Yes && File.Exists(targetExe))
                    {
                        Process.Start(new ProcessStartInfo(targetExe) { UseShellExecute = true });
                    }
                }
            }
            catch (Exception ex)
            {
                if (!silent)
                {
                    MessageBox.Show(
                        "Installation error:\n" + ex.Message,
                        "VMS Installer",
                        MessageBoxButtons.OK,
                        MessageBoxIcon.Error
                    );
                }
                Environment.ExitCode = 1;
            }
        }

        private static void CreateShortcut(
            string shortcutPath,
            string targetPath,
            string workingDir,
            string iconLocation,
            string description
        )
        {
            Type shellType = Type.GetTypeFromProgID("WScript.Shell");
            dynamic shell = Activator.CreateInstance(shellType);
            dynamic shortcut = shell.CreateShortcut(shortcutPath);
            shortcut.TargetPath = targetPath;
            shortcut.WorkingDirectory = workingDir;
            if (File.Exists(iconLocation))
            {
                shortcut.IconLocation = iconLocation + ",0";
            }
            shortcut.Description = description;
            shortcut.Save();
        }
    }
}
