$ErrorActionPreference = 'Stop'
$oneShot = $args.Count -ge 2
$manifest = @()
$outPath = $null
if ($oneShot) {
    $outPath = $args[1]
    $manifest = Get-Content -LiteralPath $args[0] -Raw -Encoding UTF8 | ConvertFrom-Json
}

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

$ocrEngine = $null
try {
    [Windows.Media.Ocr.OcrEngine, Windows.Foundation, ContentType = WindowsRuntime] | Out-Null
    [Windows.Globalization.Language, Windows.Globalization, ContentType = WindowsRuntime] | Out-Null
    [Windows.Storage.StorageFile, Windows.Storage, ContentType = WindowsRuntime] | Out-Null
    [Windows.Graphics.Imaging.BitmapDecoder, Windows.Graphics, ContentType = WindowsRuntime] | Out-Null
    $ocrEngine = [Windows.Media.Ocr.OcrEngine]::TryCreateFromLanguage((New-Object Windows.Globalization.Language 'en-US'))
} catch {
    $ocrEngine = $null
}

Add-Type -TypeDefinition @"
using System;
using System.Collections.Generic;
using System.Runtime.InteropServices;
using System.Runtime.InteropServices.ComTypes;

[ComImport, Guid("8E018A9D-2415-4677-BF08-794EA61F94BB"), InterfaceType(ComInterfaceType.InterfaceIsIUnknown)]
interface ISpellCheckerFactory {
    void GetSupportedLanguages(out IEnumString value);
    void IsSupported([MarshalAs(UnmanagedType.LPWStr)] string languageTag, [MarshalAs(UnmanagedType.Bool)] out bool value);
    void CreateSpellChecker([MarshalAs(UnmanagedType.LPWStr)] string languageTag, out ISpellChecker value);
}
[ComImport, Guid("B6FD0B71-E2BC-4653-8D05-F197E412770B"), InterfaceType(ComInterfaceType.InterfaceIsIUnknown)]
interface ISpellChecker {
    void GetLanguageTag([MarshalAs(UnmanagedType.LPWStr)] out string value);
    void Check([MarshalAs(UnmanagedType.LPWStr)] string text, out IEnumSpellingError value);
    void Suggest([MarshalAs(UnmanagedType.LPWStr)] string word, out IEnumString value);
}
[ComImport, Guid("803E3BD4-2828-4410-8290-418D1D73C762"), InterfaceType(ComInterfaceType.InterfaceIsIUnknown)]
interface IEnumSpellingError { [PreserveSig] int Next(out ISpellingError value); }
[ComImport, Guid("B7C82D61-FBE8-4B47-9B27-6C0D2E0DE0A3"), InterfaceType(ComInterfaceType.InterfaceIsIUnknown)]
interface ISpellingError {
    void GetStartIndex(out uint value);
    void GetLength(out uint value);
    void GetCorrectiveAction(out int value);
    void GetReplacement([MarshalAs(UnmanagedType.LPWStr)] out string value);
}

public static class WebtoonSpell {
    [DllImport("ole32.dll")]
    static extern int CoCreateInstance(ref Guid clsid, IntPtr outer, uint context, ref Guid iid, out ISpellCheckerFactory factory);
    static ISpellChecker checker;

    public static bool Ready() {
        try {
            Guid clsid = new Guid("7AB36653-1796-484B-BDFA-E74F1DB7C1DC");
            Guid iid = new Guid("8E018A9D-2415-4677-BF08-794EA61F94BB");
            ISpellCheckerFactory factory;
            if (CoCreateInstance(ref clsid, IntPtr.Zero, 1, ref iid, out factory) != 0) return false;
            bool supported;
            factory.IsSupported("en-US", out supported);
            if (!supported) return false;
            factory.CreateSpellChecker("en-US", out checker);
            return checker != null;
        } catch { return false; }
    }

