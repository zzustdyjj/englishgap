package com.mindgap.iris;

import android.Manifest;
import android.content.Context;
import android.content.Intent;
import android.content.pm.PackageManager;
import android.net.Uri;
import android.os.Build;
import android.provider.Settings;

import androidx.core.app.ActivityCompat;
import androidx.core.content.ContextCompat;

import com.getcapacitor.JSObject;
import com.getcapacitor.Plugin;
import com.getcapacitor.PluginCall;
import com.getcapacitor.PluginMethod;
import com.getcapacitor.annotation.CapacitorPlugin;

/**
 * 网页里调用：Capacitor.Plugins.Iris.start() / stop()（前台服务）、audioRoute()（声音走扩声器还是耳机）、setState()（悬浮窗的样子）、
 * overlay() / requestOverlay()（悬浮窗权限）；悬浮窗上点的操作以 "bubble" 事件发回网页。
 * 别的应用分享过来的截图、链接：发 "share" 事件，网页再调 takeShare() 取走（见 ShareInbox）。
 */
@CapacitorPlugin(name = "Iris")
public class IrisPlugin extends Plugin {

    private static IrisPlugin instance;

    @Override
    public void load() {
        instance = this;
        if (ShareInbox.hasPending()) shareArrived();
    }

    /** 有分享进来了：通知网页来取（网页还没开始听就先留着，开始听时补发）。 */
    static void shareArrived() {
        if (instance == null) return;
        instance.notifyListeners("share", new JSObject(), true);
    }

    @PluginMethod
    public void takeShare(PluginCall call) {
        JSObject s = ShareInbox.take();
        call.resolve(s == null ? new JSObject() : s);
    }

    /** 悬浮窗上点了暂停 / 继续 / 结束：告诉网页。 */
    static void emit(String action) {
        if (instance == null) return;
        JSObject data = new JSObject();
        data.put("action", action);
        instance.notifyListeners("bubble", data, true);
    }

    @PluginMethod
    public void setState(PluginCall call) {
        BubbleManager.setState(call.getString("state", "awake"));
        call.resolve();
    }

    @PluginMethod
    public void insets(PluginCall call) {
        JSObject r = new JSObject();
        r.put("top", MainActivity.insetTop);
        r.put("bottom", MainActivity.insetBottom);
        call.resolve(r);
    }

    @PluginMethod
    public void barStyle(PluginCall call) {
        if (getActivity() instanceof MainActivity) ((MainActivity) getActivity()).setBarStyle(call.getBoolean("dark", true));
        call.resolve();
    }

    @PluginMethod
    public void overlay(PluginCall call) {
        JSObject r = new JSObject();
        r.put("granted", Settings.canDrawOverlays(getContext()));
        call.resolve(r);
    }

    @PluginMethod
    public void requestOverlay(PluginCall call) {
        Intent i = new Intent(Settings.ACTION_MANAGE_OVERLAY_PERMISSION, Uri.parse("package:" + getContext().getPackageName()));
        i.addFlags(Intent.FLAG_ACTIVITY_NEW_TASK);
        getContext().startActivity(i);
        call.resolve();
    }

    @PluginMethod
    public void start(PluginCall call) {
        Context ctx = getContext();
        // 安卓 14 起，类型为麦克风的前台服务必须在已经有麦克风权限时才能启动（网页 getUserMedia 时已经问过）
        if (ContextCompat.checkSelfPermission(ctx, Manifest.permission.RECORD_AUDIO) != PackageManager.PERMISSION_GRANTED) {
            call.reject("还没有麦克风权限");
            return;
        }
        if (Build.VERSION.SDK_INT >= 33
            && ContextCompat.checkSelfPermission(ctx, Manifest.permission.POST_NOTIFICATIONS) != PackageManager.PERMISSION_GRANTED) {
            ActivityCompat.requestPermissions(getActivity(), new String[] { Manifest.permission.POST_NOTIFICATIONS }, 7);
        }
        try {
            ContextCompat.startForegroundService(ctx, new Intent(ctx, IrisService.class));
            call.resolve();
        } catch (Exception e) {
            call.reject("后台对话没能开启：" + e.getMessage());
        }
    }

    @PluginMethod
    public void stop(PluginCall call) {
        getContext().stopService(new Intent(getContext(), IrisService.class));
        AudioRoute.call(getContext(), false);
        call.resolve();
    }

    /** App 的版本号（设置页最下面显示）。 */
    @PluginMethod
    public void appInfo(PluginCall call) {
        JSObject r = new JSObject();
        try {
            android.content.pm.PackageInfo p = getContext().getPackageManager().getPackageInfo(getContext().getPackageName(), 0);
            r.put("version", p.versionName);
        } catch (Exception e) {
            r.put("version", "");
        }
        call.resolve(r);
    }

    /** 轻震动：tick 点选、confirm 开始通话。用系统的触感反馈（跟着系统“触感反馈”开关走，不需要权限）。 */
    @PluginMethod
    public void haptic(PluginCall call) {
        String kind = call.getString("kind", "tick");
        int type = "confirm".equals(kind) && android.os.Build.VERSION.SDK_INT >= 30
            ? android.view.HapticFeedbackConstants.CONFIRM : android.view.HapticFeedbackConstants.CLOCK_TICK;
        getActivity().runOnUiThread(() -> getBridge().getWebView().performHapticFeedback(type));
        call.resolve();
    }

    /** 通话开始 / 结束：声音一律走扩声器，戴耳机走耳机（见 AudioRoute）。 */
    @PluginMethod
    public void audioRoute(PluginCall call) {
        AudioRoute.call(getContext(), Boolean.TRUE.equals(call.getBoolean("call", false)));
        call.resolve();
    }
}
