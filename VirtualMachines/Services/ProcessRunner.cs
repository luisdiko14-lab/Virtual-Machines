using System.IO;
using System.Diagnostics;
using System.Text;
namespace VirtualMachines.Services;
public sealed record ProcessResult(int ExitCode, string Output, string Error)
{
    public bool Success => ExitCode == 0;
}
public static class ProcessRunner
{
    public static async Task<ProcessResult> RunAsync(string executable, string arguments, string? workingDirectory = null, string? standardInput = null, CancellationToken cancellationToken = default)
    {
        var isBatch = executable.EndsWith(".bat", StringComparison.OrdinalIgnoreCase) || executable.EndsWith(".cmd", StringComparison.OrdinalIgnoreCase);
        var start = isBatch
            ? new ProcessStartInfo(Environment.GetEnvironmentVariable("ComSpec") ?? "cmd.exe", $"/d /s /c \"\"{executable}\" {arguments}\"")
            : new ProcessStartInfo(executable, arguments);
        start.UseShellExecute = false;
        start.CreateNoWindow = true;
        start.RedirectStandardOutput = true;
        start.RedirectStandardError = true;
        start.RedirectStandardInput = standardInput is not null;
        start.WorkingDirectory = workingDirectory ?? Environment.CurrentDirectory;
        start.Environment["ANDROID_HOME"] = AndroidSdkService.SdkRoot;
        start.Environment["ANDROID_SDK_ROOT"] = AndroidSdkService.SdkRoot;
        if (!string.IsNullOrWhiteSpace(AndroidSdkService.JavaHome))
        {
            start.Environment["JAVA_HOME"] = AndroidSdkService.JavaHome;
            start.Environment["PATH"] = Path.Combine(AndroidSdkService.JavaHome, "bin") + Path.PathSeparator + (start.Environment["PATH"] ?? Environment.GetEnvironmentVariable("PATH"));
        }
        using var process = new Process { StartInfo = start };
        var output = new StringBuilder();
        var error = new StringBuilder();
        process.OutputDataReceived += (_, e) => { if (e.Data is not null) output.AppendLine(e.Data); };
        process.ErrorDataReceived += (_, e) => { if (e.Data is not null) error.AppendLine(e.Data); };
        process.Start();
        process.BeginOutputReadLine();
        process.BeginErrorReadLine();
        if (standardInput is not null)
        {
            await process.StandardInput.WriteAsync(standardInput);
            process.StandardInput.Close();
        }
        await process.WaitForExitAsync(cancellationToken);
        return new ProcessResult(process.ExitCode, output.ToString(), error.ToString());
    }
}