    public static bool IsBad(string word) {
        if (checker == null || string.IsNullOrWhiteSpace(word)) return false;
        IEnumSpellingError errors;
        checker.Check(word, out errors);
        ISpellingError err = null;
        int next = errors.Next(out err);
        return next == 0 && err != null;
    }

    public static string[] Suggest(string word) {
        var items = new List<string>();
        if (checker == null || string.IsNullOrWhiteSpace(word)) return items.ToArray();
        IEnumString suggest;
        checker.Suggest(word, out suggest);
        var buffer = new string[1];
        IntPtr fetched = Marshal.AllocHGlobal(4);
        try {
            for (int i = 0; i < 8; i++) {
                int hr = suggest.Next(1, buffer, fetched);
                if (hr != 0 || Marshal.ReadInt32(fetched) < 1) break;
                items.Add(buffer[0]);
            }
        } finally { Marshal.FreeHGlobal(fetched); }
        return items.ToArray();
    }
}
"@

$spellReady = [WebtoonSpell]::Ready()

function Get-OcrText([string]$path) {
    if (-not $ocrEngine -or -not (Test-Path -LiteralPath $path)) { return '' }
    $file = Await ([Windows.Storage.StorageFile]::GetFileFromPathAsync($path)) ([Windows.Storage.StorageFile])
    $stream = Await ($file.OpenAsync([Windows.Storage.FileAccessMode]::Read)) ([Windows.Storage.Streams.IRandomAccessStream])
    try {
        $decoder = Await ([Windows.Graphics.Imaging.BitmapDecoder]::CreateAsync($stream)) ([Windows.Graphics.Imaging.BitmapDecoder])
        $bitmap = Await ($decoder.GetSoftwareBitmapAsync()) ([Windows.Graphics.Imaging.SoftwareBitmap])
        $result = Await ($ocrEngine.RecognizeAsync($bitmap)) ([Windows.Media.Ocr.OcrResult])
        return [string]$result.Text
    } finally {
        $stream.Dispose()
    }
}

function Get-Distance([string]$a, [string]$b) {
    $n = $a.Length; $m = $b.Length
    $prev = 0..$m
    for ($i = 1; $i -le $n; $i++) {
        $cur = New-Object int[] ($m + 1)
        $cur[0] = $i
        for ($j = 1; $j -le $m; $j++) {
            $cost = if ($a[$i - 1] -eq $b[$j - 1]) { 0 } else { 1 }
            $cur[$j] = [Math]::Min([Math]::Min($cur[$j - 1] + 1, $prev[$j] + 1), $prev[$j - 1] + $cost)
        }
        $prev = $cur
    }
    return $prev[$m]
}

function Repair-Token([string]$token) {
    if (-not $spellReady) { return $token }
    $match = [regex]::Match($token, "^([^A-Za-z]*)([A-Za-z]+)([^A-Za-z]*)$")
    if (-not $match.Success) { return $token }
    $prefix = $match.Groups[1].Value
    $letters = $match.Groups[2].Value
    $suffix = $match.Groups[3].Value
    if ($letters.Length -lt 3) { return $token }
    $lower = $letters.ToLowerInvariant()
    $suggestions = @([WebtoonSpell]::Suggest($lower) | ForEach-Object { $_.ToLowerInvariant() })
    $variants = New-Object System.Collections.Generic.List[string]
    if ($lower.Contains('t')) {
        $variants.Add($lower.Replace('t', 'y'))
        for ($i = 0; $i -lt $lower.Length; $i++) {
            if ($lower[$i] -eq 't') {
                $variants.Add($lower.Substring(0, $i) + 'y' + $lower.Substring($i + 1))
            }
        }
    }
    $chosen = $null
    foreach ($variant in $variants) {
        if ($variant -ne $lower -and $suggestions -contains $variant -and -not [WebtoonSpell]::IsBad($variant)) {
            $chosen = $variant
            break
        }
    }
    if (-not $chosen -and [WebtoonSpell]::IsBad($lower) -and $lower -match '(.)\1\1' -and $suggestions.Count -gt 0) {
        $best = $suggestions[0]
        if ((Get-Distance $lower $best) -le 2 -and $best -match '^[a-z]+$') {
            $chosen = $best
        }
    }
    if (-not $chosen) { return $token }
    if ($letters -cmatch '^[A-Z]+$') { $chosen = $chosen.ToUpperInvariant() }
    elseif ($letters -cmatch '^[A-Z]') { $chosen = $chosen.Substring(0,1).ToUpperInvariant() + $chosen.Substring(1) }
    return $prefix + $chosen + $suffix
}

