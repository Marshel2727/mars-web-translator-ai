using System;
using System.Diagnostics;
using System.IO;
using System.Threading;

namespace MarsNativeHostLauncher
{
    internal static class Program
    {
        private static void PumpStream(Stream source, Stream destination, bool closeDestinationOnExit)
        {
            byte[] buffer = new byte[8192];
            try
            {
                while (true)
                {
                    int bytesRead = source.Read(buffer, 0, buffer.Length);
                    if (bytesRead <= 0)
                    {
                        break;
                    }
                    destination.Write(buffer, 0, bytesRead);
                    destination.Flush();
                }
            }
            catch
            {
                // Pipe closed on exit; ignore cleanly.
            }
            finally
            {
                if (closeDestinationOnExit)
                {
                    try
                    {
                        destination.Close();
                    }
                    catch
                    {
                        // Ignore close errors.
                    }
                }
            }
        }

        private static int Main(string[] args)
        {
            string exeDir = AppDomain.CurrentDomain.BaseDirectory;
            string pythonExe = Path.GetFullPath(
                Path.Combine(exeDir, "..", "server", "venv", "Scripts", "python.exe")
            );
            string hostScript = Path.Combine(exeDir, "native_host.py");

            if (!File.Exists(pythonExe) || !File.Exists(hostScript))
            {
                return 1;
            }

            ProcessStartInfo startInfo = new ProcessStartInfo
            {
                FileName = pythonExe,
                Arguments = "-u \"" + hostScript + "\"",
                WorkingDirectory = exeDir,
                UseShellExecute = false,
                CreateNoWindow = true,
                WindowStyle = ProcessWindowStyle.Hidden,
                RedirectStandardInput = true,
                RedirectStandardOutput = true,
                RedirectStandardError = true,
            };
            startInfo.EnvironmentVariables["PYTHONUTF8"] = "1";

            using (Process proc = new Process { StartInfo = startInfo })
            {
                if (!proc.Start())
                {
                    return 1;
                }

                Stream parentIn = Console.OpenStandardInput();
                Stream parentOut = Console.OpenStandardOutput();
                Stream childIn = proc.StandardInput.BaseStream;
                Stream childOut = proc.StandardOutput.BaseStream;
                Stream childErr = proc.StandardError.BaseStream;

                Thread stdinThread = new Thread(() => PumpStream(parentIn, childIn, true))
                {
                    IsBackground = true,
                };
                Thread stdoutThread = new Thread(() => PumpStream(childOut, parentOut, false))
                {
                    IsBackground = true,
                };
                Thread stderrThread = new Thread(() => PumpStream(childErr, Stream.Null, false))
                {
                    IsBackground = true,
                };

                stdinThread.Start();
                stdoutThread.Start();
                stderrThread.Start();

                proc.WaitForExit();
                stdoutThread.Join(3000);
                stderrThread.Join(1000);
                return proc.ExitCode;
            }
        }
    }
}
