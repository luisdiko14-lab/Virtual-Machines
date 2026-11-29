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
        var start = new ProcessStartInfo(executable, arguments)
        {
            UseShellExecute = false, CreateNoWindow = true, RedirectStandardOutput = true,
            RedirectStandardError = true, RedirectStandardInput = standardInput is not null,
            WorkingDirectory = workingDirectory ?? Environment.CurrentDirectory
        };
        start.Environment["ANDROID_HOME"] = AndroidSdkService.SdkRoot;
        start.Environment["ANDROID_SDK_ROOT"] = AndroidSdkService.SdkRoot;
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