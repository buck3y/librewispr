package sotto.android;

/** Between the keyboard and the process that runs the clean-up model. */
interface IWriter {
    int pid();

    /** Get the model in this file ready, and read the instructions ahead of time. */
    void load(String file, String instructions);

    /** What the model makes of `said`, or null when it can't, or not within `budget` ms. */
    String write(String file, String instructions, String more, String said, int most, long budget);

    /** How the last one went: for measurements. */
    String stats();
}
