#Requires -Version 7.2
param([string]$Plan='configs/execution_cost_sources_v0_1.json')
$ErrorActionPreference='Stop'
$pitRoot=[IO.Path]::GetFullPath((Join-Path $PSScriptRoot '..'))
$pitFolder=Join-Path $pitRoot ('outputs/execution-cost-sources/'+[DateTime]::UtcNow.ToString('yyyyMMddTHHmmssZ-')+[guid]::NewGuid().ToString('N').Substring(0,8))
foreach ($pitDir in @((Join-Path $pitRoot 'outputs'),(Join-Path $pitRoot 'outputs/execution-cost-sources'))) {
  if ((Test-Path -LiteralPath $pitDir) -and ((Test-Path -LiteralPath $pitDir -PathType Leaf) -or (Get-Item -LiteralPath $pitDir).Attributes.HasFlag([IO.FileAttributes]::ReparsePoint))) {throw 'Refusing redirected output path'}
}
New-Item -ItemType Directory -Path $pitFolder | Out-Null
$pitUtf8=[Text.UTF8Encoding]::new($false)
$pitPlanPath=[IO.Path]::GetFullPath((Join-Path $pitRoot $Plan))
$pitPlan=Get-Content -LiteralPath $pitPlanPath -Raw | ConvertFrom-Json
if ($pitPlan.protocol -cne 'execution_cost_source_capture_v0.1' -or $pitPlan.sources.Count -ne 2) {throw 'Unsupported bounded execution cost source plan'}
$pitUrls=[ordered]@{}
foreach ($pitSource in $pitPlan.sources) {
  if ($pitSource.id -cnotmatch '^[a-z][a-z0-9_]{1,39}$' -or $pitUrls.Contains($pitSource.id)) {throw 'Invalid or duplicate source identity'}
  $pitAllowed=@{
    ssi_fee_20210906='https://www.ssi.com.vn/tin-tuc/tin-tuc-su-kien-ssi/%5Btcbc%5D-ctcp-chung-khoan-ssi-ra-mat-goi-phi-giao-dich-moi-hap-dan'
    gov_transfer_tax_20230405='https://chinhsachonline.chinhphu.vn/chuyen-nhuong-co-phieu-nop-thue-the-nao-67689.htm'
  }
  if (-not $pitAllowed.ContainsKey($pitSource.id) -or $pitSource.url -cne $pitAllowed[$pitSource.id]) {throw 'Require fixed public broker/government source URL'}
  $pitUrls[$pitSource.id]=$pitSource.url
}
Copy-Item -LiteralPath $pitPlanPath -Destination (Join-Path $pitFolder 'source_plan.json')
Copy-Item -LiteralPath $PSCommandPath -Destination (Join-Path $pitFolder 'capture-execution-costs.ps1')
$pitHandler=[Net.Http.HttpClientHandler]::new()
$pitHandler.AllowAutoRedirect=$false
$pitHandler.UseCookies=$false
$pitClient=[Net.Http.HttpClient]::new($pitHandler)
$pitClient.Timeout=[TimeSpan]::FromSeconds(25)
$pitClient.DefaultRequestHeaders.UserAgent.ParseAdd('PiT-HAF-Research/0.1')
$pitRows=@()
try {
  foreach ($pitKey in $pitUrls.Keys) {
    $pitResponse=$null
    $pitStream=$null
    $pitMemory=[IO.MemoryStream]::new()
    $pitRow=[ordered]@{id=$pitKey;url=$pitUrls[$pitKey];captured_at=[DateTime]::UtcNow.ToString('o');status='failed';authentication_used=$false;automatic_retries=0;certificate_verification_disabled=$false}
    try {
      $pitResponse=$pitClient.GetAsync($pitUrls[$pitKey],[Net.Http.HttpCompletionOption]::ResponseHeadersRead).GetAwaiter().GetResult()
      $pitRow.http_status=[int]$pitResponse.StatusCode
      if ($pitRow.http_status -ne 200 -or $null -ne $pitResponse.Content.Headers.ContentRange) { throw 'Require complete HTTP 200 without redirect' }
      $pitExpected=$pitResponse.Content.Headers.ContentLength
      if ($pitExpected -gt 8MB) { throw 'Body exceeds budget' }
      $pitRow.content_type=[string]$pitResponse.Content.Headers.ContentType
      $pitEncoding=($pitResponse.Content.Headers.ContentEncoding -join ',')
      $pitRow.content_encoding=if ($pitEncoding) {$pitEncoding} else {'identity'}
      $pitStream=$pitResponse.Content.ReadAsStreamAsync().GetAwaiter().GetResult()
      $pitBuffer=[byte[]]::new(16384)
      $pitDeadline=[DateTime]::UtcNow.AddSeconds(25)
      while ($true) {
        if ([DateTime]::UtcNow -gt $pitDeadline) { throw 'Body deadline exceeded' }
        $pitN=$pitStream.ReadAsync($pitBuffer,0,$pitBuffer.Length).WaitAsync([TimeSpan]::FromSeconds(25)).GetAwaiter().GetResult()
        if ($pitN -eq 0) {break}
        $pitMemory.Write($pitBuffer,0,$pitN)
        if ($pitMemory.Length -gt 8MB) {throw 'Body exceeds budget'}
      }
      if ($null -ne $pitExpected -and $pitExpected -ne $pitMemory.Length) {throw 'Incomplete body'}
      $pitRaw=Join-Path $pitFolder ($pitKey+'.raw')
      [IO.File]::WriteAllBytes($pitRaw,$pitMemory.ToArray())
      $pitRow.status='captured'
      $pitRow.sha256=(Get-FileHash -LiteralPath $pitRaw -Algorithm SHA256).Hash.ToLowerInvariant()
      $pitRow.bytes=$pitMemory.Length
    } catch {$pitRow.error=$_.Exception.Message}
    finally {
      if ($null -ne $pitStream) {$pitStream.Dispose()}
      if ($null -ne $pitResponse) {$pitResponse.Dispose()}
      $pitMemory.Dispose()
    }
    $pitRows+=$pitRow
  }
} finally {$pitClient.Dispose();$pitHandler.Dispose()}
[IO.File]::WriteAllText((Join-Path $pitFolder 'manifest.json'),((@{protocol=$pitPlan.protocol;sources=$pitRows;research_result=$false;no_retries=$true} | ConvertTo-Json -Depth 10)+"`n"),$pitUtf8)
$pitHashes=[ordered]@{}
Get-ChildItem -LiteralPath $pitFolder -File | Sort-Object Name | ForEach-Object {$pitHashes[$_.Name]=(Get-FileHash -LiteralPath $_.FullName -Algorithm SHA256).Hash.ToLowerInvariant()}
[IO.File]::WriteAllText((Join-Path $pitFolder 'integrity.json'),((@{files=$pitHashes} | ConvertTo-Json -Depth 10)+"`n"),$pitUtf8)
Write-Output $pitFolder
if (@($pitRows | Where-Object {$_.status -ne 'captured'}).Count -gt 0) {exit 2}
