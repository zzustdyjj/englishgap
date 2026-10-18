package com.mindgap.iris;

import android.content.Context;
import android.graphics.*;
import android.os.SystemClock;
import android.view.View;

/** A quiet edge grip. No animation, audio or wake lock while standing by. */
final class EdgeHandleView extends View {
    private final Paint paint=new Paint(Paint.ANTI_ALIAS_FLAG);
    private final RectF line=new RectF();
    private String state="sleep";
    EdgeHandleView(Context context){super(context);setFocusable(true);}
    void setState(String value){state=value;invalidate();}
    @Override protected void onSizeChanged(int w,int h,int ow,int oh){
        float d=getResources().getDisplayMetrics().density;
        line.set(w-7*d,8*d,w-3*d,h-8*d);
        paint.setShader(new LinearGradient(0,0,0,h,new int[]{0x448E7475,0xFFE9CAA4,0x448E7475},null,Shader.TileMode.CLAMP));
    }
    @Override protected void onDraw(Canvas canvas){
        boolean idle="sleep".equals(state);
        float breath=.5f+.5f*(float)Math.sin(SystemClock.uptimeMillis()/1800.0);
        paint.setAlpha(idle?120:(int)(180+65*breath));
        canvas.drawRoundRect(line,line.width()/2,line.width()/2,paint);
        if(!idle && isShown())postInvalidateDelayed(80);
    }
}
