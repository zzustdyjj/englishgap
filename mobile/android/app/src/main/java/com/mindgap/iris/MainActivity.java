package com.mindgap.iris;

import android.os.Bundle;
import android.webkit.WebView;

import androidx.core.view.WindowCompat;
import androidx.core.view.WindowInsetsControllerCompat;

import com.getcapacitor.BridgeActivity;

public class MainActivity extends BridgeActivity {

    @Override
    public void onCreate(Bundle savedInstanceState) {
        registerPlugin(IrisPlugin.class);
        super.onCreate(savedInstanceState);
        // 状态栏和底部导航条后面是 App 的深色，上面的图标用白色
        getWindow().getDecorView().setBackgroundColor(0xFF0E0C12);
        WindowInsetsControllerCompat bars = WindowCompat.getInsetsController(getWindow(), getWindow().getDecorView());
        bars.setAppearanceLightStatusBars(false);
        bars.setAppearanceLightNavigationBars(false);
    }

    @Override
    public void onPause() {
        super.onPause();
        // Iris 醒着（前台服务在跑）时切到后台：让 WebView 照常运行，录音和对话不停
        if (IrisService.running && getBridge() != null) {
            WebView webView = getBridge().getWebView();
            webView.onResume();
            webView.resumeTimers();
            BubbleManager.show(this); // 屏幕边上浮一个小 Iris：还在通话中
        }
    }

    @Override
    public void onResume() {
        super.onResume();
        BubbleManager.hide();
    }
}
