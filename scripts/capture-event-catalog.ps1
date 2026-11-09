#Requires -Version 7.2
param([string]$Plan = 'configs/event_catalog_v0_1.json')
$ErrorActionPreference = 'Stop'
$pitRoot = [IO.Path]::GetFullPath((Join-Path $PSScriptRoot '..'))
$pitPlanPath = [IO.Path]::GetFullPath((Join-Path $pitRoot $Plan))
$pitPlan = Get-Content -LiteralPath $pitPlanPath -Raw | ConvertFrom-Json
if ($pitPlan.protocol -cne 'event_catalog_capture_v0.1' -or $pitPlan.symbols.Count -lt 1 -or $pitPlan.symbols.Count -gt 30) { throw 'Unsupported event capture plan' }
$pitStart = [DateTime]::ParseExact($pitPlan.start,'yyyy-MM-dd',[Globalization.CultureInfo]::InvariantCulture)
$pitEnd = [DateTime]::ParseExact($pitPlan.end,'yyyy-MM-dd',[Globalization.CultureInfo]::InvariantCulture)
if (($pitEnd-$pitStart).Days -lt 0 -or ($pitEnd-$pitStart).Days -gt 1461) { throw 'Require ordered window of at most four years' }
$pitSeen = @{}
foreach ($pitSymbol in $pitPlan.symbols) {
  if ($pitSymbol -cnotmatch '^[A-Z][A-Z0-9]{2}$' -or $pitSeen.ContainsKey($pitSymbol)) { throw 'Require unique equity symbols' }
  $pitSeen[$pitSymbol] = $true
}
$pitBase = Join-Path $pitRoot 'outputs/event-catalog-sources'
foreach ($pitDir in @((Join-Path $pitRoot 'outputs'),$pitBase)) {
  if ((Test-Path -LiteralPath $pitDir) -and ((Test-Path -LiteralPath $pitDir -PathType Leaf) -or (Get-Item -LiteralPath $pitDir).Attributes.HasFlag([IO.FileAttributes]::ReparsePoint))) { throw 'Refusing redirected output path' }
}
$pitRun = [DateTime]::UtcNow.ToString('yyyyMMddTHHmmssZ-') + [guid]::NewGuid().ToString('N').Substring(0,8)
$pitFolder = Join-Path $pitBase $pitRun
New-Item -ItemType Directory -Path $pitFolder | Out-Null
$pitUtf8 = [Text.UTF8Encoding]::new($false)
function Write-PitJson($Path,$Value) { [IO.File]::WriteAllText($Path,(($Value | ConvertTo-Json -Depth 12)+"`n"),$pitUtf8) }
Copy-Item -LiteralPath $pitPlanPath -Destination (Join-Path $pitFolder 'source_plan.json')
Copy-Item -LiteralPath $PSCommandPath -Destination (Join-Path $pitFolder 'capture-event-catalog.ps1')
$pitHandler = [Net.Http.HttpClientHandler]::new()
$pitHandler.AllowAutoRedirect = $false
$pitHandler.UseCookies = $false
$pitClient = [Net.Http.HttpClient]::new($pitHandler)
$pitClient.Timeout = [TimeSpan]::FromSeconds(25)
$pitClient.DefaultRequestHeaders.UserAgent.ParseAdd('PiT-HAF-Research/0.1')
$pitRows = @()
try {
  foreach ($pitSymbol in $pitPlan.symbols) {
    $pitUrl = 'https://iq.vietcap.com.vn/api/iq-insight-service/v1/events?ticker=' + $pitSymbol + '&fromDate=' + $pitStart.ToString('yyyyMMdd') + '&toDate=' + $pitEnd.ToString('yyyyMMdd') + '&eventCode=DIV%2CISS&page=0&size=50'
    $pitRow = [ordered]@{symbol=$pitSymbol;url=$pitUrl;captured_at=[DateTime]::UtcNow.ToString('o');status='failed';authentication_used=$false;automatic_retries=0;certificate_verification_disabled=$false}
    $pitResponse=$null
    $pitStream=$null
    $pitMemory=[IO.MemoryStream]::new()
    try {
      $pitResponse=$pitClient.GetAsync($pitUrl,[Net.Http.HttpCompletionOption]::ResponseHeadersRead).GetAwaiter().GetResult()
      $pitRow.http_status=[int]$pitResponse.StatusCode
      if ($pitRow.http_status -ne 200 -or $null -ne $pitResponse.Content.Headers.ContentRange) { throw 'Require complete HTTP 200 without redirect' }
      $pitExpected=$pitResponse.Content.Headers.ContentLength
      if ($pitExpected -gt 8MB) { throw 'Event source exceeds 8 MiB' }
      $pitRow.content_type=[string]$pitResponse.Content.Headers.ContentType
      $pitEncoding=($pitResponse.Content.Headers.ContentEncoding -join ',')
      $pitRow.content_encoding=if ($pitEncoding) { $pitEncoding } else { 'identity' }
      $pitStream=$pitResponse.Content.ReadAsStreamAsync().GetAwaiter().GetResult()
      $pitBuffer=[byte[]]::new(16384)
      $pitDeadline=[DateTime]::UtcNow.AddSeconds(25)
      while ($true) {
        if ([DateTime]::UtcNow -gt $pitDeadline) { throw 'Event source body deadline exceeded' }
        $pitN=$pitStream.ReadAsync($pitBuffer,0,$pitBuffer.Length).WaitAsync([TimeSpan]::FromSeconds(25)).GetAwaiter().GetResult()
        if ($pitN -eq 0) { break }
        $pitMemory.Write($pitBuffer,0,$pitN)
        if ($pitMemory.Length -gt 8MB) { throw 'Event source exceeds 8 MiB' }
      }
      if ($null -ne $pitExpected -and $pitExpected -ne $pitMemory.Length) { throw 'Incomplete event source body' }
      $pitRaw=Join-Path $pitFolder ($pitSymbol+'.raw')
      [IO.File]::WriteAllBytes($pitRaw,$pitMemory.ToArray())
      $pitRow.sha256=(Get-FileHash -LiteralPath $pitRaw -Algorithm SHA256).Hash.ToLowerInvariant()
      $pitRow.bytes=$pitMemory.Length
      $pitRow.status='captured'
    } catch { $pitRow.error_type=$_.Exception.GetType().FullName; $pitRow.error=$_.Exception.Message }
    finally {
      if ($null -ne $pitStream) { $pitStream.Dispose() }
      if ($null -ne $pitResponse) { $pitResponse.Dispose() }
      $pitMemory.Dispose()
    }
    Write-PitJson (Join-Path $pitFolder ($pitSymbol+'.json')) $pitRow
    $pitRows += $pitRow
  }
} finally { $pitClient.Dispose(); $pitHandler.Dispose() }
Write-PitJson (Join-Path $pitFolder 'manifest.json') @{protocol=$pitPlan.protocol;sources=$pitRows;research_result=$false;engine='Windows .NET HttpClient default TLS verification';no_retries=$true}
$pitHashes=[ordered]@{}
Get-ChildItem -LiteralPath $pitFolder -File | Sort-Object Name | ForEach-Object { $pitHashes[$_.Name]=(Get-FileHash -LiteralPath $_.FullName -Algorithm SHA256).Hash.ToLowerInvariant() }
Write-PitJson (Join-Path $pitFolder 'integrity.json') @{files=$pitHashes}
Write-Output $pitFolder
if (@($pitRows | Where-Object { $_.status -ne 'captured' }).Count -gt 0) { exit 2 }
