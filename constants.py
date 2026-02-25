import os
from enum import IntEnum


class CoinFlip(IntEnum):

    heads = 1
    tails = 2

STAFF_ROLE = int(os.getenv('STAFF_ROLE'))
if not STAFF_ROLE:
    STAFF_ROLE = 0