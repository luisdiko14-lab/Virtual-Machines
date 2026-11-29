using System.IO;
using System.IO.Compression;
using System.Net.Http;
using System.Text;
namespace VirtualMachines.Services;
public sealed class AndroidSdkService
{
    public const string AvdName = "VM_Pixel8Pro_API34";
    public static string SdkRoot => Path.Combine(Environment.GetFolderPath(Environment.SpecialFolder.LocalApplicationData), "VirtualMachines", "AndroidSdk");
    private static readonly HttpClient Http = new() { Timeout = TimeSpan.FromMinutes(20) };
    private const string CommandLineToolsUrl = "https://dl.google.com/android/repository/commandlinetools-win-13114758_latest.zip";
    private const string JdkUrl = "https://api.adoptium.net/v3/binary/latest/17/ga/windows/x64/jdk/hotspot/normal/eclipse";
    public static string JavaHome { get; private set; } = DetectJavaHome();
    private static string DetectJavaHome()
    {
        var configured = Environment.GetEnvironmentVariable("JAVA_HOME");
        if (!string.IsNullOrWhiteSpace(configured) && File.Exists(Path.Combine(configured, "bin", "java.exe"))) return configured;
        var studioJbr = Path.Combine(Environment.GetFolderPath(Environment.SpecialFolder.ProgramFiles), "Android", "Android Studio", "jbr");
        return File.Exists(Path.Combine(studioJbr, "bin", "java.exe")) ? studioJbr : string.Empty;
    }
    public event Action<string>? Progress;
    private void Report(string message) => Progress?.Invoke(message);
    public bool IsInstalled => File.Exists(SdkManager) && File.Exists(EmulatorExe);
    public string SdkManager => Path.Combine(SdkRoot, "cmdline-tools", "latest", "bin", "sdkmanager.bat");
    public string AvdManager => Path.Combine(SdkRoot, "cmdline-tools", "latest", "bin", "avdmanager.bat");
    public string EmulatorExe => Path.Combine(SdkRoot, "emulator", "emulator.exe");
    public string AdbExe => Path.Combine(SdkRoot, "platform-tools", "adb.exe");
    public string AvdPath => Path.Combine(Environment.GetFolderPath(Environment.SpecialFolder.UserProfile), ".android", "avd", AvdName + ".avd");
    public bool IsAvdCreated => File.Exists(Path.Combine(Environment.GetFolderPath(Environment.SpecialFolder.UserProfile), ".android", "avd", AvdName + ".ini"));
    public async Task InstallAsync(CancellationToken cancellationToken = default)
    {
        Directory.CreateDirectory(SdkRoot);
        if (!File.Exists(SdkManager))
        {
            Report("Downloading official Android command-line tools…");
            var archive = Path.Combine(Path.GetTempPath(), "vm-android-commandlinetools.zip");
            await using (var source = await Http.GetStreamAsync(CommandLineToolsUrl, cancellationToken))
            await using (var target = File.Create(archive))
                await source.CopyToAsync(target, cancellationToken);
            Report("Extracting Android SDK tools…");
            var extract = Path.Combine(Path.GetTempPath(), "vm-android-tools-" + Guid.NewGuid().ToString("N"));
            Directory.CreateDirectory(extract);
            ZipFile.ExtractToDirectory(archive, extract, true);
            var extractedTools = Path.Combine(extract, "cmdline-tools");
            var destination = Path.Combine(SdkRoot, "cmdline-tools", "latest");
            Directory.CreateDirectory(Path.GetDirectoryName(destination)!);
            if (Directory.Exists(destination)) Directory.Delete(destination, true);
            Directory.Move(extractedTools, destination);
            Directory.Delete(extract, true);
            File.Delete(archive);
        }
        await EnsureJavaAsync(cancellationToken);
        Report("Accepting Android SDK licenses…");
        var licenses = await ProcessRunner.RunAsync(SdkManager, $"--sdk_root=\"{SdkRoot}\" --licenses", standardInput: string.Concat(Enumerable.Repeat("y\n", 100)), cancellationToken: cancellationToken);
        if (!licenses.Success && !licenses.Output.Contains("All SDK package licenses accepted", StringComparison.OrdinalIgnoreCase))
            throw new InvalidOperationException("Could not accept Android SDK licenses. " + licenses.Error + licenses.Output);
        Report("Installing Android Emulator, ADB and Android 14 Google APIs image (this is a large download)…");
        var install = await ProcessRunner.RunAsync(SdkManager, $"--sdk_root=\"{SdkRoot}\" --install \"platform-tools\" \"emulator\" \"platforms;android-34\" \"system-images;android-34;google_apis;x86_64\"", standardInput: string.Concat(Enumerable.Repeat("y\n", 100)), cancellationToken: cancellationToken);
        if (!install.Success) throw new InvalidOperationException("Android SDK installation failed. " + install.Error + install.Output);
        Report("Android SDK installation completed.");
    }
    private async Task EnsureJavaAsync(CancellationToken cancellationToken)
    {
        if (!string.IsNullOrWhiteSpace(JavaHome) && File.Exists(Path.Combine(JavaHome, "bin", "java.exe"))) return;
        Report("Downloading a compatible Java 17 runtime for Android SDK tools…");
        var archive = Path.Combine(Path.GetTempPath(), "vm-temurin-jdk17.zip");
        await using (var source = await Http.GetStreamAsync(JdkUrl, cancellationToken))
        await using (var target = File.Create(archive))
            await source.CopyToAsync(target, cancellationToken);
        var extract = Path.Combine(Path.GetTempPath(), "vm-jdk-" + Guid.NewGuid().ToString("N"));
        Directory.CreateDirectory(extract);
        ZipFile.ExtractToDirectory(archive, extract, true);
        var javaExe = Directory.GetFiles(extract, "java.exe", SearchOption.AllDirectories)
            .FirstOrDefault(file => string.Equals(Path.GetFileName(Path.GetDirectoryName(file)), "bin", StringComparison.OrdinalIgnoreCase));
        if (javaExe is null) throw new InvalidOperationException("The Java 17 download did not contain bin/java.exe.");
        var javaHome = Directory.GetParent(Path.GetDirectoryName(javaExe)!)!.FullName;
        var destination = Path.Combine(Path.GetDirectoryName(SdkRoot)!, "Java17");
        if (Directory.Exists(destination)) Directory.Delete(destination, true);
        Directory.Move(javaHome, destination);
        Directory.Delete(extract, true);
        File.Delete(archive);
        JavaHome = destination;
        Report("Java 17 runtime installed.");
    }
    public async Task CreateAvdAsync(CancellationToken cancellationToken = default)
    {
        if (!File.Exists(AvdManager)) throw new FileNotFoundException("Android SDK tools are not installed.");
        if (!IsAvdCreated)
        {
            Report("Creating Pixel 8 Pro Android 14 virtual device…");
            var package = "system-images;android-34;google_apis;x86_64";
            var result = await ProcessRunner.RunAsync(AvdManager, $"create avd -n {AvdName} -k \"{package}\" -d pixel_8_pro --force", standardInput: "no\n", cancellationToken: cancellationToken);
            if (!result.Success)
            {
                result = await ProcessRunner.RunAsync(AvdManager, $"create avd -n {AvdName} -k \"{package}\" --force", standardInput: "no\n", cancellationToken: cancellationToken);
                if (!result.Success) throw new InvalidOperationException("Could not create Android Virtual Device. " + result.Error + result.Output);
            }
        }
        WriteHardwareProfile();
        Report("Pixel 8 Pro profile configured: Android 14, 6 GB RAM, 4 CPU cores.");
    }
    private void WriteHardwareProfile()
    {
        Directory.CreateDirectory(AvdPath);
        var config = Path.Combine(AvdPath, "config.ini");
        var values = new Dictionary<string, string>(StringComparer.OrdinalIgnoreCase);
        if (File.Exists(config))
            foreach (var line in File.ReadAllLines(config))
            {
                var split = line.Split('=', 2);
                if (split.Length == 2) values[split[0].Trim()] = split[1].Trim();
            }
        var settings = new Dictionary<string, string>
        {
            ["AvdId"] = AvdName, ["avd.ini.displayname"] = "Pixel 8 Pro (Android 14)",
            ["hw.device.name"] = "pixel_8_pro", ["hw.device.manufacturer"] = "Google",
            ["hw.lcd.width"] = "1344", ["hw.lcd.height"] = "2992", ["hw.lcd.density"] = "480",
            ["hw.ramSize"] = "6144", ["hw.cpu.ncore"] = "4", ["vm.heapSize"] = "512",
            ["hw.gpu.enabled"] = "yes", ["hw.gpu.mode"] = "auto",
            ["hw.keyboard"] = "yes", ["hw.sensors.orientation"] = "yes",
            ["hw.sensors.proximity"] = "yes", ["hw.camera.back"] = "virtualscene",
            ["hw.camera.front"] = "emulated", ["disk.dataPartition.size"] = "8G",
            ["fastboot.forceColdBoot"] = "no", ["fastboot.forceFastBoot"] = "yes",
            ["PlayStore.enabled"] = "false"
        };
        foreach (var pair in settings) values[pair.Key] = pair.Value;
        File.WriteAllLines(config, values.Select(p => p.Key + "=" + p.Value), Encoding.UTF8);
        var ini = Path.Combine(Environment.GetFolderPath(Environment.SpecialFolder.UserProfile), ".android", "avd", AvdName + ".ini");
        Directory.CreateDirectory(Path.GetDirectoryName(ini)!);
        if (!File.Exists(ini)) File.WriteAllText(ini, "avd.ini.encoding=UTF-8\npath=" + AvdPath + "\npath.rel=avd/" + AvdName + ".avd\ntarget=android-34\n");
    }
    public Task StartEmulatorAsync(CancellationToken cancellationToken = default)
    {
        cancellationToken.ThrowIfCancellationRequested();
        if (!File.Exists(EmulatorExe)) throw new FileNotFoundException("Android Emulator is not installed.");
        var start = new System.Diagnostics.ProcessStartInfo(EmulatorExe, $"-avd {AvdName} -gpu auto -accel auto -no-boot-anim")
        { UseShellExecute = false, WorkingDirectory = Path.GetDirectoryName(EmulatorExe)! };
        start.Environment["ANDROID_HOME"] = SdkRoot;
        start.Environment["ANDROID_SDK_ROOT"] = SdkRoot;
        var launched = System.Diagnostics.Process.Start(start);
        if (launched is null) throw new InvalidOperationException("Windows could not start the Android Emulator.");
        launched.Dispose();
        Report("Android Emulator launched. First boot can take several minutes.");
        return Task.CompletedTask;
    }
    public async Task StopEmulatorAsync(CancellationToken cancellationToken = default)
    {
        if (!File.Exists(AdbExe)) return;
        var devices = await ProcessRunner.RunAsync(AdbExe, "devices", cancellationToken: cancellationToken);
        var serial = devices.Output.Split('\n').FirstOrDefault(x => x.StartsWith("emulator-", StringComparison.Ordinal))?.Split('\t')[0];
        if (serial is not null)
        {
            var result = await ProcessRunner.RunAsync(AdbExe, $"-s {serial} emu kill", cancellationToken: cancellationToken);
            if (!result.Success) throw new InvalidOperationException(result.Error);
        }
        Report("Stop command sent.");
    }
    public async Task<string> GetDeviceStatusAsync(CancellationToken cancellationToken = default)
    {
        if (!File.Exists(AdbExe)) return "SDK not installed";
        var result = await ProcessRunner.RunAsync(AdbExe, "devices -l", cancellationToken: cancellationToken);
        var device = result.Output.Split('\n').FirstOrDefault(x => x.StartsWith("emulator-", StringComparison.Ordinal) && x.Contains("\tdevice"));
        return device is null ? "Not running" : "Connected · " + device.Split('\t')[0];
    }
    public async Task InstallApkAsync(string apkPath, CancellationToken cancellationToken = default)
    {
        var devices = await ProcessRunner.RunAsync(AdbExe, "devices", cancellationToken: cancellationToken);
        var serial = devices.Output.Split('\n').FirstOrDefault(x => x.StartsWith("emulator-", StringComparison.Ordinal) && x.Contains("\tdevice"))?.Split('\t')[0];
        if (serial is null) throw new InvalidOperationException("Start the Android emulator and wait until Android finishes booting before installing an APK.");
        var result = await ProcessRunner.RunAsync(AdbExe, $"-s {serial} install -r \"{apkPath}\"", cancellationToken: cancellationToken);
        if (!result.Success) throw new InvalidOperationException(result.Error + result.Output);
        Report("APK installed successfully.");
    }
}