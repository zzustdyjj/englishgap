package com.mindgap.iris;

import android.content.Intent;
import android.graphics.Color;
import android.graphics.Rect;
import android.os.Bundle;
import android.webkit.WebView;
import android.webkit.RenderProcessGoneDetail;
import android.util.Log;
import androidx.webkit.WebViewCompat;
import androidx.webkit.WebViewFeature;
import java.io.BufferedReader;
import java.io.InputStreamReader;
import java.io.IOException;
import java.util.Arrays;
import java.util.HashSet;

import androidx.activity.OnBackPressedCallback;
import androidx.core.graphics.Insets;
import androidx.core.view.ViewCompat;
import androidx.core.view.WindowCompat;
import androidx.core.view.WindowInsetsCompat;
import androidx.core.view.WindowInsetsControllerCompat;

import com.getcapacitor.BridgeActivity;
import com.getcapacitor.WebViewListener;

public class MainActivity extends BridgeActivity {
    static volatile boolean visible;
    private boolean drawerEdgeEnabled = true;

    void setDrawerEdgeEnabled(boolean enabled) {
        drawerEdgeEnabled = enabled;
        updateDrawerEdge(getBridge().getWebView());
    }

    private void updateDrawerEdge(WebView view) {
        if (!drawerEdgeEnabled) {
            ViewCompat.setSystemGestureExclusionRects(view, java.util.Collections.emptyList());
            return;
        }
        float density = getResources().getDisplayMetrics().density;
        int band = Math.min(view.getHeight(), (int) (200 * density));
        int y = (view.getHeight() - band) / 2;
        ViewCompat.setSystemGestureExclusionRects(view, java.util.Collections.singletonList(
                new Rect(0, y, (int) (40 * density), y + band)));
    }

    /** 状态栏、底部导航条的高度（dp）：网页按它留白，内容铺满全屏但不被挡住。 */
    static volatile float insetTop = 0, insetBottom = 0;

    @Override
    public void onCreate(Bundle savedInstanceState) {
        registerPlugin(IrisPlugin.class);
        super.onCreate(savedInstanceState);
        // 铺满全屏：状态栏、导航条透明，后面就是页面自己的颜色（侧边栏打开时就是侧边栏的颜色）
        WindowCompat.setDecorFitsSystemWindows(getWindow(), false);
        getWindow().setStatusBarColor(Color.TRANSPARENT);
        getWindow().setNavigationBarColor(Color.TRANSPARENT);
        setBarStyle(true);
        preferHighRefreshRate();
        WebView webView = getBridge().getWebView();
        if (WebViewFeature.isFeatureSupported(WebViewFeature.DOCUMENT_START_SCRIPT)) {
            try (BufferedReader reader = new BufferedReader(new InputStreamReader(
                    getAssets().open("pronunciation-player.js"), "UTF-8"))) {
                StringBuilder script = new StringBuilder();
                String line;
                while ((line = reader.readLine()) != null) script.append(line).append('\n');
                WebViewCompat.addDocumentStartJavaScript(webView, script.toString(),
                        new HashSet<>(Arrays.asList("https://player.bilibili.com", "https://www.bilibili.com")));
            } catch (IOException e) {
                Log.w("Saturn", "Pronunciation media integration unavailable", e);
            }
        }
        getBridge().addWebViewListener(new WebViewListener(){
            @Override public void onPageStarted(WebView view){drawerEdgeEnabled = true; updateDrawerEdge(view); IrisPlugin.resetConversation(MainActivity.this);}
            @Override public boolean onRenderProcessGone(WebView view,RenderProcessGoneDetail detail){IrisPlugin.resetConversation(MainActivity.this);return false;}
        });
        webView.getSettings().setMediaPlaybackRequiresUserGesture(false);
        if (android.os.Build.VERSION.SDK_INT >= 26) webView.setRendererPriorityPolicy(WebView.RENDERER_PRIORITY_IMPORTANT, false);
        ViewCompat.setOnApplyWindowInsetsListener(webView, (v, insets) -> {
            Insets bars = insets.getInsets(WindowInsetsCompat.Type.systemBars() | WindowInsetsCompat.Type.displayCutout());
            float d = getResources().getDisplayMetrics().density;
            insetTop = bars.top / d;
            insetBottom = bars.bottom / d;
            // 铺满全屏时弹出输入法网页不会变矮：把输入法的高度告诉网页，输入框自己抬到输入法上面
            float ime = insets.getInsets(WindowInsetsCompat.Type.ime()).bottom / d;
            v.post(() -> ((WebView) v).evaluateJavascript(
                "document.documentElement.style.setProperty('--sat','" + insetTop + "px');"
                    + "document.documentElement.style.setProperty('--sab','" + insetBottom + "px');"
                    + "document.documentElement.style.setProperty('--kb','" + ime + "px');", null));
            return insets;
        });
        // 手势导航下，从屏幕左边缘往右划是系统“返回”，网页收不到，拉不出功能栏。
        // 左边缘中间这一段让给 App：从这里划进来就是拉抽屉（系统每条边最多让出 200dp）
        webView.addOnLayoutChangeListener((v, l, t, r, b, oldL, oldT, oldR, oldB) -> updateDrawerEdge(webView));
        ShareInbox.accept(this, getIntent()); // 从别的应用"分享到 Iris English"打开的
        // 系统返回（左右边缘往里划）：交给网页——先收抽屉、关土星、回到 Iris；网页说“已经在最外面了”，就退到后台（不关掉，对话不断）
        getOnBackPressedDispatcher().addCallback(this, new OnBackPressedCallback(true) {
            @Override
            public void handleOnBackPressed() {
                getBridge().getWebView().evaluateJavascript("window.irisBack ? window.irisBack() : false", value -> {
                    if (!"true".equals(value)) moveTaskToBack(true);
                });
            }
        });
    }

