package kr.sojeol.app;

import android.Manifest;
import android.app.Activity;
import android.app.AlertDialog;
import android.content.DialogInterface;
import android.content.Intent;
import android.content.SharedPreferences;
import android.content.pm.PackageManager;
import android.net.Uri;
import android.net.http.SslError;
import android.os.Bundle;
import android.webkit.PermissionRequest;
import android.webkit.SslErrorHandler;
import android.webkit.ValueCallback;
import android.webkit.WebChromeClient;
import android.webkit.WebResourceError;
import android.webkit.WebResourceRequest;
import android.webkit.WebSettings;
import android.webkit.WebView;
import android.webkit.WebViewClient;
import android.widget.EditText;

import java.util.ArrayList;
import java.util.List;

/** 소절이 앱: PC에서 mobile/serve_lan.ps1로 띄운 소절이 서버를 여는 WebView 한 장 (LLM 키는 PC에만 있음). */
public class MainActivity extends Activity {
    private static final int REQ_PERM = 1, REQ_FILE = 2;
    private WebView web;
    private SharedPreferences prefs;
    private PermissionRequest pendingPerm;
    private ValueCallback<Uri[]> fileCb;

    @Override
    protected void onCreate(Bundle saved) {
        super.onCreate(saved);
        prefs = getSharedPreferences("sojeol", MODE_PRIVATE);
        web = new WebView(this);
        setContentView(web);
        WebSettings s = web.getSettings();
        s.setJavaScriptEnabled(true);
        s.setDomStorageEnabled(true);
        s.setMediaPlaybackRequiresUserGesture(false);

        web.setWebViewClient(new WebViewClient() {
            @Override
            public void onReceivedSslError(WebView v, SslErrorHandler h, SslError e) {
                // PC의 자체 서명 인증서: 사용자가 넣은 소절이 서버 주소에서만 허용, 다른 사이트는 거부
                String host = Uri.parse(e.getUrl()).getHost();
                if (host != null && host.equals(Uri.parse(server()).getHost())) h.proceed(); else h.cancel();
            }

            @Override
            public void onReceivedError(WebView v, WebResourceRequest r, WebResourceError err) {
                if (r.isForMainFrame()) askServer("연결하지 못했어요. PC에서 serve_lan.ps1이 켜져 있는지, 같은 Wi-Fi인지 확인해 주세요.");
            }
        });

        web.setWebChromeClient(new WebChromeClient() {
            @Override
            public void onPermissionRequest(PermissionRequest r) {  // 마이크·카메라: 안드로이드 권한을 받은 뒤 웹에 허락
                pendingPerm = r;
                requestPermissions(new String[]{Manifest.permission.RECORD_AUDIO, Manifest.permission.CAMERA}, REQ_PERM);
            }

            @Override
            public boolean onShowFileChooser(WebView v, ValueCallback<Uri[]> cb, FileChooserParams p) {  // 사진·영상 첨부
                if (fileCb != null) fileCb.onReceiveValue(null);
                fileCb = cb;
                try {
                    startActivityForResult(p.createIntent(), REQ_FILE);
                } catch (Exception ex) {
                    fileCb = null;
                    return false;
                }
                return true;
            }
        });

        if (prefs.getString("server", null) == null) askServer("PC에서 serve_lan.ps1을 켠 뒤 창에 나온 주소를 넣어 주세요.");
        else web.loadUrl(server());
    }

    private String server() {
        return prefs.getString("server", getString(R.string.default_server));
    }

    private void askServer(String msg) {
        final EditText in = new EditText(this);
        in.setText(server());
        new AlertDialog.Builder(this).setTitle("소절이 서버 주소").setMessage(msg).setView(in)
                .setPositiveButton("연결", new DialogInterface.OnClickListener() {
                    @Override
                    public void onClick(DialogInterface d, int w) {
                        String url = in.getText().toString().trim();
                        if (!url.startsWith("http")) url = "https://" + url;
                        prefs.edit().putString("server", url).apply();
                        web.loadUrl(url);
                    }
                })
                .setNegativeButton("닫기", new DialogInterface.OnClickListener() {
                    @Override
                    public void onClick(DialogInterface d, int w) {
                        if (web.getUrl() == null) finish();
                    }
                })
                .show();
    }

    @Override
    public void onRequestPermissionsResult(int code, String[] perms, int[] res) {
        if (code != REQ_PERM || pendingPerm == null) return;
        List<String> ok = new ArrayList<>();
        for (String r : pendingPerm.getResources()) {
            String need = PermissionRequest.RESOURCE_AUDIO_CAPTURE.equals(r) ? Manifest.permission.RECORD_AUDIO
                    : PermissionRequest.RESOURCE_VIDEO_CAPTURE.equals(r) ? Manifest.permission.CAMERA : null;
            if (need != null && checkSelfPermission(need) == PackageManager.PERMISSION_GRANTED) ok.add(r);
        }
        if (ok.isEmpty()) pendingPerm.deny(); else pendingPerm.grant(ok.toArray(new String[0]));
        pendingPerm = null;
    }

    @Override
    protected void onActivityResult(int code, int result, Intent data) {
        if (code == REQ_FILE && fileCb != null) {
            fileCb.onReceiveValue(WebChromeClient.FileChooserParams.parseResult(result, data));
            fileCb = null;
        }
    }

    @Override
    public void onBackPressed() {  // 휴대폰 뒤로 가기 = 브라우저 뒤로 가기 (연락망에서 대화로 돌아오기 포함)
        if (web.canGoBack()) { web.goBack(); return; }
        new AlertDialog.Builder(this).setTitle("소절이")
                .setItems(new String[]{"앱 닫기", "서버 주소 바꾸기"}, new DialogInterface.OnClickListener() {
                    @Override
                    public void onClick(DialogInterface d, int i) {
                        if (i == 0) finish(); else askServer("새 주소를 넣어 주세요.");
                    }
                }).show();
    }
}
