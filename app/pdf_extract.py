from __future__ import annotations

import re
import shutil
import subprocess
from pathlib import Path

IMAGE_EXTS = {".png", ".jpg", ".jpeg", ".webp", ".bmp"}


def natural_key(name: str) -> list:
    return [int(part) if part.isdigit() else part.lower() for part in re.split(r"(\d+)", name)]


def list_images(folder: Path) -> list[Path]:
    files = [p for p in folder.iterdir() if p.is_file() and p.suffix.lower() in IMAGE_EXTS]
    return sorted(files, key=lambda p: natural_key(p.name))


def _jpeg_images(data: bytes) -> list[tuple[int, int]]:
    found: list[tuple[int, int]] = []
    n = len(data)
    i = 0
    while i < n - 2:
        if not (data[i] == 0xFF and data[i + 1] == 0xD8 and data[i + 2] == 0xFF):
            i += 1
            continue
        start = i
        pos = i + 2
        width = height = 0
        ended = False
        while pos < n - 1:
            if data[pos] != 0xFF:
                pos += 1
                continue
            while pos < n and data[pos] == 0xFF:
                pos += 1
            if pos >= n:
                break
            marker = data[pos]
            pos += 1
            if marker == 0xD9:
                ended = True
                break
            if marker in (0x00, 0x01, 0xD8) or 0xD0 <= marker <= 0xD7:
                continue
            if pos + 1 >= n:
                break
            seg_len = (data[pos] << 8) + data[pos + 1]
            if seg_len < 2 or pos + seg_len > n:
                break
            is_sof = (
                0xC0 <= marker <= 0xC3
                or 0xC5 <= marker <= 0xC7
                or 0xC9 <= marker <= 0xCB
                or 0xCD <= marker <= 0xCF
            )
            if is_sof and seg_len >= 7:
                height = (data[pos + 3] << 8) + data[pos + 4]
                width = (data[pos + 5] << 8) + data[pos + 6]
            if marker == 0xDA:
                pos += seg_len
                while pos < n - 1:
                    if data[pos] != 0xFF:
                        pos += 1
                        continue
                    look = pos + 1
                    while look < n and data[look] == 0xFF:
                        look += 1
                    if look >= n:
                        pos = n
                        break
                    nxt = data[look]
                    if nxt == 0x00 or 0xD0 <= nxt <= 0xD7:
                        pos = look + 1
                        continue
                    pos = look - 1
                    while pos > start and data[pos] != 0xFF:
                        pos -= 1
                    break
                continue
            pos += seg_len
        if ended and width >= 400 and height >= 400:
            found.append((start, pos - start))
            i = pos
        else:
            i = start + 2
    return found


def extract_pdf(pdf_path: Path, out_dir: Path) -> list[Path]:
    out_dir.mkdir(parents=True, exist_ok=True)
    data = pdf_path.read_bytes()
    slices = _jpeg_images(data)
    saved: list[Path] = []
    if len(slices) >= 3:
        for index, (start, length) in enumerate(slices, start=1):
            dest = out_dir / f"{index:03d}.jpg"
            dest.write_bytes(data[start : start + length])
            saved.append(dest)
        return saved
    return _render_pdf_pages(pdf_path, out_dir)


def _render_pdf_pages(pdf_path: Path, out_dir: Path) -> list[Path]:
    script = r"""
$ErrorActionPreference = 'Stop'
Add-Type -AssemblyName System.Runtime.WindowsRuntime
$asTaskGeneric = ([System.WindowsRuntimeSystemExtensions].GetMethods() | Where-Object {
    $_.Name -eq 'AsTask' -and $_.GetParameters().Count -eq 1 -and $_.GetParameters()[0].ParameterType.Name -eq 'IAsyncOperation`1'
})[0]
function Await($WinRtTask, $ResultType) {
    $asTask = $asTaskGeneric.MakeGenericMethod($ResultType)
    $netTask = $asTask.Invoke($null, @($WinRtTask))
    $netTask.Wait(-1) | Out-Null
    $netTask.Result
}
function AwaitAction($WinRtTask) {
    $asTask = ([System.WindowsRuntimeSystemExtensions].GetMethods() | Where-Object {
        $_.Name -eq 'AsTask' -and $_.GetParameters().Count -eq 1 -and $_.GetParameters()[0].ParameterType.Name -eq 'IAsyncAction'
    })[0]
    $netTask = $asTask.Invoke($null, @($WinRtTask))
    $netTask.Wait(-1) | Out-Null
}
[Windows.Storage.StorageFile, Windows.Storage, ContentType = WindowsRuntime] | Out-Null
[Windows.Data.Pdf.PdfDocument, Windows.Data.Pdf, ContentType = WindowsRuntime] | Out-Null
[Windows.Storage.Streams.InMemoryRandomAccessStream, Windows.Storage.Streams, ContentType = WindowsRuntime] | Out-Null
$pdf = $args[0]
$outDir = $args[1]
$file = Await ([Windows.Storage.StorageFile]::GetFileFromPathAsync($pdf)) ([Windows.Storage.StorageFile])
$doc = Await ([Windows.Data.Pdf.PdfDocument]::LoadFromFileAsync($file)) ([Windows.Data.Pdf.PdfDocument])
for ($n = 0; $n -lt $doc.PageCount; $n++) {
    $page = $doc.GetPage([uint32]$n)
    $stream = New-Object Windows.Storage.Streams.InMemoryRandomAccessStream
    AwaitAction ($page.RenderToStreamAsync($stream))
    $reader = New-Object Windows.Storage.Streams.DataReader($stream.GetInputStreamAt(0))
    Await ($reader.LoadAsync([uint32]$stream.Size)) ([uint32]) | Out-Null
    $bytes = New-Object byte[] $stream.Size
    $reader.ReadBytes($bytes)
    $name = '{0:D3}.png' -f ($n + 1)
    [System.IO.File]::WriteAllBytes((Join-Path $outDir $name), $bytes)
    $reader.Dispose(); $stream.Dispose(); $page.Dispose()
}
"""
    startupinfo = subprocess.STARTUPINFO()
    startupinfo.dwFlags |= subprocess.STARTF_USESHOWWINDOW
    startupinfo.wShowWindow = 0
    subprocess.run(
        ["powershell", "-NoProfile", "-WindowStyle", "Hidden", "-ExecutionPolicy", "Bypass", "-Command", script, str(pdf_path), str(out_dir)],
        check=True,
        startupinfo=startupinfo,
        creationflags=subprocess.CREATE_NO_WINDOW,
    )
    return list_images(out_dir)


def copy_images(paths: list[Path], out_dir: Path, keep_order: bool = False) -> list[Path]:
    out_dir.mkdir(parents=True, exist_ok=True)
    ordered = list(paths) if keep_order else sorted(paths, key=lambda p: natural_key(p.name))
    saved = []
    for index, src in enumerate(ordered, start=1):
        dest = out_dir / f"{index:03d}{src.suffix.lower()}"
        shutil.copy2(src, dest)
        saved.append(dest)
    return saved
