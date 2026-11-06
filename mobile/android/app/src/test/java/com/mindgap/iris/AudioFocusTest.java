package com.mindgap.iris;

import android.media.AudioManager;
import org.junit.Test;
import static org.junit.Assert.*;

public class AudioFocusTest {
    @Test public void transientInterruptionAndGainAreDifferentFromPermanentLoss() {
        assertEquals("focus_transient", AudioRoute.focusAction(AudioManager.AUDIOFOCUS_LOSS_TRANSIENT));
        // 语音教学被压低音量会漏听，短暂 duck 也暂停并等待恢复。
        assertEquals("focus_transient", AudioRoute.focusAction(AudioManager.AUDIOFOCUS_LOSS_TRANSIENT_CAN_DUCK));
        assertEquals("focus_gain", AudioRoute.focusAction(AudioManager.AUDIOFOCUS_GAIN));
        assertEquals("focus_loss", AudioRoute.focusAction(AudioManager.AUDIOFOCUS_LOSS));
        assertNull(AudioRoute.focusAction(0));
    }
}
