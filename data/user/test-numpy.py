# a short test to import numpy

try:
    import numpy as np
except ImportError as err:
    raise ImportError("unable to import numpy") from err

a = np.array([1, 2, 3])
print(a * 2)  # [2 4 6]
