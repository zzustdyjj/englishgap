package com.mindgap.iris;

import android.Manifest;
import android.content.Context;
import android.content.Intent;
import android.content.pm.PackageManager;
import android.os.Build;

import androidx.core.app.ActivityCompat;
import androidx.core.content.ContextCompat;

import com.getcapacitor.Plugin;
import com.getcapacitor.PluginCall;
import com.getcapacitor.PluginMethod;
import com.getcapacitor.annotation.CapacitorPlugin;

/** 网页里调用：Capacitor.Plugins.Iris.start() / stop()。麦克风开着时启动前台服务，停了就撤掉。 */
@CapacitorPlugin(name = "Iris")
public class IrisPlugin extends Plugin {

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
        call.resolve();
    }
}
