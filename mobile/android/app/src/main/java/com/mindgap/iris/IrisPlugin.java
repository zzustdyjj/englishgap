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
import com.getcapacitor.annotation.Permission;
import com.getcapacitor.annotation.PermissionCallback;
import com.getcapacitor.PermissionState;

/**
 * 网页里调用：Capacitor.Plugins.Iris.start() / stop()（前台服务）、audioRoute()（声音走扩声器还是耳机）、setState()（悬浮窗的样子）、
 * overlay() / requestOverlay()（悬浮窗权限）；悬浮窗上点的操作以 "bubble" 事件发回网页。
 * 别的应用分享过来的截图、链接：发 "share" 事件，网页再调 takeShare() 取走（见 ShareInbox）。
 */
@CapacitorPlugin(name = "Iris", permissions = {@Permission(alias="microphone", strings={Manifest.permission.RECORD_AUDIO})})
public class IrisPlugin extends Plugin {

    private static IrisPlugin instance;
    private static volatile boolean edgeListening;
    static volatile int recordSession=-1;
    private static PluginCall recordingCall;
    static boolean webReady(){return instance!=null && edgeListening;}
    static void keepWebRunning(){
        if(instance==null)return;
        instance.getActivity().runOnUiThread(()->{if(instance!=null){instance.getBridge().getWebView().onResume();instance.getBridge().getWebView().resumeTimers();}});
    }

    static void resetConversation(Context context){
        edgeListening=false;cancelRecording();EdgeInbox.clear();CaptureActivity.cancelCurrent();
        context.stopService(new Intent(context,IrisService.class));BubbleManager.setState("sleep");
    }
    @Override protected void handleOnDestroy(){resetConversation(getContext());instance=null;super.handleOnDestroy();}

    @PluginMethod public void setDrawerEdge(PluginCall call) {
        boolean enabled = call.getBoolean("enabled", true);
        getActivity().runOnUiThread(() -> {
            ((MainActivity) getActivity()).setDrawerEdgeEnabled(enabled);
            call.resolve();
        });
    }

    @PluginMethod public void edgeListening(PluginCall call){edgeListening=true;call.resolve();}
    static void edgeArrived(){if(instance!=null)instance.notifyListeners("edge",new JSObject(),true);}
    static void cancelEdge(int id){cancelEdge(id,null);}
    static void cancelEdge(int id,String error){if(instance!=null){JSObject data=new JSObject();data.put("id",id);if(error!=null)data.put("error",error);instance.notifyListeners("edgeCancel",data,true);}}
    @PluginMethod public void edgePending(PluginCall call){JSObject result=new JSObject();result.put("pending",CaptureActivity.active());call.resolve(result);}
    @PluginMethod public void takeEdge(PluginCall call){JSObject value=EdgeInbox.take();call.resolve(value==null?new JSObject():value);}
    @PluginMethod public void edgeReady(PluginCall call){
        int id=call.getInt("id",0);boolean success=call.getBoolean("success",false);String error=call.getString("error");
        boolean cancelled=call.getBoolean("cancelled",false);
        getActivity().runOnUiThread(()->{if(cancelled)CaptureActivity.cancel(id);else CaptureActivity.ready(id,success,error);});call.resolve();
    }
    @PluginMethod public void edge(PluginCall call){
        Boolean enable=call.getBoolean("enabled");
        if(enable!=null)getActivity().runOnUiThread(()->EdgeService.enable(getContext(),enable));
        JSObject result=new JSObject();result.put("enabled",enable==null?EdgeService.enabled(getContext()):enable);result.put("granted",Settings.canDrawOverlays(getContext()));call.resolve(result);
    }
    @PluginMethod public void record(PluginCall call){
        getActivity().runOnUiThread(()->{
            if(recordingCall!=null)recordingCall.reject("录音请求已被替换");
            recordSession=call.getInt("session",0);recordingCall=call;
            IrisService.captureOwner=call.getInt("edgeId",0);
            if(getPermissionState("microphone")!=PermissionState.GRANTED)requestPermissionForAlias("microphone",call,"microphonePermission");
            else startNativeRecording(call);
        });
    }
    @PermissionCallback private void microphonePermission(PluginCall call){
        if(recordingCall!=call)return;
        if(getPermissionState("microphone")==PermissionState.GRANTED)startNativeRecording(call);
        else {recordingCall=null;recordSession=-1;call.reject("没有麦克风权限");}
    }
    private void startNativeRecording(PluginCall call){
        getActivity().runOnUiThread(()->{
            if(recordingCall!=call)return;
            try{ContextCompat.startForegroundService(getContext(),new Intent(getContext(),IrisService.class).setAction("record").putExtra("session",recordSession));}
            catch(RuntimeException e){recordingCall=null;call.reject("后台录音没能开启，请回到 App 重试");}
        });
    }
    static void recordingReady(int session){
        if(recordSession!=session||recordingCall==null)return;
        JSObject result=new JSObject();result.put("rate",NativeMicrophone.RATE);recordingCall.resolve(result);recordingCall=null;
    }
    static void recordingFailed(String error){
        if(recordingCall!=null){recordingCall.reject(error);recordingCall=null;}
        if(instance!=null){JSObject data=new JSObject();data.put("error",error);instance.notifyListeners("microphoneError",data);}
    }
    static void audioFrame(int session,String pcm){
        if(instance==null||recordSession!=session)return;
        JSObject frame=new JSObject();frame.put("session",session);frame.put("data",pcm);instance.notifyListeners("microphone",frame);
    }
    @PluginMethod public void stopRecord(PluginCall call){
        int session=call.getInt("session",-1);
        getActivity().runOnUiThread(()->{if(recordSession==session){cancelRecording();getContext().stopService(new Intent(getContext(),IrisService.class));}});call.resolve();
    }
    private static void cancelRecording(){
        recordSession=-1;if(recordingCall!=null){recordingCall.reject("通话已结束");recordingCall=null;}NativeMicrophone.stop();
    }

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
        getActivity().runOnUiThread(()->{cancelRecording();getContext().stopService(new Intent(getContext(), IrisService.class));AudioRoute.call(getContext(),false);call.resolve();});
    }

    /** App 的版本号（设置页最下面显示）。 */
    @PluginMethod
    public void appInfo(PluginCall call) {
        JSObject r = new JSObject();
        r.put("edgeAssistant",true);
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
