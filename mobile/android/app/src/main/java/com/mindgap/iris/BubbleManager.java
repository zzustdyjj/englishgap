package com.mindgap.iris;

import android.animation.ValueAnimator;
import android.content.Context;
import android.content.Intent;
import android.content.res.ColorStateList;
import android.graphics.PixelFormat;
import android.graphics.Typeface;
import android.graphics.drawable.GradientDrawable;
import android.graphics.drawable.RippleDrawable;
import android.os.Build;
import android.os.Handler;
import android.os.Looper;
import android.provider.Settings;
import android.util.DisplayMetrics;
import android.view.Gravity;
import android.view.MotionEvent;
import android.view.View;
import android.view.ViewConfiguration;
import android.view.WindowManager;
import android.view.animation.DecelerateInterpolator;
import android.widget.Button;
import android.widget.LinearLayout;
import android.widget.TextView;

/** 土星悬浮球：后台通话状态，以及回到对话 / 结束通话。 */
final class BubbleManager {
    private static WindowManager wm;
    private static LinearLayout root, panel;
    private static BubbleView bubble;
    private static TextView status;
    private static Button endBtn;
    private static WindowManager.LayoutParams lp;
    private static ValueAnimator docking;
    private static String state="awake";
    private static boolean endArmed;
    private static int panelOffsetX,panelOffsetY;
    private static final Handler main=new Handler(Looper.getMainLooper());
    private static final Runnable disarm=()->{
        endArmed=false;
        if(endBtn!=null){endBtn.setText("结束通话");endBtn.setTextColor(0xFFE4B3A7);}
    };

