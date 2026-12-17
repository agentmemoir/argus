The driver self-test fixture copies the driver code without bytecode. Parallel self-test jobs wrote bytecode into the live tree while the fixture copied it, so a job could fail before any case ran.
