param(
    [switch]$Semantic,
    [string]$ModelPath = 'models/multilingual-minilm'
)
$ErrorActionPreference = 'Stop'
Set-Location $PSScriptRoot
$python = if (Test-Path '.venv/Scripts/python.exe') { (Resolve-Path '.venv/Scripts/python.exe').Path } else { 'python' }
$profile = if ($Semantic) { 'DocuMind-Semantic' } else { 'DocuMind' }
$oldEnv = @{}
foreach ($name in @('DOCUMIND_BUILD_SEMANTIC','DOCUMIND_HOME','HF_HUB_OFFLINE','TRANSFORMERS_OFFLINE','HF_HUB_DISABLE_TELEMETRY')) {
    $oldEnv[$name] = [Environment]::GetEnvironmentVariable($name, 'Process')
}
$temp = $null
$passed = $false
try {
    # Έλεγχος του τοπικού μοντέλου πριν από την κατασκευή.
    if ($Semantic) {
        $ModelPath = (Resolve-Path -LiteralPath $ModelPath).Path
        if (-not (Test-Path -LiteralPath (Join-Path $ModelPath 'modules.json') -PathType Leaf)) { throw 'Local model modules.json missing' }
        if (-not (Test-Path -LiteralPath (Join-Path $ModelPath 'model.safetensors') -PathType Leaf)) { throw 'Local model.safetensors missing' }
        & $python -c "import torch, sentence_transformers; assert torch.version.cuda is None, 'Use CPU-only PyTorch'; print('Semantic dependencies OK:', torch.__version__, sentence_transformers.__version__)"
        if ($LASTEXITCODE -ne 0) { throw 'Semantic dependencies check failed' }
    }
    $env:DOCUMIND_BUILD_SEMANTIC = if ($Semantic) { '1' } else { '0' }
    $env:HF_HUB_OFFLINE = '1'
    $env:TRANSFORMERS_OFFLINE = '1'
    $env:HF_HUB_DISABLE_TELEMETRY = '1'
    & $python -m PyInstaller --noconfirm --clean --workpath "build/$profile" DocuMind.spec
    if ($LASTEXITCODE -ne 0) { throw 'PyInstaller failed' }

    # Δοκιμή σε αντίγραφο της διανομής με απομονωμένη βάση και ρυθμίσεις.
    $temp = Join-Path ([System.IO.Path]::GetTempPath()) ('DocuMind-' + [guid]::NewGuid())
    New-Item -ItemType Directory -Path $temp | Out-Null
    Copy-Item "dist/$profile" (Join-Path $temp 'app') -Recurse
    $env:DOCUMIND_HOME = Join-Path $temp 'data'
    $exe = Join-Path $temp 'app/DocuMind.exe'
    Push-Location $temp
    try {
        $version = & $exe --version
        if ($LASTEXITCODE -ne 0 -or ($version -join "`n").Trim() -ne '1.1.0') { throw 'Invalid EXE version' }
        $result = & $exe demo
        if ($LASTEXITCODE -ne 0) { throw 'Demo failed' }
        $answer = ($result -join "`n") | ConvertFrom-Json
        if ($answer.mode -ne 'extractive' -or $answer.answer -notmatch '30 days') { throw 'Invalid demo answer' }
        Write-Host 'EXE demo smoke test passed.'
        if ($Semantic) {
            & $exe --semantic-path $ModelPath evaluate --top 1 --output evaluation.json | Out-Host
            if ($LASTEXITCODE -ne 0) { throw 'Semantic evaluation failed' }
            $ev = Get-Content -LiteralPath evaluation.json -Raw -Encoding UTF8 | ConvertFrom-Json
            if ($ev.retrieval -ne 'hybrid' -or $ev.questions -ne 12 -or $ev.hit_rate -ne 1 -or $ev.mrr -ne 1) { throw 'Semantic benchmark regression' }
            & $exe --db lab.db load-demo | Out-Host
            if ($LASTEXITCODE -ne 0) { throw 'Demo import failed' }
            & $exe --db lab.db --semantic-path $ModelPath ask 'For how long can equipment be reserved?' --mode hybrid --top 1 --compact --output cross-language.json | Out-Host
            if ($LASTEXITCODE -ne 0) { throw 'Cross-language search failed' }
            $result = Get-Content -LiteralPath cross-language.json -Raw -Encoding UTF8 | ConvertFrom-Json
            $expected = '"3 \u03ce\u03c1\u03b5\u03c2"' | ConvertFrom-Json
            if ($result.retrieval -ne 'hybrid' -or $result.mode -ne 'extractive' -or $result.sources[0].filename -ne 'greek_policy.txt' -or -not $result.answer.Contains($expected)) { throw 'Cross-language evidence regression' }
            Write-Host 'EXE semantic benchmark: 12/12 PASS.'
            Write-Host 'EXE cross-language smoke test passed.'
        }
        $passed = $true
    } finally { Pop-Location }
    Write-Host "Build and smoke tests passed: dist/$profile/DocuMind.exe"
} finally {
    foreach ($name in $oldEnv.Keys) { [Environment]::SetEnvironmentVariable($name, $oldEnv[$name], 'Process') }
    if ($temp -and (Test-Path -LiteralPath $temp)) {
        if ($passed) { Remove-Item -LiteralPath $temp -Recurse -Force -ErrorAction SilentlyContinue }
        else { Write-Warning "Smoke test files retained at $temp" }
    }
}
