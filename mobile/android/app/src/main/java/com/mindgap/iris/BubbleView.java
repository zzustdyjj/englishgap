package com.mindgap.iris;

import android.content.Context;
import android.graphics.Bitmap;
import android.graphics.BitmapFactory;
import android.graphics.Canvas;
import android.graphics.Paint;
import android.graphics.Path;
import android.graphics.RadialGradient;
import android.graphics.RectF;
import android.graphics.Shader;
import android.os.SystemClock;
import android.view.View;

/** 复用正式土星图标；状态只改变缓慢呼吸的暖光，不旋转图标。 */
public class BubbleView extends View {
    private final Bitmap mark;
    private final Paint image = new Paint(Paint.ANTI_ALIAS_FLAG | Paint.FILTER_BITMAP_FLAG);
    private final Paint glow = new Paint(Paint.ANTI_ALIAS_FLAG);
    private final Paint ring = new Paint(Paint.ANTI_ALIAS_FLAG);
    private final Path mask = new Path();
    private final RectF bounds = new RectF();
    private final long start = SystemClock.uptimeMillis();
    private String state = "awake";

    public BubbleView(Context context) {
        super(context);
        // 前景 PNG 在所有安卓版本都有，不依赖自适应图标的 XML 遮罩。
        mark = BitmapFactory.decodeResource(getResources(), R.mipmap.ic_launcher_foreground);
        ring.setStyle(Paint.Style.STROKE);
        ring.setColor(0xFFE6BC8D);
        setFocusable(true);
    }
    void setState(String value) {
        state = value == null ? "awake" : value;
        invalidate();
    }
    @Override protected void onSizeChanged(int w, int h, int oldw, int oldh) {
        bounds.set(0, 0, w, h);
        mask.reset();mask.addCircle(w/2f,h/2f,w*.38f,Path.Direction.CW);
        glow.setShader(new RadialGradient(w/2f,h/2f,w*.49f,
            new int[]{0x00D8A673,0x00D8A673,0x18D8A673,0x00D8A673},
            new float[]{0,.7f,.83f,1},Shader.TileMode.CLAMP));
    }
    @Override protected void onDraw(Canvas canvas) {
        float w=getWidth(),cx=w/2f,cy=getHeight()/2f;
        float t=(SystemClock.uptimeMillis()-start)/1000f;
        boolean quiet="paused".equals(state) || "sleep".equals(state);
        float speed="speaking".equals(state) ? 2.1f : "listening".equals(state) ? 1.5f : 1.1f;
        float breath=.5f+.5f*(float)Math.sin(t*speed);
        glow.setAlpha(quiet ? 40 : (int)(75+50*breath));
        canvas.drawCircle(cx,cy,w*.49f,glow);
        ring.setStrokeWidth(w*.013f);
        ring.setAlpha(quiet ? 35 : (int)(55+30*breath));
        canvas.drawCircle(cx,cy,w*(.405f+.009f*breath),ring);
        image.setAlpha(quiet ? 160 : 255);
        canvas.save();canvas.clipPath(mask);canvas.drawBitmap(mark,null,bounds,image);canvas.restore();
        if (!quiet && isShown()) postInvalidateDelayed(33);
    }
}
