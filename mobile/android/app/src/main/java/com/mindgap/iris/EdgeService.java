package com.mindgap.iris;

import android.app.*;
import android.content.*;
import android.content.pm.ServiceInfo;
import android.os.*;
import android.provider.Settings;
import androidx.core.app.NotificationCompat;
import androidx.core.content.ContextCompat;

/** The user-visible, idle edge entry; deliberately independent of the microphone. */
public class EdgeService extends Service {
    static volatile boolean running;
    static boolean enabled(Context c){return c.getSharedPreferences("edge",MODE_PRIVATE).getBoolean("enabled",true);}
    static void enable(Context c,boolean enabled){
        c.getSharedPreferences("edge",MODE_PRIVATE).edit().putBoolean("enabled",enabled).apply();
        if(enabled)ensure(c);else c.stopService(new Intent(c,EdgeService.class));
    }
    static void ensure(Context c){
        if(!enabled(c)||!Settings.canDrawOverlays(c))return;
        try{ContextCompat.startForegroundService(c,new Intent(c,EdgeService.class));}
        catch(RuntimeException e){android.util.Log.w("SaturnEdge","Unable to start edge entry",e);}
    }
    static void refresh(Context c){
        new Handler(Looper.getMainLooper()).post(()->{
            if(running && enabled(c) && !MainActivity.visible && !CaptureActivity.active())BubbleManager.show(c);
            else BubbleManager.hide();
        });
    }
    @Override public int onStartCommand(Intent i,int flags,int id){
        if(i!=null && "hide".equals(i.getAction())){enable(this,false);return START_NOT_STICKY;}
        NotificationManager nm=getSystemService(NotificationManager.class);
        if(Build.VERSION.SDK_INT>=26)nm.createNotificationChannel(new NotificationChannel("saturn-edge","边缘条",NotificationManager.IMPORTANCE_LOW));
        PendingIntent open=PendingIntent.getActivity(this,20,new Intent(this,MainActivity.class).addFlags(Intent.FLAG_ACTIVITY_SINGLE_TOP),PendingIntent.FLAG_IMMUTABLE|PendingIntent.FLAG_UPDATE_CURRENT);
        PendingIntent hide=PendingIntent.getService(this,21,new Intent(this,EdgeService.class).setAction("hide"),PendingIntent.FLAG_IMMUTABLE|PendingIntent.FLAG_UPDATE_CURRENT);
        Notification n=new NotificationCompat.Builder(this,"saturn-edge").setSmallIcon(R.drawable.ic_stat_iris)
            .setContentTitle("Saturn English · 边缘条已开启").setContentText("向内滑动边缘条，截图问 Iris")
            .setContentIntent(open).addAction(0,"隐藏边缘条",hide).setOngoing(true).setSilent(true).build();
        if(Build.VERSION.SDK_INT>=34)startForeground(20,n,ServiceInfo.FOREGROUND_SERVICE_TYPE_SPECIAL_USE);else startForeground(20,n);
        running=true;refresh(this);return START_NOT_STICKY;
    }
    @Override public void onTaskRemoved(Intent rootIntent){
        stopService(new Intent(this,IrisService.class));stopService(new Intent(this,ScreenCaptureService.class));stopSelf();
    }
    @Override public void onDestroy(){running=false;BubbleManager.hide();super.onDestroy();}
    @Override public IBinder onBind(Intent i){return null;}
}
