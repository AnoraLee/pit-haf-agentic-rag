#Requires -Version 7.2
param([string]$Plan = 'configs/trade_prices_v0_1.json')
$ErrorActionPreference = 'Stop'
$pitRoot = [IO.Path]::GetFullPath((Join-Path $PSScriptRoot '..'))
$pitPlanPath = [IO.Path]::GetFullPath((Join-Path $pitRoot $Plan))
$pitPlan = Get-Content -LiteralPath $pitPlanPath -Raw | ConvertFrom-Json
if ($pitPlan.protocol -cne 'dual_trade_price_capture_v0.1' -or $pitPlan.symbols.Count -lt 1 -or $pitPlan.symbols.Count -gt 3 -or $pitPlan.ssi_page_size -ne 40 -or $pitPlan.max_ssi_pages -ne 25 -or $pitPlan.vndirect_page_size -ne 1000) { throw 'Unsupported trade price capture plan' }
$pitStart = [DateTime]::ParseExact($pitPlan.start,'yyyy-MM-dd',[Globalization.CultureInfo]::InvariantCulture)
$pitEnd = [DateTime]::ParseExact($pitPlan.end,'yyyy-MM-dd',[Globalization.CultureInfo]::InvariantCulture)
if (($pitEnd-$pitStart).Days -lt 0 -or ($pitEnd-$pitStart).Days -gt 1461) { throw 'Require ordered window of at most four years' }
$pitSeen = @{}
foreach ($pitSymbol in $pitPlan.symbols) {
  if ($pitSymbol -cnotmatch '^[A-Z][A-Z0-9]{2}$' -or $pitSeen.ContainsKey($pitSymbol)) { throw 'Require unique equity symbols' }
  $pitSeen[$pitSymbol] = $true
}
$pitBase = Join-Path $pitRoot 'outputs/trade-price-sources'
foreach ($pitDir in @((Join-Path $pitRoot 'outputs'),$pitBase)) {
  if ((Test-Path -LiteralPath $pitDir) -and ((Test-Path -LiteralPath $pitDir -PathType Leaf) -or (Get-Item -LiteralPath $pitDir).Attributes.HasFlag([IO.FileAttributes]::ReparsePoint))) { throw 'Refusing redirected output path' }
}
$pitFolder = Join-Path $pitBase ([DateTime]::UtcNow.ToString('yyyyMMddTHHmmssZ-') + [guid]::NewGuid().ToString('N').Substring(0,8))
New-Item -ItemType Directory -Path $pitFolder | Out-Null
$pitUtf8 = [Text.UTF8Encoding]::new($false)
function Write-PitJson($Path,$Value) { [IO.File]::WriteAllText($Path,(($Value | ConvertTo-Json -Depth 12)+"`n"),$pitUtf8) }
Copy-Item -LiteralPath $pitPlanPath -Destination (Join-Path $pitFolder 'source_plan.json')
Copy-Item -LiteralPath $PSCommandPath -Destination (Join-Path $pitFolder 'capture-trade-prices.ps1')
$pitHandler = [Net.Http.HttpClientHandler]::new()
$pitHandler.AllowAutoRedirect = $false
$pitHandler.UseCookies = $false
$pitClient = [Net.Http.HttpClient]::new($pitHandler)
$pitClient.Timeout = [TimeSpan]::FromSeconds(25)
$pitClient.DefaultRequestHeaders.UserAgent.ParseAdd('PiT-HAF-Research/0.1')
function Get-PitSource($Symbol,$Vendor,$Page,$Url) {
  $pitId = $Symbol+'_'+$Vendor+'_'+$Page.ToString('000')
  $pitRow = [ordered]@{id=$pitId;symbol=$Symbol;vendor=$Vendor;page=$Page;url=$Url;captured_at=[DateTime]::UtcNow.ToString('o');status='failed';authentication_used=$false;automatic_retries=0;certificate_verification_disabled=$false}
  $pitResponse=$null
  $pitStream=$null
  $pitMemory=[IO.MemoryStream]::new()
  try {
    $pitResponse=$pitClient.GetAsync($Url,[Net.Http.HttpCompletionOption]::ResponseHeadersRead).GetAwaiter().GetResult()
    $pitRow.http_status=[int]$pitResponse.StatusCode
    if ($pitRow.http_status -ne 200 -or $null -ne $pitResponse.Content.Headers.ContentRange) { throw 'Require complete HTTP 200 without redirect' }
    $pitExpected=$pitResponse.Content.Headers.ContentLength
    if ($pitExpected -gt 8MB) { throw 'Trade price source exceeds 8 MiB' }
    $pitRow.content_type=[string]$pitResponse.Content.Headers.ContentType
    $pitEncoding=($pitResponse.Content.Headers.ContentEncoding -join ',')
    $pitRow.content_encoding=if ($pitEncoding) { $pitEncoding } else { 'identity' }
    $pitStream=$pitResponse.Content.ReadAsStreamAsync().GetAwaiter().GetResult()
    $pitBuffer=[byte[]]::new(16384)
    $pitDeadline=[DateTime]::UtcNow.AddSeconds(25)
    while ($true) {
      if ([DateTime]::UtcNow -gt $pitDeadline) { throw 'Trade source body deadline exceeded' }
      $pitN=$pitStream.ReadAsync($pitBuffer,0,$pitBuffer.Length).WaitAsync([TimeSpan]::FromSeconds(25)).GetAwaiter().GetResult()
      if ($pitN -eq 0) { break }
      $pitMemory.Write($pitBuffer,0,$pitN)
      if ($pitMemory.Length -gt 8MB) { throw 'Trade source exceeds 8 MiB' }
    }
    if ($null -ne $pitExpected -and $pitExpected -ne $pitMemory.Length) { throw 'Incomplete trade source body' }
    $pitRaw=Join-Path $pitFolder ($pitId+'.raw')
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
  Write-PitJson (Join-Path $pitFolder ($pitId+'.json')) $pitRow
  return $pitRow
}
function Read-PitJson($Row) {
  $pitBytes=[IO.File]::ReadAllBytes((Join-Path $pitFolder ($Row.id+'.raw')))
  if ($Row.content_encoding -eq 'gzip') {
    $pitCompressed=[IO.MemoryStream]::new($pitBytes)
    $pitGzip=[IO.Compression.GZipStream]::new($pitCompressed,[IO.Compression.CompressionMode]::Decompress)
    $pitDecoded=[IO.MemoryStream]::new()
    try {
      $pitBuffer=[byte[]]::new(16384)
      while (($pitN=$pitGzip.Read($pitBuffer,0,$pitBuffer.Length)) -gt 0) {
        $pitDecoded.Write($pitBuffer,0,$pitN)
        if ($pitDecoded.Length -gt 8MB) { throw 'Decoded pagination exceeds budget' }
      }
      $pitBytes=$pitDecoded.ToArray()
    } finally { $pitGzip.Dispose(); $pitCompressed.Dispose(); $pitDecoded.Dispose() }
  } elseif ($Row.content_encoding -ne 'identity') { throw 'Unknown source encoding' }
  return ($pitUtf8.GetString($pitBytes) | ConvertFrom-Json)
}
$pitRows=@()
$pitPaginationErrors=@()
try {
  foreach ($pitSymbol in $pitPlan.symbols) {
    $pitFrom=[Uri]::EscapeDataString($pitStart.ToString('dd/MM/yyyy'))
    $pitTo=[Uri]::EscapeDataString($pitEnd.ToString('dd/MM/yyyy'))
    for ($pitPage=1; $pitPage -le $pitPlan.max_ssi_pages; $pitPage++) {
      $pitUrl='https://iboard-api.ssi.com.vn/statistics/company/ssmi/stock-info?symbol='+$pitSymbol+'&page='+$pitPage+'&pageSize=40&fromDate='+$pitFrom+'&toDate='+$pitTo
      $pitRow=Get-PitSource $pitSymbol 'SSI' $pitPage $pitUrl
      $pitRows += $pitRow
      if ($pitRow.status -ne 'captured') { break }
      try {
        $pitPayload=Read-PitJson $pitRow
        if ($pitPayload.code -cne 'SUCCESS' -or $pitPayload.paging.page -ne $pitPage -or $pitPayload.paging.pageSize -ne 40 -or $pitPayload.paging.total -lt 0) { throw 'SSI pagination identity differs' }
        if ($pitPage*40 -ge $pitPayload.paging.total) { break }
        if ($pitPage -eq $pitPlan.max_ssi_pages) { throw 'SSI page budget exhausted; history incomplete' }
      } catch { $pitPaginationErrors += @{id=$pitRow.id;error=$_.Exception.Message}; break }
    }
    $pitQuery=[Uri]::EscapeDataString('code:'+$pitSymbol+'~date:gte:'+$pitPlan.start+'~date:lte:'+$pitPlan.end)
    $pitUrl='https://api-finfo.vndirect.com.vn/v4/stock_prices?sort=date&size=1000&q='+$pitQuery
    $pitRows += (Get-PitSource $pitSymbol 'VNDIRECT' 1 $pitUrl)
  }
} finally { $pitClient.Dispose(); $pitHandler.Dispose() }
Write-PitJson (Join-Path $pitFolder 'manifest.json') @{protocol=$pitPlan.protocol;sources=$pitRows;pagination_errors=$pitPaginationErrors;research_result=$false;engine='Windows .NET HttpClient default TLS verification';no_retries=$true}
$pitHashes=[ordered]@{}
Get-ChildItem -LiteralPath $pitFolder -File | Sort-Object Name | ForEach-Object { $pitHashes[$_.Name]=(Get-FileHash -LiteralPath $_.FullName -Algorithm SHA256).Hash.ToLowerInvariant() }
Write-PitJson (Join-Path $pitFolder 'integrity.json') @{files=$pitHashes}
Write-Output $pitFolder
if (@($pitRows | Where-Object { $_.status -ne 'captured' }).Count -gt 0 -or $pitPaginationErrors.Count -gt 0) { exit 2 }
