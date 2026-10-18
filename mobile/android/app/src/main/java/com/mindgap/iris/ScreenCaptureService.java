package com.mindgap.iris;

import android.app.*;
import android.content.Intent;
import android.content.pm.ServiceInfo;
import android.graphics.*;
import android.hardware.display.*;
import android.media.*;
import android.media.projection.*;
import android.os.*;
import android.util.*;
import android.view.WindowManager;
import androidx.core.app.NotificationCompat;
import java.io.ByteArrayOutputStream;
import java.nio.ByteBuffer;
import java.util.concurrent.atomic.AtomicBoolean;

/** One consent, one frame; never keep a screen-sharing session open while idle. */
public class ScreenCaptureService extends Service {
    private MediaProjection projection;
    private VirtualDisplay display;
    private ImageReader reader;
    private HandlerThread thread;
    private Handler worker;
    private final Handler main=new Handler(Looper.getMainLooper());
    private final AtomicBoolean done=new AtomicBoolean();
    private int request;
    private long deadline;
    @Override public int onStartCommand(Intent intent,int flags,int startId){
        NotificationManager nm=getSystemService(NotificationManager.class);
        if(Build.VERSION.SDK_INT>=26)nm.createNotificationChannel(new NotificationChannel("saturn-capture","截图提问",NotificationManager.IMPORTANCE_LOW));
        Notification n=new NotificationCompat.Builder(this,"saturn-capture").setSmallIcon(R.drawable.ic_stat_iris).setContentTitle("Saturn English · 正在截取画面").setSilent(true).build();
        if(Build.VERSION.SDK_INT>=29)startForeground(22,n,ServiceInfo.FOREGROUND_SERVICE_TYPE_MEDIA_PROJECTION);else startForeground(22,n);
        if(intent==null){stopSelf();return START_NOT_STICKY;}
        request=intent.getIntExtra("request",0);
        thread=new HandlerThread("saturn-screenshot");thread.start();worker=new Handler(thread.getLooper());
        try{
            Intent permission=Build.VERSION.SDK_INT>=33?intent.getParcelableExtra("data",Intent.class):intent.getParcelableExtra("data");
            projection=getSystemService(MediaProjectionManager.class).getMediaProjection(intent.getIntExtra("result",0),permission);
            projection.registerCallback(new MediaProjection.Callback(){@Override public void onStop(){finish(null,"屏幕获取已取消");}},worker);
            DisplayMetrics metrics=new DisplayMetrics();getSystemService(WindowManager.class).getDefaultDisplay().getRealMetrics(metrics);
            reader=ImageReader.newInstance(metrics.widthPixels,metrics.heightPixels,PixelFormat.RGBA_8888,2);
            display=projection.createVirtualDisplay("Saturn screenshot",metrics.widthPixels,metrics.heightPixels,metrics.densityDpi,DisplayManager.VIRTUAL_DISPLAY_FLAG_AUTO_MIRROR,reader.getSurface(),null,worker);
            deadline=SystemClock.uptimeMillis()+6000;
            // Let the system consent window disappear before taking the current frame.
            worker.postDelayed(this::frame,350);
        }catch(RuntimeException e){finish(null,"没能截取画面，请重新授权后再试");}
        return START_NOT_STICKY;
    }
    private void frame(){
        if(done.get())return;
        Image image=null;Bitmap bitmap=null;
        try{
            image=reader.acquireLatestImage();
            if(image==null){if(SystemClock.uptimeMillis()<deadline){worker.postDelayed(this::frame,100);return;}throw new IllegalStateException("no frame");}
            Image.Plane plane=image.getPlanes()[0];ByteBuffer buffer=plane.getBuffer();int width=image.getWidth(),height=image.getHeight();
            int paddedWidth=plane.getRowStride()/plane.getPixelStride();
            bitmap=Bitmap.createBitmap(paddedWidth,height,Bitmap.Config.ARGB_8888);bitmap.copyPixelsFromBuffer(buffer);
            if(paddedWidth!=width){Bitmap cropped=Bitmap.createBitmap(bitmap,0,0,width,height);bitmap.recycle();bitmap=cropped;}
            float scale=Math.min(1f,2000f/Math.max(width,height));
            if(scale<1f){Bitmap resized=Bitmap.createScaledBitmap(bitmap,Math.round(width*scale),Math.round(height*scale),true);bitmap.recycle();bitmap=resized;}
            ByteArrayOutputStream bytes=new ByteArrayOutputStream();bitmap.compress(Bitmap.CompressFormat.JPEG,88,bytes);
            finish(Base64.encodeToString(bytes.toByteArray(),Base64.NO_WRAP),null);
        }catch(Exception e){finish(null,"截图失败，请重试或从相册分享截图");}
        finally{if(image!=null)image.close();if(bitmap!=null)bitmap.recycle();}
    }
    private void finish(String image,String error){
        if(!done.compareAndSet(false,true))return;
        main.post(()->{CaptureActivity.captured(request,image,error);stopSelf();});
    }
    @Override public void onDestroy(){
        if(done.compareAndSet(false,true))CaptureActivity.captured(request,null,"屏幕获取已取消");
        if(worker!=null)worker.removeCallbacksAndMessages(null);
        if(display!=null)display.release();if(reader!=null)reader.close();if(projection!=null)projection.stop();
        if(thread!=null)thread.quitSafely();super.onDestroy();
    }
    @Override public IBinder onBind(Intent i){return null;}
}
