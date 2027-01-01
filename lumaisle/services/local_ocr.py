"""手动选择的本地图片文字识别。通过系统 WinRT OCR，不访问任何网络服务。"""
from pathlib import Path
import os
import subprocess

# 固定脚本，路径单独通过子进程环境传递，不拼接剪贴板文本、文件名或其它命令。
_OCR = r'''
$ErrorActionPreference = 'Stop'
[Console]::OutputEncoding = [Text.Encoding]::UTF8
Add-Type -AssemblyName System.Runtime.WindowsRuntime
$null=[Windows.Storage.StorageFile,Windows.Storage,ContentType=WindowsRuntime]
$null=[Windows.Storage.Streams.IRandomAccessStream,Windows.Storage.Streams,ContentType=WindowsRuntime]
$null=[Windows.Graphics.Imaging.BitmapDecoder,Windows.Graphics.Imaging,ContentType=WindowsRuntime]
$null=[Windows.Graphics.Imaging.SoftwareBitmap,Windows.Graphics.Imaging,ContentType=WindowsRuntime]
$null=[Windows.Media.Ocr.OcrEngine,Windows.Foundation,ContentType=WindowsRuntime]
$null=[Windows.Media.Ocr.OcrResult,Windows.Foundation,ContentType=WindowsRuntime]
$method = [System.WindowsRuntimeSystemExtensions].GetMethods() | Where-Object { $_.Name -eq 'AsTask' -and $_.IsGenericMethod -and $_.GetGenericArguments().Length -eq 1 -and $_.GetParameters().Length -eq 1 -and $_.GetParameters()[0].ParameterType.Name -eq 'IAsyncOperation`1' } | Select-Object -First 1
function Wait-WinRt($op,$type) {
  $t=$method.MakeGenericMethod($type).Invoke($null,@($op)); $t.GetAwaiter().GetResult()
}
$engine=[Windows.Media.Ocr.OcrEngine]::TryCreateFromUserProfileLanguages()
if (!$engine) { exit 2 }
$file=Wait-WinRt ([Windows.Storage.StorageFile]::GetFileFromPathAsync($env:LUMA_OCR_INPUT)) ([Windows.Storage.StorageFile])
$stream=Wait-WinRt ($file.OpenAsync([Windows.Storage.FileAccessMode]::Read)) ([Windows.Storage.Streams.IRandomAccessStream])
try {
  $decoder=Wait-WinRt ([Windows.Graphics.Imaging.BitmapDecoder]::CreateAsync($stream)) ([Windows.Graphics.Imaging.BitmapDecoder])
  $bitmap=Wait-WinRt ($decoder.GetSoftwareBitmapAsync()) ([Windows.Graphics.Imaging.SoftwareBitmap])
  $result=Wait-WinRt ($engine.RecognizeAsync($bitmap)) ([Windows.Media.Ocr.OcrResult])
  foreach($line in $result.Lines) { [Console]::WriteLine($line.Text) }
} finally { $stream.Dispose() }
'''


def recognize(path, directory):
    source=Path(path).resolve(strict=True)
    if source.parent!=Path(directory).resolve() or source.suffix.lower()!='.png':
        raise ValueError('只识别应用保存的剪贴板图片')
    exe=Path(os.environ['SystemRoot'])/'System32/WindowsPowerShell/v1.0/powershell.exe'
    result=subprocess.run([str(exe),'-NoProfile','-NonInteractive','-Command',_OCR],timeout=30,
                          creationflags=subprocess.CREATE_NO_WINDOW,env=dict(os.environ,LUMA_OCR_INPUT=str(source)),
                          capture_output=True,check=True)
    return result.stdout.decode('utf-8-sig','replace').strip()
