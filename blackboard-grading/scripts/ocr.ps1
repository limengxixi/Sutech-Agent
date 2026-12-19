param([Parameter(Mandatory=$true)][string]$List)
# Windows PowerShell 5.1. No installation and no external services.
$ErrorActionPreference = 'Stop'
Add-Type -AssemblyName System.Runtime.WindowsRuntime
$null = [Windows.Media.Ocr.OcrEngine,Windows.Foundation,ContentType=WindowsRuntime]
$null = [Windows.Graphics.Imaging.BitmapDecoder,Windows.Graphics.Imaging,ContentType=WindowsRuntime]
$null = [Windows.Storage.StorageFile,Windows.Storage,ContentType=WindowsRuntime]
$fn = [System.WindowsRuntimeSystemExtensions].GetMethods() | Where-Object {
    $_.Name -eq 'AsTask' -and $_.IsGenericMethod -and $_.GetParameters().Count -eq 1 -and $_.GetParameters()[0].ParameterType.Name -eq 'IAsyncOperation' + [char]96 + '1'
} | Select-Object -First 1
function Wait-GradeImageOperation($Op, $ResultType) {
    $task = $fn.MakeGenericMethod($ResultType).Invoke($null,@($Op))
    return $task.GetAwaiter().GetResult()
}
$engine = [Windows.Media.Ocr.OcrEngine]::TryCreateFromUserProfileLanguages()
if (-not $engine) {throw 'No installed OCR language'}
$jobs = Get-Content -Raw -LiteralPath $List -Encoding UTF8 | ConvertFrom-Json
foreach($entry in $jobs) {
    $stream = $null
    $bitmap = $null
    try {
        $img = Wait-GradeImageOperation ([Windows.Storage.StorageFile]::GetFileFromPathAsync($entry.image)) ([Windows.Storage.StorageFile])
        $stream = Wait-GradeImageOperation ($img.OpenReadAsync()) ([Windows.Storage.Streams.IRandomAccessStreamWithContentType])
        $decoder = Wait-GradeImageOperation ([Windows.Graphics.Imaging.BitmapDecoder]::CreateAsync($stream)) ([Windows.Graphics.Imaging.BitmapDecoder])
        $bitmap = Wait-GradeImageOperation ($decoder.GetSoftwareBitmapAsync()) ([Windows.Graphics.Imaging.SoftwareBitmap])
        $res = Wait-GradeImageOperation ($engine.RecognizeAsync($bitmap)) ([Windows.Media.Ocr.OcrResult])
        [IO.File]::WriteAllText($entry.out, ($res.Lines.Text -join [Environment]::NewLine), [Text.UTF8Encoding]::new($false))
    } catch { Write-Warning ('OCR failed: ' + $_.Exception.GetType().Name) }
    finally { if ($stream) {$stream.Dispose()}; if ($bitmap) {$bitmap.Dispose()} }
}
