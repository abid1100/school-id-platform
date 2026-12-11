$ErrorActionPreference='Stop'
$root=(Resolve-Path "$PSScriptRoot/..").Path
$lines=& "$root/studio_desktop/build.ps1"
$exe=($lines | Where-Object {$_ -like 'Viewer: *'}).Substring(8)
Add-Type -AssemblyName PresentationFramework,PresentationCore,WindowsBase
$a=[Reflection.Assembly]::LoadFrom($exe)
$w=New-Object StudioDesktop.ReviewWindow
if (!$w.LoadFiles([string[]]@("$root\studio_desktop\fixtures\synthetic-review.json"))) {throw 'Fixture failed'}
$v=$w.Content
$v.Measure([Windows.Size]::new(960,720));$v.Arrange([Windows.Rect]::new(0,0,960,720));$v.UpdateLayout()
$b=[Windows.Media.Imaging.RenderTargetBitmap]::new(960,720,96,96,[Windows.Media.PixelFormats]::Pbgra32)
$dv=New-Object Windows.Media.DrawingVisual
$dc=$dv.RenderOpen();$dc.DrawRectangle([Windows.Media.Brushes]::White,$null,[Windows.Rect]::new(0,0,960,720));$dc.DrawRectangle([Windows.Media.VisualBrush]::new($v),$null,[Windows.Rect]::new(0,0,960,720));$dc.Close();$b.Render($dv)
$enc=New-Object Windows.Media.Imaging.PngBitmapEncoder;$enc.Frames.Add([Windows.Media.Imaging.BitmapFrame]::Create($b));$out=[IO.Directory]::CreateDirectory("$root/docs/ui-tour");$stream=[IO.File]::Create([IO.Path]::Combine($out.FullName,'studio-native.png'));try{$enc.Save($stream)}finally{$stream.Close();$w.Close()};Write-Output 'Rendered loaded StudioReview controls.'