package com.mindgap.iris;

import android.animation.ValueAnimator;
import android.content.Context;
import android.content.Intent;
import android.graphics.Canvas;
import android.graphics.Paint;
import android.graphics.PixelFormat;
import android.graphics.Path;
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
import android.widget.LinearLayout;

/**
 * 悬浮窗：App 在后台、Iris 醒着时，屏幕边上浮着一个小 Iris，表示还在通话中。
 * 可以拖动，松手吸到屏幕边上；点一下展开三个小圆点：回到对话、暂停/继续、结束（结束要连点两下）。
 */
final class BubbleManager {

    private static WindowManager wm;
    private static LinearLayout root;
    private static BubbleView bubble;
    private static LinearLayout panel;
    private static IconView pauseBtn, endBtn;
    private static WindowManager.LayoutParams lp;
    private static String state = "awake";
    private static boolean endArmed = false;
    private static final Handler main = new Handler(Looper.getMainLooper());

    private BubbleManager() {}

    static int dp(Context c, float v) {
        return Math.round(v * c.getResources().getDisplayMetrics().density);
    }

    static void show(Context ctx) {
        if (root != null || !Settings.canDrawOverlays(ctx)) return;
        Context app = ctx.getApplicationContext();
        wm = (WindowManager) app.getSystemService(Context.WINDOW_SERVICE);
        DisplayMetrics dm = app.getResources().getDisplayMetrics();
        int size = dp(app, 60);

        root = new LinearLayout(app);
        root.setOrientation(LinearLayout.HORIZONTAL);
        root.setGravity(Gravity.CENTER_VERTICAL);
        bubble = new BubbleView(app);
        bubble.setState(state);
        panel = new LinearLayout(app);
        panel.setOrientation(LinearLayout.HORIZONTAL);
        panel.setVisibility(View.GONE);
        int b = dp(app, 44), gap = dp(app, 6);
        IconView back = new IconView(app, IconView.BACK);
        pauseBtn = new IconView(app, "paused".equals(state) ? IconView.PLAY : IconView.PAUSE);
        endBtn = new IconView(app, IconView.MOON);
        for (IconView v : new IconView[] { back, pauseBtn, endBtn }) {
            LinearLayout.LayoutParams p = new LinearLayout.LayoutParams(b, b);
            p.setMargins(gap, 0, gap, 0);
            panel.addView(v, p);
        }
        back.setOnClickListener(v -> backToApp(app));
        pauseBtn.setOnClickListener(v -> {
            IrisPlugin.emit("paused".equals(state) ? "resume" : "pause");
            collapse();
        });
        endBtn.setOnClickListener(v -> {
            if (!endArmed) { // 结束要连点两下，免得误触
                endArmed = true;
                endBtn.setArmed(true);
                main.postDelayed(() -> { endArmed = false; if (endBtn != null) endBtn.setArmed(false); }, 3000);
                return;
            }
            endArmed = false;
            IrisPlugin.emit("end");
            hide();
        });
        root.addView(bubble, new LinearLayout.LayoutParams(size, size));

        int type = Build.VERSION.SDK_INT >= 26 ? WindowManager.LayoutParams.TYPE_APPLICATION_OVERLAY
            : WindowManager.LayoutParams.TYPE_PHONE;
        lp = new WindowManager.LayoutParams(WindowManager.LayoutParams.WRAP_CONTENT, WindowManager.LayoutParams.WRAP_CONTENT,
            type, WindowManager.LayoutParams.FLAG_NOT_FOCUSABLE, PixelFormat.TRANSLUCENT);
        lp.gravity = Gravity.TOP | Gravity.START;
        lp.x = dm.widthPixels - size - dp(app, 6);
        lp.y = dm.heightPixels / 3;
        bubble.setOnTouchListener(new Dragger(app));
        wm.addView(root, lp);
    }

    static void hide() {
        main.post(() -> {
            if (root != null && wm != null) {
                try { wm.removeView(root); } catch (Exception ignored) { }
            }
            root = null; bubble = null; panel = null; pauseBtn = null; endBtn = null;
        });
    }

    static void setState(String s) {
        state = s == null ? "awake" : s;
        main.post(() -> {
            if (bubble != null) bubble.setState(state);
            if (pauseBtn != null) pauseBtn.setKind("paused".equals(state) ? IconView.PLAY : IconView.PAUSE);
        });
    }

    private static void backToApp(Context app) {
        Intent i = new Intent(app, MainActivity.class)
            .addFlags(Intent.FLAG_ACTIVITY_NEW_TASK | Intent.FLAG_ACTIVITY_REORDER_TO_FRONT);
        app.startActivity(i);
    }

    private static void toggle() {
        if (panel == null) return;
        if (panel.getVisibility() == View.VISIBLE) { collapse(); return; }
        // 在屏幕右边时，三个圆点放在小 Iris 左边
        boolean right = lp.x > root.getResources().getDisplayMetrics().widthPixels / 2;
        root.removeView(panel);
        root.addView(panel, right ? 0 : 1);
        panel.setVisibility(View.VISIBLE);
        if (right) lp.x = Math.max(0, lp.x - dp(root.getContext(), 168));
        wm.updateViewLayout(root, lp);
    }

