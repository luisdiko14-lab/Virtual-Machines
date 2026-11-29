using System.IO;
using System.IO.Compression;
using System.Net.Http;
using System.Text;
namespace VirtualMachines.Services;

public sealed record EmulatorConfiguration(
    int AndroidVersion, int RamMb, int CpuCores, int Width, int Height, int Density, string GraphicsMode)
{
    public string AndroidName => AndroidVersion switch
    {
        29 => "Android 10", 30 => "Android 11", 31 => "Android 12",
        33 => "Android 13", 34 => "Android 14", 35 => "Android 15", 36 => "Android 16", _ => $"Android API {AndroidVersion}"
    };
    public string ImagePackage => $"system-images;android-{AndroidVersion};google_apis;x86_64";
    public string AvdName => $"VM_API{AndroidVersion}_{RamMb}_{CpuCores}_{Width}x{Height}";
}

public sealed class AndroidSdkService
{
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
    private static string AvdDirectory(EmulatorConfiguration config) =>
        Path.Combine(Environment.GetFolderPath(Environment.SpecialFolder.UserProfile), ".android", "avd");
    private static string AvdPath(EmulatorConfiguration config) => Path.Combine(AvdDirectory(config), config.AvdName + ".avd");
    public bool IsAvdCreated(EmulatorConfiguration config) => File.Exists(Path.Combine(AvdDirectory(config), config.AvdName + ".ini"));

    public async Task InstallAsync(EmulatorConfiguration config, CancellationToken cancellationToken = default)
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
        var licenses = await ProcessRunner.RunAsync(SdkManager, $"--sdk_root=\"{SdkRoot}\" --licenses",
            standardInput: string.Concat(Enumerable.Repeat("y\n", 100)), cancellationToken: cancellationToken);
        if (!licenses.Success && !licenses.Output.Contains("All SDK package licenses accepted", StringComparison.OrdinalIgnoreCase))
            throw new InvalidOperationException("Could not accept Android SDK licenses. " + licenses.Error + licenses.Output);
        Report($"Installing Android Emulator, ADB and {config.AndroidName} Google APIs image…");
        var install = await ProcessRunner.RunAsync(SdkManager,
            $"--sdk_root=\"{SdkRoot}\" --install \"platform-tools\" \"emulator\" \"platforms;android-{config.AndroidVersion}\" \"{config.ImagePackage}\"",
            standardInput: string.Concat(Enumerable.Repeat("y\n", 100)), cancellationToken: cancellationToken);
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

    public async Task CreateAvdAsync(EmulatorConfiguration config, CancellationToken cancellationToken = default)
    {
        if (!File.Exists(AvdManager)) throw new FileNotFoundException("Android SDK tools are not installed.");
        if (!IsAvdCreated(config))
        {
            Report($"Creating {config.AndroidName} virtual device…");
            var result = await ProcessRunner.RunAsync(AvdManager,
                $"create avd -n {config.AvdName} -k \"{config.ImagePackage}\" -d pixel_2 --force",
                standardInput: "no\n", cancellationToken: cancellationToken);
            if (!result.Success)
            {
                result = await ProcessRunner.RunAsync(AvdManager,
                    $"create avd -n {config.AvdName} -k \"{config.ImagePackage}\" --force",
                    standardInput: "no\n", cancellationToken: cancellationToken);
                if (!result.Success) throw new InvalidOperationException("Could not create Android Virtual Device. " + result.Error + result.Output);
            }
        }
        WriteHardwareProfile(config);
        Report($"{config.AndroidName} device configured: {config.RamMb} MB RAM, {config.CpuCores} CPU cores, {config.Width}×{config.Height}.");
    }

    private void WriteHardwareProfile(EmulatorConfiguration config)
    {
        var avdPath = AvdPath(config);
        Directory.CreateDirectory(avdPath);
        var configFile = Path.Combine(avdPath, "config.ini");
        var values = new Dictionary<string, string>(StringComparer.OrdinalIgnoreCase);
        if (File.Exists(configFile))
            foreach (var line in File.ReadAllLines(configFile))
            {
                var split = line.Split('=', 2);
                if (split.Length == 2) values[split[0].Trim()] = split[1].Trim();
            }
        var settings = new Dictionary<string, string>
        {
            ["AvdId"] = config.AvdName, ["avd.ini.displayname"] = $"{config.AndroidName} Virtual Device",
            ["hw.device.name"] = "pixel_2", ["hw.device.manufacturer"] = "Google",
            ["hw.lcd.width"] = config.Width.ToString(), ["hw.lcd.height"] = config.Height.ToString(), ["hw.lcd.density"] = config.Density.ToString(),
            ["hw.ramSize"] = config.RamMb.ToString(), ["hw.cpu.ncore"] = config.CpuCores.ToString(), ["vm.heapSize"] = "512",
            ["hw.gpu.enabled"] = "yes", ["hw.gpu.mode"] = config.GraphicsMode,
            ["hw.keyboard"] = "yes", ["hw.sensors.orientation"] = "yes",
            ["hw.sensors.proximity"] = "yes", ["hw.camera.back"] = "virtualscene",
            ["hw.camera.front"] = "emulated", ["disk.dataPartition.size"] = "8G",
            ["fastboot.forceColdBoot"] = "no", ["fastboot.forceFastBoot"] = "yes",
            ["PlayStore.enabled"] = "false"
        };
        foreach (var pair in settings) values[pair.Key] = pair.Value;
        File.WriteAllLines(configFile, values.Select(p => p.Key + "=" + p.Value), Encoding.UTF8);
        var ini = Path.Combine(AvdDirectory(config), config.AvdName + ".ini");
        Directory.CreateDirectory(Path.GetDirectoryName(ini)!);
        File.WriteAllText(ini, "avd.ini.encoding=UTF-8\npath=" + avdPath + "\npath.rel=avd/" + config.AvdName + ".avd\ntarget=android-" + config.AndroidVersion + "\n");
    }

    public Task StartEmulatorAsync(EmulatorConfiguration config, CancellationToken cancellationToken = default)
    {
        cancellationToken.ThrowIfCancellationRequested();
        if (!File.Exists(EmulatorExe)) throw new FileNotFoundException("Android Emulator is not installed.");
        var start = new System.Diagnostics.ProcessStartInfo(EmulatorExe,
            $"-avd {config.AvdName} -gpu {config.GraphicsMode} -accel auto -no-boot-anim")
        { UseShellExecute = false, WorkingDirectory = Path.GetDirectoryName(EmulatorExe)! };
        start.Environment["ANDROID_HOME"] = SdkRoot;
        start.Environment["ANDROID_SDK_ROOT"] = SdkRoot;
        var launched = System.Diagnostics.Process.Start(start);
        if (launched is null) throw new InvalidOperationException("Windows could not start the Android Emulator.");
        launched.Dispose();
        Report($"{config.AndroidName} emulator launched. First boot can take several minutes.");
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
