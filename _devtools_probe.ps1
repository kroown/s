Add-Type -AssemblyName System.Windows.Forms, System.Drawing

Add-Type @"
using System;
using System.Runtime.InteropServices;
public class W {
  [DllImport("user32.dll")] public static extern bool SetForegroundWindow(IntPtr h);
  [DllImport("user32.dll")] public static extern bool ShowWindow(IntPtr h, int c);
  [DllImport("user32.dll")] public static extern bool GetWindowRect(IntPtr h, out RECT r);
  [DllImport("user32.dll")] public static extern bool IsWindowVisible(IntPtr h);
  public struct RECT { public int L, T, R, B; }
}
"@

$exe = "$env:LOCALAPPDATA\Exodus\app-26.11.20\Exodus.exe"
Get-Process Exodus -ErrorAction SilentlyContinue | Stop-Process -Force
Start-Sleep -Seconds 3
Start-Process -FilePath $exe -WorkingDirectory (Split-Path $exe) | Out-Null
Start-Sleep -Seconds 12

$p = Get-Process Exodus | Where-Object { $_.MainWindowTitle } | Select-Object -First 1
"window: '$($p.MainWindowTitle)'  hwnd=$($p.MainWindowHandle)"
$h = $p.MainWindowHandle
[void][W]::ShowWindow($h, 3)
[void][W]::SetForegroundWindow($h)
Start-Sleep -Seconds 2

function Shot($path) {
  $r = New-Object W+RECT
  [void][W]::GetWindowRect($h, [ref]$r)
  $w = $r.R - $r.L; $ht = $r.B - $r.T
  $bmp = New-Object System.Drawing.Bitmap $w, $ht
  $g = [System.Drawing.Graphics]::FromImage($bmp)
  $g.CopyFromScreen($r.L, $r.T, 0, 0, $bmp.Size)
  $bmp.Save($path, [System.Drawing.Imaging.ImageFormat]::Png)
  $g.Dispose(); $bmp.Dispose()
  "saved $path  ($w x $ht)"
}

Shot "$PSScriptRoot\shots\devtools-before.png"

[System.Windows.Forms.SendKeys]::SendWait("^+{I}")
Start-Sleep -Seconds 4
Shot "$PSScriptRoot\shots\devtools-after.png"

"windows now:"
Get-Process | Where-Object { $_.MainWindowTitle } | Where-Object { $_.MainWindowTitle -match 'DevTools|Exodus' } | ForEach-Object { "  $($_.ProcessName): $($_.MainWindowTitle)" }
