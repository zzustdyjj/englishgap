package com.mindgap.iris;

import android.content.Context;
import android.graphics.Canvas;
import android.graphics.LinearGradient;
import android.graphics.Paint;
import android.graphics.Path;
import android.graphics.RectF;
import android.graphics.Shader;
import android.os.SystemClock;
import android.view.View;

/** 悬浮窗里的小 Iris：渐变圆 + 笑眼，外圈跟着状态动（在听时呼吸、在想时转、在说时一圈圈波纹、暂停时变淡闭眼）。 */
public class BubbleView extends View {

    private final Paint body = new Paint(Paint.ANTI_ALIAS_FLAG);
    private final Paint eyes = new Paint(Paint.ANTI_ALIAS_FLAG);
    private final Paint ring = new Paint(Paint.ANTI_ALIAS_FLAG);
    private final Path path = new Path();
    private final RectF arc = new RectF();
    private final long start = SystemClock.uptimeMillis();
    private String state = "awake";

    public BubbleView(Context context) {
        super(context);
        eyes.setStyle(Paint.Style.STROKE);
        eyes.setColor(0xFFFFFFFF);
        eyes.setStrokeCap(Paint.Cap.ROUND);
        eyes.setStrokeJoin(Paint.Join.ROUND);
        ring.setStyle(Paint.Style.STROKE);
        ring.setStrokeCap(Paint.Cap.ROUND);
    }

    void setState(String s) {
        state = s == null ? "awake" : s;
        invalidate();
    }

    private void eye(float s, float ox, float oy, float footX, float apexX, float apexY, float innerX) {
        float footY = 78, innerY = 72;
        float p1x = apexX + (footX - apexX) * 0.16f, p1y = apexY + (footY - apexY) * 0.16f;
        float p2x = apexX + (innerX - apexX) * 0.224f, p2y = apexY + (innerY - apexY) * 0.224f;
        path.moveTo(ox + footX * s, oy + footY * s);
        path.lineTo(ox + p1x * s, oy + p1y * s);
        path.quadTo(ox + apexX * s, oy + apexY * s, ox + p2x * s, oy + p2y * s);
        path.lineTo(ox + innerX * s, oy + innerY * s);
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

        // 笑眼（暂停时眯起来）
        float s = r * 1.15f / 88f;
        float ox = cx - 60 * s, oy = cy - 63 * s;
        float apexY = paused ? 70 : 44;
        path.reset();
        eye(s, ox, oy, 16, 36, apexY, 52);
        eye(s, ox, oy, 104, 84, apexY, 68);
        eyes.setStrokeWidth(12 * s);
        eyes.setAlpha(paused ? 170 : 255);
        c.drawPath(path, eyes);

        postInvalidateOnAnimation();
    }
}
