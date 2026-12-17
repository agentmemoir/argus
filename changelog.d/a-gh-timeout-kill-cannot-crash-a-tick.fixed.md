A `gh` call that times out ends as a timeout refusal even when its process group has already exited at the deadline, instead of raising an operating-system error that halted the tick.
