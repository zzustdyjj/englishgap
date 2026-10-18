package com.mindgap.iris;

import android.app.Notification;
import android.app.NotificationChannel;
import android.app.NotificationManager;
import android.app.PendingIntent;
import android.app.Service;
import android.content.Intent;
import android.content.pm.ServiceInfo;
import android.os.Build;
import android.os.IBinder;
import android.os.PowerManager;

import androidx.core.app.NotificationCompat;

/**
 * Iris 醒着、麦克风开着时的前台服务：通知栏常驻一条“Iris 正在对话”，
 * 告诉系统 App 在后台用麦克风，切到别的应用、关屏时别把它停掉。
 */
public class IrisService extends Service {

    static final String CHANNEL = "iris";
    static volatile boolean running = false;
    static volatile int captureOwner;
    private PowerManager.WakeLock wakeLock;

    @Override
    public int onStartCommand(Intent intent, int flags, int startId) {
        NotificationManager nm = getSystemService(NotificationManager.class);
        if (Build.VERSION.SDK_INT >= 26 && nm.getNotificationChannel(CHANNEL) == null) {
            NotificationChannel channel = new NotificationChannel(CHANNEL, "和 Iris 对话", NotificationManager.IMPORTANCE_LOW);
            channel.setDescription("Iris 醒着时常驻，保证切到别的应用、关屏时对话不中断");
            nm.createNotificationChannel(channel);
        }
        Intent open = new Intent(this, MainActivity.class)
            .addFlags(Intent.FLAG_ACTIVITY_SINGLE_TOP | Intent.FLAG_ACTIVITY_CLEAR_TOP);
        PendingIntent back = PendingIntent.getActivity(this, 0, open,
            PendingIntent.FLAG_IMMUTABLE | PendingIntent.FLAG_UPDATE_CURRENT);
        Notification notification = new NotificationCompat.Builder(this, CHANNEL)
            .setSmallIcon(R.drawable.ic_stat_iris)
            .setContentTitle("Saturn English · 通话中")
            .setContentText("Iris 在听。点这里回到对话")
            .setContentIntent(back)
            .setOngoing(true)
            .setPriority(NotificationCompat.PRIORITY_LOW)
            .setCategory(NotificationCompat.CATEGORY_SERVICE)
            .build();
        if (Build.VERSION.SDK_INT >= 29) {
            startForeground(1, notification, ServiceInfo.FOREGROUND_SERVICE_TYPE_MICROPHONE);
        } else {
            startForeground(1, notification);
        }
        if (wakeLock == null) { // 关屏后 CPU 不睡，录音和网络不断；最多 4 小时，防止忘了结束一直耗电
            PowerManager pm = getSystemService(PowerManager.class);
            wakeLock = pm.newWakeLock(PowerManager.PARTIAL_WAKE_LOCK, "mindgap:iris");
            wakeLock.acquire(4 * 60 * 60 * 1000L);
        }
        running = true;
        IrisPlugin.keepWebRunning();
        if(intent!=null && "prepare".equals(intent.getAction()))CaptureActivity.serviceReady();
        if(intent!=null && "record".equals(intent.getAction())){
            int session=intent.getIntExtra("session",-1);
            if(session!=IrisPlugin.recordSession){if(IrisPlugin.recordSession<0)stopSelf();return START_NOT_STICKY;}
            try{
                AudioRoute.call(this,true);
                NativeMicrophone.start(new NativeMicrophone.Sink(){
                    public void frame(String pcm){IrisPlugin.audioFrame(session,pcm);}
                    public void failed(String message){new android.os.Handler(getMainLooper()).post(()->{if(IrisPlugin.recordSession==session){IrisPlugin.recordingFailed(message);stopSelf();}});}
                });
                IrisPlugin.recordingReady(session);
            }catch(RuntimeException e){IrisPlugin.recordingFailed("麦克风没能开启，请检查权限或其他应用是否占用");stopSelf();}
        }
        return START_NOT_STICKY;
    }

    @Override
    public void onDestroy() {
        running = false;
        captureOwner=0;
        NativeMicrophone.stop();AudioRoute.call(this,false);
        BubbleManager.setState("sleep");EdgeService.refresh(this);
        if (wakeLock != null && wakeLock.isHeld()) wakeLock.release();
        wakeLock = null;
        super.onDestroy();
    }

    @Override
    public IBinder onBind(Intent intent) {
        return null;
    }
}
