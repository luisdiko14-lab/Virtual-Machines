param([int]$Width=1280,[int]$Height=720)
$source=@'
using System;
using System.Runtime.InteropServices;
public class VmDisplaySettings {
 [StructLayout(LayoutKind.Sequential, CharSet=CharSet.Ansi)]
 public struct DEVMODE {
  [MarshalAs(UnmanagedType.ByValTStr, SizeConst=32)] public string dmDeviceName;
  public short dmSpecVersion, dmDriverVersion, dmSize, dmDriverExtra;
  public int dmFields, dmPositionX, dmPositionY, dmDisplayOrientation, dmDisplayFixedOutput;
  public short dmColor, dmDuplex, dmYResolution, dmTTOption, dmCollate;
  [MarshalAs(UnmanagedType.ByValTStr, SizeConst=32)] public string dmFormName;
  public short dmLogPixels;
  public int dmBitsPerPel, dmPelsWidth, dmPelsHeight, dmDisplayFlags, dmDisplayFrequency, dmICMMethod, dmICMIntent, dmMediaType, dmDitherType, dmReserved1, dmReserved2, dmPanningWidth, dmPanningHeight;
 }
 [DllImport("user32.dll", CharSet=CharSet.Ansi)] public static extern int EnumDisplaySettings(string device, int mode, ref DEVMODE settings);
 [DllImport("user32.dll", CharSet=CharSet.Ansi)] public static extern int ChangeDisplaySettings(ref DEVMODE settings, int flags);
 public static int Set(int width, int height) {
  DEVMODE d = new DEVMODE(); d.dmSize = (short)Marshal.SizeOf(d);
  if (!EnumDisplaySettings(null, -1, ref d)) return -1;
  d.dmPelsWidth=width; d.dmPelsHeight=height; d.dmFields=0x80000|0x100000;
  return ChangeDisplaySettings(ref d, 1);
 }
}
'@
Add-Type -TypeDefinition $source
$result=[VmDisplaySettings]::Set($Width,$Height)
Write-Output "Display resolution request result: $result"
if($result -ne 0){exit 1}
