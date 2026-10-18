package com.mindgap.iris;

import android.content.*;
import android.content.res.ColorStateList;
import android.graphics.PixelFormat;
import android.graphics.Typeface;
import android.graphics.drawable.*;
import android.os.*;
import android.provider.Settings;
import android.util.DisplayMetrics;
import android.view.*;
import android.widget.*;

/** Persistent edge grip and a compact, interruptible action menu. UI thread only. */
final class BubbleManager {
    private static WindowManager wm;
    private static LinearLayout root,panel;
    private static EdgeHandleView handle;
    private static TextView status;
    private static WindowManager.LayoutParams lp;
    private static int anchorY;
    private static String state="sleep",note="";
    private static final Handler main=new Handler(Looper.getMainLooper());
    private static boolean menuCall;
    private BubbleManager(){}
    static int dp(Context c,float n){return Math.round(n*c.getResources().getDisplayMetrics().density);}
    private static boolean inCall(){return !"sleep".equals(state);}
    static boolean isMuted(){return "paused".equals(state);}
    private static String label(){
        if(!note.isEmpty())return note;
        switch(state){case "listening":case "awake":return "Iris 在听 · 直接说就行";case "thinking":return "Iris 在思考";case "speaking":return "Iris 在回应";case "paused":return "麦克风已静音";default:return "Iris 在旁边 · 向内滑动唤出";}
    }
    static void show(Context context){
        if(Looper.myLooper()!=Looper.getMainLooper()){main.post(()->show(context));return;}
        if(root!=null||!Settings.canDrawOverlays(context))return;
        Context c=context.getApplicationContext();wm=(WindowManager)c.getSystemService(Context.WINDOW_SERVICE);
        DisplayMetrics dm=c.getResources().getDisplayMetrics();
        root=new LinearLayout(c);root.setOrientation(LinearLayout.HORIZONTAL);root.setGravity(Gravity.TOP);
        handle=new EdgeHandleView(c);handle.setState(state);handle.setContentDescription("Saturn English，向内滑动展开菜单");
        root.addView(handle,new LinearLayout.LayoutParams(dp(c,22),dp(c,92)));
        handle.setOnClickListener(v->{if(panel.getVisibility()==View.VISIBLE)collapse();else expand();});
        handle.setOnTouchListener(new Gesture(c));
        handle.addOnLayoutChangeListener((v,l,t,r,b,ol,ot,or,ob)->androidx.core.view.ViewCompat.setSystemGestureExclusionRects(v,java.util.Collections.singletonList(new android.graphics.Rect(0,0,r-l,b-t))));
        panel=new LinearLayout(c);panel.setOrientation(LinearLayout.VERTICAL);panel.setPadding(dp(c,14),dp(c,14),dp(c,14),dp(c,12));
        GradientDrawable card=new GradientDrawable(GradientDrawable.Orientation.TL_BR,new int[]{0xFA2A2028,0xFA141119});card.setCornerRadius(dp(c,20));card.setStroke(dp(c,1),0x44D8B18C);panel.setBackground(card);
        panel.setVisibility(View.GONE);root.addView(panel,new LinearLayout.LayoutParams(dp(c,228),-2));buildMenu(c);
        int type=Build.VERSION.SDK_INT>=26?WindowManager.LayoutParams.TYPE_APPLICATION_OVERLAY:WindowManager.LayoutParams.TYPE_PHONE;
        lp=new WindowManager.LayoutParams(-2,-2,type,WindowManager.LayoutParams.FLAG_NOT_FOCUSABLE|WindowManager.LayoutParams.FLAG_NOT_TOUCH_MODAL|WindowManager.LayoutParams.FLAG_WATCH_OUTSIDE_TOUCH,PixelFormat.TRANSLUCENT);
        lp.gravity=Gravity.TOP|Gravity.START;lp.x=dm.widthPixels-dp(c,22);
        lp.y=(int)(c.getSharedPreferences("edge",Context.MODE_PRIVATE).getFloat("y",.36f)*dm.heightPixels);
        anchorY=lp.y;
        root.setOnTouchListener((v,e)->{if(e.getActionMasked()==MotionEvent.ACTION_OUTSIDE){collapse();return true;}return false;});
        try{wm.addView(root,lp);}catch(RuntimeException e){root=null;handle=null;panel=null;wm=null;}
    }
    private static void buildMenu(Context c){
        panel.removeAllViews();menuCall=inCall();
        TextView title=new TextView(c);title.setText("Saturn English");title.setTextColor(0xFFF4E6D7);title.setTextSize(15);title.setTypeface(Typeface.create("serif",0));panel.addView(title);
        status=new TextView(c);status.setText(label());status.setTextColor(0xFFC8B3B4);status.setTextSize(11);status.setPadding(0,dp(c,5),0,dp(c,10));panel.addView(status);
        add(c,"截图问",0xFFE9CAA4,()->CaptureActivity.launch(c,true));
        if(menuCall){
            add(c,"paused".equals(state)?"继续收音":"静音",0xFFF4E6D7,()->{IrisPlugin.emit("paused".equals(state)?"resume":"pause");collapse();});
        }else add(c,"直接聊",0xFFF4E6D7,()->CaptureActivity.launch(c,false));
        add(c,"回到 App",0xFFF4E6D7,()->{collapse();c.startActivity(new Intent(c,MainActivity.class).addFlags(Intent.FLAG_ACTIVITY_NEW_TASK|Intent.FLAG_ACTIVITY_REORDER_TO_FRONT));});
        if(menuCall)add(c,"结束通话",0xFFE7AFA5,()->{IrisPlugin.emit("end");c.stopService(new Intent(c,IrisService.class));setState("sleep");collapse();});
        TextView hide=new TextView(c);hide.setText("隐藏边缘条");hide.setTextColor(0xFFAD959C);hide.setTextSize(11);hide.setGravity(Gravity.CENTER);hide.setPadding(0,dp(c,12),0,dp(c,4));hide.setOnClickListener(v->EdgeService.enable(c,false));panel.addView(hide);
    }
    private static void add(Context c,String text,int color,Runnable action){
        Button b=new Button(c);b.setText(text);b.setTextColor(color);b.setTextSize(13);b.setAllCaps(false);b.setMinHeight(0);b.setMinimumHeight(0);b.setStateListAnimator(null);b.setPadding(dp(c,10),0,dp(c,10),0);
        GradientDrawable g=new GradientDrawable();g.setColor(0xFF3A2D35);g.setCornerRadius(dp(c,12));b.setBackground(new RippleDrawable(ColorStateList.valueOf(0x22E9CAA4),g,null));
        LinearLayout.LayoutParams p=new LinearLayout.LayoutParams(-1,dp(c,44));p.topMargin=dp(c,6);panel.addView(b,p);b.setOnClickListener(v->action.run());
    }
    private static void expand(){
        if(root==null||panel.getVisibility()==View.VISIBLE)return;
        Context c=root.getContext();panel.animate().cancel();panel.setVisibility(View.VISIBLE);root.removeView(panel);root.addView(panel,0,new LinearLayout.LayoutParams(dp(c,228),-2));
        place();panel.setAlpha(.2f);panel.setTranslationX(dp(c,12));panel.animate().alpha(1).translationX(0).setDuration(260).start();
    }
    private static void collapse(){if(panel==null)return;panel.animate().cancel();panel.setAlpha(1);panel.setTranslationX(0);panel.setVisibility(View.GONE);place();}
    private static void place(){
        if(root==null||lp==null)return;Context c=root.getContext();DisplayMetrics dm=c.getResources().getDisplayMetrics();
        int width=dp(c,22)+(panel.getVisibility()==View.VISIBLE?dp(c,228):0);
        panel.measure(View.MeasureSpec.makeMeasureSpec(dp(c,228),View.MeasureSpec.EXACTLY),View.MeasureSpec.makeMeasureSpec(0,View.MeasureSpec.UNSPECIFIED));
        int grip=dp(c,92),height=panel.getVisibility()==View.VISIBLE?Math.max(grip,panel.getMeasuredHeight()):grip;
        anchorY=Math.max(dp(c,32),Math.min(dm.heightPixels-grip-dp(c,30),anchorY));
        lp.x=dm.widthPixels-width;lp.y=Math.max(dp(c,32),Math.min(dm.heightPixels-height-dp(c,30),anchorY-(height-grip)/2));
        LinearLayout.LayoutParams hp=(LinearLayout.LayoutParams)handle.getLayoutParams();hp.topMargin=anchorY-lp.y;handle.setLayoutParams(hp);
        if(root.isAttachedToWindow())wm.updateViewLayout(root,lp);
    }
    static void hide(){
        if(Looper.myLooper()!=Looper.getMainLooper()){main.post(BubbleManager::hide);return;}
        if(panel!=null)panel.animate().cancel();if(root!=null&&wm!=null){try{wm.removeView(root);}catch(IllegalArgumentException ignored){}}
        root=null;panel=null;handle=null;status=null;lp=null;wm=null;
    }
    static void setState(String value){
        main.post(()->{boolean was=inCall();boolean muted="paused".equals(state);state=value==null?"sleep":value;if(!inCall()||"listening".equals(state)||"thinking".equals(state)||"speaking".equals(state))note="";
            if(handle!=null)handle.setState(state);
            if(panel!=null&&(was!=inCall()||muted!= "paused".equals(state)))buildMenu(root.getContext());
            if(status!=null)status.setText(label());place();});
    }
    static void setNote(String value){main.post(()->{note=value==null?"":value;if(status!=null)status.setText(label());});}
    private static final class Gesture implements View.OnTouchListener{
        private final int slop;private float x,y;private int startY,axis;private boolean changed;
        Gesture(Context c){slop=ViewConfiguration.get(c).getScaledTouchSlop();}
        @Override public boolean onTouch(View v,MotionEvent e){
            if(root==null)return false;
            switch(e.getActionMasked()){
                case MotionEvent.ACTION_DOWN:panel.animate().cancel();panel.setAlpha(1);panel.setTranslationX(0);x=e.getRawX();y=e.getRawY();startY=anchorY;axis=0;changed=false;return true;
                case MotionEvent.ACTION_MOVE:
                    float dx=e.getRawX()-x,dy=e.getRawY()-y;
                    if(axis==0&&Math.hypot(dx,dy)>slop)axis=Math.abs(dx)>Math.abs(dy)?1:2;
                    if(axis==2){collapse();anchorY=startY+Math.round(dy);place();changed=true;}
                    else if(axis==1&&Math.abs(dx)>dp(v.getContext(),22)){if(dx<0)expand();else collapse();changed=true;}
                    return true;
                case MotionEvent.ACTION_UP:if(axis==0&&!changed)v.performClick();if(axis==2)v.getContext().getSharedPreferences("edge",Context.MODE_PRIVATE).edit().putFloat("y",(float)anchorY/v.getResources().getDisplayMetrics().heightPixels).apply();return true;
                case MotionEvent.ACTION_CANCEL:axis=0;return true;
                default:return false;
            }
        }
    }
}
