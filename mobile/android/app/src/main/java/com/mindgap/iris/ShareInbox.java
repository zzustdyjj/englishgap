package com.mindgap.iris;

import android.content.ContentResolver;
import android.content.Context;
import android.content.Intent;
import android.graphics.Bitmap;
import android.graphics.BitmapFactory;
import android.net.Uri;
import android.os.Build;
import android.util.Base64;

import com.getcapacitor.JSArray;
import com.getcapacitor.JSObject;

import java.io.ByteArrayOutputStream;
import java.io.InputStream;
import java.util.ArrayList;
import java.util.concurrent.ExecutorService;
import java.util.concurrent.Executors;

/**
 * 别的应用"分享"给 Iris 的东西（截图、视频链接、一段文字）：先在这里缩小、存着，
 * 再通知网页来取（Iris.takeShare()）。网页可能还没加载完，所以不直接推过去。
 */
final class ShareInbox {

    private static final int MAX_SIDE = 2000;   // 截图缩到长边 2000 像素以内，和网页里自己选图时一样
    private static final int MAX_IMAGES = 4;
    private static final ExecutorService worker = Executors.newSingleThreadExecutor();
    private static JSObject pending;

    private ShareInbox() {}

    /** 是分享进来的 Intent 就处理（后台线程里读图），处理完通知网页。 */
    static void accept(Context ctx, Intent intent) {
        if (intent == null) return;
        String action = intent.getAction();
        if (!Intent.ACTION_SEND.equals(action) && !Intent.ACTION_SEND_MULTIPLE.equals(action)) return;
        ArrayList<Uri> uris = new ArrayList<>();
        if (Intent.ACTION_SEND_MULTIPLE.equals(action)) {
            ArrayList<Uri> list = parcelableList(intent);
            if (list != null) uris.addAll(list);
        } else {
            Uri one = parcelable(intent);
            if (one != null) uris.add(one);
        }
        String text = intent.getStringExtra(Intent.EXTRA_TEXT);
        String subject = intent.getStringExtra(Intent.EXTRA_SUBJECT);
        ContentResolver resolver = ctx.getContentResolver();
        // 读完就不再处理同一个 Intent（转屏、回到前台时 getIntent() 还是它）
        intent.setAction(null);
        worker.execute(() -> {
            JSArray images = new JSArray();
            int skipped = 0;
            for (Uri uri : uris) {
                if (images.length() >= MAX_IMAGES) { skipped++; continue; }
                String data = shrink(resolver, uri);
                if (data != null) images.put(data);
            }
            JSObject share = new JSObject();
            share.put("images", images);
            share.put("skipped", skipped);
            share.put("text", text == null ? "" : text);
            share.put("subject", subject == null ? "" : subject);
            synchronized (ShareInbox.class) { pending = share; }
            IrisPlugin.shareArrived();
        });
    }

    /** 网页来取：取走就清空。 */
    static synchronized JSObject take() {
        JSObject s = pending;
        pending = null;
        return s;
    }

    static synchronized boolean hasPending() {
        return pending != null;
    }

    /** 读一张图，缩到长边 MAX_SIDE 以内，转成 JPEG 的 base64；读不了返回 null。 */
    private static String shrink(ContentResolver resolver, Uri uri) {
        try {
            BitmapFactory.Options bounds = new BitmapFactory.Options();
            bounds.inJustDecodeBounds = true;
            try (InputStream in = resolver.openInputStream(uri)) { BitmapFactory.decodeStream(in, null, bounds); }
            int side = Math.max(bounds.outWidth, bounds.outHeight);
            if (side <= 0) return null;
            BitmapFactory.Options opts = new BitmapFactory.Options();
            opts.inSampleSize = 1;
            while (side / (opts.inSampleSize * 2) >= MAX_SIDE) opts.inSampleSize *= 2;
            Bitmap bmp;
            try (InputStream in = resolver.openInputStream(uri)) { bmp = BitmapFactory.decodeStream(in, null, opts); }
            if (bmp == null) return null;
            int longSide = Math.max(bmp.getWidth(), bmp.getHeight());
            if (longSide > MAX_SIDE) {
                float k = (float) MAX_SIDE / longSide;
                Bitmap scaled = Bitmap.createScaledBitmap(bmp, Math.round(bmp.getWidth() * k), Math.round(bmp.getHeight() * k), true);
                bmp.recycle();
                bmp = scaled;
            }
            ByteArrayOutputStream out = new ByteArrayOutputStream();
            bmp.compress(Bitmap.CompressFormat.JPEG, 88, out);
            bmp.recycle();
            return Base64.encodeToString(out.toByteArray(), Base64.NO_WRAP);
        } catch (Exception e) {
            return null;
        }
    }

    @SuppressWarnings("deprecation")
    private static Uri parcelable(Intent intent) {
        if (Build.VERSION.SDK_INT >= 33) return intent.getParcelableExtra(Intent.EXTRA_STREAM, Uri.class);
        return intent.getParcelableExtra(Intent.EXTRA_STREAM);
    }

    @SuppressWarnings("deprecation")
    private static ArrayList<Uri> parcelableList(Intent intent) {
        if (Build.VERSION.SDK_INT >= 33) return intent.getParcelableArrayListExtra(Intent.EXTRA_STREAM, Uri.class);
        return intent.getParcelableArrayListExtra(Intent.EXTRA_STREAM);
    }
}