    private BubbleManager() {}
    static int dp(Context c,float value){return Math.round(value*c.getResources().getDisplayMetrics().density);}
    private static String statusLabel(){
        switch(state){
            case "listening":return "Iris 在听";
            case "thinking":return "Iris 在思考";
            case "speaking":return "Iris 在回应";
            case "paused":return "通话中 · 暂未收音";
            case "sleep":return "通话已结束";
            default:return "通话进行中";
        }
    }
    static void show(Context context){
        if(root!=null || !Settings.canDrawOverlays(context))return;
        Context app=context.getApplicationContext();
        wm=(WindowManager)app.getSystemService(Context.WINDOW_SERVICE);
        DisplayMetrics dm=app.getResources().getDisplayMetrics();
        int size=dp(app,60);
        root=new LinearLayout(app);root.setOrientation(LinearLayout.HORIZONTAL);root.setGravity(Gravity.CENTER_VERTICAL);
        bubble=new BubbleView(app);bubble.setState(state);
        bubble.setContentDescription("Saturn English，"+statusLabel()+"，展开通话操作");
        bubble.setOnClickListener(v->toggle());
        bubble.setOnTouchListener(new Dragger(app));
        root.addView(bubble,new LinearLayout.LayoutParams(size,size));

        panel=new LinearLayout(app);panel.setOrientation(LinearLayout.VERTICAL);
        panel.setPadding(dp(app,12),dp(app,10),dp(app,12),dp(app,10));
        GradientDrawable card=new GradientDrawable(GradientDrawable.Orientation.TL_BR,new int[]{0xFA271C24,0xFA120F17});
        card.setCornerRadius(dp(app,18));card.setStroke(dp(app,1),0x42D8B18C);panel.setBackground(card);
        TextView title=new TextView(app);title.setText("Saturn English");title.setTextSize(12);
        title.setTextColor(0xFFF4E6D7);title.setTypeface(Typeface.create("serif",Typeface.NORMAL));panel.addView(title);
        status=new TextView(app);status.setText(statusLabel());status.setTextSize(11);status.setTextColor(0xFFC4ACAF);panel.addView(status);
        LinearLayout actions=new LinearLayout(app);actions.setOrientation(LinearLayout.HORIZONTAL);
        LinearLayout.LayoutParams actionRow=new LinearLayout.LayoutParams(-1,dp(app,44));actionRow.topMargin=dp(app,6);
        panel.addView(actions,actionRow);
        Button back=action(app,"回到对话",0xFFF4E6D7);endBtn=action(app,"结束通话",0xFFE4B3A7);
        LinearLayout.LayoutParams left=new LinearLayout.LayoutParams(0,-1,1);left.rightMargin=dp(app,6);
        actions.addView(back,left);actions.addView(endBtn,new LinearLayout.LayoutParams(0,-1,1));
        back.setOnClickListener(v->backToApp(app));
        endBtn.setOnClickListener(v->{
            if(!endArmed){
                endArmed=true;endBtn.setText("再次点击结束");endBtn.setTextColor(0xFFFFB4A5);
                main.removeCallbacks(disarm);main.postDelayed(disarm,3000);return;
            }
            IrisPlugin.emit("end");hide();
        });
        panel.setVisibility(View.GONE);
        int type=Build.VERSION.SDK_INT>=26 ? WindowManager.LayoutParams.TYPE_APPLICATION_OVERLAY : WindowManager.LayoutParams.TYPE_PHONE;
        lp=new WindowManager.LayoutParams(-2,-2,type,WindowManager.LayoutParams.FLAG_NOT_FOCUSABLE,PixelFormat.TRANSLUCENT);
        lp.gravity=Gravity.TOP|Gravity.START;lp.x=dm.widthPixels-size-dp(app,6);lp.y=dm.heightPixels/3;
        wm.addView(root,lp);
    }
    private static Button action(Context context,String label,int color){
        Button button=new Button(context);button.setText(label);button.setTextColor(color);button.setTextSize(11);
        button.setAllCaps(false);button.setMinWidth(0);button.setMinimumWidth(0);button.setMinHeight(0);button.setMinimumHeight(0);
        button.setPadding(dp(context,4),0,dp(context,4),0);button.setStateListAnimator(null);
        GradientDrawable shape=new GradientDrawable();shape.setColor(0xFF352831);shape.setCornerRadius(dp(context,11));
        button.setBackground(new RippleDrawable(ColorStateList.valueOf(0x25E9C9A5),shape,null));return button;
    }
    static void hide(){
        Runnable remove=()->{
            stopDocking();main.removeCallbacks(disarm);endArmed=false;
            if(root!=null && wm!=null){try{wm.removeView(root);}catch(IllegalArgumentException ignored){}}
            root=null;bubble=null;panel=null;status=null;endBtn=null;lp=null;wm=null;
        };
        if(Looper.myLooper()==Looper.getMainLooper())remove.run();else main.post(remove);
    }
    static void setState(String value){
        state=value==null ? "awake" : value;
        main.post(()->{
            if(bubble!=null){bubble.setState(state);bubble.setContentDescription("Saturn English，"+statusLabel()+"，展开通话操作");}
            if(status!=null)status.setText(statusLabel());
        });
    }
    private static void backToApp(Context context){
        context.startActivity(new Intent(context,MainActivity.class).addFlags(Intent.FLAG_ACTIVITY_NEW_TASK|Intent.FLAG_ACTIVITY_REORDER_TO_FRONT));
    }
    private static void toggle(){
        if(panel==null)return;
        if(panel.getVisibility()==View.VISIBLE){collapse();return;}
        Context c=root.getContext();DisplayMetrics dm=c.getResources().getDisplayMetrics();int size=dp(c,60);
        boolean right=lp.x+size/2>dm.widthPixels/2;
        root.removeView(panel);
        LinearLayout.LayoutParams p=new LinearLayout.LayoutParams(dp(c,204),-2);
        if(right)p.rightMargin=dp(c,8);else p.leftMargin=dp(c,8);
        root.addView(panel,right ? 0 : 1,p);panel.setVisibility(View.VISIBLE);
        panel.measure(View.MeasureSpec.makeMeasureSpec(dp(c,204),View.MeasureSpec.EXACTLY),View.MeasureSpec.makeMeasureSpec(0,View.MeasureSpec.UNSPECIFIED));
        int oldX=lp.x,oldY=lp.y,span=dp(c,212),height=Math.max(size,panel.getMeasuredHeight());
        lp.x=Math.max(0,Math.min(dm.widthPixels-size-span,right ? lp.x-span : lp.x));
        lp.y=Math.max(0,Math.min(dm.heightPixels-height,lp.y-(height-size)/2));
        panelOffsetX=oldX-lp.x;panelOffsetY=oldY-lp.y;wm.updateViewLayout(root,lp);
    }
    private static void collapse(){
        if(panel==null || panel.getVisibility()!=View.VISIBLE)return;
        main.removeCallbacks(disarm);disarm.run();panel.setVisibility(View.GONE);
        lp.x+=panelOffsetX;lp.y+=panelOffsetY;wm.updateViewLayout(root,lp);
    }
    private static void stopDocking(){if(docking!=null){docking.cancel();docking=null;}}
    private static final class Dragger implements View.OnTouchListener {
        private final int slop;
        private float downX,downY;
        private int startX,startY;
        private boolean dragging;
        Dragger(Context context){slop=ViewConfiguration.get(context).getScaledTouchSlop();}
        @Override public boolean onTouch(View view,MotionEvent event){
            switch(event.getActionMasked()){
                case MotionEvent.ACTION_DOWN:
                    stopDocking();downX=event.getRawX();downY=event.getRawY();startX=lp.x;startY=lp.y;dragging=false;return true;
                case MotionEvent.ACTION_MOVE:
                    float dx=event.getRawX()-downX,dy=event.getRawY()-downY;
                    if(!dragging && Math.hypot(dx,dy)>slop){
                        dragging=true;collapse();startX=lp.x;startY=lp.y;downX=event.getRawX();downY=event.getRawY();
                    }
                    if(dragging){
                        DisplayMetrics dm=view.getResources().getDisplayMetrics();int size=dp(view.getContext(),60);
                        lp.x=Math.max(0,Math.min(dm.widthPixels-size,startX+Math.round(event.getRawX()-downX)));
                        lp.y=Math.max(0,Math.min(dm.heightPixels-size,startY+Math.round(event.getRawY()-downY)));
                        wm.updateViewLayout(root,lp);
                    }
                    return true;
                case MotionEvent.ACTION_UP:
                    if(!dragging){view.performClick();return true;}
                    int width=view.getResources().getDisplayMetrics().widthPixels,size=dp(view.getContext(),60);
                    int target=lp.x+size/2<width/2 ? dp(view.getContext(),6) : width-size-dp(view.getContext(),6);
                    docking=ValueAnimator.ofInt(lp.x,target);docking.setDuration(300);docking.setInterpolator(new DecelerateInterpolator(1.5f));
                    docking.addUpdateListener(a->{if(root!=null){lp.x=(int)a.getAnimatedValue();wm.updateViewLayout(root,lp);}});
                    docking.start();dragging=false;return true;
                case MotionEvent.ACTION_CANCEL:dragging=false;return true;
                default:return false;
            }
        }
    }
}
