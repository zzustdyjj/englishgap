package com.mindgap.iris;
import static org.junit.Assert.*;
import android.app.Instrumentation;
import android.content.Context;
import android.os.SystemClock;
import android.view.*;
import android.widget.TextView;
import androidx.test.ext.junit.runners.AndroidJUnit4;
import androidx.test.platform.app.InstrumentationRegistry;
import java.lang.reflect.Field;
import org.junit.*;
import org.junit.runner.RunWith;
@RunWith(AndroidJUnit4.class)
public class BubbleOverlayTest {
 private final Instrumentation instrument=InstrumentationRegistry.getInstrumentation();
 private final Context context=instrument.getTargetContext();
 private Object field(String name){try{Field f=BubbleManager.class.getDeclaredField(name);f.setAccessible(true);return f.get(null);}catch(Exception e){throw new AssertionError(e);}}
 private ViewGroup root(){return (ViewGroup)field("root");}
 private TextView text(View v,String s){if(v instanceof TextView && s.contentEquals(((TextView)v).getText()))return (TextView)v;if(v instanceof ViewGroup){ViewGroup g=(ViewGroup)v;for(int i=0;i<g.getChildCount();i++){TextView f=text(g.getChildAt(i),s);if(f!=null)return f;}}return null;}
 private void show(String s){instrument.runOnMainSync(()->{BubbleManager.setState(s);BubbleManager.show(context);});instrument.waitForIdleSync();assertNotNull(root());SystemClock.sleep(100);}
 private void touch(View v,int a,float x,float y){long t=SystemClock.uptimeMillis();MotionEvent e=MotionEvent.obtain(t,t,a,x,y,0);v.dispatchTouchEvent(e);e.recycle();}
 @After public void cleanup(){instrument.runOnMainSync(BubbleManager::hide);instrument.waitForIdleSync();}
 @Test public void standbyIsNarrowHandleAndInwardSwipeOpensScreenshotMenu(){show("sleep");View v=root().getChildAt(0);assertTrue("待命入口应为窄长条",v.getHeight()>v.getWidth()*2);assertEquals(View.GONE,((View)field("panel")).getVisibility());instrument.runOnMainSync(()->{touch(v,0,500,100);touch(v,2,350,100);touch(v,1,350,100);});instrument.waitForIdleSync();assertNotNull(text(root(),"截图问"));assertNotNull(text(root(),"直接聊"));assertNotNull(text(root(),"回到 App"));assertNotNull(text(root(),"Iris 在旁边 · 向内滑动唤出"));assertEquals(View.VISIBLE,((View)field("panel")).getVisibility());}
 @Test public void callEndKeepsStandbyHandleAndCancelDoesNotClick(){show("listening");View v=root().getChildAt(0);instrument.runOnMainSync(v::performClick);instrument.waitForIdleSync();assertNotNull(text(root(),"截图问"));assertNotNull(text(root(),"静音"));assertNotNull(text(root(),"结束通话"));instrument.runOnMainSync(()->text(root(),"结束通话").performClick());instrument.waitForIdleSync();assertNotNull(root());assertEquals(View.GONE,((View)field("panel")).getVisibility());instrument.runOnMainSync(()->{touch(v,0,500,100);touch(v,3,500,100);});instrument.waitForIdleSync();assertEquals(View.GONE,((View)field("panel")).getVisibility());}
 @Test public void verticalDragKeepsHandleAtEdgeWithoutOpeningMenu(){show("sleep");View v=root().getChildAt(0);int before=((WindowManager.LayoutParams)field("lp")).y;instrument.runOnMainSync(()->{touch(v,0,500,100);touch(v,2,498,250);touch(v,1,498,250);});instrument.waitForIdleSync();assertTrue(((WindowManager.LayoutParams)field("lp")).y>before);assertEquals(View.GONE,((View)field("panel")).getVisibility());}
 @Test public void systemDeliveredInwardSwipeOpensMenuWithoutMovingGrip(){
  show("sleep");View grip=root().getChildAt(0);int[] location=new int[2];instrument.runOnMainSync(()->grip.getLocationOnScreen(location));
  float x=location[0]+grip.getWidth()*.75f,y=location[1]+grip.getHeight()/2f;long start=SystemClock.uptimeMillis();
  for(int n=0;n<=12;n++){int action=n==0?0:n==12?1:2;MotionEvent e=MotionEvent.obtain(start,SystemClock.uptimeMillis(),action,x-n*12,y,0);instrument.getUiAutomation().injectInputEvent(e,true);e.recycle();SystemClock.sleep(15);}
  instrument.waitForIdleSync();assertEquals("系统返回手势不能抢走边缘条",View.VISIBLE,((View)field("panel")).getVisibility());
  int[] after=new int[2];instrument.runOnMainSync(()->grip.getLocationOnScreen(after));assertEquals("展开时手柄不能上下跳",location[1],after[1]);
 }
}
