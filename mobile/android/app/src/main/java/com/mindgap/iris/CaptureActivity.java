package com.mindgap.iris;

import android.Manifest;
import android.app.Activity;
import android.content.*;
import android.content.pm.PackageManager;
import android.graphics.Color;
import android.media.projection.*;
import android.os.*;
import android.view.WindowManager;
import android.widget.Toast;
import androidx.core.content.ContextCompat;
import java.lang.ref.WeakReference;

/** User-invoked transparent permission host; keeps the source app visible underneath. */
public class CaptureActivity extends Activity {
    private static WeakReference<CaptureActivity> current=new WeakReference<>(null);
    private static int sequence;
    private int request;
    private int originalSession;
    private boolean screenshot,hadCall,wasMuted,warming,delivered,finished;
    private final Handler main=new Handler(Looper.getMainLooper());
    private final Runnable timeout=()->fail("准备对话超时，请回到 App 后重试");
    static boolean active(){return current.get()!=null;}
    static void launch(Context c,boolean screenshot){
        if(active())return;
        c.startActivity(new Intent(c,CaptureActivity.class).putExtra("screenshot",screenshot).addFlags(Intent.FLAG_ACTIVITY_NEW_TASK));
    }
    @Override public void onCreate(Bundle state){
        super.onCreate(state);current=new WeakReference<>(this);request=++sequence;
        getWindow().clearFlags(WindowManager.LayoutParams.FLAG_DIM_BEHIND);
        getWindow().setStatusBarColor(Color.TRANSPARENT);getWindow().setNavigationBarColor(Color.TRANSPARENT);
        screenshot=getIntent().getBooleanExtra("screenshot",true);hadCall=IrisService.running;wasMuted=BubbleManager.isMuted();
        originalSession=IrisPlugin.recordSession;
        BubbleManager.hide();
        if(!IrisPlugin.webReady()){
            Toast.makeText(this,"请先打开 Saturn，完成页面加载后再试",Toast.LENGTH_LONG).show();finish();
            startActivity(new Intent(this,MainActivity.class).addFlags(Intent.FLAG_ACTIVITY_REORDER_TO_FRONT));return;
        }
        if(hadCall)IrisPlugin.emit("pause");
        if(ContextCompat.checkSelfPermission(this,Manifest.permission.RECORD_AUDIO)!=PackageManager.PERMISSION_GRANTED)requestPermissions(new String[]{Manifest.permission.RECORD_AUDIO},42);
        else begin();
    }
    private void begin(){
        if(screenshot){
            MediaProjectionManager manager=getSystemService(MediaProjectionManager.class);
            Intent permission=Build.VERSION.SDK_INT>=34?manager.createScreenCaptureIntent(MediaProjectionConfig.createConfigForDefaultDisplay()):manager.createScreenCaptureIntent();
            startActivityForResult(permission,43);
        }else prepare(null);
    }
    @Override public void onRequestPermissionsResult(int code,String[] names,int[] grants){
        super.onRequestPermissionsResult(code,names,grants);
        if(code==42){if(grants.length>0&&grants[0]==PackageManager.PERMISSION_GRANTED)begin();else fail("没有麦克风权限，未开启收音");}
    }
    @Override protected void onActivityResult(int code,int result,Intent data){
        super.onActivityResult(code,result,data);
        if(code!=43)return;
        if(result!=RESULT_OK||data==null){fail(null);return;}
        try{ContextCompat.startForegroundService(this,new Intent(this,ScreenCaptureService.class).putExtra("result",result).putExtra("data",data).putExtra("request",request));}
        catch(RuntimeException e){fail("没能截取画面，请再试一次");}
    }
    static void captured(int id,String image,String error){
        CaptureActivity a=current.get();if(a==null||a.request!=id||a.finished)return;
        if(error!=null){a.fail(error);return;}a.prepare(image);
    }
    private String image;
    private void prepare(String value){
        image=value;warming=!hadCall;
        // Capture the source first, then foreground the conversation before waiting for WebView/mic.
        if(screenshot){
            try{startActivity(new Intent(this,MainActivity.class).addFlags(Intent.FLAG_ACTIVITY_NEW_TASK|Intent.FLAG_ACTIVITY_REORDER_TO_FRONT));}
            catch(RuntimeException e){fail("没能打开对话，请打开 Saturn 后重试");return;}
        }
        if(warming&&!NativeMicrophone.running()&&IrisPlugin.recordSession<0)IrisService.captureOwner=request;
        main.postDelayed(timeout,15000);
        try{ContextCompat.startForegroundService(this,new Intent(this,IrisService.class).setAction("prepare"));}
        catch(RuntimeException e){fail("后台对话没能开启，请回到 App 重试");}
    }
    static void serviceReady(){CaptureActivity a=current.get();if(a!=null&&!a.finished&&!a.delivered)a.deliver();}
    private void deliver(){delivered=true;EdgeInbox.offer(request,image,hadCall,wasMuted);IrisPlugin.edgeArrived();}
    static void ready(int id,boolean success,String error){
        CaptureActivity a=current.get();if(a==null||a.request!=id||a.finished)return;
        if(!success){a.fail(error==null||error.isEmpty()?"麦克风没能开启，请回到 App 重试":error);return;}
        a.finished=true;a.main.removeCallbacks(a.timeout);
        if(a.screenshot){BubbleManager.setNote("截图已挂上 · 直接说哪里不会");Toast.makeText(a,"截图好了，直接说哪里不会",Toast.LENGTH_SHORT).show();}
        a.finish();
    }
    static void cancel(int id){CaptureActivity a=current.get();if(a!=null&&a.request==id)a.fail(null,false);}
    static void cancelCurrent(){CaptureActivity a=current.get();if(a!=null)a.fail(null,false);}
    private void fail(String message){
        fail(message,true);
    }
    private void fail(String message,boolean restorePreviousCall){
        if(finished)return;finished=true;main.removeCallbacks(timeout);EdgeInbox.clear();IrisPlugin.cancelEdge(request,message);
        stopService(new Intent(this,ScreenCaptureService.class));
        if(warming&&IrisService.captureOwner==request)stopService(new Intent(this,IrisService.class));
        if(restorePreviousCall&&hadCall&&!wasMuted&&NativeMicrophone.running()&&IrisPlugin.recordSession==originalSession)IrisPlugin.emit("resume");
        if(message!=null)Toast.makeText(this,message,Toast.LENGTH_LONG).show();finish();
    }
    @Override public void onBackPressed(){fail(null);}
    @Override protected void onDestroy(){
        if(!finished)fail(null);
        if(current.get()==this)current.clear();main.removeCallbacks(timeout);super.onDestroy();EdgeService.refresh(this);
    }
}
