using System.IO;
using Microsoft.Win32;
using System.Windows;
using System.Windows.Controls;
using VirtualMachines.Services;
namespace VirtualMachines;
public partial class MainWindow : Window
{
    private readonly AndroidSdkService _android = new();
    private bool _busy;
    private bool _uiReady;
    public MainWindow()
    {
        InitializeComponent();
        _uiReady = true;
        UpdateConfigurationSummary();
        _android.Progress += message => Dispatcher.Invoke(() => Log(message));
        Loaded += async (_, _) => await RefreshStatusAsync();
        Log("Virtual Machines initialized. Configure your Android virtual device to begin.");
    }
    private EmulatorConfiguration ReadConfiguration()
    {
        static string Tag(ComboBox box) => ((ComboBoxItem)box.SelectedItem).Tag?.ToString() ?? "";
        var version = int.Parse(Tag(AndroidVersionBox));
        var resolution = Tag(ResolutionBox).Split('x');
        return new EmulatorConfiguration(
            version,
            int.Parse(Tag(RamBox)),
            int.Parse(Tag(CpuBox)),
            int.Parse(resolution[0]),
            int.Parse(resolution[1]),
            int.Parse(resolution[2]),
            Tag(GraphicsBox));
    }
    private void Configuration_Changed(object sender, SelectionChangedEventArgs e)
    {
        if (_uiReady) UpdateConfigurationSummary();
    }
    private void UpdateConfigurationSummary()
    {
        var config = ReadConfiguration();
        var version = config.AndroidVersion;
        VersionBadge.Text = $"ANDROID {config.AndroidName.ToUpperInvariant()} · API {version}";
        DeviceDescription.Text = $"{config.AndroidName} · Google APIs · x86_64";
        AndroidVersionNumber.Text = config.AndroidName.Replace("Android ", "");
    }
    private void Log(string message)
    {
        LogBox.AppendText($"[{DateTime.Now:HH:mm:ss}] {message}{Environment.NewLine}");
        LogBox.ScrollToEnd();
        ProgressText.Text = message;
    }
    private async Task RunActionAsync(string title, Func<Task> action)
    {
        if (_busy) return;
        _busy = true;
        SetButtons(false);
        ProgressBar.IsIndeterminate = true;
        Log(title);
        try { await action(); Log(title + " — completed."); }
        catch (Exception ex) { Log("ERROR: " + ex.Message); MessageBox.Show(this, ex.Message, "Virtual Machines", MessageBoxButton.OK, MessageBoxImage.Error); }
        finally { ProgressBar.IsIndeterminate = false; ProgressBar.Value = 0; _busy = false; SetButtons(true); await RefreshStatusAsync(); }
    }
    private void SetButtons(bool enabled)
    {
        InstallButton.IsEnabled = enabled; CreateButton.IsEnabled = enabled; StartButton.IsEnabled = enabled;
        StopButton.IsEnabled = enabled; ApkButton.IsEnabled = enabled;
        AndroidVersionBox.IsEnabled = enabled; RamBox.IsEnabled = enabled; CpuBox.IsEnabled = enabled;
        ResolutionBox.IsEnabled = enabled; GraphicsBox.IsEnabled = enabled;
    }
    private async Task RefreshStatusAsync()
    {
        SdkStatus.Text = _android.IsInstalled ? "Installed" : "Not installed";
        AvdStatus.Text = _android.IsAvdCreated(ReadConfiguration()) ? "Created" : "Not created";
        try { DeviceStatus.Text = await _android.GetDeviceStatusAsync(); }
        catch { DeviceStatus.Text = "Unavailable"; }
    }
    private async void InstallButton_Click(object sender, RoutedEventArgs e)
    {
        var config = ReadConfiguration();
        await RunActionAsync($"Installing Android {config.AndroidName} components", async () => await _android.InstallAsync(config));
    }
    private async void CreateButton_Click(object sender, RoutedEventArgs e)
    {
        var config = ReadConfiguration();
        await RunActionAsync($"Creating {config.AndroidName} virtual device", async () =>
        {
            if (!File.Exists(_android.SdkManager)) await _android.InstallAsync(config);
            await _android.CreateAvdAsync(config);
        });
    }
    private async void StartButton_Click(object sender, RoutedEventArgs e)
    {
        var config = ReadConfiguration();
        await RunActionAsync($"Starting {config.AndroidName} emulator", async () =>
        {
            if (!File.Exists(_android.SdkManager)) await _android.InstallAsync(config);
            if (!_android.IsAvdCreated(config)) await _android.CreateAvdAsync(config);
            await _android.StartEmulatorAsync(config);
        });
    }
    private async void StopButton_Click(object sender, RoutedEventArgs e)
    {
        await RunActionAsync("Stopping Android emulator", async () => await _android.StopEmulatorAsync());
    }
    private async void ApkButton_Click(object sender, RoutedEventArgs e)
    {
        var dialog = new OpenFileDialog { Title = "Select Android APK", Filter = "Android packages (*.apk)|*.apk", CheckFileExists = true };
        if (dialog.ShowDialog(this) != true) return;
        await RunActionAsync("Installing APK", async () => await _android.InstallApkAsync(dialog.FileName));
    }
    private async void RefreshButton_Click(object sender, RoutedEventArgs e) => await RefreshStatusAsync();
}