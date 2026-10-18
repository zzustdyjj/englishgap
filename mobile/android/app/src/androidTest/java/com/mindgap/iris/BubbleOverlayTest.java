package com.mindgap.iris;

import static org.junit.Assert.*;

import android.app.Instrumentation;
import android.content.Context;
import android.graphics.Bitmap;
import android.graphics.Canvas;
import android.os.SystemClock;
import android.view.MotionEvent;
import android.view.View;
import android.view.ViewGroup;
import android.widget.Button;
import android.widget.TextView;
import androidx.test.ext.junit.runners.AndroidJUnit4;
import androidx.test.platform.app.InstrumentationRegistry;
import java.io.File;
import java.io.FileOutputStream;
import java.lang.reflect.Field;
import org.junit.After;
import org.junit.Test;
import org.junit.runner.RunWith;

/** 真机原生悬浮窗：直接展示控件，不开启麦克风或发送学习消息。 */
@RunWith(AndroidJUnit4.class)
public class BubbleOverlayTest {
    private final Instrumentation instrument = InstrumentationRegistry.getInstrumentation();
    private final Context context = instrument.getTargetContext();

    private Object field(String name) {
        try {
            Field f = BubbleManager.class.getDeclaredField(name);
            f.setAccessible(true);
            return f.get(null);
        } catch (ReflectiveOperationException e) { throw new AssertionError(e); }
    }
    private ViewGroup root() { return (ViewGroup) field("root"); }
    private TextView text(View view, String value) {
        if (view instanceof TextView && value.contentEquals(((TextView) view).getText())) return (TextView) view;
        if (view instanceof ViewGroup) {
            ViewGroup group = (ViewGroup) view;
            for (int i=0;i<group.getChildCount();i++) {
                TextView found = text(group.getChildAt(i), value);
                if (found != null) return found;
            }
        }
        return null;
    }
    private int buttons(View view) {
        if (view instanceof Button) return 1;
        int count=0;
        if (view instanceof ViewGroup) {
            ViewGroup group=(ViewGroup)view;
            for(int i=0;i<group.getChildCount();i++) count+=buttons(group.getChildAt(i));
        }
        return count;
    }
    private void show() {
        instrument.runOnMainSync(()->{BubbleManager.setState("listening");BubbleManager.show(context);});
        instrument.waitForIdleSync();
        assertNotNull("需要手机已允许显示悬浮窗", root());
    }
    private void touch(View view, int action, float x) {
        long now=SystemClock.uptimeMillis();
        MotionEvent event=MotionEvent.obtain(now,now,action,x,30,0);
        view.dispatchTouchEvent(event);event.recycle();
    }
    @After public void cleanup() {
        instrument.runOnMainSync(BubbleManager::hide);instrument.waitForIdleSync();
    }
    @Test public void panelUsesSaturnBrandAndCurrentCallActions() {
        show();
        instrument.runOnMainSync(()->root().getChildAt(0).performClick());
        instrument.waitForIdleSync();
        assertNotNull(text(root(),"Saturn English"));
        assertNotNull(text(root(),"Iris 在听"));
        assertNotNull(text(root(),"回到对话"));
        assertNotNull(text(root(),"结束通话"));
        assertEquals(2,buttons(root()));
        instrument.runOnMainSync(()->BubbleManager.setState("thinking"));instrument.waitForIdleSync();
        assertNotNull(text(root(),"Iris 在思考"));
        instrument.runOnMainSync(()->BubbleManager.setState("speaking"));instrument.waitForIdleSync();
        assertNotNull(text(root(),"Iris 在回应"));
        SystemClock.sleep(150);
        if ("true".equals(InstrumentationRegistry.getArguments().getString("preview"))) SystemClock.sleep(20000);
        instrument.runOnMainSync(()->{
            try {
                for (boolean light : new boolean[]{false,true}) {
                    Bitmap image=Bitmap.createBitmap(root().getWidth(),root().getHeight(),Bitmap.Config.ARGB_8888);
                    Canvas canvas=new Canvas(image);canvas.drawColor(light ? 0xFFF3F1EE : 0xFF111018);root().draw(canvas);
                    File out=new File(context.getExternalFilesDir("ui-checks"),light ? "overlay-expanded-light.png" : "overlay-expanded.png");
                    try(FileOutputStream stream=new FileOutputStream(out)){image.compress(Bitmap.CompressFormat.PNG,100,stream);}
                    image.recycle();
                }
            } catch(Exception e){throw new AssertionError(e);}
        });
        instrument.runOnMainSync(()->text(root(),"结束通话").performClick());
        assertNotNull(text(root(),"再次点击结束"));
        assertNotNull(root());
        instrument.runOnMainSync(()->text(root(),"再次点击结束").performClick());instrument.waitForIdleSync();
        assertNull(root());
    }
    @Test public void touchingDuringDockingStopsOldMovement() {
        show();
        View bubble=root().getChildAt(0);
        instrument.runOnMainSync(()->{
            touch(bubble,MotionEvent.ACTION_DOWN,400);
            touch(bubble,MotionEvent.ACTION_MOVE,350);
            touch(bubble,MotionEvent.ACTION_MOVE,150);
            touch(bubble,MotionEvent.ACTION_UP,150);
        });
        SystemClock.sleep(45);
        int[] heldX=new int[1];
        instrument.runOnMainSync(()->{
            touch(bubble,MotionEvent.ACTION_DOWN,150);
            heldX[0]=((android.view.WindowManager.LayoutParams)field("lp")).x;
        });
        SystemClock.sleep(130);
        instrument.runOnMainSync(()->{
            assertEquals("按住后不能继续被旧吸边动画拖走",heldX[0],((android.view.WindowManager.LayoutParams)field("lp")).x);
            touch(bubble,MotionEvent.ACTION_CANCEL,150);
        });
    }
}
