param([string]$Fixture = (Join-Path $PSScriptRoot 'fixtures\synthetic-review.json'))

$ErrorActionPreference = 'Stop'
$framework = Join-Path $env:WINDIR 'Microsoft.NET\Framework64\v4.0.30319'
$csc = Join-Path $framework 'csc.exe'
$scratch = Join-Path $env:LOCALAPPDATA 'hermes\cache\scratch'
if (-not (Test-Path -LiteralPath $csc -PathType Leaf)) { throw '64-bit Windows .NET Framework csc.exe is required.' }
if (-not (Test-Path -LiteralPath $scratch -PathType Container)) { throw 'Hermes scratch directory is required.' }
$build = Join-Path $scratch ('studio-review-' + [Guid]::NewGuid().ToString('N'))
$null = New-Item -ItemType Directory -Path $build
$viewer = Join-Path $build 'StudioReview.exe'
$checks = Join-Path $build 'StudioReview.Checks.exe'
$corrupt = Join-Path $build 'corrupt.json'
$references = @('WPF\WindowsBase.dll', 'WPF\PresentationCore.dll', 'WPF\PresentationFramework.dll', 'System.Xaml.dll') |
    ForEach-Object { '-reference:' + (Join-Path $framework $_) }
$flags = @('-nologo', '-langversion:5', '-platform:x64', '-warnaserror+', '-optimize+')

function Assert-Exit([string]$Step) {
    if ($LASTEXITCODE -ne 0) { throw "$Step failed (exit $LASTEXITCODE). Scratch: $build" }
}

$oldTemp = $env:TEMP
$oldTmp = $env:TMP
try {
    $env:TEMP = $env:TMP = $build
    & $csc @flags @references '-target:winexe' ('-out:' + $viewer) (Join-Path $PSScriptRoot 'Review.cs') (Join-Path $PSScriptRoot 'ReviewWindow.cs')
    Assert-Exit 'Viewer compile'
    & $csc @flags @references '-target:exe' ('-out:' + $checks) ('-reference:' + $viewer) (Join-Path $PSScriptRoot 'Checks.cs')
    Assert-Exit 'Checks compile'
    [IO.File]::WriteAllText($corrupt, '{"rows":[')
    & $checks '--self-test'
    Assert-Exit 'Parser/viewmodel self-test'
    & $checks '--wpf-smoke' $Fixture $corrupt
    Assert-Exit 'WPF smoke'
} finally {
    $env:TEMP = $oldTemp
    $env:TMP = $oldTmp
}
Write-Output "Viewer: $viewer"
Write-Output "Checks: $checks"
