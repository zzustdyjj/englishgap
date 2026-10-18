package com.mindgap.iris;

import static org.junit.Assert.*;
import android.content.Context;
import android.content.Intent;
import android.os.SystemClock;
import androidx.core.content.ContextCompat;
import androidx.test.core.app.ActivityScenario;
import androidx.test.ext.junit.runners.AndroidJUnit4;
import androidx.test.platform.app.InstrumentationRegistry;
import java.util.concurrent.atomic.AtomicReference;
import org.junit.Test;
import org.junit.runner.RunWith;

/** Real microphone ownership across document navigation, without uploading audio. */
@RunWith(AndroidJUnit4.class)
public class VoiceLifetimeTest {
    @Test public void pageReloadReleasesNativeMicrophoneAndKeepsStandby() {
        android.app.Instrumentation instrument=InstrumentationRegistry.getInstrumentation();
        Context context=instrument.getTargetContext();
        try(ActivityScenario<MainActivity> scenario=ActivityScenario.launch(MainActivity.class)) {
            AtomicReference<MainActivity> activity=new AtomicReference<>();
            scenario.onActivity(activity::set);
            long deadline=SystemClock.uptimeMillis()+10000;
            int[] progress={0};
            do {
                instrument.runOnMainSync(()->progress[0]=activity.get().getBridge().getWebView().getProgress());
                if(progress[0]==100)break;
                SystemClock.sleep(100);
            } while(SystemClock.uptimeMillis()<deadline);
            assertEquals("Test needs a loaded web document",100,progress[0]);
            instrument.runOnMainSync(()->{
                IrisPlugin.recordSession=9917;
                ContextCompat.startForegroundService(context,new Intent(context,IrisService.class).setAction("record").putExtra("session",9917));
            });
            deadline=SystemClock.uptimeMillis()+3000;
            while(!NativeMicrophone.running() && SystemClock.uptimeMillis()<deadline)SystemClock.sleep(50);
            assertTrue("麦克风应先实际运行",NativeMicrophone.running());
            instrument.runOnMainSync(()->activity.get().getBridge().getWebView().reload());
            deadline=SystemClock.uptimeMillis()+3000;
            while((NativeMicrophone.running()||IrisService.running) && SystemClock.uptimeMillis()<deadline)SystemClock.sleep(50);
            assertFalse("页面替换后不能遗留原生录音",NativeMicrophone.running());
            assertFalse("页面替换后应释放麦克风服务",IrisService.running);
            assertTrue("待命边缘条服务仍应保留",EdgeService.running);
        } finally {context.stopService(new Intent(context,IrisService.class));}
    }
}
