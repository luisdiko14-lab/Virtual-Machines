using System.IO;
using Microsoft.Win32;
using System.Windows;
using System.Windows.Threading;
using VirtualMachines.Services;
namespace VirtualMachines;
public partial class MainWindow : Window
{
    private readonly AndroidSdkService _android = new();
    private bool _busy;
    public MainWindow()
    {
        InitializeComponent();
        _android.Progress += message => Dispatcher.Invoke(() => Log(message));
        Loaded += async (_, _) => await RefreshStatusAsync();
        Log("Virtual Machines initialized. Android 14 / Pixel 8 Pro profile selected.");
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
    }
    private async Task RefreshStatusAsync()
    {
        SdkStatus.Text = _android.IsInstalled ? "Installed" : "Not installed";
        AvdStatus.Text = _android.IsAvdCreated ? "Created" : "Not created";
        try { DeviceStatus.Text = await _android.GetDeviceStatusAsync(); }
        catch { DeviceStatus.Text = "Unavailable"; }
    }
    private async void InstallButton_Click(object sender, RoutedEventArgs e)
    {
        await RunActionAsync("Installing Android SDK components", async () => await _android.InstallAsync());
    }
    private async void CreateButton_Click(object sender, RoutedEventArgs e)
    {
        await RunActionAsync("Creating Android 14 Pixel 8 Pro", async () =>
        {
            if (!File.Exists(_android.SdkManager)) await _android.InstallAsync();
            await _android.CreateAvdAsync();
        });
    }
    private async void StartButton_Click(object sender, RoutedEventArgs e)
    {
        await RunActionAsync("Starting Android emulator", async () =>
        {
            if (!File.Exists(_android.SdkManager)) await _android.InstallAsync();
            if (!_android.IsAvdCreated) await _android.CreateAvdAsync();
            await _android.StartEmulatorAsync();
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