# Open a COPY of a workbook in a separate, invisible Excel, compute it, and write DIR\calc.xlsx a PNG per chart
# and cf.tsv, the colours conditional formatting gives each cell (sheet, row, column, fill, font colour, bold).
# Called by preview_hub.py from WSL. Macros are off, links are not updated, nothing is asked, the source file is not touched.
param([string]$In, [string]$Dir)
$ErrorActionPreference = 'Stop'
$x = New-Object -ComObject Excel.Application
try {
  $x.Visible = $false; $x.DisplayAlerts = $false; $x.AutomationSecurity = 3; $x.EnableEvents = $false
  $b = $x.Workbooks.Open($In, 0, $true, [Type]::Missing, 'no-password')
  $x.CalculateFull()
  $n = 0; $cf = @()
  $hex = { param($v) $i = [int]$v; '{0:X2}{1:X2}{2:X2}' -f ($i -band 255), (($i -shr 8) -band 255), (($i -shr 16) -band 255) }
  foreach ($s in $b.Worksheets) {
    $n++
    if ($s.Visible -ne -1) { continue }
    try { $cells = $s.Cells.SpecialCells(-4172) } catch { $cells = $null }  # cells with conditional formatting
    if ($cells) {
      $left = 3000
      foreach ($c in $cells.Cells) {
        if ($left-- -le 0) { $cf += "$n`tmore"; break }
        $d = $c.DisplayFormat
        $fill = if ($d.Interior.ColorIndex -eq -4142) { '' } else { & $hex $d.Interior.Color }
        $cf += "$n`t$($c.Row)`t$($c.Column)`t$fill`t$(& $hex $d.Font.Color)`t$([int][bool]$d.Font.Bold)"
      }
    }
    $k = 0
    foreach ($c in $s.ChartObjects()) {
      $k++
      try { $s.Activate(); $c.Activate(); [void]$c.Chart.Export("$Dir\chart-$n-$k.png", 'PNG') } catch { }
    }
  }
  [IO.File]::WriteAllLines("$Dir\cf.tsv", [string[]]$cf)
  $b.SaveAs("$Dir\calc.xlsx", 51)
  $b.Close($false)
} finally {
  $x.Quit()
  [void][Runtime.InteropServices.Marshal]::ReleaseComObject($x)
}
