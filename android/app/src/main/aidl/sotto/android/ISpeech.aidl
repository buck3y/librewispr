package sotto.android;

import android.os.SharedMemory;

/** Between the keyboard and the process that runs the speech model. */
interface ISpeech {
    /** So that a model that hangs can be stopped. */
    int pid();

    /** Get the model in this folder ready. */
    void load(String folder);

    /** 16 kHz mono 16-bit sound to text. */
    String transcribe(String folder, in SharedMemory sound, int bytes);
}