    private static void collapse() {
        if (panel == null || panel.getVisibility() != View.VISIBLE) return;
        boolean right = root.indexOfChild(panel) == 0;
        panel.setVisibility(View.GONE);
        if (right) lp.x = lp.x + dp(root.getContext(), 168);
        wm.updateViewLayout(root, lp);
    }

    /** 拖动小 Iris，松手吸到最近的屏幕边；没怎么动就算点了一下。 */
    private static final class Dragger implements View.OnTouchListener {
        private final int slop;
        private float downX, downY;
        private int startX, startY;
        private boolean dragging;

        Dragger(Context c) {
            slop = ViewConfiguration.get(c).getScaledTouchSlop();
        }

        @Override
        public boolean onTouch(View v, MotionEvent e) {
            switch (e.getActionMasked()) {
                case MotionEvent.ACTION_DOWN:
                    downX = e.getRawX(); downY = e.getRawY();
                    startX = lp.x; startY = lp.y;
                    dragging = false;
                    return true;
                case MotionEvent.ACTION_MOVE:
                    float dx = e.getRawX() - downX, dy = e.getRawY() - downY;
                    if (!dragging && Math.hypot(dx, dy) > slop) { dragging = true; collapse(); startX = lp.x; startY = lp.y; downX = e.getRawX(); downY = e.getRawY(); }
                    if (dragging) {
                        lp.x = startX + Math.round(e.getRawX() - downX);
                        lp.y = startY + Math.round(e.getRawY() - downY);
                        wm.updateViewLayout(root, lp);
                    }
                    return true;
                case MotionEvent.ACTION_UP:
                    if (!dragging) { toggle(); return true; }
                    int screen = v.getResources().getDisplayMetrics().widthPixels;
                    int target = lp.x + root.getWidth() / 2 < screen / 2 ? dp(v.getContext(), 6)
                        : screen - root.getWidth() - dp(v.getContext(), 6);
                    ValueAnimator anim = ValueAnimator.ofInt(lp.x, target).setDuration(220);
                    anim.addUpdateListener(a -> {
                        if (root == null) return;
                        lp.x = (int) a.getAnimatedValue();
                        wm.updateViewLayout(root, lp);
                    });
                    anim.start();
                    return true;
                default:
                    return false;
            }
        }
    }

    /** 面板上的小圆点：深色圆底 + 白色细线图标。 */
    static final class IconView extends View {
        static final int BACK = 0, PAUSE = 1, PLAY = 2, MOON = 3;
        private int kind;
        private boolean armed;
        private final Paint bg = new Paint(Paint.ANTI_ALIAS_FLAG);
        private final Paint line = new Paint(Paint.ANTI_ALIAS_FLAG);
        private final Path p = new Path();

        IconView(Context c, int kind) {
            super(c);
            this.kind = kind;
            line.setStyle(Paint.Style.STROKE);
            line.setColor(0xFFFFFFFF);
            line.setStrokeCap(Paint.Cap.ROUND);
            line.setStrokeJoin(Paint.Join.ROUND);
            setClickable(true);
        }

        void setKind(int k) { kind = k; invalidate(); }
        void setArmed(boolean a) { armed = a; invalidate(); }

        @Override
        protected void onDraw(Canvas c) {
            float w = getWidth(), h = getHeight(), cx = w / 2, cy = h / 2, u = w / 24f;
            bg.setColor(armed ? 0xEEE5484D : 0xE61C1820);
            c.drawCircle(cx, cy, w / 2, bg);
            line.setStrokeWidth(1.8f * u);
            p.reset();
            if (kind == BACK) { // 弯回去的箭头
                p.moveTo(cx - 3 * u, cy - 5 * u); p.lineTo(cx - 7 * u, cy - u); p.lineTo(cx - 3 * u, cy + 3 * u);
                p.moveTo(cx - 7 * u, cy - u); p.lineTo(cx + 3 * u, cy - u);
                p.quadTo(cx + 7 * u, cy - u, cx + 7 * u, cy + 3 * u); p.quadTo(cx + 7 * u, cy + 6 * u, cx + 3 * u, cy + 6 * u);
            } else if (kind == PAUSE) {
                p.moveTo(cx - 3 * u, cy - 5 * u); p.lineTo(cx - 3 * u, cy + 5 * u);
                p.moveTo(cx + 3 * u, cy - 5 * u); p.lineTo(cx + 3 * u, cy + 5 * u);
            } else if (kind == PLAY) {
                p.moveTo(cx - 3 * u, cy - 5 * u); p.lineTo(cx + 5 * u, cy); p.lineTo(cx - 3 * u, cy + 5 * u); p.close();
            } else { // 月亮：结束，睡去
                p.addCircle(cx, cy, 6 * u, Path.Direction.CW);
                Path cut = new Path();
                cut.addCircle(cx + 3.5f * u, cy - 3 * u, 5.5f * u, Path.Direction.CW);
                p.op(cut, Path.Op.DIFFERENCE);
            }
            c.drawPath(p, line);
        }
    }
}
