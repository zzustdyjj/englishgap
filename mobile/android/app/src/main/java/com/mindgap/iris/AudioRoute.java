package com.mindgap.iris;

import android.content.Context;
import android.media.AudioDeviceCallback;
import android.media.AudioDeviceInfo;
import android.media.AudioManager;
import android.media.AudioAttributes;
import android.media.AudioFocusRequest;
import android.os.Build;
import android.os.Handler;
import android.os.Looper;

/**
 * Iris 的声音从哪儿出来：一律扩声器；插了有线耳机、连了蓝牙耳机就走耳机。
 * 通话时网页开着麦克风，安卓会切到“通话模式”，很多手机在这个模式下默认改走听筒——所以通话期间明确指定出口，
 * 中途插拔耳机也跟着换；通话结束就交还给系统（不通话时本来就是扩声器）。
 */
final class AudioRoute {

    private static AudioDeviceCallback watcher;
    private static AudioFocusRequest focus;
    private static Integer previousMode;
    private static final AudioManager.OnAudioFocusChangeListener focusChange = change -> {
        // 系统临时抢占不能等同于用户点静音；焦点回来后网页恢复原来的播放位置。
        String action = focusAction(change);
        if (previousMode != null && action != null) IrisPlugin.emit(action);
    };

    static String focusAction(int change) {
        switch (change) {
            case AudioManager.AUDIOFOCUS_LOSS_TRANSIENT:
            case AudioManager.AUDIOFOCUS_LOSS_TRANSIENT_CAN_DUCK: return "focus_transient";
            case AudioManager.AUDIOFOCUS_GAIN: return "focus_gain";
            case AudioManager.AUDIOFOCUS_LOSS: return "focus_loss";
            default: return null;
        }
    }

    private AudioRoute() {}

    static void call(Context ctx, boolean on) {
        AudioManager am = (AudioManager) ctx.getSystemService(Context.AUDIO_SERVICE);
        if (am == null) return;
        if (on) {
            if(previousMode==null){
                previousMode=am.getMode();
                if(Build.VERSION.SDK_INT>=26){
                    focus=new AudioFocusRequest.Builder(AudioManager.AUDIOFOCUS_GAIN_TRANSIENT)
                        .setAudioAttributes(new AudioAttributes.Builder().setUsage(AudioAttributes.USAGE_VOICE_COMMUNICATION).setContentType(AudioAttributes.CONTENT_TYPE_SPEECH).build())
                        .setOnAudioFocusChangeListener(focusChange,new Handler(Looper.getMainLooper())).build();
                    am.requestAudioFocus(focus);
                }else am.requestAudioFocus(focusChange,AudioManager.STREAM_VOICE_CALL,AudioManager.AUDIOFOCUS_GAIN_TRANSIENT);
                am.setMode(AudioManager.MODE_IN_COMMUNICATION);
            }
            apply(am);
            if (watcher == null) {
                watcher = new AudioDeviceCallback() {
                    @Override public void onAudioDevicesAdded(AudioDeviceInfo[] added) { apply(am); }
                    @Override public void onAudioDevicesRemoved(AudioDeviceInfo[] removed) { apply(am); }
                };
                am.registerAudioDeviceCallback(watcher, new Handler(Looper.getMainLooper()));
            }
        } else {
            if (watcher != null) {
                am.unregisterAudioDeviceCallback(watcher);
                watcher = null;
            }
            if (Build.VERSION.SDK_INT >= 31) am.clearCommunicationDevice();
            else am.setSpeakerphoneOn(false);
            if(previousMode!=null){
                if(am.getMode()==AudioManager.MODE_IN_COMMUNICATION)am.setMode(previousMode);
                previousMode=null;
                if(Build.VERSION.SDK_INT>=26&&focus!=null){am.abandonAudioFocusRequest(focus);focus=null;}
                else am.abandonAudioFocus(focusChange);
            }
        }
    }

    private static boolean isHeadset(int type) {
        return type == AudioDeviceInfo.TYPE_WIRED_HEADSET || type == AudioDeviceInfo.TYPE_WIRED_HEADPHONES
            || type == AudioDeviceInfo.TYPE_USB_HEADSET || type == AudioDeviceInfo.TYPE_BLUETOOTH_SCO
            || type == AudioDeviceInfo.TYPE_BLUETOOTH_A2DP
            || (Build.VERSION.SDK_INT >= 31 && type == AudioDeviceInfo.TYPE_BLE_HEADSET);
    }

    private static void apply(AudioManager am) {
        if (Build.VERSION.SDK_INT >= 31) {
            AudioDeviceInfo headset = null, speaker = null;
            for (AudioDeviceInfo d : am.getAvailableCommunicationDevices()) {
                if (isHeadset(d.getType()) && headset == null) headset = d;
                if (d.getType() == AudioDeviceInfo.TYPE_BUILTIN_SPEAKER) speaker = d;
            }
            AudioDeviceInfo pick = headset != null ? headset : speaker;
            if (pick != null) am.setCommunicationDevice(pick);
            return;
        }
        boolean headset = false;
        for (AudioDeviceInfo d : am.getDevices(AudioManager.GET_DEVICES_OUTPUTS)) headset |= isHeadset(d.getType());
        am.setSpeakerphoneOn(!headset);
    }
}
