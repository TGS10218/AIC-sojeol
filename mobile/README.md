# 소절이 모바일 이식

- 구조: 소절이 서버(Gradio, LLM 키, 음성 인식)는 PC에서만 돌고, 휴대폰은 브라우저나 앱(WebView)으로 화면만 엶
- 화면 기준: 폭 360px × 높이 800px (StatCounter 2026 모바일 해상도 상위, 갤럭시 대부분), 아이폰 390×844도 확인
- 휴대폰 접속은 HTTPS 필수: 휴대폰 브라우저는 HTTPS에서만 마이크·카메라를 허락함. `serve_lan.ps1`이 자체 서명 인증서를 만들어 씀

## 검토 순서

### 1) PC 웹브라우저

```powershell
uv run --env-file .env python -m sojeol.app
```

- http://localhost:7860 접속, 브라우저 탭 제목이 `소절이 v0.24.1`인지 확인

### 2) PC 모바일 에뮬레이터 (Edge 기기 모드, 설치 없음)

1. 1)처럼 앱을 켜고 Edge로 http://localhost:7860 접속
2. `F12` → `Ctrl+Shift+M` (기기 도구 모음)
3. 위쪽 기기 목록에서 `Galaxy S20 Ultra`(360×800 계열)나 크기 직접 입력 `360 × 800` 선택, 아이폰은 `iPhone 12 Pro`(390×844)
4. `F5`로 새로고침 (휴대폰용 화면 배치가 처음부터 적용되도록)

- 확인할 것: 위에 작업실 그림, 그 아래 색인표 3개(지금 이야기·지난 이야기·소절이와 나), 첫 장의 적는 자리와 "건네기"가 스크롤 없이 보임
- APK는 이 방식으로 실행할 수 없음 (4)에서 휴대폰으로 확인)

### 3) 휴대폰 웹브라우저

1. PC와 휴대폰을 **같은 Wi-Fi**에 연결
2. PC에서 실행

   ```powershell
   powershell -ExecutionPolicy Bypass -File mobile\serve_lan.ps1
   ```

3. 창에 나온 `휴대폰 주소: https://192.168.x.x:7860`을 휴대폰 Chrome·삼성 인터넷에 입력
4. "연결이 비공개로 설정되어 있지 않습니다" 경고 → `고급` → `계속` (PC가 직접 만든 인증서라서 나옴, 처음 한 번)
5. Windows 방화벽 창이 PC에 뜨면 **개인 네트워크만** 허용

- 접속이 안 되면: 교육장·회사 Wi-Fi는 기기끼리 연결을 막는 경우가 많음 → 휴대폰 핫스팟에 PC를 연결해서 다시 시도
- 주의: 켜 둔 동안 같은 네트워크의 다른 기기도 같은 주소로 들어올 수 있음 (대화 목록 포함). 검토가 끝나면 창 닫기

### 4) 휴대폰 앱 (APK)

1. APK 만들기 (처음 한 번 도구 약 300MB를 `.tools\`에 내려받음)

   ```powershell
   powershell -ExecutionPolicy Bypass -File mobile\android\build_apk.ps1
   ```

2. 결과 `mobile\dist\sojeol-<버전>.apk`를 휴대폰으로 옮김 (USB 복사 또는 카카오톡 "나와의 채팅")
3. 휴대폰에서 파일을 눌러 설치. "출처를 알 수 없는 앱" 허용을 물으면 그 앱(파일 관리자·카카오톡)만 허용
4. PC에서 `serve_lan.ps1`을 켠 상태로 앱 실행. 처음에 서버 주소를 물으면 PC 창의 주소 입력 (빌드한 날의 PC 주소가 미리 들어 있음)

- 앱 동작: 마이크·카메라는 처음 쓸 때 안드로이드 권한을 물음, 사진·영상 첨부는 갤러리 열림, 휴대폰 뒤로 가기는 앱 안에서 뒤로 가기
- 서버 주소 바꾸기: 첫 화면에서 뒤로 가기 → `서버 주소 바꾸기`
- 인증서 경고는 사용자가 넣은 서버 주소에서만 넘어가고, 다른 사이트는 막음
- 아이폰: APK는 안드로이드 전용. 아이폰은 3) 브라우저 방식으로 검토

## 파일

| 파일 | 하는 일 |
|---|---|
| `serve_lan.ps1` | 같은 Wi-Fi용 HTTPS로 소절이 실행, 인증서는 `data/cert/` (git 제외) |
| `android/src/.../MainActivity.java` | WebView 앱 본체 (마이크·카메라 권한, 파일 첨부, 뒤로 가기, 서버 주소 저장) |
| `android/AndroidManifest.xml` | 앱 이름·권한, 최소 Android 7.0 (API 24) |
| `android/res/mipmap-*/ic_launcher.png` | 앱 아이콘 (밤 바탕에 음표, 브라우저 탭 아이콘과 같은 모양) |
| `android/build_apk.ps1` | Gradle 없이 JDK + Android build-tools로 APK 빌드, 내려받은 파일은 체크섬 확인 |
