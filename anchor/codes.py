"""
Epoch codes: the secret code that a chirp carries.

An epoch is one chirp period (1,2,3,4...)
Each epoch gets a random code, then the device proves it heard chirp n by sending back the epoch n code. 
"""

import secrets #random numbers that are safe for secrets - similar to random but more secure

# The characters a code is made of: 
ALPHABET = "abcdefghjkmnpqrstuvwxyz23456789"
CODE_LEN = 6

class CodeBook:
    def __init__(self, room_id: str = "r1", window: int = 1):
        #window = how many of the most recent epochs' codes are accepted.
        if window < 1:
            raise ValueError("window must be >= 1")
        self.room_id = room_id
        self.window = window
        self.epoch = 0  # the current epoch number
        self._codes: dict[int, str] = {}  # epoch -> payload (what the chirp carries), only for accepted epochs

    def next_epoch(self) -> tuple[int, str, int | None]:
        """
        Start a new epoch
        Returns (epoch, payload, closed_epoch). 
        payload is what the chirp carries.
        closed_epoch is the epoch whose code just stopped being accepted (None during the first few epochs).
        """
        self.epoch += 1
        code = "".join(secrets.choice(ALPHABET) for _ in range(CODE_LEN))
        payload = self.room_id + code
        self._codes[self.epoch] = payload

        # Forget the code that just fell out of the window.
        closed = self.epoch - self.window
        if closed >= 1:
            del self._codes[closed]
            return self.epoch, payload, closed
        return self.epoch, payload, None

    def check(self, payload: str) -> int | None:
        """Which accepted epoch does this payload belong to? None if invalid/too old."""
        for epoch, known in self._codes.items():
            if secrets.compare_digest(known.encode(), str(payload).encode()):
                return epoch
        return None