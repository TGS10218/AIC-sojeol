# 뭔일 MVP 안드로이드 앱(APK) 빌드. Android Studio·Gradle 없이 JDK + Android build-tools만으로 만듦
# 사용: powershell -ExecutionPolicy Bypass -File mobile\android\build_apk.ps1
# 처음 한 번 도구를 저장소 안 .tools\ (git 제외)에 내려받음: JDK 17 약 180MB, build-tools 34 약 58MB, platform 34 약 64MB
# 내려받으면 Android SDK 이용약관(https://developer.android.com/studio/terms)에 동의한 것으로 봄
# 결과: mobile\dist\sojeol-<버전>.apk (디버그 서명, 개인 휴대폰 설치용)
$ErrorActionPreference = "Stop"
$root = Split-Path (Split-Path $PSScriptRoot); Set-Location $root
$tools = "$root\.tools"; $dl = "$tools\dl"; New-Item -ItemType Directory -Force $dl | Out-Null

function Get-Tool($url, $file, $sha, $algo) {
    $path = "$dl\$file"
    if (-not (Test-Path $path)) { Write-Host "내려받는 중: $url"; Invoke-WebRequest $url -OutFile $path -UseBasicParsing }
    $got = (Get-FileHash $path -Algorithm $algo).Hash.ToLower()
    if ($got -ne $sha.ToLower()) { Remove-Item $path; throw "$file 체크섬이 맞지 않아 지웠어요. 다시 실행해 주세요." }
    return $path
}
function Expand-Once($zip, $dest) {  # 압축 안의 최상위 폴더 경로를 돌려줌 (옮기지 않음: 백신 검사 중이면 이동이 막힘)
    if (-not (Test-Path $dest)) {
        try { Expand-Archive $zip $dest -Force } catch { Remove-Item $dest -Recurse -Force -ErrorAction SilentlyContinue; throw }
    }
    return (Get-ChildItem $dest -Directory | Select-Object -First 1).FullName
}

# 1. 도구 (체크섬: JDK는 Microsoft 공개 sha256, Android는 dl.google.com repository2-3.xml의 sha1)
$ProgressPreference = "SilentlyContinue"
# 체크섬 파일은 application/octet-stream이라 PowerShell 5가 바이트 배열로 읽음 → 파일로 받아 글로 읽음
Invoke-WebRequest "https://aka.ms/download-jdk/microsoft-jdk-17-windows-x64.zip.sha256sum.txt" -OutFile "$dl\jdk17.sha256" -UseBasicParsing
$jdkSha = ((Get-Content "$dl\jdk17.sha256" -Raw).Trim() -split "\s+")[0]
$jdk = Expand-Once (Get-Tool "https://aka.ms/download-jdk/microsoft-jdk-17-windows-x64.zip" "jdk17.zip" $jdkSha "SHA256") "$tools\jdk"
$bt = Expand-Once (Get-Tool "https://dl.google.com/android/repository/build-tools_r34-windows.zip" "build-tools.zip" `
    "62cfde1b6fcc3ad12a4d2ba1b537e752768bfd47" "SHA1") "$tools\build-tools"
$plat = Expand-Once (Get-Tool "https://dl.google.com/android/repository/platform-34-ext12_r01.zip" "platform.zip" `
    "ba80ccbcc29b29f25ac926a08c0b2777f0bce842" "SHA1") "$tools\platform"
$env:JAVA_HOME = $jdk; $env:Path = "$jdk\bin;$env:Path"
$jar = "$plat\android.jar"

# 2. 버전·기본 서버 주소 (pyproject.toml의 version, 이 PC의 지금 네트워크 주소)
$ver = (Select-String -Path pyproject.toml -Pattern '^version = "(.+)"').Matches[0].Groups[1].Value
$p = $ver.Split("."); $code = [int]$p[0] * 10000 + [int]$p[1] * 100 + [int]$p[2]
$ip = (Get-NetIPConfiguration | Where-Object { $_.IPv4DefaultGateway -and $_.NetAdapter.Status -eq "Up" } |
       Select-Object -First 1).IPv4Address.IPAddress
$src = "$root\mobile\android"; $b = "$root\mobile\android\build"
if (Test-Path $b) { Remove-Item $b -Recurse -Force }
New-Item -ItemType Directory -Force "$b\res\values", "$b\gen", "$b\obj", "$b\dex" | Out-Null
Copy-Item "$src\res\*" "$b\res" -Recurse
$xml = "<?xml version=`"1.0`" encoding=`"utf-8`"?>`n<resources>`n  <string name=`"app_name`">뭔일</string>`n" +
       "  <string name=`"default_server`">https://${ip}:7860</string>`n</resources>`n"
[IO.File]::WriteAllText("$b\res\values\strings.xml", $xml, (New-Object Text.UTF8Encoding $false))

# 3. 리소스 → 코드 → dex → 정렬 → 서명 (도구들이 안내 글을 stderr에 써서 PowerShell 5가 오류로 오인함 → 종료 코드로만 판단)
$ErrorActionPreference = "Continue"
& "$bt\aapt2.exe" compile --dir "$b\res" -o "$b\res.zip"; if ($LASTEXITCODE) { throw "aapt2 compile 실패" }
& "$bt\aapt2.exe" link -o "$b\base.apk" -I $jar --manifest "$src\AndroidManifest.xml" --java "$b\gen" `
    --min-sdk-version 24 --target-sdk-version 34 --version-code $code --version-name $ver "$b\res.zip"
if ($LASTEXITCODE) { throw "aapt2 link 실패" }
$java = Get-ChildItem "$src\src", "$b\gen" -Recurse -Filter *.java | ForEach-Object FullName
& javac -encoding UTF-8 -source 8 -target 8 -bootclasspath $jar -nowarn -d "$b\obj" $java; if ($LASTEXITCODE) { throw "javac 실패" }
$classes = Get-ChildItem "$b\obj" -Recurse -Filter *.class | ForEach-Object FullName
& "$bt\d8.bat" --lib $jar --min-api 24 --release --output "$b\dex" $classes; if ($LASTEXITCODE) { throw "d8 실패" }
& jar uf "$b\base.apk" -C "$b\dex" classes.dex; if ($LASTEXITCODE) { throw "jar 실패" }
& "$bt\zipalign.exe" -p -f 4 "$b\base.apk" "$b\aligned.apk"; if ($LASTEXITCODE) { throw "zipalign 실패" }
$ks = "$tools\debug.keystore"
if (-not (Test-Path $ks)) {
    & keytool -genkeypair -keystore $ks -storepass android -keypass android -alias sojeol -keyalg RSA -keysize 2048 `
        -validity 10000 -dname "CN=Mwonil MVP Debug" 2>&1 | Out-Null
    if ($LASTEXITCODE) { throw "keytool 실패" }
}
New-Item -ItemType Directory -Force "$root\mobile\dist" | Out-Null
$out = "$root\mobile\dist\sojeol-$ver.apk"
& "$bt\apksigner.bat" sign --ks $ks --ks-pass pass:android --out $out "$b\aligned.apk"; if ($LASTEXITCODE) { throw "apksigner 실패" }
& "$bt\apksigner.bat" verify $out; if ($LASTEXITCODE) { throw "서명 확인 실패" }
Write-Host ""
Write-Host "완성: $out ($([math]::Round((Get-Item $out).Length / 1KB)) KB), 기본 서버 https://${ip}:7860" -ForegroundColor Green
