# 휴대폰(같은 Wi-Fi)에서 소절이에 접속하도록 HTTPS로 띄움. 휴대폰 브라우저와 APK 모두 이 서버에 붙음
# 사용: powershell -ExecutionPolicy Bypass -File mobile\serve_lan.ps1
# 주의: 같은 네트워크의 다른 기기도 이 주소로 들어올 수 있음 (대화 목록 포함). 검토가 끝나면 창을 닫아 끄기
$ErrorActionPreference = "Stop"
Set-Location (Split-Path $PSScriptRoot)
$ip = (Get-NetIPConfiguration | Where-Object { $_.IPv4DefaultGateway -and $_.NetAdapter.Status -eq "Up" } |
       Select-Object -First 1).IPv4Address.IPAddress
if (-not $ip) { throw "네트워크 주소를 찾지 못했어요. Wi-Fi나 유선 연결을 확인해 주세요." }
$dir = "data/cert"; New-Item -ItemType Directory -Force $dir | Out-Null
$crt = "$dir/sojeol-$ip.crt"; $key = "$dir/sojeol-$ip.key"
if (-not (Test-Path $crt)) {  # 주소가 바뀌면 그 주소용 인증서를 새로 만듦 (1년)
    $openssl = (Get-Command openssl -ErrorAction SilentlyContinue).Source
    if (-not $openssl) { $openssl = "C:\Program Files\Git\usr\bin\openssl.exe" }  # Git for Windows에 들어 있음
    $ErrorActionPreference = "Continue"  # openssl은 진행 표시를 stderr에 써서, PowerShell 5가 오류로 오인함
    & $openssl req -x509 -newkey rsa:2048 -nodes -days 365 -subj "/CN=sojeol-dev" `
        -addext "subjectAltName=IP:$ip,DNS:localhost" -keyout $key -out $crt 2>&1 | Out-Null
    $ErrorActionPreference = "Stop"
    if ($LASTEXITCODE -ne 0 -or -not (Test-Path $crt)) { throw "인증서를 만들지 못했어요 (openssl)." }
}
$env:SOJEOL_HOST = "0.0.0.0"; $env:SOJEOL_CERT = $crt; $env:SOJEOL_KEY = $key
if (-not $env:SOJEOL_PORT) { $env:SOJEOL_PORT = "7860" }
Write-Host ""
Write-Host "휴대폰 주소: https://${ip}:$($env:SOJEOL_PORT)" -ForegroundColor Green
Write-Host "처음 한 번 '연결이 비공개로 설정되어 있지 않습니다' 경고가 나오면 [고급] → [계속]을 눌러 주세요."
Write-Host "Windows 방화벽 창이 뜨면 '개인 네트워크'만 허용해 주세요."
Write-Host ""
uv run --env-file .env python -m sojeol.app