    /** 已经开着时又有分享进来（launchMode=singleTask，不会新开一个）。 */
    @Override
    protected void onNewIntent(Intent intent) {
        super.onNewIntent(intent);
        ShareInbox.accept(this, intent);
    }

    /**
     * 屏幕支持 90/120Hz 时向系统要最高的那档（分辨率不变）。不要的话很多手机（比如 OPPO）给普通 App 只开 60Hz，
     * 手指在屏幕上时才临时提到 90Hz：按返回、点按钮触发的动画都只有 60 帧，和 iPhone 比就是“不够顺”。
     * 系统仍可以在省电模式、发热时自己降下来。
     */
    void preferHighRefreshRate() {
        if (android.os.Build.VERSION.SDK_INT < 23) return;
        android.view.Display display = getWindowManager().getDefaultDisplay();
        android.view.Display.Mode cur = display.getMode(), best = cur;
        for (android.view.Display.Mode m : display.getSupportedModes()) {
            if (m.getPhysicalWidth() == cur.getPhysicalWidth() && m.getPhysicalHeight() == cur.getPhysicalHeight()
                    && m.getRefreshRate() > best.getRefreshRate() + 0.5f) best = m;
        }
        android.view.WindowManager.LayoutParams lp = getWindow().getAttributes();
        if (lp.preferredDisplayModeId == best.getModeId()) return;
        lp.preferredDisplayModeId = best.getModeId();
        getWindow().setAttributes(lp);
    }

    /** 深色主题：状态栏图标用白色；浅色主题：用黑色。 */
    void setBarStyle(boolean dark) {
        runOnUiThread(() -> {
            getWindow().getDecorView().setBackgroundColor(dark ? 0xFF0E0C12 : 0xFFF6F2EE);
            WindowInsetsControllerCompat bars = WindowCompat.getInsetsController(getWindow(), getWindow().getDecorView());
            bars.setAppearanceLightStatusBars(!dark);
            bars.setAppearanceLightNavigationBars(!dark);
        });
    }

    @Override
    public void onPause() {
        visible = false;
        super.onPause();
        // WebView 隔一阵才把 Cookie 写进存储：刚登录完 App 就被系统杀掉的话，登录会丢。切到后台时马上写
        android.webkit.CookieManager.getInstance().flush();
        // Iris 醒着（前台服务在跑）时切到后台：让 WebView 照常运行，录音和对话不停
        if (IrisService.running && getBridge() != null) {
            WebView webView = getBridge().getWebView();
            webView.onResume();
            webView.resumeTimers();
        }
        EdgeService.refresh(this);
    }

    @Override
    public void onResume() {
        visible = true;
        super.onResume();
        preferHighRefreshRate(); // 有的系统切回来会把刷新率重置
        BubbleManager.hide();
        EdgeService.ensure(this);
    }
}