function Repair-Text([string]$text) {
    if ([string]::IsNullOrWhiteSpace($text)) { return '' }
    $parts = [regex]::Split($text.Trim(), '(\s+)')
    $fixed = foreach ($part in $parts) {
        if ($part -match '^\s+$') { $part } else { Repair-Token $part }
    }
    return (($fixed -join '') -replace '\s+', ' ').Trim()
}

function Score-Text([string]$text) {
    if ([string]::IsNullOrWhiteSpace($text)) { return -100 }
    $words = [regex]::Matches($text, "[A-Za-z]+") | ForEach-Object { $_.Value }
    if ($words.Count -eq 0) { return -50 }
    $bad = 0
    foreach ($word in $words) {
        if ($word.Length -ge 3 -and [WebtoonSpell]::IsBad($word.ToLowerInvariant())) { $bad++ }
    }
    return ($words.Count * 3) - ($bad * 4) + [Math]::Min(20, $text.Length / 8)
}

function Repair-Manifest($items) {
    $results = @()
    foreach ($item in @($items)) {
        $mit = Repair-Text ([string]$item.mit)
        $win = ''
        if ($item.crop) { $win = Repair-Text (Get-OcrText ([string]$item.crop)) }
        $chosen = $mit
        $chosen = ([string]$chosen) -replace '[\x00-\x1F]', ' '
        $mitLetters = ([regex]::Matches($mit, "[A-Za-z]")).Count
        $winLetters = ([regex]::Matches($win, "[A-Za-z]")).Count
        $winDigits = ([regex]::Matches($win, "\d")).Count
        $digitsOk = $winDigits -le [Math]::Max(2, [int]($winLetters / 3))
        if ($mitLetters -lt 2 -and $winLetters -ge 2 -and $digitsOk) {
            $chosen = $win
        } elseif ($digitsOk -and $winLetters -gt $mitLetters + 4 -and (Score-Text $win) -gt (Score-Text $mit) + 2) {
            $chosen = $win
        } elseif ($digitsOk -and $winLetters -ge 3 -and (Score-Text $win) -gt (Score-Text $mit) + 6) {
            $chosen = $win
        }
        $chosen = ([string]$chosen) -replace '[\x00-\x1F]', ' '
        $results += [pscustomobject]@{ id = $item.id; text = $chosen }
    }
    $json = $results | ConvertTo-Json -Compress
    if ([string]::IsNullOrWhiteSpace($json)) { return '[]' }
    if (-not $json.TrimStart().StartsWith('[')) { return "[$json]" }
    return $json
}

if ($args.Count -ge 2) {
    Repair-Manifest $manifest | Set-Content -LiteralPath $outPath -Encoding UTF8
    return
}

[Console]::Out.WriteLine('ready')
[Console]::Out.Flush()
while ($true) {
    $line = [Console]::In.ReadLine()
    if ($null -eq $line -or $line.Trim().ToLowerInvariant() -eq 'exit') { break }
    if ([string]::IsNullOrWhiteSpace($line)) { continue }
    try {
        $items = $line | ConvertFrom-Json
        [Console]::Out.WriteLine((Repair-Manifest $items))
    } catch {
        [Console]::Out.WriteLine('[]')
    }
    [Console]::Out.Flush()
}
