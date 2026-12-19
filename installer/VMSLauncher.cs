using System;
using System.Diagnostics;
using System.IO;
using System.Net.Sockets;
using System.Threading;
using System.Windows.Forms;

namespace VMSLauncher
{
    static class Program
    {
        private const string Host = "127.0.0.1";
        private const int Port = 8000;
        private const string Url = "http://127.0.0.1:8000/";
        private const string PreferredPython = @"C:\Users\accounts4\AppData\Roaming\uv\python\cpython-3.12-windows-x86_64-none\python.exe";

        [STAThread]
        static void Main()
        {
            string appDir = AppDomain.CurrentDomain.BaseDirectory;
            if (!File.Exists(Path.Combine(appDir, "app.py")))
            {
                appDir = @"D:\Backup\VMS";
            }

            if (!IsPortOpen(Host, Port))
            {
                string pythonExe = File.Exists(PreferredPython) ? PreferredPython : "python";
                try
                {
                    var psi = new ProcessStartInfo
                    {
                        FileName = pythonExe,
                        Arguments = "-m uvicorn app:app --host 127.0.0.1 --port 8000 --reload",
                        WorkingDirectory = appDir,
                        CreateNoWindow = true,
                        UseShellExecute = false,
                        WindowStyle = ProcessWindowStyle.Hidden
                    };
                    Process.Start(psi);

                    for (int i = 0; i < 40; i++)
                    {
                        Thread.Sleep(250);
                        if (IsPortOpen(Host, Port)) break;
                    }
                }
                catch (Exception ex)
                {
                    MessageBox.Show(
                        "Failed to start VMS server:\n" + ex.Message,
                        "VENDOR MANAGEMENT SYSTEM (VMS)",
                        MessageBoxButtons.OK,
                        MessageBoxIcon.Error
                    );
                    return;
                }
            }

            try
            {
                Process.Start(new ProcessStartInfo(Url) { UseShellExecute = true });
            }
            catch (Exception ex)
            {
                MessageBox.Show(
                    "Server is running at " + Url + "\nCould not open browser: " + ex.Message,
                    "VENDOR MANAGEMENT SYSTEM (VMS)",
                    MessageBoxButtons.OK,
                    MessageBoxIcon.Information
                );
            }
        }

        private static bool IsPortOpen(string host, int port)
        {
            try
            {
                using (var client = new TcpClient())
                {
                    var result = client.BeginConnect(host, port, null, null);
                    bool success = result.AsyncWaitHandle.WaitOne(TimeSpan.FromMilliseconds(250));
                    if (!success) return false;
                    client.EndConnect(result);
                    return true;
                }
            }
            catch
            {
                return false;
            }
        }
    }
}
