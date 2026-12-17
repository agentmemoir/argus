The driver's portable lock, used without flock, records its owner's pid and is taken over when that pid is gone, so a tick killed outright no longer blocks every later tick.
