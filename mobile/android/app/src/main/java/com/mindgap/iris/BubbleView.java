package com.mindgap.iris;

import android.content.Context;
import android.graphics.Canvas;
import android.graphics.Matrix;
import android.graphics.LinearGradient;
import android.graphics.Paint;
import android.graphics.Path;
import android.graphics.RectF;
import android.graphics.Shader;
import android.os.SystemClock;
import android.view.View;

import androidx.core.graphics.PathParser;

/** 悬浮窗里的小 Iris：渐变圆里一朵白色鸢尾（和 App 图标同一朵），外圈跟着状态动（在听时呼吸、在想时转、在说时一圈圈波纹、暂停时变淡）。 */
public class BubbleView extends View {

    private final Paint body = new Paint(Paint.ANTI_ALIAS_FLAG);
    private final Paint flower = new Paint(Paint.ANTI_ALIAS_FLAG);
    private final Paint ring = new Paint(Paint.ANTI_ALIAS_FLAG);
    private static final String[] IRIS = {
        "M12 11.2C10.4 8.6 10.6 5.2 12 2.6c1.4 2.6 1.6 6 0 8.6z",
        "M11.4 10.6C9.2 9.4 7.9 7.2 8.1 4.6c2 .9 3.3 3 3.3 6z",
        "M12.6 10.6c2.2-1.2 3.5-3.4 3.3-6-2 .9-3.3 3-3.3 6z",
        "M12 11.2c-2.6-.9-5.6-.2-7.6 2.2 1.1 1.6 2.8 2.1 4.3 1.6 1.5-.6 2.5-2 3.3-3.8z",
        "M12 11.2c2.6-.9 5.6-.2 7.6 2.2-1.1 1.6-2.8 2.1-4.3 1.6-1.5-.6-2.5-2-3.3-3.8z",
        "M12 12.5v9",
        "M12 20.2c1.3-1.8 2.9-2.8 4.6-3.1"
    };
    private final Path iris = new Path(), drawn = new Path();
    private final Matrix fit = new Matrix();
    private final RectF arc = new RectF();
    private final long start = SystemClock.uptimeMillis();
    private String state = "awake";

    public BubbleView(Context context) {
        super(context);
        flower.setStyle(Paint.Style.STROKE);
        flower.setColor(0xFFFFF7F0);
        flower.setStrokeCap(Paint.Cap.ROUND);
        flower.setStrokeJoin(Paint.Join.ROUND);
        for (String d : IRIS) iris.addPath(PathParser.createPathFromPathData(d));
        ring.setStyle(Paint.Style.STROKE);
        ring.setStrokeCap(Paint.Cap.ROUND);
    }

    void setState(String s) {
        state = s == null ? "awake" : s;
        invalidate();
    }

    @Override
    protected void onDraw(Canvas c) {
        float w = getWidth();
        float cx = w / 2f, cy = getHeight() / 2f;
        float r = w * 0.34f;
        float t = (SystemClock.uptimeMillis() - start) / 1000f;
        boolean paused = "paused".equals(state);

        // 外圈
        ring.setStrokeWidth(w * 0.03f);
        if ("listening".equals(state)) {
            ring.setColor(0xFFFF9F43);
            ring.setAlpha(170);
            c.drawCircle(cx, cy, r * (1.18f + 0.07f * (float) Math.sin(t * 8)), ring);
        } else if ("speaking".equals(state)) {
            ring.setColor(0xFFFF6B5A);
            for (int k = 0; k < 2; k++) {
                float phase = (t * 0.9f + k * 0.5f) % 1f;
                ring.setAlpha((int) (180 * (1 - phase)));
                c.drawCircle(cx, cy, r * (1.05f + 0.4f * phase), ring);
            }
        } else if ("thinking".equals(state)) {
            ring.setColor(0xFFE8508A);
            ring.setAlpha(200);
            float rr = r * 1.18f;
            arc.set(cx - rr, cy - rr, cx + rr, cy + rr);
            c.drawArc(arc, (t * 240) % 360, 100, false, ring);
        }

        // 身体：和 logo 一样的渐变
        body.setShader(new LinearGradient(cx - r, cy - r, cx + r, cy + r,
            new int[] { 0xFFFF9F43, 0xFFFF6B5A, 0xFFE8508A }, null, Shader.TileMode.CLAMP));
        body.setAlpha(paused ? 140 : 255);
        float breathe = "awake".equals(state) ? 1 + 0.03f * (float) Math.sin(t * 2) : 1;
        c.drawCircle(cx, cy, r * breathe, body);

        // 鸢尾：24×24 的线稿放大到圆里（暂停时淡一点）
        float k = r * 1.5f / 24f;
        fit.setScale(k, k);
        fit.postTranslate(cx - 12 * k, cy - 12 * k);
        iris.transform(fit, drawn);
        flower.setStrokeWidth(1.5f * k);
        flower.setAlpha(paused ? 150 : 240);
        c.drawPath(drawn, flower);

        postInvalidateOnAnimation();
    }
}
