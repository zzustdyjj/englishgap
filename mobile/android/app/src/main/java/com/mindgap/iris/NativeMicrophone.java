package com.mindgap.iris;

import android.media.*;
import android.media.audiofx.*;
import android.util.Base64;

/** PCM capture belongs to the microphone foreground service, not WebView visibility. */
final class NativeMicrophone {
    static final int RATE=16000;
    interface Sink {void frame(String base64);void failed(String message);}
    private static volatile AudioRecord recorder;
    private static AcousticEchoCanceler echo;
    private static NoiseSuppressor noise;
    private NativeMicrophone(){}
    static boolean running(){return recorder!=null;}
    static synchronized void start(Sink sink){
        stop();
        int min=AudioRecord.getMinBufferSize(RATE,AudioFormat.CHANNEL_IN_MONO,AudioFormat.ENCODING_PCM_16BIT);
        if(min<=0)throw new IllegalStateException("手机不支持此录音格式");
        AudioRecord record=new AudioRecord(MediaRecorder.AudioSource.VOICE_COMMUNICATION,RATE,AudioFormat.CHANNEL_IN_MONO,AudioFormat.ENCODING_PCM_16BIT,Math.max(min,6400));
        if(record.getState()!=AudioRecord.STATE_INITIALIZED){record.release();throw new IllegalStateException("麦克风没能初始化");}
        recorder=record;
        try {
            if(AcousticEchoCanceler.isAvailable()){echo=AcousticEchoCanceler.create(record.getAudioSessionId());if(echo!=null)echo.setEnabled(true);}
            if(NoiseSuppressor.isAvailable()){noise=NoiseSuppressor.create(record.getAudioSessionId());if(noise!=null)noise.setEnabled(true);}
            record.startRecording();
            if(record.getRecordingState()!=AudioRecord.RECORDSTATE_RECORDING)throw new IllegalStateException("麦克风未开始收音");
        }catch(RuntimeException e){stop();throw e;}
        Thread thread=new Thread(()->{
            android.os.Process.setThreadPriority(android.os.Process.THREAD_PRIORITY_AUDIO);
            short[] samples=new short[1600];
            while(recorder==record){
                int read=record.read(samples,0,samples.length,AudioRecord.READ_BLOCKING);
                if(recorder!=record)break;
                if(read<=0){sink.failed("录音中断，请重新开启通话");break;}
                byte[] bytes=new byte[read*2];
                for(int n=0;n<read;n++){bytes[n*2]=(byte)samples[n];bytes[n*2+1]=(byte)(samples[n]>>8);}
                sink.frame(Base64.encodeToString(bytes,Base64.NO_WRAP));
            }
        },"saturn-microphone");thread.start();
    }
    static synchronized void stop(){
        AudioRecord old=recorder;recorder=null;
        if(old!=null){try{old.stop();}catch(IllegalStateException ignored){}old.release();}
        if(echo!=null){echo.release();echo=null;}if(noise!=null){noise.release();noise=null;}
    }
}
