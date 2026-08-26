/* AudioTrackPlayer.java — Play raw PCM through Android AudioTrack (Java audio pipeline).
 *
 * This triggers the full AudioFlinger effects chain including RJDSP.
 * Compile with: javac AudioTrackPlayer.java  (needs android.jar)
 *
 * Or use as a single-file app_process launcher:
 *   adb push AudioTrackPlayer.java /data/local/tmp/
 *   adb push probe.pcm /data/local/tmp/
 *   CLASSPATH=/data/local/tmp app_process / com.example.AudioTrackPlayer /data/local/tmp/probe.pcm 48000 2
 *
 * This uses AudioTrack in streaming mode which goes through the mixer and
 * triggers any installed effects (including RJDSP's AudioEffect hook).
 */

import android.media.AudioTrack;
import android.media.AudioFormat;
import android.media.AudioManager;
import java.io.FileInputStream;

public class AudioTrackPlayer {
    public static void main(String[] args) throws Exception {
        if (args.length < 3) {
            System.err.println("Usage: AudioTrackPlayer <pcm_path> <sample_rate> <channels>");
            System.exit(1);
        }
        String path = args[0];
        int sr = Integer.parseInt(args[1]);
        int channels = Integer.parseInt(args[2]);

        int channelConfig = channels == 2 ?
            AudioFormat.CHANNEL_OUT_STEREO : AudioFormat.CHANNEL_OUT_MONO;
        int bufferSize = AudioTrack.getMinBufferSize(sr, channelConfig,
            AudioFormat.ENCODING_PCM_FLOAT);
        if (bufferSize < 1024) bufferSize = 4096;

        AudioTrack track = new AudioTrack(
            AudioManager.STREAM_MUSIC,
            sr,
            channelConfig,
            AudioFormat.ENCODING_PCM_FLOAT,
            bufferSize,
            AudioTrack.MODE_STREAM);

        FileInputStream fis = new FileInputStream(path);
        byte[] buf = new byte[bufferSize * channels * 4];
        int totalRead = 0;

        track.play();
        int n;
        while ((n = fis.read(buf)) > 0) {
            track.write(buf, 0, n, AudioTrack.WRITE_BLOCKING);
            totalRead += n;
        }
        fis.close();

        // Let the buffer drain
        Thread.sleep(500);
        track.stop();
        track.release();

        System.err.println("Played " + totalRead + " bytes");
    }
}